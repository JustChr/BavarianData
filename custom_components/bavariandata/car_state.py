"""Everything the coordinator remembers about one car, in one place.

The coordinator used to keep each car's state as some fifty ``{vin: value}``
dicts side by side -- the SoC tracker in one, the session builder in another,
the trip's close timer in a third -- so "everything about this car" was spread
over the whole class, and a car's state was only as consistent as every place
that touched one of them. A :class:`Vehicle` holds it all, split by what it
is for:

=================  ==========================================================
``charge``         the SoC tracker, the estimate and its rate, charging
                   power, and the energy counters (they exist with history
                   off too)
``session``        the charging session being recorded: builder, cost, mix,
                   held energy, the restored-session and close debounce state
``trip``           the drive being recorded and how its close is decided
``gps``            the position stream: pairing BMW's two-part fix, movement
``report``         the vehicle-report debounce and the phone's route for it
=================  ==========================================================

A field that is ``None`` is what an absent dict key used to be. Nothing here
imports Home Assistant; the timers' cancel callbacks are opaque values.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .readings import parse_time
from collections.abc import Callable

from .history.energy_mix import MixAccumulator
from .history.held_energy import HeldEnergy
from .history.pricing import CostAccumulator
from .history.sessions import SessionBuilder
from .history.silent_draw import SilentDraw
from .history.trip_builder import GpsTracker, TripBuilder
from .phone_route import PhoneRoute
from .route_weather import WaypointSampler
from .soc_tracking import SocTracking
from .target_split import TargetSplit

Cancel = Callable[[], None]


class _ReadOnlyWhenEmpty:
    """Refuses writes on :data:`NO_CAR`'s parts, so a read path can't fill one."""

    _frozen = False

    def __setattr__(self, name: str, value: Any) -> None:
        if self._frozen:
            raise AttributeError(f"{type(self).__name__} of no car is read-only")
        object.__setattr__(self, name, value)

    def take(self, name: str) -> Any:
        """A field's value, leaving it unset: what ``dict.pop(vin, None)`` was.

        On :data:`NO_CAR` every field is already unset, so nothing is written.
        """

        value = getattr(self, name)
        if value is not None:
            setattr(self, name, None)
        return value


@dataclass
class DescriptorState:
    value: Any
    unit: str | None
    timestamp: str | None
    # Came back from before a restart (an entity's last state), not from BMW in
    # this run. ``timestamp`` is still the time the car measured it.
    restored: bool = False

    @property
    def at(self) -> datetime | None:
        """When the car measured it (``timestamp`` read by ``readings.parse_time``)."""

        return parse_time(self.timestamp)


@dataclass
class ChargeState(_ReadOnlyWhenEmpty):
    """The battery and what flows into it, whether or not history is on."""

    tracking: SocTracking | None = None
    # Which charge-target readings to believe (D#431: the iX3 G08 streams two).
    target_split: TargetSplit | None = None
    soc_rate: float | None = None
    soc_estimate: float | None = None
    # What drives the estimate right now, "meter" or "stream" -- kept so a
    # switch alone, with the figure unchanged, still updates the entity.
    soc_source: str | None = None
    # Whole minutes until a home charge reaches its target (``charge_eta``).
    charge_eta: int | None = None
    charging_power_w: float | None = None
    direct_power_w: float | None = None
    ac_voltage_v: float | None = None
    ac_current_a: float | None = None
    ac_phase_count: int | None = None
    # BMW's stamp on each of the three, and since when (our clock) a figure
    # mixing two snapshots has been held back (``VehicleCharging._ac_unsettled``).
    ac_voltage_at: datetime | None = None
    ac_current_at: datetime | None = None
    ac_phase_at: datetime | None = None
    ac_held_since: datetime | None = None
    # Energy delivered, integrated from effective charging power over time.
    # ``lifetime`` is monotonic (feeds the HA Energy dashboard); ``session``
    # resets when a new charging session starts.
    energy_lifetime_wh: float | None = None
    energy_session_wh: float | None = None
    energy_session_start: datetime | None = None
    # How far back a SoC reading may date and still belong to this session, on
    # BMW's clock: the opening status's own timestamp where it predates our
    # ``energy_session_start``. A batch that arrives late carries readings
    # stamped before we saw it, and they are this session's all the same (#332).
    energy_session_soc_since: datetime | None = None
    # SoC at the moment the current session opened, for the energy ceiling.
    energy_session_soc: float | None = None
    # When that SoC was read (BMW's clock). Only a reading from when the charge
    # began may prove a floor under it (``history.sessions.proven_energy_kwh``);
    # not kept across a restart, so a restored session is never floored.
    energy_session_soc_at: datetime | None = None
    # Unbounded integral behind ``energy_session_wh``. Kept so the exposed total
    # can rise again the moment a fresh SoC reading grants the room, instead of
    # the charge being written off while the reading was pending.
    energy_session_raw_wh: float | None = None
    energy_last_time: datetime | None = None

    def tracker(self) -> SocTracking:
        """The SoC tracker, made on first use."""

        if self.tracking is None:
            self.tracking = SocTracking()
        return self.tracking

    def target_filter(self) -> TargetSplit:
        """The charge-target filter, made on first use."""

        if self.target_split is None:
            self.target_split = TargetSplit()
        return self.target_split


@dataclass
class SessionState(_ReadOnlyWhenEmpty):
    """The charging session being recorded (``history`` on) and its close."""

    builder: SessionBuilder | None = None
    cost: CostAccumulator | None = None
    # Running source mix (PV / house battery / grid). Separate from the cost
    # accumulator because the two can be configured independently: a solar
    # share is worth having with no tariff set, and a tariff with no PV.
    mix: MixAccumulator | None = None
    # What the SoC ceiling is holding back, with the mix and price each
    # increment arrived at (see ``history/held_energy.py``).
    held: HeldEnergy | None = None
    # Set while a charge restored from the store at startup waits for the
    # stream's word either way: when the snapshot was taken.
    restored_at: datetime | None = None
    # Closes a restored session the stream never confirmed; without it an
    # outage that spanned the end of a charge would leave the record open.
    restored_timer: Cancel | None = None
    # The stop a restored session is waiting out (the flap debounce) before it
    # is closed, so a repeat of the same stop does not put the close off.
    restored_stop: str | None = None
    # When the in-progress charge was last written to the store. Refreshed on
    # a cadence: a charge runs for hours and each write rewrites the document.
    saved_at: datetime | None = None
    # SoC a resumed session was last seen at before the restart. Set only
    # between the resume and the first SoC reading that can measure what the
    # gap cost (see ``_apply_gap_credit``).
    gap_credit_soc: float | None = None
    # The raw energy total when a metered session resumed: the claim on what the
    # wallbox meter counted across the restart. Set until that credit is taken
    # (see ``_credit_gap_from_meter``), or the SoC's was taken instead.
    gap_raw_wh: float | None = None
    # Where the bound wallbox meter stood when this session's cost was last
    # billed: a cursor, so no kilowatt-hour is billed twice.
    grid_meter_billed: float | None = None
    # A reading below that cursor not yet known to be a glitch or a reset
    # (``history.meter_reading``): billed as nothing until the next one decides.
    grid_meter_dip: float | None = None
    # Where the meter stood at the snapshot of a run restored after a restart.
    # What it counted from there to the first reading after the restart came
    # while nobody watched: no price is known for it, so it is counted
    # unpriced, and the cursor starts again from that reading (review G7).
    grid_meter_gap_from: float | None = None
    # The close debounce: a pending timer means charging just stopped and we
    # wait to see whether it resumes (a flap) before committing the close.
    close_timer: Cancel | None = None
    # When, and on which status, the charge behind a pending close stopped:
    # the record ends there, and the plugged-in hold counts from it.
    stopped: tuple[datetime, str] | None = None
    # The SoC the charge had reached when it stopped. A reading in the wait
    # can raise the record's end (BMW's last step arriving late), never lower
    # it: a pack settling after a fast charge is not the charge (the i5, 19 Dec
    # 2026: 42 % filed as 41).
    stopped_soc: float | None = None
    # The pending close is a finished charge's (CHARGINGENDED), waiting only
    # for the rest of the snapshot that ended it: no pause, no plugged-in hold.
    finishing: bool = False
    # BMW's stamp on the status that finished the charge, while one is pending.
    finished_stamp: datetime | None = None
    # The finished charge filed last, for a SoC reading from the snapshot that
    # ended it arriving after the filing: its id, BMW's stamp on the status
    # that finished it, and when it was filed. In memory only.
    finished: tuple[str, datetime, datetime] | None = None
    # The pending close was announced as a pause: its resume is announced too.
    paused: bool = False
    # The cable came out while this run was still open (plugged in, unplugged):
    # the plug-in's runs fold into one record once it has closed (#369).
    fold_after: tuple[datetime, datetime] | None = None
    # That unplug ends the plug-in (not a drive with the cable still reading
    # in): the plug-in stays on record until the fold, then is cleared.
    fold_ends_plug_in: bool = False
    # The wallbox meter watched between runs while the cable is in at home: a
    # climb the car never announced becomes a silent run (#369). In memory only.
    silent: SilentDraw | None = None


@dataclass
class ClosedTrip:
    """The trip stored last, with the readings it was closed on."""

    trip: Any
    mileage_start: float | None
    odometer: float | None
    soc: float | None
    closed_at: datetime


@dataclass
class TripState(_ReadOnlyWhenEmpty):
    """The drive being recorded, and the evidence its open and close rest on."""

    builder: TripBuilder | None = None
    # The drive's weather waypoints (``trip_weather``), only while the user has
    # route weather on. In memory only: dropped once looked up.
    waypoints: WaypointSampler | None = None
    # The stationary-close debounce's cancel callback.
    close_timer: Cancel | None = None
    # When an unevidenced close was first held off. Set only while a trip is
    # held open through stream silence; bounded by ``TRIP_SILENT_HOLD_MAX_S``.
    held_since: datetime | None = None
    # The last *positive* evidence the car is standing still: a fix showing
    # no movement, or an explicit ``isMoving: false``. Newer than the last
    # movement means "the car stopped"; older (or none) while the debounce
    # expires means "the stream stopped" -- see ``_hold_close_on_silence``.
    last_stop_evidence: datetime | None = None
    # Driver-door state. ``None`` on cars that don't stream the door, where
    # detection falls back to GPS alone.
    driver_door_open: bool | None = None
    # When the driver door opened during a trip too soon after the last
    # movement to count as an arrival on the spot -- the i5 sends it within a
    # second of the final fix. Kept until the car moves on.
    door_arrival: datetime | None = None
    # The odometer and SoC as of the last fix that showed the car parked, for
    # the next trip's start. A car that streams in snapshots (an i4) sends both
    # ahead of the fix that first shows it moving, already moved on.
    parked_reading: tuple[float | None, float | None] | None = None
    # The tank as of the same moment, for a car with an engine (D#427).
    parked_fuel: float | None = None
    # The trip stored last, while a reading that lands after its close may
    # still be its own (see ``_settle_late_reading``), and when one came in.
    closed: ClosedTrip | None = None
    late_reading_at: datetime | None = None
    pending_start: tuple[datetime, tuple[float, float] | None] | None = None
    # The zone the trip started in (name and entity id, for "left a zone"),
    # and whether this trip already left it.
    start_zone: tuple[str, str] | None = None
    zone_left_fired: bool = False
    # Trip-capture bookkeeping (``trip_debug`` only): when the close timer is
    # due, for the countdown on each fix line, and the open trip's stats.
    close_due: datetime | None = None
    capture: dict[str, Any] | None = None
    # Serialises trip detection. Each MQTT message is its own task, so two
    # fixes can interleave at the geocode ``await`` in ``_open_trip`` and both
    # pass the "no open trip" check; the lock makes check-then-open atomic.
    lock: asyncio.Lock | None = None


@dataclass
class GpsState(_ReadOnlyWhenEmpty):
    """The position stream: BMW's two-part fix and what it says about movement."""

    # Movement detection from the position stream: the i5 streams no
    # motion/ignition, and its ``trip.segment`` batches come mid-drive.
    tracker: GpsTracker | None = None
    # The last fix classified as movement. A segment batch must not close a
    # trip the track still shows to be under way.
    last_move: datetime | None = None
    # The last settled position (every complete fix, moving or not): where a
    # new trip's track starts, rather than at the first movement fix.
    last_position: tuple[float, float] | None = None
    # Pairing of the two-message fix (lat and lon arrive separately): which
    # halves arrived since the last complete fix, since when (the stale escape
    # hatch), and BMW's timestamp of the last fix processed, which drops BMW's
    # duplicate redelivery of the same position.
    pending_parts: set[str] | None = None
    pending_since: datetime | None = None
    last_fix_ts: datetime | None = None
    # Wall-clock of the last fix, for the inter-fix gap (``trip_debug``).
    last_fix_at: datetime | None = None


