"""What a finished charge becomes in Spritmonitor.de, and how it is sent.

Spritmonitor is a fuel and charging logbook: each entry is one fill-up or one
charge, with its odometer, its energy and what it cost, and the logbook works
out consumption and costs from the series. Its users type every charge in by
hand. BavarianData already keeps each plug-in as one record (``history/``), so
this files that record as the entry, once, after the cable came out.

Home Assistant-free, like ``abrp.py``: the entry, the settings, which records
are due and the HTTP calls are plain functions, unit-tested without an HA
install. ``spritmonitor_push.py`` decides when to send.

**One record, one entry, once.** A record is due when it has ended after
sending was switched on, its plug-in is over (the runs of a plug-in are folded
into one record at the unplug, so an earlier send would split one charge into
several entries), and nothing it overlaps was sent before. Each entry carries a
``clientid`` derived from the record, and Spritmonitor stores a repeat of it as
the same entry: a reply lost on the way never makes a duplicate.

**Say which reading it is.** ``grid_kwh`` (a wallbox meter, or BMW's charging
history) is what the charger delivered; ``energy_kwh`` is what reached the
pack, losses not included. Spritmonitor has a field for exactly that
(``charge_info``: ``source_wallbox`` / ``source_vehicle``), so the entry names
its source and the logbook can tell them apart.

**The logbook's first entry is a ``first``.** With no entry before it there is
no distance to it, and Spritmonitor files a ``full`` one as invalid and loses
its SoC, which the next partial charge needs as its starting point. A
``first`` keeps it (``updatefuelings``: a first sets the level to its own SoC,
a full one to 100 %).

**An incomplete figure doesn't get its own consumption.** A charge caught late,
or one Home Assistant restarted through, holds only a floor on its energy.
Filed with its SoC it would claim a consumption from too few kilowatt-hours, so
it goes as a partial charge without one: Spritmonitor then carries its energy
on to the next charge that has a SoC, and the note says why.
"""

from __future__ import annotations

import enum
import hashlib
import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, tzinfo, UTC
from typing import Any

import aiohttp

from .const import (
    OPTION_SPRITMONITOR_ENABLED,
    OPTION_SPRITMONITOR_FUELSORT,
    OPTION_SPRITMONITOR_LABEL,
    OPTION_SPRITMONITOR_SINCE,
    OPTION_SPRITMONITOR_TANK,
    OPTION_SPRITMONITOR_TOKEN,
    OPTION_SPRITMONITOR_TRIP_UNIT,
    OPTION_SPRITMONITOR_VEHICLE,
)
from .history.models import ChargingSession
from .vehicle_options import SPRITMONITOR_OPTIONS, cars_with_own

_LOGGER = logging.getLogger(__name__)

API_URL = "https://api.spritmonitor.de/v1/"
# Spritmonitor's application id for BavarianData, issued by Spritmonitor for
# this integration. It names the client, it is no login and grants nothing on
# its own (every call also needs the user's token), so it lives in git.
APP_ID = "587cd2596d3f4e4a55a5ffe4c3f348ff"
# So Spritmonitor's logs can tell this integration from other Home Assistant
# setups, which share aiohttp's default agent.
USER_AGENT = "BavarianData/HomeAssistant (https://github.com/JustChr/BavarianData)"
TIMEOUT = aiohttp.ClientTimeout(total=20)

# Spritmonitor's own ids (its API's fuelsorts.json, tanks.json, quantityunits.json).
TANKTYPE_ELECTRICITY = 5
FUELSORT_ELECTRICITY = 19
FUELSORT_GREEN_ELECTRICITY = 24
ELECTRIC_FUELSORTS = frozenset({FUELSORT_ELECTRICITY, FUELSORT_GREEN_ELECTRICITY})
QUANTITY_UNIT_KWH = 5
PRICE_TOTAL = 0
TRIP_UNIT_MILES = "mi"
KM_PER_MILE = 1.609344

