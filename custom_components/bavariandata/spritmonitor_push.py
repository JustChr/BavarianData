"""File each switched-on car's finished charges in Spritmonitor.

The Home Assistant half of the Spritmonitor log; the entry, the settings,
which records are due and the HTTP calls live in the HA-free
``spritmonitor.py``.

Looked at whenever the charging history changes (a run closed, a plug-in
folded at the unplug, BMW's history merged in), a moment after it settles, and
once an hour for anything a failed send left behind. What was sent is kept in
a store of its own, so a restart never sends a charge twice; Spritmonitor's
``clientid`` covers the one case the store can't, a reply lost on the way.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .debug import debug_enabled, mask_vin
from .history.models import ChargingSession
from .spritmonitor import (
    held_back,
    AddResult,
    Result,
    SentLog,
    SpritmonitorCar,
    SpritmonitorConfig,
    async_add,
    async_currencies,
    async_tank_empty,
    charge_entry,
    due,
)

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1
# The history settles in bursts (a run's close, then the fold at the unplug).
SEND_DEBOUNCE_S = 10
# How often a car is looked at again for a charge a failed send left behind.
RETRY_S = 3600
RETRY = timedelta(seconds=RETRY_S)
# A car whose token Spritmonitor refused is asked again this often, not on
# every charge: the log says so once, and the Configure screen says why.
REFUSED_RETRY_S = 6 * 3600
# A charge Spritmonitor's server fails on (HTTP 500, an exception on that
# entry's values) is given up after this many tries, so it can't hold back
# every charge after it. Silence (no answer, a timeout, maintenance) never is.
SERVER_FAILURES_MAX = 3


def store_key(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_spritmonitor"


def _salt(value: Any) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value) else None


async def async_forget_vehicles(hass: HomeAssistant, entry_id: str, vins: list[str]) -> None:
    """Drop these cars' sent logs (the cars left the account).

    Called with the entry unloaded, so no push holds the log in memory and
    writes it back. The entries already in the user's logbook stay theirs.
    """

    store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, store_key(entry_id))
    data = await store.async_load()
    vehicles = data.get("vehicles") if isinstance(data, dict) else None
    if not isinstance(vehicles, dict) or not any(vin in vehicles for vin in vins):
        return
    assert isinstance(data, dict)
    data["vehicles"] = {vin: log for vin, log in vehicles.items() if vin not in vins}
    await store.async_save(data)


class SpritmonitorPush:
    """Keeps each switched-on car's Spritmonitor logbook up with its charges."""

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: Any,
        *,
        config: SpritmonitorConfig,
        entry_id: str,
    ) -> None:
        self.hass = hass
        self._coordinator = coordinator
        self._config = config
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, store_key(entry_id))
        self._logs: dict[str, SentLog] = {}
        # Mixed into every clientid (``spritmonitor.client_id``); made once, kept.
        self._salt = ""
        self._loaded = False
        self._timers: dict[str, Any] = {}
        self._refused: dict[str, float] = {}
        self._said_capacity: set[str] = set()
        # Cars told about a wait Spritmonitor caused (no answer, a server
        # error, no currency list), so an outage is said once, not hourly;
        # cleared by the next entry that goes through.
        self._said_waiting: set[str] = set()
        self._currencies: dict[str, int] | None = None
        self._lock = asyncio.Lock()
        self._clock = time.monotonic
        self._closed = False
        # A save is waiting in the store's delay (``_async_save``).
        self._dirty = False

    @property
    def config(self) -> SpritmonitorConfig:
        return self._config

    @property
    def enabled(self) -> bool:
        return self._config.any_enabled and not self._closed

    def sent_log(self, vin: str) -> SentLog:
        return self._logs.setdefault(vin, SentLog())

    async def async_load(self) -> None:
        """Read what was sent before. A broken store starts empty, never blocks setup."""

        try:
            data = await self._store.async_load()
        except Exception:  # noqa: BLE001 - a corrupt store must not block setup
            _LOGGER.exception("Could not read the Spritmonitor log; starting fresh")
            data = None
        vehicles = data.get("vehicles") if isinstance(data, dict) else None
        if isinstance(vehicles, dict):
            self._logs = {str(vin): SentLog.from_dict(log) for vin, log in vehicles.items()}
        salt = _salt(data.get("salt")) if isinstance(data, dict) else None
        self._salt = salt or secrets.token_hex(16)
        self._loaded = True

    def _data(self) -> dict[str, Any]:
        return {
            "salt": self._salt,
            "vehicles": {vin: log.as_dict() for vin, log in self._logs.items()},
        }

    def _data_to_save(self) -> dict[str, Any]:
        self._dirty = False
        return self._data()

    @callback
    def _async_save(self) -> None:
        self._dirty = True
        self._store.async_delay_save(self._data_to_save, 1)

    @callback
    def apply_config(self, config: SpritmonitorConfig) -> None:
        """Adopt changed settings in place (a reload would restart the stream)."""

        self._config = config
        self._refused.clear()
        self._said_capacity.clear()
        self._said_waiting.clear()
        self._currencies = None

    @callback
    def async_schedule(self, vin: str | None = None) -> None:
        """Queue a look at one car (or all), coalescing a burst."""

        if not self.enabled:
            return
        vins = [vin] if vin else list(self._config.cars)
        for target in vins:
            if not target or target in self._timers or not self._config.sends(target):
                continue

            @callback
            def _fire(_now: Any, target: str = target) -> None:
                self._timers.pop(target, None)
                self.hass.async_create_task(self.async_send_due(target), eager_start=False)

            self._timers[target] = async_call_later(self.hass, SEND_DEBOUNCE_S, _fire)

    async def async_shutdown(self) -> None:
        """Stop, and write the log now rather than in a second.

        Removing a car or the entry runs once this has returned, on a store of
        its own: a delayed write still pending here would land after it and
        bring the removed log back. So a send still under way finishes first
        (its entry is in the user's logbook and must be remembered), then the
        log is written at once, which also drops the pending write. Awaited by
        ``async_unload_entry`` itself, never left to an unload callback that
        Home Assistant stops waiting for. A second call does nothing.
        """

        self._closed = True
        for cancel in self._timers.values():
            cancel()
        self._timers.clear()
        async with self._lock:
            if self._dirty:
                self._dirty = False
                await self._store.async_save(self._data())

    async def async_send_all(self) -> None:
        """The hourly retry."""

        if not self.enabled:
            return
        for vin in list(self._config.cars):
            await self.async_send_due(vin)

    async def async_send_due(self, vin: str) -> None:
        """Send every record of this car that is due, oldest first."""

        if not self.enabled or not self._loaded or not self._config.sends(vin):
            _LOGGER.debug(
                "[spritmonitor] %s: not looked at (switched on: %s, log read: %s)",
                mask_vin(vin),
                self._config.sends(vin) and not self._closed,
                self._loaded,
            )
            return
        refused_at = self._refused.get(vin)
        if refused_at is not None and self._clock() - refused_at < REFUSED_RETRY_S:
            return
        history = self._coordinator.history
        if history is None:
            return
        car = self._config.car(vin)
        assert car.since is not None and car.vehicle is not None and car.tank is not None
        async with self._lock:
            if self._closed:
                # Shut down while this waited for the lock: the log is written.
                return
            log = self.sent_log(vin)
            target = f"{car.vehicle}:{car.tank}"
            if log.target != target:
                # Another logbook: what went to the old one doesn't count here.
                log = self._logs[vin] = SentLog(target=target)
            sessions = history.sessions(vin)
            plugged_at = history.plugged_at(vin)
            pending = due(sessions, since=car.since, plugged_at=plugged_at, sent=log)
            if not pending:
                _LOGGER.debug(
                    "[spritmonitor] %s: nothing due; newest charges: %s",
                    mask_vin(vin),
                    "; ".join(
                        f"ending {(record.end or record.start).isoformat()}: {reason}"
                        for record, reason in held_back(
                            sessions, since=car.since, plugged_at=plugged_at, sent=log
                        )
                    )
                    or "none stored",
                )
                return
            _LOGGER.debug(
                "[spritmonitor] %s: %s charge(s) due, oldest ending %s",
                mask_vin(vin),
                len(pending),
                (pending[0].end or pending[0].start).isoformat(),
            )
            session = async_get_clientsession(self.hass)
            if self._currencies is None:
                result, self._currencies = await async_currencies(session, token=car.token)
                if result in (Result.REJECTED, Result.APP_REFUSED):
                    self._refuse(vin, result, ())
                    return
            if self._currencies is None and any(record.cost for record in pending):
                # Sent now, the charge would go without its price for good.
                self._say_waiting(vin, pending[0], "its list of currencies could not be read")
                return
            # Only a logbook that holds nothing of ours yet can start with this,
            # and it has to: a first charge sent as an ordinary one is filed
            # as invalid, without its charge level. So it waits until
            # Spritmonitor says whether the logbook is empty. A charge it
            # refused is in the log but not in the logbook, so only an entry
            # that landed (it has an id) settles it.
            first = False
            if not log.landed:
                result, empty = await async_tank_empty(
                    session,
                    token=car.token,
                    vehicle=car.vehicle,
                    tank=car.tank,
                )
                if result in (Result.REJECTED, Result.APP_REFUSED, Result.NO_TARGET):
                    self._refuse(vin, result, ("not found",) if result is Result.NO_TARGET else ())
                    return
                if empty is None:
                    self._say_waiting(
                        vin, pending[0], "it could not say whether the logbook is empty"
                    )
                    return
                first = empty
            for record in pending:
                sent = await self._async_send_one(session, vin, car, log, record, first=first)
                if sent is None:
                    return
                # A refused or given-up charge never reached the logbook: the
                # next one is still its first.
                first = first and not sent

    async def _async_send_one(
        self,
        session: Any,
        vin: str,
        car: SpritmonitorCar,
        log: SentLog,
        record: ChargingSession,
        *,
        first: bool,
    ) -> bool | None:
        """File one record: whether it reached the logbook, ``None`` to stop here."""

        unanswered = log.attempt(record)
        if unanswered is not None and unanswered.first:
            first = True
        entry = charge_entry(
            record,
            vin=vin,
            car=car,
            currencies=self._currencies,
            tz=dt_util.get_default_time_zone(),
            first=first,
            clientid=None if unanswered is None else unanswered.clientid,
            salt=self._salt,
        )
        added = await self._async_add(session, car, entry)
        if added.result is Result.INVALID and added.percent_refused and "percent" in entry:
            # The Spritmonitor vehicle has no battery capacity set, and Spritmonitor
            # takes no charge level without one: file the charge without it.
            if vin not in self._said_capacity:
                self._said_capacity.add(vin)
                _LOGGER.warning(
                    "Spritmonitor takes no charge level for %s's Spritmonitor vehicle until "
                    "its battery capacity is set in the vehicle's settings on "
                    "spritmonitor.de; charges go without it meanwhile",
                    mask_vin(vin),
                )
            entry = {key: value for key, value in entry.items() if key != "percent"}
            added = await self._async_add(session, car, entry)
        if added.result in (Result.REJECTED, Result.APP_REFUSED, Result.NO_TARGET):
            self._refuse(vin, added.result, added.messages)
            return None
        if added.result is Result.UNREACHABLE:
            attempt = log.note_attempt(
                record, entry["clientid"], failed=added.status == 500, first=first
            )
            self._async_save()
            if attempt.failures < SERVER_FAILURES_MAX:
                # Left due: the next change or the hourly retry sends it.
                self._say_waiting(
                    vin,
                    record,
                    "it did not answer"
                    if added.status is None
                    else f"it answered HTTP {added.status}",
                )
                return None
            _LOGGER.warning(
                "Spritmonitor failed on the charge of %s ending %s %s times; "
                "skipping it so the charges after it can go",
                mask_vin(vin),
                (record.end or record.start).isoformat(),
                attempt.failures,
            )
        elif added.result is Result.INVALID:
            # Spritmonitor will refuse this one every time; say so once and
            # move on rather than block the charges after it.
            _LOGGER.warning(
                "Spritmonitor refused the charge of %s ending %s: %s",
                mask_vin(vin),
                (record.end or record.start).isoformat(),
                "; ".join(added.messages) or "no reason given",
            )
        self._refused.pop(vin, None)
        self._said_waiting.discard(vin)
        log.note(record, added.entry_id)
        self._async_save()
        if debug_enabled():
            _LOGGER.debug(
                "[spritmonitor] %s %s %s -> %s",
                vin,
                record.id,
                sorted(entry),
                added.result.value,
            )
        return added.result is Result.OK

    def _refuse(self, vin: str, result: Result, messages: Sequence[str]) -> None:
        """Spritmonitor refused this car's token, app or vehicle: said once, retried in hours."""

        if self._refused.get(vin) is None:
            if result is Result.REJECTED:
                _LOGGER.warning(
                    "Spritmonitor refused the token, so no charges reach "
                    "Spritmonitor. Check it in Configure > Share live data > "
                    "Spritmonitor."
                )
            elif result is Result.APP_REFUSED:
                _LOGGER.warning(
                    "Spritmonitor no longer accepts this version of BavarianData, "
                    "so no charges reach Spritmonitor. Update BavarianData; the "
                    "charges wait until then."
                )
            else:
                _LOGGER.warning(
                    "Spritmonitor takes no entries for %s's Spritmonitor vehicle (%s). "
                    "Pick it again in Configure > Share live data > Spritmonitor; "
                    "the charges wait until then.",
                    mask_vin(vin),
                    "; ".join(messages) or "no reason given",
                )
        self._refused[vin] = self._clock()

    def _say_waiting(self, vin: str, record: ChargingSession, why: str) -> None:
        """Say once per outage that a charge waits on Spritmonitor, and why."""

        args = (mask_vin(vin), (record.end or record.start).isoformat(), why)
        if vin in self._said_waiting:
            _LOGGER.debug("[spritmonitor] %s: the charge ending %s still waits: %s", *args)
            return
        self._said_waiting.add(vin)
        _LOGGER.warning(
            "Spritmonitor did not take the charge of %s ending %s yet (%s); "
            "trying again within the hour",
            *args,
        )

    async def _async_add(
        self, session: Any, car: SpritmonitorCar, entry: dict[str, str]
    ) -> AddResult:
        assert car.vehicle is not None and car.tank is not None
        return await async_add(
            session,
            token=car.token,
            vehicle=car.vehicle,
            tank=car.tank,
            entry=entry,
        )

    async def async_clear(self) -> None:
        """Forget everything sent (the integration is being removed)."""

        self._logs.clear()
        await self._store.async_remove()