@dataclass
class ReportState(_ReadOnlyWhenEmpty):
    """The vehicle-report debounce (``vehicle_report.py``) and the phone's route."""

    timer: Cancel | None = None
    # The odometer reading the debounce is waiting on.
    pending: float | None = None
    # Phone positions held for a report trip's route (``phone_route.py``).
    phone_route: PhoneRoute | None = None
    # The second phone's (``trip_settings.TripSettings.phones``, slot 1).
    phone_route_2: PhoneRoute | None = None

    def route_in(self, slot: int) -> PhoneRoute | None:
        return self.phone_route_2 if slot else self.phone_route

    def set_route_in(self, slot: int, route: PhoneRoute | None) -> None:
        if slot:
            self.phone_route_2 = route
        else:
            self.phone_route = route


@dataclass
class Vehicle:
    """One car's whole state in the coordinator."""

    vin: str
    charge: ChargeState = field(default_factory=ChargeState)
    session: SessionState = field(default_factory=SessionState)
    trip: TripState = field(default_factory=TripState)
    gps: GpsState = field(default_factory=GpsState)
    report: ReportState = field(default_factory=ReportState)
    # The day's outside temperature where the car is parked (``trip_weather``,
    # with route weather on): ``date``, ``temp_c``, ``temp_min_c``,
    # ``temp_max_c``, ``source`` (``car`` or ``home``). Never a position.
    outside: dict[str, Any] | None = None
    # The tank's fill level when the car last measured its litres: the car's
    # stamp of those litres, and the level beside them (``history.fuel``'s
    # ``litres_follow_level``). In memory only.
    fuel_anchor: tuple[datetime, float] | None = None
    # Descriptors the stream delivered since this instance started --
    # situations are judged on these alone, never on a value restored after a
    # restart (``vehicle_triggers``).
    live_descriptors: set[str] = field(default_factory=set)


def _no_car() -> Vehicle:
    car = Vehicle("", live_descriptors=frozenset())  # type: ignore[arg-type]
    for part in (car.charge, car.session, car.trip, car.gps, car.report):
        object.__setattr__(part, "_frozen", True)
    return car


# What a read of a car the coordinator has never heard of sees: every field
# unset, and nothing writable -- reads must not create a car. Writes go through
# ``CardataCoordinator._car``.
NO_CAR = _no_car()