# A charge that ended at this level or above is a full one. Spritmonitor reads
# "full" as a full battery; anything less goes as a partial charge with its
# SoC, which gets a consumption of its own just the same.
FULL_AT_PERCENT = 99.5

# Spritmonitor's limits on the optional charging fields (its FuelingForm);
# a value outside them would get the whole entry refused, so it is left out.
POWER_KW_RANGE = (1.0, 1000.0)
DURATION_MAX_MIN = 60000

# Written into the entry's note when its energy is only a floor.
NOTE_INCOMPLETE = "BavarianData: energy incomplete (charge seen only in part)"

# How many sent records the log keeps per car. A car charges once or twice a
# day at most, and a record is only ever due once, shortly after it ended.
SENT_LOG_SIZE = 200


class Result(enum.Enum):
    """How a call went, in the terms the Configure screen and the log report."""

    OK = "ok"
    # The user's token was refused (HTTP 401): a setting to fix.
    REJECTED = "rejected"
    # BavarianData's application id was refused (HTTP 403, "Invalid application
    # identifier"): no token helps, only a release with an id Spritmonitor takes.
    APP_REFUSED = "app_refused"
    # Spritmonitor answered, but refused the entry's values (``errors`` > 0,
    # with the form's messages per field).
    INVALID = "invalid"
    # Spritmonitor answered, but the Spritmonitor vehicle or tank takes no entries
    # (deleted, someone else's, unreadable): a setting to fix, not a charge.
    NO_TARGET = "no_target"
    # Nothing usable came back: no network, a timeout, Spritmonitor down.
    UNREACHABLE = "unreachable"


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------


@dataclass
class SpritmonitorCar:
    """One car's Spritmonitor settings."""

    enabled: bool = False
    token: str = ""
    vehicle: int | None = None
    tank: int | None = None
    fuelsort: int = FUELSORT_ELECTRICITY
    trip_unit: str = "km"
    label: str = ""
    since: datetime | None = None

    @property
    def sends(self) -> bool:
        return (
            self.enabled
            and bool(self.token)
            and self.vehicle is not None
            and self.tank is not None
            and self.since is not None
        )


@dataclass
class SpritmonitorConfig:
    """The Spritmonitor settings, read off the config entry's options."""

    cars: dict[str, SpritmonitorCar] = field(default_factory=dict)

    def car(self, vin: str) -> SpritmonitorCar:
        return self.cars.get(vin) or SpritmonitorCar()

    def sends(self, vin: str) -> bool:
        """Whether ``vin``'s charges are sent to Spritmonitor."""

        return self.car(vin).sends

    @property
    def any_enabled(self) -> bool:
        return any(car.sends for car in self.cars.values())

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> SpritmonitorConfig:
        own = cars_with_own(options, SPRITMONITOR_OPTIONS)
        return cls(
            cars={
                vin: SpritmonitorCar(
                    enabled=bool(values.get(OPTION_SPRITMONITOR_ENABLED)),
                    token=_text(values.get(OPTION_SPRITMONITOR_TOKEN)),
                    vehicle=_int(values.get(OPTION_SPRITMONITOR_VEHICLE)),
                    tank=_int(values.get(OPTION_SPRITMONITOR_TANK)),
                    fuelsort=fuelsort(values.get(OPTION_SPRITMONITOR_FUELSORT)),
                    trip_unit=_text(values.get(OPTION_SPRITMONITOR_TRIP_UNIT)) or "km",
                    label=_text(values.get(OPTION_SPRITMONITOR_LABEL)),
                    since=_time(values.get(OPTION_SPRITMONITOR_SINCE)),
                )
                for vin, values in own.items()
            },
        )


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(str(value).strip())
    except ValueError:
        return None
    return number if number > 0 else None


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return None if number != number else number


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def fuelsort(value: Any) -> int:
    """An electricity fuel sort; anything else falls back to plain Electricity."""

    number = _int(value)
    return number if number in ELECTRIC_FUELSORTS else FUELSORT_ELECTRICITY


