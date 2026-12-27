"""Persistence for the history layer.

The only module in ``history/`` that imports Home Assistant -- everything it
calls into (record shape, retention, cost) lives in the HA-free siblings so it
stays unit-testable.

History deliberately does *not* live in the recorder: the recorder purges after
ten days by default, and charging history is worth keeping for years. This is a
small JSON document maintained by the same ``Store`` helper the vehicle-image
cache and request log already use.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, UTC
from typing import Any
from collections.abc import Callable, Mapping

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..debug import debug_enabled, mask_vin
from ..readings import parse_time
from .cardata_history import (
    CostFn,
    ZoneFn,
    merge_cardata_sessions,
    session_from_cardata,
)
from .sessions import drop_house_figures_elsewhere, flag_unbilled_meter_energy
from .models import SCHEMA_VERSION, ChargingSession, merge_session, prune_sessions
from .fuel import CHANGED_REFUEL
from .impossible_trips import impossible_trips
from .fuel import note_reading as note_fuel_reading
from .fuel import report as fuel_report
from .fuel import set_cost as set_fuel_cost
from .odometer import km_per_day, note_reading
from .plug_in import fold_plug_in
from .trips import FUEL_STATS, Trip, merge_trip, prune_trips

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1
# The sections that change while a car drives or charges: the open charge,
# the odometer log, the tank, the reports, the plug-in, the outside
# temperature. They also go to a small store of their own, saved without the
# archive of charges and trips, which with routes recorded took half a second
# on the event loop at every save and was saved again with each kilometre on
# a motorway (review H9).
HOT_SECTIONS = ("open_sessions", "reports", "odometer", "fuel", "outside", "plug_ins")
# Sessions end minutes apart at worst, so a generous debounce costs nothing and
# guarantees we never write from the hot stream path.
SAVE_DELAY_S = 30
# How often a plain tank reading is worth a save (see ``async_note_fuel``).
FUEL_SAVE_INTERVAL = timedelta(minutes=15)
DEFAULT_RETAIN_MONTHS: int | None = 24
# Backstop against unbounded growth even with retention set to "forever".
MAX_SESSIONS_PER_VIN = 2000
# Trips are far more frequent than charges (several a day vs a few a week), so
# their cap is higher for the same "forever" retention to remain useful.
MAX_TRIPS_PER_VIN = 5000


class HistoryStore:
    """In-memory history for one config entry, persisted lazily."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        *,
        retain_months: int | None = DEFAULT_RETAIN_MONTHS,
        max_sessions: int = MAX_SESSIONS_PER_VIN,
        max_trips: int = MAX_TRIPS_PER_VIN,
        remember_locations: bool = False,
    ) -> None:
        self.hass = hass
        self.retain_months = retain_months
        # *Remember charging locations*: whether a charge keeps the coordinates
        # it was made at. Off by default -- it is the one charging setting that
        # writes raw positions to disk (see ``forget_locations``).
        self.remember_locations = remember_locations
        self.max_sessions = max_sessions
        self.max_trips = max_trips
        # The archive: everything, the hot sections included, so a release
        # from before the split still finds them. Saved when a charge or a trip
        # changes.
        self._store: Store[dict[str, Any]] = Store(
            hass, STORE_VERSION, f"{DOMAIN}_{entry_id}_history"
        )
        # The hot sections alone, saved whenever one of them changes. Read over
        # the archive's copy when it was saved at the same time or later.
        self._state_store: Store[dict[str, Any]] = Store(
            hass, STORE_VERSION, f"{DOMAIN}_{entry_id}_history_state"
        )
        self._sessions: dict[str, list[ChargingSession]] = {}
        self._trips: dict[str, list[Trip]] = {}
        # In-progress charges, one per VIN: the snapshot of a session that had
        # not closed yet. Kept out of ``_sessions`` on purpose -- nothing that
        # sums, exports or backfills history may see a record that is still
        # moving. The coordinator drains this at startup.
        self._open_sessions: dict[str, dict[str, Any]] = {}
        # The last odometer reading announced as a vehicle report, one per VIN
        # (``vehicle_report.py``). Persisted because a restart's REST catch-up
        # replays the car's last values, and only a record that survives the
        # restart can tell that replay from a new report.
        self._reports: dict[str, dict[str, Any]] = {}
        # One odometer reading per local day, per VIN (``odometer.py``): the
        # car's pace for projected service dates and the mileage overview.
        self._odometer: dict[str, dict[str, float]] = {}
        # The tank's last reading and its refuels, per VIN (``fuel.py``): the
        # Fuel view of a petrol or diesel car.
        self._fuel: dict[str, dict[str, Any]] = {}
        self._fuel_saved_at: dict[str, datetime] = {}
        # The day's outside temperature where each car is parked
        # (``trip_weather``): kept so a restart neither leaves the Real Range
        # sensor without it until the next lookup nor asks Open-Meteo again.
        # Never a position.
        self._outside: dict[str, dict[str, Any]] = {}
        # When the cable went into each car that has it in now (ISO time): the
        # plug-in whose runs fold into one record when it comes out (#369).
        # Kept so a restart during a night's wait still knows the evening.
        self._plug_ins: dict[str, str] = {}
        # Trips the user kept when the repair offered them as impossible (#407),
        # per VIN, so the repair never offers them again.
        self._kept_trips: dict[str, list[str]] = {}
        self._loaded = False
        # Set when the file was written by a newer release (a downgrade): it is
        # then never written, so the upgrade back finds it whole (H11).
        self._read_only = False

    async def _read_documents(self) -> Any:
        """The archive with the often-changing sections laid over it.

        Either file may be unreadable; the other still loads.
        """

        try:
            data = await self._store.async_load()
        except Exception:  # noqa: BLE001 - a corrupt store must not block setup
            _LOGGER.exception("Could not read charging history; starting empty")
            data = None
        try:
            state = await self._state_store.async_load()
        except Exception:  # noqa: BLE001 - the archive's copy stands in
            _LOGGER.exception("Could not read the history's state; using the archive's copy")
            state = None
        return _with_state(data, state)

    def _load_sessions(self, data: dict[str, Any]) -> None:
        """The charging sessions, and the snapshots of charges still running."""

        for vin, raw_sessions in _mapping(data.get("sessions")).items():
            restored = [
                session
                for session in (
                    _record(ChargingSession.from_dict, item, "charge", vin)
                    for item in _items(raw_sessions)
                )
                if session is not None
            ]
            if restored:
                self._sessions[vin] = self._prune(restored)

        # ``open_sessions`` is absent in every store written before in-progress
        # charges were snapshotted; like ``trips``, a plain ``.get`` is the whole
        # migration. Kept additive for the same reason the trip track was: a
        # schema bump makes an older build refuse the entire document.
        for vin, snapshot in _mapping(data.get("open_sessions")).items():
            if isinstance(snapshot, dict):
                self._open_sessions[vin] = snapshot

    def _load_odometer(self, data: dict[str, Any]) -> None:
        """The daily odometer log; a car without one starts from its charges."""

        # Additive, like ``open_sessions``: absent in every older store. Seeded
        # from the charging sessions' odometer, so a store written before the
        # log existed starts with its charges' readings rather than empty -- a
        # pace needs four weeks of span.
        for vin, raw_log in _mapping(data.get("odometer")).items():
            if isinstance(raw_log, dict):
                self._odometer[vin] = {
                    str(day): float(km)
                    for day, km in raw_log.items()
                    if isinstance(km, (int, float))
                }
        for vin, sessions in self._sessions.items():
            if self._odometer.get(vin):
                # A kept log already holds its charges' readings, in the order
                # they came. Noting them again after the fact changed it on
                # every restart: a charge ending the day a low reading was kept
                # aside dropped that ``candidate:`` (H2's spike rule).
                continue
            log = self._odometer.setdefault(vin, {})
            for session in sessions:
                stamp = session.end or session.start
                if session.mileage_km is not None and stamp is not None:
                    note_reading(log, dt_util.as_local(stamp).date(), session.mileage_km)
            if not log:
                del self._odometer[vin]

    def _load_trips(self, data: dict[str, Any]) -> None:
        """The trips; absent in schema-1 stores, so a plain ``.get`` upgrades them."""

        for vin, raw_trips in _mapping(data.get("trips")).items():
            restored_trips = [
                trip
                for trip in (
                    _record(Trip.from_dict, item, "trip", vin) for item in _items(raw_trips)
                )
                if trip is not None
            ]
            if restored_trips:
                self._trips[vin] = self._prune_trips(restored_trips)

    def _load_sections(self, data: dict[str, Any]) -> None:
        """The small per-car sections, each additive: absent in older stores."""

        for vin, report in _mapping(data.get("reports")).items():
            if isinstance(report, dict):
                self._reports[vin] = report
        for vin, raw_fuel in _mapping(data.get("fuel")).items():
            if isinstance(raw_fuel, dict):
                self._fuel[vin] = raw_fuel
        for vin, reading in _mapping(data.get("outside")).items():
            if isinstance(reading, dict):
                self._outside[vin] = reading
        for vin, stamp in _mapping(data.get("plug_ins")).items():
            if isinstance(stamp, str) and parse_time(stamp) is not None:
                self._plug_ins[vin] = stamp
        for vin, kept in _mapping(data.get("kept_trips")).items():
            if isinstance(kept, list):
                self._kept_trips[vin] = [str(trip_id) for trip_id in kept]

    async def async_load(self) -> None:
        """Read the store once at setup. Never raises -- history is not critical."""

        data = await self._read_documents()
        self._loaded = True
        if not data:
            return
        if not isinstance(data, dict):
            _LOGGER.error("Charging history is not a document (%s); starting empty", type(data))
            return

        schema = data.get("schema", 0)
        if schema > SCHEMA_VERSION:
            # Written by a newer version of the integration (a downgrade).
            # Refusing to touch it means an upgrade back doesn't find it mangled.
            _LOGGER.warning(
                "Charging history was written by a newer version (schema %s > %s); "
                "leaving it untouched and starting empty",
                schema,
                SCHEMA_VERSION,
            )
            self._read_only = True
            return

        self._load_sessions(data)
        self._load_odometer(data)
        self._load_trips(data)
        self._load_sections(data)

        if debug_enabled():
            # Confirms the store survived a restart, and how much of it did --
            # the one thing a purely in-memory bug would look identical to.
            _LOGGER.debug(
                "[history] restored schema=%s sessions=%s trips=%s open=%s (retain=%s months)",
                schema,
                {vin: len(items) for vin, items in self._sessions.items()},
                {vin: len(items) for vin, items in self._trips.items()},
                list(self._open_sessions),
                self.retain_months,
            )

    @callback
    def reresolve_zones(self, zone_fn: ZoneFn) -> int:
        """Fix legacy imported sessions that stored raw coordinates but no zone.

        Older builds imported charging history before the import path resolved
        zones, leaving records like ``{"zone": None, "lat": .., "lon": ..}`` --
        which the card shows as "public" even for a charge at Home. Re-run the
        zone lookup locally (no BMW request, no quota) and, on a hit, replace the
        record with a plain ``{"zone": name}`` -- which also drops the stored
        coordinates, restoring the "coordinates are never persisted" invariant.

        A miss is left untouched (coordinates and any BMW address kept) so a
        genuinely-public charge still shows its address and a lookup that ran
        before zones finished loading is retried on the next start. Idempotent.
        """

        if zone_fn is None:
            return 0
        fixed = 0
        for sessions in self._sessions.values():
            for session in sessions:
                loc = session.location
                if not isinstance(loc, dict) or loc.get("zone"):
                    continue
                lat = loc.get("lat")
                lon = loc.get("lon")
                if lat is None or lon is None:
                    continue
                zone = zone_fn(lat, lon)
                if zone:
                    session.location = {"zone": zone}
                    if self.remember_locations:
                        session.location.update(lat=lat, lon=lon)
                    fixed += 1
        if fixed:
            if debug_enabled():
                _LOGGER.debug("[history] re-resolved %s legacy charge location(s) to a zone", fixed)
            self.async_schedule_save()
        return fixed

    @callback
    def forget_locations(self) -> int:
        """Strip stored coordinates from every charge, open ones included.

        What turning *Remember charging locations* off means, and run at every
        setup while it is off -- which also clears coordinates an older build's
        imports left behind. Run after :meth:`reresolve_zones`, which needs
        them once more to name a legacy record's zone. Zones, addresses and
        operators stay: they are what the places list groups by without a map.
        Returns how many records changed; idempotent.
        """

        def strip(location: Any) -> Any:
            if not isinstance(location, dict) or ("lat" not in location and "lon" not in location):
                return None
            return {k: v for k, v in location.items() if k not in ("lat", "lon")}

        changed = 0
        for sessions in self._sessions.values():
            for session in sessions:
                stripped = strip(session.location)
                if stripped is not None:
                    session.location = stripped
                    changed += 1
        for snapshot in self._open_sessions.values():
            stripped = strip(snapshot.get("location"))
            if stripped is not None:
                snapshot["location"] = stripped
                changed += 1
        if changed:
            if debug_enabled():
                _LOGGER.debug("[history] removed coordinates from %s charge(s)", changed)
            self.async_schedule_save()
            self.async_schedule_state_save()
        return changed

    @callback
    def drop_house_figures_elsewhere(self) -> int:
        """Strip the home mix and tariff cost from stored charges made elsewhere.

        Before #97 a charge at a public charger was given the house's energy
        mix and billed at the home tariff. Run after :meth:`reresolve_zones`,
        so a legacy import that now resolves to Home is judged as Home. The
        rule is :func:`sessions.drop_house_figures_elsewhere`. Idempotent.
        """

        fixed = sum(
            drop_house_figures_elsewhere(session)
            for sessions in self._sessions.values()
            for session in sessions
        )
        if fixed:
            if debug_enabled():
                _LOGGER.debug("[history] cleared house mix/cost from %s away charge(s)", fixed)
            self.async_schedule_save()
        return fixed

    @callback
    def drop_battery_car_fuel(self, battery_electric: Callable[[str], bool]) -> int:
        """Take the fuel figures off stored trips of cars that have no tank.

        Before v0.9.42 a report trip kept whatever the tank fields said, so an
        all-electric i3s listed "0 L" (D#473). Idempotent.
        """

        fixed = 0
        for vin, trips in self._trips.items():
            if not battery_electric(vin):
                continue
            for trip in (one for stored in trips for one in (stored, *stored.parts)):
                kept = {k: v for k, v in (trip.stats or {}).items() if k not in FUEL_STATS}
                if kept != (trip.stats or {}):
                    trip.stats = kept
                    fixed += 1
        if fixed:
            if debug_enabled():
                _LOGGER.debug("[history] cleared fuel from %s battery-car trip(s)", fixed)
            self.async_schedule_save()
        return fixed

    @callback
    def flag_unbilled_meter_energy(self) -> int:
        """Mark stored metered charges whose mix and cost fell short as partial.

        Before v0.9.22-beta.4 most of a charge's metered kWh could go unbilled
        (#197). The rule is :func:`sessions.flag_unbilled_meter_energy`.
        Idempotent.
        """

        fixed = sum(
            flag_unbilled_meter_energy(session)
            for sessions in self._sessions.values()
            for session in sessions
        )
        if fixed:
            if debug_enabled():
                _LOGGER.debug("[history] marked %s short-billed metered charge(s) partial", fixed)
            self.async_schedule_save()
        return fixed

    def _prune(self, sessions: list[ChargingSession]) -> list[ChargingSession]:
        return prune_sessions(
            sessions,
            now=datetime.now(UTC),
            retain_months=self.retain_months,
            max_entries=self.max_sessions,
        )

    def _prune_trips(self, trips: list[Trip]) -> list[Trip]:
        return prune_trips(
            trips,
            now=datetime.now(UTC),
            retain_months=self.retain_months,
            max_entries=self.max_trips,
        )

    def sessions(
        self,
        vin: str | None = None,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int | None = None,
    ) -> list[ChargingSession]:
        """Recorded sessions, newest first, optionally filtered."""

        if vin is not None:
            found = list(self._sessions.get(vin, []))
        else:
            found = [item for group in self._sessions.values() for item in group]
            found.sort(key=lambda item: item.start, reverse=True)

        if start is not None:
            found = [item for item in found if item.start >= start]
        if end is not None:
            found = [item for item in found if item.start <= end]
        if limit is not None:
            found = found[:limit]
        return found

    def find_session(self, vin: str, session_id: str) -> ChargingSession | None:
        """A single stored charge by id, for the cost service."""

        for session in self._sessions.get(vin, []):
            if session_id in session.ids:
                return session
        return None

    def add_session(self, session: ChargingSession) -> None:
        """Store a finished session (replacing one with the same id) and save."""

        existing = self._sessions.get(session.vin, [])
        merged = merge_session(existing, session)
        # The window counts back from now, never from the record: one stamped
        # in the future (a car clock gone wrong) would drop everything before it.
        self._sessions[session.vin] = prune_sessions(
            merged,
            now=datetime.now(UTC),
            retain_months=self.retain_months,
            max_entries=self.max_sessions,
        )
        self.async_schedule_save()

    def open_sessions(self) -> dict[str, dict[str, Any]]:
        """The snapshotted in-progress charges, by VIN."""

        return dict(self._open_sessions)

    @callback
    def async_set_open_session(self, vin: str, snapshot: dict[str, Any]) -> None:
        """Record (or refresh) the in-progress charge for one VIN."""

        self._open_sessions[vin] = snapshot
        self.async_schedule_state_save()

    @callback
    def async_clear_open_session(self, vin: str) -> bool:
        """Forget the in-progress charge for one VIN; True if there was one.

        Called when the session closes -- by then it is a real record, and
        leaving the snapshot behind would resurrect it as a duplicate on the
        next start.
        """

        if self._open_sessions.pop(vin, None) is None:
            return False
        self.async_schedule_state_save()
        return True

    def last_report(self, vin: str) -> dict[str, Any] | None:
        """The last odometer reading announced for one VIN, or ``None``."""

        report = self._reports.get(vin)
        return dict(report) if report is not None else None

    @callback
    def async_set_last_report(self, vin: str, report: dict[str, Any]) -> None:
        """Record the reading just announced (or seeded) for one VIN."""

        self._reports[vin] = dict(report)
        self.async_schedule_state_save()

    def outside(self, vin: str) -> dict[str, Any] | None:
        """The last day's outside temperature stored for one VIN (a copy), or ``None``."""

        reading = self._outside.get(vin)
        return dict(reading) if reading is not None else None

    @callback
    def async_set_outside(self, vin: str, reading: dict[str, Any]) -> None:
        """Keep the day's outside temperature for one VIN."""

        self._outside[vin] = dict(reading)
        self.async_schedule_state_save()

    def plugged_at(self, vin: str) -> datetime | None:
        """When the cable went into the car, while it is in; else ``None``."""

        return parse_time(self._plug_ins.get(vin))

    @callback
    def async_set_plugged_at(self, vin: str, at: datetime | None) -> None:
        """Note the cable going in (``at``), or coming out (``None``)."""

        if at is None:
            if self._plug_ins.pop(vin, None) is None:
                return
        else:
            self._plug_ins[vin] = at.astimezone(UTC).isoformat()
        self.async_schedule_state_save()

    @callback
    def async_fold_plug_in(
        self, vin: str, *, plugged_at: datetime, unplugged_at: datetime
    ) -> ChargingSession | None:
        """Fold the runs of one plug-in into one record; the record, or ``None``.

        A drive ended inside the plug-in means the cable came out unseen: only
        the runs after it count (``plug_in.plug_in_runs``).
        """

        sessions = self._sessions.get(vin, [])
        ends = [
            trip.end
            for trip in self._trips.get(vin, [])
            if trip.end is not None and trip.end <= unplugged_at
        ]
        folded = fold_plug_in(
            sessions,
            plugged_at=plugged_at,
            unplugged_at=unplugged_at,
            driven_at=max(ends) if ends else None,
        )
        if folded is None:
            return None
        kept, removed = folded
        self._sessions[vin] = [session for session in sessions if session not in removed]
        self.async_schedule_save()
        return kept

    def odometer_log(self, vin: str) -> dict[str, float]:
        """The daily odometer log for one VIN (a copy), ``{"YYYY-MM-DD": km}``."""

        return dict(self._odometer.get(vin, {}))

    @callback
    def async_note_odometer(self, vin: str, day: date, km: float) -> None:
        """Record an odometer reading for ``day``; saved only when it changed."""

        if note_reading(self._odometer.setdefault(vin, {}), day, km):
            self.async_schedule_state_save()

    @callback
    def async_note_fuel(
        self,
        vin: str,
        when: datetime,
        *,
        litres: float | None,
        percent: float | None,
        km: float | None,
        source: str | None = None,
    ) -> None:
        """Feed one tank reading to the fuel log.

        A refuel is saved at once (debounced like everything else); a plain
        reading only every :data:`FUEL_SAVE_INTERVAL`, because the tank reports
        every few minutes while driving and the last reading only matters as
        the "before" of the next refuel.
        """

        changed = note_fuel_reading(
            self._fuel.setdefault(vin, {}),
            when,
            litres=litres,
            percent=percent,
            km=km,
            source=source,
        )
        if changed is None:
            return
        now = datetime.now(UTC)
        last_saved = self._fuel_saved_at.get(vin)
        if (
            changed == CHANGED_REFUEL
            or last_saved is None
            or now - last_saved >= FUEL_SAVE_INTERVAL
        ):
            self._fuel_saved_at[vin] = now
            self.async_schedule_state_save()

    def fuel_report(self, vin: str, now: datetime, *, hybrid: bool = False) -> dict[str, Any]:
        """Refuels and consumption for one VIN (``fuel.report``)."""

        return fuel_report(self._fuel.get(vin, {}), now, hybrid=hybrid)

    @callback
    def set_refuel_cost(self, vin: str, refuel: str, cost: dict[str, Any] | None) -> bool:
        """Enter or take back what a logged refuel cost; ``False`` if there is none."""

        if not set_fuel_cost(self._fuel.get(vin, {}), refuel, cost):
            return False
        self.async_schedule_state_save()
        return True

    def km_per_day(self, vin: str, today: date) -> float | None:
        """The car's pace over the last 90 days, or ``None`` until it is known."""

        return km_per_day(self._odometer.get(vin, {}), today)

    def import_cardata_sessions(
        self,
        vin: str,
        raw_sessions: Any,
        *,
        cost_fn: CostFn | None = None,
        zone_fn: ZoneFn | None = None,
        home_zone: str | None = None,
    ) -> tuple[int, int]:
        """Import BMW's REST charging history, returning (added, updated).

        Overlapping live-recorded sessions are enriched in place (grid energy,
        SoC, odometer, location, power curve, cost) rather than duplicated;
        genuinely new charges -- pre-install or from while HA was down -- are
        added. Saves only when something changed.
        """

        incoming = [
            session
            for session in (
                session_from_cardata(
                    vin,
                    raw,
                    cost_fn=cost_fn,
                    zone_fn=zone_fn,
                    home_zone=home_zone,
                    keep_coordinates=self.remember_locations,
                )
                for raw in (raw_sessions or [])
            )
            if session is not None
        ]
        if not incoming:
            return (0, 0)

        merged, added, updated = merge_cardata_sessions(
            self._sessions.get(vin, []), incoming, home_zone=home_zone
        )
        if not (added or updated):
            return (0, 0)
        self._sessions[vin] = prune_sessions(
            merged,
            now=datetime.now(UTC),
            retain_months=self.retain_months,
            max_entries=self.max_sessions,
        )
        self.async_schedule_save()
        return (added, updated)

    def trips(
        self,
        vin: str | None = None,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int | None = None,
    ) -> list[Trip]:
        """Recorded trips, newest first, optionally filtered by VIN / date range."""

        if vin is not None:
            found = list(self._trips.get(vin, []))
        else:
            found = [item for group in self._trips.values() for item in group]
            found.sort(key=lambda item: item.start, reverse=True)

        if start is not None:
            found = [item for item in found if item.start >= start]
        if end is not None:
            found = [item for item in found if item.start <= end]
        if limit is not None:
            found = found[:limit]
        return found

    def impossible_trips(self) -> list[Trip]:
        """Stored trips no car could have driven, not yet kept by the user (#407)."""

        kept = {trip_id for ids in self._kept_trips.values() for trip_id in ids}
        return impossible_trips((trip for trips in self._trips.values() for trip in trips), kept)

    @callback
    def async_settle_impossible(self, remove: list[Trip], keep: list[Trip]) -> None:
        """Remove the trips the user ticked in the repair, remember the ones kept."""

        gone = {trip.id for trip in remove}
        for vin in {trip.vin for trip in remove}:
            self._trips[vin] = [trip for trip in self._trips.get(vin, []) if trip.id not in gone]
        for trip in keep:
            kept = self._kept_trips.setdefault(trip.vin, [])
            if trip.id not in kept:
                kept.append(trip.id)
        if remove or keep:
            self.async_schedule_save()

    def find_trip(self, vin: str, trip_id: str) -> Trip | None:
        """A single stored trip by id, for the reclassification service."""

        for trip in self._trips.get(vin, []):
            if trip.id == trip_id:
                return trip
        return None

    def add_trip(self, trip: Trip) -> None:
        """Store a finished trip (replacing one with the same id) and save."""

        existing = self._trips.get(trip.vin, [])
        merged = merge_trip(existing, trip)
        # Counted back from now, as for sessions (add_session).
        self._trips[trip.vin] = prune_trips(
            merged,
            now=datetime.now(UTC),
            retain_months=self.retain_months,
            max_entries=self.max_trips,
        )
        self.async_schedule_save()

    @callback
    def async_replace_trips(self, vin: str, remove: list[Trip], add: list[Trip]) -> None:
        """Take trips out and put others in their place: delete, merge, separate.

        Not through :meth:`add_trip`: a merged trip has the id of its first part,
        and what replaces a record there inherits the weather of the old one.
        """

        gone = {trip.id for trip in remove}
        left = [trip for trip in self._trips.get(vin, []) if trip.id not in gone]
        self._trips[vin] = sorted([*left, *add], key=lambda trip: trip.start, reverse=True)
        if not self._trips[vin]:
            del self._trips[vin]
        self.async_schedule_save()

    def refuels(self, vin: str) -> list[dict[str, Any]]:
        """The stored refuels of a car, oldest first."""

        return [item for item in _items(self._fuel.get(vin, {}).get("refuels")) if item]

    @callback
    def async_schedule_save(self) -> None:
        """Save the archive soon: a charge or a trip changed."""

        if self._read_only:
            return
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY_S)

    @callback
    def async_schedule_state_save(self) -> None:
        """Save the hot sections soon, without the archive (:data:`HOT_SECTIONS`)."""

        if self._read_only:
            return
        self._state_store.async_delay_save(self._state_to_save, SAVE_DELAY_S)

    @callback
    def _state_to_save(self) -> dict[str, Any]:
        data = self._data_to_save(archive=False)
        return {key: data[key] for key in ("schema", "saved_at", *HOT_SECTIONS)}

    @callback
    def _data_to_save(self, archive: bool = True) -> dict[str, Any]:
        if not archive:
            return {
                "schema": SCHEMA_VERSION,
                "saved_at": dt_util.utcnow().isoformat(),
                "open_sessions": dict(self._open_sessions),
                "reports": dict(self._reports),
                "odometer": {vin: dict(log) for vin, log in self._odometer.items()},
                "fuel": {vin: dict(log) for vin, log in self._fuel.items()},
                "outside": {vin: dict(reading) for vin, reading in self._outside.items()},
                "plug_ins": dict(self._plug_ins),
            }
        return {
            "schema": SCHEMA_VERSION,
            "saved_at": dt_util.utcnow().isoformat(),
            "sessions": {
                vin: [session.to_dict() for session in sessions]
                for vin, sessions in self._sessions.items()
            },
            "trips": {
                vin: [trip.to_dict() for trip in trips] for vin, trips in self._trips.items()
            },
            "open_sessions": dict(self._open_sessions),
            "reports": dict(self._reports),
            "odometer": {vin: dict(log) for vin, log in self._odometer.items()},
            "fuel": {vin: dict(log) for vin, log in self._fuel.items()},
            "outside": {vin: dict(reading) for vin, reading in self._outside.items()},
            "plug_ins": dict(self._plug_ins),
            "kept_trips": {vin: list(ids) for vin, ids in self._kept_trips.items()},
        }

    async def async_save_now(self) -> None:
        """Flush immediately -- used on unload so a pending debounce isn't lost."""

        if self._loaded and not self._read_only:
            await self._store.async_save(self._data_to_save())
            await self._state_store.async_save(self._state_to_save())

    def forget_vehicle(self, vin: str) -> None:
        """Drop everything recorded for one car (its device was deleted)."""

        for records in (
            self._sessions,
            self._trips,
            self._open_sessions,
            self._reports,
            self._odometer,
            self._fuel,
            self._outside,
            self._plug_ins,
            self._kept_trips,
        ):
            records.pop(vin, None)
        self.async_schedule_save()
        self.async_schedule_state_save()

    async def async_clear(self) -> None:
        """Delete all stored history (the user-facing 'Delete all history')."""

        self._sessions = {}
        self._trips = {}
        self._open_sessions = {}
        # Emptied with the rest: the next reading then only seeds the record,
        # so deleting history can never announce a report that is a replay.
        self._reports = {}
        self._odometer = {}
        self._fuel = {}
        self._outside = {}
        self._plug_ins = {}
        self._kept_trips = {}
        await self._store.async_remove()
        await self._state_store.async_remove()