# --------------------------------------------------------------------------
# Which records are due
# --------------------------------------------------------------------------


def client_id(vin: str, session_id: str, salt: str = "") -> str:
    """The entry's idempotency key: 32 hex digits, the same on every resend.

    ``salt`` is a random value kept with the sent log (``spritmonitor_push``):
    the key holds the VIN, and a session id is the VIN plus the charge's start,
    so without it the entry's date would leave little to guess on the way back
    to the VIN.
    """

    digest = hashlib.sha256(f"bavariandata|{salt}|{vin}|{session_id}".encode()).hexdigest()
    return digest[:32]


@dataclass
class SentLog:
    """The records already sent for one car, and their Spritmonitor entries.

    Kept by id *and* by time window: BMW's charging history can widen a
    record to its own window when it is merged in later, which changes the
    record's id, and a record that overlaps one already sent is that charge.
    """

    entries: dict[str, int | None] = field(default_factory=dict)
    windows: list[tuple[datetime, datetime]] = field(default_factory=list)
    # The logbook tank (``Target.key``) these went to. Another tank is another
    # logbook: nothing sent to the old one counts there, its first entry included.
    target: str = ""
    # Sends that got no answer, by window: the clientid they went out with,
    # and how often the server failed on them. A retry reuses the clientid
    # even when BMW's history has moved the record's start (and so its id)
    # since, so a reply lost on the way can't become a second entry.
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def landed(self) -> bool:
        """Whether an entry of ours is known to be in the logbook.

        A refused or given-up charge is in :attr:`entries` without an id: it
        never reached the logbook, which may still be empty. An answer without
        an id leaves it unknown, and asking the logbook again settles that.
        """

        return any(entry_id is not None for entry_id in self.entries.values())

    def has(self, session: ChargingSession) -> bool:
        if any(session_id in self.entries for session_id in session.ids):
            return True
        return any(_overlaps(session, start, stop) for start, stop in self.windows)

    def note(self, session: ChargingSession, entry_id: int | None) -> None:
        self.entries[session.id] = entry_id
        self.windows.append((session.start, session.end or session.start))
        self.attempts = [
            item for item in self.attempts if not _overlaps(session, item.start, item.stop)
        ]
        while len(self.entries) > SENT_LOG_SIZE:
            self.entries.pop(next(iter(self.entries)))
        del self.windows[:-SENT_LOG_SIZE]

    def attempt(self, session: ChargingSession) -> Attempt | None:
        """The unanswered send of this charge, if there was one."""

        return next(
            (item for item in self.attempts if _overlaps(session, item.start, item.stop)), None
        )

    def note_attempt(
        self, session: ChargingSession, clientid: str, *, failed: bool, first: bool = False
    ) -> Attempt:
        """Remember an unanswered send; ``failed`` when the server answered with an error.

        ``first`` when it went as the logbook's first entry: if it was stored
        after all, the tank is no longer empty, and the retry must not turn
        the stored first entry into an ordinary one.
        """

        found = self.attempt(session)
        if found is None:
            found = Attempt(session.start, session.end or session.start, clientid, first=first)
            self.attempts.append(found)
            del self.attempts[:-SENT_LOG_SIZE]
        if failed:
            found.failures += 1
        return found

    def as_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "entries": dict(self.entries),
            "windows": [[start.isoformat(), stop.isoformat()] for start, stop in self.windows],
            "attempts": [
                [
                    item.start.isoformat(),
                    item.stop.isoformat(),
                    item.clientid,
                    item.failures,
                    item.first,
                ]
                for item in self.attempts
            ],
        }

    @classmethod
    def from_dict(cls, data: Any) -> SentLog:
        log = cls()
        if not isinstance(data, Mapping):
            return log
        log.target = _text(data.get("target"))
        entries = data.get("entries")
        if isinstance(entries, Mapping):
            log.entries = {str(key): _int(value) for key, value in entries.items()}
        windows = data.get("windows")
        if isinstance(windows, list):
            for window in windows:
                if not isinstance(window, list) or len(window) != 2:
                    continue
                start, stop = _time(window[0]), _time(window[1])
                if start is not None and stop is not None:
                    log.windows.append((start, stop))
        attempts = data.get("attempts")
        if isinstance(attempts, list):
            for item in attempts:
                if not isinstance(item, list) or len(item) != 5:
                    continue
                start, stop = _time(item[0]), _time(item[1])
                clientid, failures = _text(item[2]), item[3]
                if start is None or stop is None or len(clientid) != 32:
                    continue
                count = failures if isinstance(failures, int) and failures > 0 else 0
                log.attempts.append(Attempt(start, stop, clientid, count, item[4] is True))
        return log


@dataclass
class Attempt:
    """A send that got no answer (see :attr:`SentLog.attempts`)."""

    start: datetime
    stop: datetime
    clientid: str
    failures: int = 0
    first: bool = False


def _overlaps(session: ChargingSession, start: datetime, stop: datetime) -> bool:
    end = session.end or session.start
    if start == stop or session.start == end:
        # A zero-length window still names its moment.
        return start <= end and session.start <= stop
    return start < end and session.start < stop


def skip_reason(session: ChargingSession) -> str | None:
    """Why a record is never sent, or ``None`` if it can be."""

    if session.end is None:
        return "open"
    if session.preconditioning_only:
        # The car heated or cooled itself; nothing went into the battery.
        return "preconditioning"
    energy = _float(session.effective_energy_kwh)
    if energy is None or round(energy, 2) <= 0:
        # Spritmonitor's quantity has two decimals; less would be filed as 0.
        return "no_energy"
    if _float(session.mileage_km) is None:
        # Spritmonitor places an entry by its odometer; without one the
        # logbook can't work out a distance for it.
        return "no_odometer"
    return None


def not_due_reason(
    session: ChargingSession,
    *,
    since: datetime,
    plugged_at: datetime | None,
    sent: SentLog,
) -> str | None:
    """Why a record is not sent now, or ``None`` if it is due.

    ``plugged_at`` is when the car's current plug-in began, ``None`` when no
    cable is in (or the car never says). A record that ended inside an open
    plug-in waits: the unplug folds the plug-in's runs into one record. One
    that ends right where the plug-in begins belongs to the plug-in before.
    """

    end = session.end
    if end is None:
        return "open"
    if end <= since:
        return "before_switched_on"
    if plugged_at is not None and end > plugged_at:
        return "plug_in_open"
    if sent.has(session):
        return "sent"
    return skip_reason(session)


def due(
    sessions: Iterable[ChargingSession],
    *,
    since: datetime,
    plugged_at: datetime | None,
    sent: SentLog,
) -> list[ChargingSession]:
    """The records to send now, oldest first (:func:`not_due_reason`)."""

    found = [
        session
        for session in sessions
        if not_due_reason(session, since=since, plugged_at=plugged_at, sent=sent) is None
    ]
    found.sort(key=lambda session: session.start)
    return found


def held_back(
    sessions: Iterable[ChargingSession],
    *,
    since: datetime,
    plugged_at: datetime | None,
    sent: SentLog,
    count: int = 3,
) -> list[tuple[ChargingSession, str]]:
    """The newest ``count`` records with why each isn't due, newest first.

    For the log when nothing is: says which rule held the last charges back.
    """

    newest = sorted(sessions, key=lambda session: session.end or session.start, reverse=True)
    found = []
    for session in newest[:count]:
        reason = not_due_reason(session, since=since, plugged_at=plugged_at, sent=sent)
        if reason is not None:
            found.append((session, reason))
    return found


# --------------------------------------------------------------------------
# The entry
# --------------------------------------------------------------------------


def _number(value: float, digits: int) -> str:
    text = f"{round(value, digits):.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def incomplete(session: ChargingSession) -> bool:
    """Whether the record's energy is only a floor (see the module docstring)."""

    if session.grid_source == "bmw":
        # BMW's own history covers the whole plug-in, however little of it
        # Home Assistant saw.
        return False
    return bool(session.late_start or session.interrupted)