def _with_state(data: Any, state: Any) -> Any:
    """The archive with the state store's hot sections over it, when they are as new.

    The archive carries a copy of the hot sections too (for a release from
    before the split); the state store is saved on every change of one, so it
    is the newer copy unless the archive was saved after it.
    """

    if not isinstance(data, dict) or not isinstance(state, dict):
        return data if data else state if isinstance(state, dict) else data
    if state.get("schema", 0) > SCHEMA_VERSION:
        return data
    state_at, archive_at = parse_time(state.get("saved_at")), parse_time(data.get("saved_at"))
    if archive_at is not None and (state_at is None or state_at < archive_at):
        return data
    return {**data, **{key: state[key] for key in HOT_SECTIONS if key in state}}


def _mapping(value: Any) -> Mapping[str, Any]:
    """A stored section by VIN, or nothing when it isn't one (H12)."""

    return value if isinstance(value, Mapping) else {}


def _items(value: Any) -> list[Any]:
    """A car's stored records, or none when they aren't a list (H12)."""

    return value if isinstance(value, list) else []


def _record[T](parse: Callable[[Any], T | None], item: Any, kind: str, vin: str) -> T | None:
    """One stored record, or ``None`` when it can't be read.

    One malformed record used to abort the whole entry's setup (H12): now it
    is dropped and logged, and the rest of the history loads.
    """

    if not isinstance(item, dict):
        return None
    try:
        return parse(item)
    except Exception:  # noqa: BLE001 - one bad record must not cost the rest
        _LOGGER.warning("Dropped a stored %s of %s that could not be read", kind, mask_vin(vin))
        return None