def charge_entry(
    session: ChargingSession,
    *,
    vin: str,
    car: SpritmonitorCar,
    currencies: Mapping[str, int] | None,
    tz: tzinfo,
    first: bool = False,
    clientid: str | None = None,
    salt: str = "",
) -> dict[str, str]:
    """The form Spritmonitor's ``fueling.json`` gets for one finished record.

    Only call it for a record :func:`skip_reason` lets through. ``first`` when
    the logbook's tank has no entry yet (see the module docstring);
    ``clientid`` to resend under the key an unanswered send went out with;
    ``salt`` goes into a new one (:func:`client_id`).
    """

    end = session.end or session.start
    energy = _float(session.effective_energy_kwh) or 0.0
    measured = session.grid_kwh is not None
    entry: dict[str, str] = {
        "date": end.astimezone(tz).strftime("%d.%m.%Y"),
        "quantity": _number(energy, 2),
        "quantityunitid": str(QUANTITY_UNIT_KWH),
        "fuelsortid": str(car.fuelsort),
        "clientid": clientid or client_id(vin, session.id, salt),
    }

    mileage = _float(session.mileage_km) or 0.0
    if car.trip_unit == TRIP_UNIT_MILES:
        mileage /= KM_PER_MILE
    entry["odometer"] = str(int(round(mileage)))

    soc = _float(session.soc_end)
    if first:
        entry["type"] = "first"
        if soc is not None and soc >= 1:
            entry["percent"] = _number(soc, 0)
        if incomplete(session):
            entry["note"] = NOTE_INCOMPLETE
    elif incomplete(session):
        entry["type"] = "notfull"
        entry["note"] = NOTE_INCOMPLETE
    elif soc is not None and soc >= FULL_AT_PERCENT:
        entry["type"] = "full"
    else:
        entry["type"] = "notfull"
        if soc is not None and soc >= 1:
            entry["percent"] = _number(soc, 0)

    info = []
    method = session.charge_method
    if method in ("ac", "dc"):
        info.append(method)
    info.append("source_wallbox" if measured else "source_vehicle")
    entry["charge_info"] = ",".join(info)

    duration = session.duration_s
    if duration:
        entry["charging_duration"] = str(min(DURATION_MAX_MIN, max(1, round(duration / 60))))
    power = _float(session.peak_power_kw)
    if power is not None and POWER_KW_RANGE[0] <= round(power, 1) <= POWER_KW_RANGE[1]:
        entry["charging_power"] = _number(power, 1)

    price = _price(session.cost, currencies)
    if price is not None:
        entry["price"] = _number(price[0], 2)
        entry["currencyid"] = str(price[1])
        entry["pricetype"] = str(PRICE_TOTAL)
    return entry


# Spritmonitor names a few currencies its own way.
_CURRENCY_ALIASES = {"JPY": "YEN"}


def _price(cost: Any, currencies: Mapping[str, int] | None) -> tuple[float, int] | None:
    """The record's cost as ``(amount, Spritmonitor currency id)``, if it has a whole one."""

    if not isinstance(cost, Mapping) or not currencies or cost.get("partial"):
        return None
    amount = _float(cost.get("amount"))
    code = _text(cost.get("currency")).upper()
    if amount is None or amount < 0 or not code:
        return None
    currency = currencies.get(_CURRENCY_ALIASES.get(code, code))
    return None if currency is None else (amount, currency)


# --------------------------------------------------------------------------
# The API
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    """A Spritmonitor vehicle's electricity tank, as the Configure screen offers it."""

    vehicle: int
    tank: int
    label: str
    trip_unit: str
    fuelsort: int

    @property
    def key(self) -> str:
        return f"{self.vehicle}:{self.tank}"


def _headers(token: str) -> dict[str, str]:
    return {"Application-Id": APP_ID, "Authorization": f"Bearer {token}", "User-Agent": USER_AGENT}


async def _call(
    session: aiohttp.ClientSession,
    path: str,
    *,
    token: str,
    data: Mapping[str, str] | None = None,
    params: Mapping[str, str] | None = None,
) -> tuple[Result, Any]:
    """One request; never raises. Writes are POSTed so the form stays out of URLs.

    A non-200 answer other than 401/403 is ``UNREACHABLE`` with the HTTP
    status as its body, so a caller can tell a server error from silence.
    """

    method = "POST" if data is not None else "GET"
    try:
        async with session.request(
            method,
            API_URL + path,
            headers=_headers(token),
            data=dict(data) if data is not None else None,
            params=dict(params) if params is not None else None,
            timeout=TIMEOUT,
        ) as response:
            if response.status == 401:
                return Result.REJECTED, None
            if response.status == 403:
                return Result.APP_REFUSED, None
            if response.status != 200:
                _LOGGER.debug("[spritmonitor] %s answered HTTP %s", path, response.status)
                return Result.UNREACHABLE, response.status
            body = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.debug("[spritmonitor] %s failed: %s", path, type(err).__name__)
        return Result.UNREACHABLE, None
    return Result.OK, body


def _label(vehicle: Mapping[str, Any], tank: Mapping[str, Any], *, tanks: int) -> str:
    name = " ".join(
        part for part in (_text(vehicle.get("make")), _text(vehicle.get("model"))) if part
    )
    sign = _text(vehicle.get("sign"))
    label = f"{name} ({sign})" if sign else name
    if tanks > 1:
        label = f"{label}, {_text(tank.get('name')) or tank.get('id')}"
    return label or f"#{vehicle.get('id')}"


async def async_targets(
    session: aiohttp.ClientSession, *, token: str
) -> tuple[Result, list[Target]]:
    """The user's vehicles' electricity tanks, for the Configure screen to offer."""

    result, vehicles = await _call(session, "vehicles.json", token=token)
    if result is not Result.OK:
        return result, []
    if not isinstance(vehicles, list):
        return Result.UNREACHABLE, []
    targets: list[Target] = []
    for vehicle in vehicles:
        if not isinstance(vehicle, Mapping) or _int(vehicle.get("id")) is None:
            continue
        vehicle_id = _int(vehicle.get("id"))
        assert vehicle_id is not None
        result, tanks = await _call(session, f"vehicle/{vehicle_id}/tanks.json", token=token)
        if result is not Result.OK:
            return result, []
        if not isinstance(tanks, list):
            continue
        known = [
            tank for tank in tanks if isinstance(tank, Mapping) and _int(tank.get("id")) is not None
        ]
        electric = [
            tank for tank in known if _int(tank.get("fuelsorttype")) == TANKTYPE_ELECTRICITY
        ]
        for tank in electric:
            tank_id = _int(tank.get("id"))
            assert tank_id is not None
            targets.append(
                Target(
                    vehicle=vehicle_id,
                    tank=tank_id,
                    label=_label(vehicle, tank, tanks=len(known)),
                    trip_unit=_text(vehicle.get("tripunit")) or "km",
                    fuelsort=await _last_fuelsort(
                        session, token=token, vehicle=vehicle_id, tank=tank_id
                    ),
                )
            )
    return Result.OK, targets


async def _last_fuelsort(
    session: aiohttp.ClientSession, *, token: str, vehicle: int, tank: int
) -> int:
    """The electricity sort the tank's newest entry used: an owner on green
    electricity keeps it. Plain Electricity when the tank is empty."""

    result, entries = await _call(
        session,
        f"vehicle/{vehicle}/tank/{tank}/fuelings.json",
        token=token,
        params={"limit": "1"},
    )
    if result is not Result.OK or not isinstance(entries, list) or not entries:
        return FUELSORT_ELECTRICITY
    newest = max(
        (entry for entry in entries if isinstance(entry, Mapping)),
        key=lambda entry: _int(entry.get("id")) or 0,
        default=None,
    )
    return fuelsort(None if newest is None else newest.get("fuelsortid"))


async def async_tank_empty(
    session: aiohttp.ClientSession, *, token: str, vehicle: int, tank: int
) -> tuple[Result, bool | None]:
    """Whether the logbook tank has no entry yet; ``None`` when that can't be told.

    With the result: a refused token or app, and a vehicle or tank that is
    gone (404, ``NO_TARGET``), need the user, not another try.
    """

    result, entries = await _call(
        session,
        f"vehicle/{vehicle}/tank/{tank}/fuelings.json",
        token=token,
        params={"limit": "1"},
    )
    if result is Result.UNREACHABLE and entries == 404:
        return Result.NO_TARGET, None
    if result is not Result.OK:
        return result, None
    if not isinstance(entries, list):
        return Result.UNREACHABLE, None
    return Result.OK, not entries


async def async_currencies(
    session: aiohttp.ClientSession, *, token: str
) -> tuple[Result, dict[str, int] | None]:
    """Spritmonitor's currency ids by code (``{"EUR": 0, ...}``), or ``None``.

    With the result, so a refused token is told from a list that could not be
    read: the one needs the user, the other only another try.
    """

    result, body = await _call(session, "currencies.json", token=token)
    if result is not Result.OK:
        return result, None
    if not isinstance(body, list):
        return Result.UNREACHABLE, None
    found: dict[str, int] = {}
    for item in body:
        if not isinstance(item, Mapping):
            continue
        code = _text(item.get("name")).upper()
        number = item.get("id")
        if code and isinstance(number, int) and not isinstance(number, bool):
            found[code] = number
    return (Result.OK, found) if found else (Result.UNREACHABLE, None)


@dataclass
class AddResult:
    result: Result
    entry_id: int | None = None
    messages: Sequence[str] = ()
    # The HTTP status of an error answer (``UNREACHABLE`` only).
    status: int | None = None
    # The form refused the charge level: a battery-electric Spritmonitor vehicle
    # without its battery capacity set refuses any entry that carries one.
    percent_refused: bool = False


def _names_field(errors: Any, name: str) -> bool:
    if isinstance(errors, Mapping):
        return any(key == name or _names_field(value, name) for key, value in errors.items())
    return False


def _messages(errors: Any) -> list[str]:
    if isinstance(errors, Mapping):
        found = []
        for key, value in errors.items():
            for text in _messages(value):
                found.append(f"{key}: {text}")
        return found
    if isinstance(errors, list):
        return [text for item in errors for text in _messages(item)]
    return [str(errors)]


async def async_add(
    session: aiohttp.ClientSession,
    *,
    token: str,
    vehicle: int,
    tank: int,
    entry: Mapping[str, str],
) -> AddResult:
    """File one entry. A repeat of the same ``clientid`` answers with the stored entry."""

    result, body = await _call(
        session, f"vehicle/{vehicle}/tank/{tank}/fueling.json", token=token, data=entry
    )
    if result is Result.UNREACHABLE and body == 404:
        # The vehicle or tank is gone, as ``async_tank_empty`` tells it: a
        # setting to fix, not silence to wait out with every charge behind it.
        return AddResult(Result.NO_TARGET, messages=("not found",))
    if result is not Result.OK:
        status = body if isinstance(body, int) and not isinstance(body, bool) else None
        return AddResult(result, status=status)
    if isinstance(body, Mapping) and _int(body.get("errors")):
        errors = body.get("errormessages")
        if not isinstance(errors, Mapping):
            # The form's messages come per field; a plain list is the
            # controller's own refusal of the vehicle or tank.
            return AddResult(Result.NO_TARGET, messages=_messages(errors))
        return AddResult(
            Result.INVALID,
            messages=_messages(errors),
            percent_refused=_names_field(errors, "percent"),
        )
    if isinstance(body, Mapping):
        return AddResult(Result.OK, entry_id=_int(body.get("id")))
    return AddResult(Result.UNREACHABLE)
