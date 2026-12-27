"""Trip detection: when a drive starts and ends, and the trip it becomes.

BMW sends no "trip started" or "trip ended" a detector can rely on: the i5
streams no motion or ignition, its ``trip.segment`` batches arrive mid-drive,
and the position comes as two messages a second apart. So a drive is read off
the evidence there is -- a fix that moved, the driver door, motion and
ignition on cars that stream them, a fresh segment batch -- and closed on a
debounce that holds through stream silence rather than splitting a drive in a
tunnel. The trip is then dated by the car's own readings, classified (commute,
chains of legs), announced (arrived, ended) and stored.

The pieces that need no Home Assistant -- the track, the jitter rule, the
classification -- live in ``history/``; this applies them to one car's state
(``car_state.TripState`` and ``GpsState``) through its host, the coordinator.
Trip bookkeeping must never break the stream: every entry point swallows and
logs.
"""

from __future__ import annotations

from collections.abc import Mapping

import logging
from datetime import datetime, timedelta, UTC
from typing import TYPE_CHECKING, Any, Protocol

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later

from .car_signals import (
    DOOR_ARRIVAL_STOP_S,
    DOOR_SETTLE_S,
    GPS_PAIR_PARTS,
    TRIP_CLOSE_DEBOUNCE_S,
    TRIP_SILENT_HOLD_MAX_S,
)
from .car_state import ClosedTrip, Vehicle
from .places import Places
from .debug import mask_vin
from .vehicle_report import fuel_stats
from .history.trip_builder import (
    GpsTracker,
    TripBuilder,
    is_gps_jump,
    is_gps_movement,
    is_noise_trip,
    silence_implies_stop,
)
from .trip_capture import TripLog
from .trip_settings import TripSettings

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .history.geocoding import ReverseGeocoder
    from .history.store import HistoryStore
    from .trip_weather import TripWeather
    from .vehicle_events import VehicleEvents
    from .vehicle_reports import VehicleReports

from .trip_recorder import TripRecorder
from .trip_restart import TripRestart
from .trip_readings import TripReadings
from .trip_gps import TripGps

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")


class TripHost(Protocol):
    """What trip detection reads and does, from the coordinator."""

    hass: HomeAssistant
    entry_id: str
    history: HistoryStore | None
    geocoder: ReverseGeocoder | None
    trip_debug: bool
    trip_log: TripLog
    events: VehicleEvents
    reports: VehicleReports
    weather: TripWeather

    @property
    def signal_trips(self) -> str: ...
    @property
    def signal_trip_active(self) -> str: ...

    @property
    def _cars(self) -> dict[str, Vehicle]: ...
    def _car(self, vin: str) -> Vehicle: ...
    def _peek(self, vin: str) -> Vehicle: ...
    def _vins_where(self, test: Any) -> list[str]: ...
    def get_state(self, vin: str, descriptor: str) -> Any: ...
    def _value(self, vin: str, descriptor: str) -> Any: ...

    places: Places

    def _current_soc(self, vin: str) -> float | None: ...
    def odometer_km(self, vin: str) -> float | None: ...
    def battery_capacity_kwh(self, vin: str) -> float | None: ...
    def is_plug_in_hybrid(self, vin: str) -> bool: ...
    def is_combustion_only(self, vin: str) -> bool: ...
    def _fuel_litres(self, vin: str) -> float | None: ...
    def trip_settings_for(self, vin: str) -> TripSettings: ...
    def _fire(self, event_type: str, payload: Mapping[str, Any]) -> None: ...
    def _drive_started(self, vin: str, at: datetime) -> None: ...


class VehicleTrips(TripRecorder, TripRestart, TripReadings, TripGps):
    """Detects, closes and records the drives of one account's cars."""

    def __init__(self, host: TripHost) -> None:
        self._host = host

    # --- trips (roadmap Phase 3) -------------------------------------------

    async def process_trip_signals(
        self,
        vin: str,
        now: datetime,
        motion: bool | None,
        ignition: bool | None,
        segment_fresh: bool,
    ) -> None:
        """React to this batch's motion / ignition / segment signals.

        A secondary path to the GPS detector (:meth:`_process_gps_signal`): cars
        that *do* stream motion/ignition still open and close on them, and a
        genuinely fresh segment batch closes with BMW's own statistics. Kept off
        the per-descriptor path (called once per message) because closing a trip
        may await a reverse geocode. All of it is guarded: trip bookkeeping must
        never break the stream.
        """

        if self._host.history is None:
            return
        try:
            open_trip = self._host._peek(vin).trip.builder is not None
            # Which of these BMW actually streams (and in what order) is the one
            # thing no unit test here can answer, so record every observation
            # under the opt-in debug flag. Tag it so a drive can be grepped out
            # of an otherwise very chatty debug log.
            if motion is not None or ignition is not None or segment_fresh:
                self._host.trip_log.cap(
                    "[trip] %s signals moving=%s ignition=%s segment=%s open=%s",
                    vin,
                    motion,
                    ignition,
                    segment_fresh,
                    open_trip,
                )

            # A fresh segment batch is BMW's own completed-trip marker on cars
            # that stream one at the *end* of a drive -- but the i5 emits these
            # batches repeatedly mid-drive (identical shape: fresh timestamp, no
            # travelledDistance), so honouring every one chops a continuous drive
            # into sub-minute fragments that then drop out as noise. Only trust a
            # segment close when the GPS track isn't still showing movement; a
            # genuinely parked car (or one that streams no GPS at all) still
            # closes promptly here, otherwise the GPS debounce owns the close.
            if segment_fresh and open_trip and not self._gps_recently_moving(vin, now):
                await self._close_trip(vin, now, reason="segment")
                return

            started = motion is True or ignition is True
            if started and not open_trip:
                # No fix was processed in this batch, so the last one on record is
                # still the last time the car was seen parked.
                await self._open_trip(vin, now, parked_until=self._host._peek(vin).gps.last_fix_at)
            if motion is True:
                # Moving again: cancel any pending stationary-close.
                self._drop_door_arrival_on_move(vin, now)
                self._host._peek(vin).trip.take("held_since")
                self._cancel_trip_close_timer(vin)
            elif motion is False:
                # An explicit "not moving" is stop evidence in its own right, so a
                # car that streams it never has its close held (see
                # ``_hold_close_on_silence``).
                self._host._car(vin).trip.last_stop_evidence = now
                if open_trip:
                    self._arm_trip_close_timer(vin)
        except Exception:  # noqa: BLE001 - never let trip logic break the stream
            _LOGGER.exception("Trip detection failed for %s", mask_vin(vin))

    async def process_door_signal(self, vin: str, now: datetime, door_open: bool) -> None:
        """Refine trip start/end from the driver door, when the car streams it.

        Closing the door (driver got in) arms a start marker at that position, so
        the next movement seeds the trip there. Opening the door after the car has
        stopped means the driver is getting out -- an arrival -- so an open trip
        is closed promptly instead of waiting out the GPS debounce. A pure
        accelerator: cars that never send the door fall back to GPS alone.
        """

        if self._host.history is None:
            return
        try:
            previous = self._host._peek(vin).trip.driver_door_open
            self._host._car(vin).trip.driver_door_open = door_open
            if previous is None or previous == door_open:
                return  # first reading or no transition
            open_trip = self._host._peek(vin).trip.builder is not None

            if door_open and open_trip:
                # Opened while a trip is open: an arrival, but only once the car
                # has actually stopped (guards a flickery read mid-move).
                last_move = self._host._peek(vin).gps.last_move
                stopped = self._stopped_for_door(vin, now)
                # Seen standing: a fix since the last movement showed it, or the
                # door already opened on arrival and the car never moved on.
                evidence = self._host._peek(vin).trip.last_stop_evidence
                seen_standing = (
                    last_move is None
                    or (evidence is not None and evidence >= last_move)
                    or self._host._peek(vin).trip.door_arrival is not None
                )
                if stopped and seen_standing:
                    self._host.trip_log.cap(
                        "[trip.door] %s driver door opened while stopped -> close",
                        vin,
                        substrate=True,
                    )
                    await self._close_trip(vin, now, reason="door")
                elif stopped:
                    # Quiet, but not seen standing: on a car that streams in
                    # snapshots the final fix comes right behind the door, the last
                    # few minutes of the drive in it (issue #183). Let the snapshot
                    # land, then close; the door stays the arrival.
                    trip = self._host._car(vin).trip
                    if trip.door_arrival is None:
                        trip.door_arrival = now
                    self._cancel_trip_close_timer(vin)
                    self._arm_trip_close_timer(vin, delay_s=DOOR_SETTLE_S)
                    self._host.trip_log.cap(
                        "[trip.door] %s driver door opened -> close in %ds",
                        vin,
                        DOOR_SETTLE_S,
                        substrate=True,
                    )
                else:
                    # Too soon to close on: it arrives right behind the final fix.
                    # Remember it -- if the car moves on it is dropped, otherwise
                    # it dates the arrival and says the car stopped.
                    trip = self._host._car(vin).trip
                    if trip.door_arrival is None:
                        trip.door_arrival = now
            elif not door_open and not open_trip:
                # Closed with no trip open: the driver just got in. Mark the start
                # here so the next movement seeds the trip from this spot.
                self._host._car(vin).trip.pending_start = (
                    now,
                    self._host._peek(vin).gps.last_position,
                )
                self._host.trip_log.cap(
                    "[trip.door] %s driver door closed -> start marked at %s",
                    vin,
                    self._host._peek(vin).gps.last_position,
                    substrate=True,
                )
        except Exception:  # noqa: BLE001 - never let trip logic break the stream
            _LOGGER.exception("Door trip detection failed for %s", mask_vin(vin))

    async def process_gps_signal(
        self,
        vin: str,
        now: datetime,
        fix_ts: datetime | None = None,
        parts: set[str] | None = None,
    ) -> None:
        """Open, extend and close trips from the live GPS position stream.

        The primary detector on a vehicle that streams neither motion/ignition
        nor a fresh segment batch: a fix that moves more than the jitter
        threshold opens a trip (if none is open) and adds its hop to the track
        distance; the close is left to the debounce timer, reset on every moving
        fix so a mid-drive GPS dropout still closes the trip, and armed once on a
        stationary fix so a parked car that keeps polling still closes promptly.

        ``fix_ts`` is the fix's own BMW timestamp (when known), used only by the
        trip-capture ``[trip.gps]`` line to expose stream latency and cadence.
        ``parts`` is which halves of the fix this batch carried (see
        ``_gps_fix_ready``); a caller that can't say assumes a complete pair.
        """

        if self._host.history is None:
            return
        # BMW sends latitude and longitude as two separate messages ~1 s apart.
        # Acting on each pairs a fresh component with a stale one, so the first
        # message plots a phantom right-angle point (and doubles the distance)
        # that the second never gets to correct. Wait until *both* halves of the
        # fix have arrived, so the tracker only ever sees a settled position --
        # unless a half has frozen long enough to risk a stall. The half is
        # registered *before* asking whether both coordinates are known: on a
        # fresh install the very first latitude has no longitude yet, and
        # dropping it unregistered left every later fix paired one behind.
        prev_fix_ts = self._host._peek(vin).gps.last_fix_ts
        if not self._gps_fix_ready(vin, now, set(parts or GPS_PAIR_PARTS)):
            return
        latitude = self._host.places.coordinate(vin, "latitude")
        longitude = self._host.places.coordinate(vin, "longitude")
        if latitude is None or longitude is None:
            return
        try:
            tracker = self._host._peek(vin).gps.tracker
            if tracker is None:
                tracker = self._host._car(vin).gps.tracker = GpsTracker()
            step_km = tracker.step(latitude, longitude)
            moving = is_gps_movement(step_km)
            open_trip = self._host._peek(vin).trip.builder is not None

            # Inter-fix gap and stream latency -- the two numbers that explain a
            # mid-drive split (a gap over the debounce) or a laggy close.
            prev_fix = self._host._peek(vin).gps.last_fix_at
            gap_s = (now - prev_fix).total_seconds() if prev_fix is not None else None
            self._host._car(vin).gps.last_fix_at = now

            # Only BMW's own stamps on both fixes can judge a jump: arrival
            # times bunch (2.6 km "in 21 s" on a real drive), and an unstamped
            # fix leaves ``last_fix_ts`` on the previous one, a span of 0 s.
            fix_ts_now = self._gps_fix_timestamp(vin)
            span_s = (
                (fix_ts_now - prev_fix_ts).total_seconds()
                if fix_ts_now is not None
                and prev_fix_ts is not None
                and fix_ts_now == self._host._peek(vin).gps.last_fix_ts
                else None
            )
            if is_gps_jump(step_km, span_s):
                # A wild fix, or the hop back from one: no car drives that fast.
                # It neither opens nor extends a trip (#407).
                self._host.trip_log.cap(
                    "[trip.gps] %s JUMP ignored (%dm in %ss)",
                    vin,
                    round(step_km * 1000),
                    int(span_s or 0),
                    substrate=True,
                )
                return

            if moving:
                if (
                    open_trip
                    and self._host._peek(vin).trip.held_since is not None
                    and silence_implies_stop(gap_s, step_km, min_gap_s=TRIP_CLOSE_DEBOUNCE_S)
                ):
                    # The fixes are back, but barely anywhere: the car stood
                    # through the silence (a garage that swallows the fix), so the
                    # held close was right after all. Close it *before* stamping
                    # this movement, or the backdated end would land on this
                    # departure instead of the real arrival -- then let the fix
                    # below open the new trip.
                    self._host._peek(vin).trip.take("held_since")
                    self._cancel_trip_close_timer(vin)
                    self._host.trip_log.cap(
                        "[trip.timer] %s held close CONFIRMED by distance (%dm over %ds silence)",
                        vin,
                        round(step_km * 1000),
                        int(gap_s or 0),
                        substrate=True,
                    )
                    # This fix is already on its way out: the drive ended where the
                    # car stood, which is also where the next one starts.
                    await self._close_trip(
                        vin, now, reason="silent", stood_at=self._host._peek(vin).gps.last_position
                    )
                    open_trip = False
                self._drop_door_arrival_on_move(vin, now)
                self._host._car(vin).gps.last_move = now
                if not open_trip:
                    # Seed the track from where the car actually started (the
                    # parked position / door-close point), not this already
                    # moved-on fix -- done inside _open_trip before we overwrite
                    # the last GPS position below. ``prev_fix`` is the last fix that
                    # still showed the car parked, which bounds how far the start
                    # may be backdated (see _trip_start_seed).
                    await self._open_trip(vin, now, parked_until=prev_fix)
                    open_trip = True
                builder = self._host._peek(vin).trip.builder
                if builder is not None:
                    builder.add_gps_km(step_km)
                    # Record the route point too, stamped with this fix's time
                    # (opt-in; a no-op otherwise).
                    builder.add_track_point(latitude, longitude, now)
                    self._host.weather.note_fix(vin, latitude, longitude, now)
                    self._host.events.check_zone_left(vin, latitude, longitude)
                # The fixes are back and the car has moved on: the drive never
                # ended, so drop any hold and keep going as one trip.
                self._host._peek(vin).trip.take("held_since")
                # Rolling window: keep the trip alive while the car is moving,
                # but guarantee a close even if the fixes stop arriving.
                self._reset_trip_close_timer(vin)
            else:
                # A fix that arrived showing no movement is the one thing that
                # positively says the *car* stopped rather than the stream.
                self._host._car(vin).trip.last_stop_evidence = now
                if open_trip and self._host._peek(vin).trip.held_since is not None:
                    # A held close, now confirmed: the stream went quiet while the
                    # car was already parked. Close on the spot -- the end is
                    # backdated to the last movement, so nothing is lost.
                    self._host._peek(vin).trip.take("held_since")
                    self._cancel_trip_close_timer(vin)
                    self._host.trip_log.cap(
                        "[trip.timer] %s held close CONFIRMED by a stationary fix",
                        vin,
                        substrate=True,
                    )
                    await self._close_trip(vin, now, reason="silent")
                    open_trip = False
                elif (
                    open_trip
                    and self._host._peek(vin).trip.door_arrival is not None
                    and self._stopped_for_door(vin, now)
                ):
                    # The door opened and the car is seen standing: arrived. Not
                    # within seconds of the last move, though: a door opened at a
                    # car park barrier is followed by the car driving on.
                    self._host.trip_log.cap(
                        "[trip.door] %s standing after the door opened -> close",
                        vin,
                        substrate=True,
                    )
                    await self._close_trip(vin, now, reason="door")
                    open_trip = False
                elif open_trip:
                    # Stationary fix: start the countdown but don't keep resetting
                    # it, or a car that streams its parked position never closes.
                    self._arm_trip_close_timer(vin)
                if not open_trip:
                    self.settle_late_reading(vin, moved=False)
                    self._host._car(vin).trip.parked_reading = (
                        self._host.odometer_km(vin),
                        self._host._current_soc(vin),
                    )
                    self._host._car(vin).trip.parked_fuel = self._fuel_now(vin)

            # Remember where the car is now, for the next trip's start seed.
            self._host._car(vin).gps.last_position = (latitude, longitude)
            self._note_capture_fix(vin, now, step_km, moving, gap_s)
            if self._host.trip_debug:
                self._log_gps_fix(
                    vin,
                    now,
                    latitude,
                    longitude,
                    step_km,
                    moving,
                    gap_s,
                    fix_ts,
                    open_trip,
                )
        except Exception:  # noqa: BLE001 - never let trip logic break the stream
            _LOGGER.exception("GPS trip detection failed for %s", mask_vin(vin))

    def note_stored_fix(self, vin: str, now: datetime, parts: set[str]) -> None:
        """Take a position from BMW's stored copy (a REST answer) as a parked one.

        It neither opens nor extends a trip: it is where the car stood when it
        last reported, and after a silent spell that is where it has since
        parked (#518). A drive in progress keeps following its live fixes, which
        the stored copy only lags. Otherwise the tracker, the parked position
        and the parked readings move to it, so the next drive starts from there
        rather than adding the unseen one to its distance.
        """

        if self._host.history is None or not self._gps_fix_ready(vin, now, set(parts)):
            return
        latitude = self._host.places.coordinate(vin, "latitude")
        longitude = self._host.places.coordinate(vin, "longitude")
        if latitude is None or longitude is None:
            return
        if self._host._peek(vin).trip.builder is not None:
            return
        car = self._host._car(vin)
        if car.gps.tracker is None:
            car.gps.tracker = GpsTracker()
        car.gps.tracker.step(latitude, longitude)
        car.gps.last_fix_at = now
        car.gps.last_position = (latitude, longitude)
        car.trip.parked_reading = (self._host.odometer_km(vin), self._host._current_soc(vin))
        car.trip.parked_fuel = self._fuel_now(vin)
        self._host.trip_log.cap(
            "[trip.gps] %s stored fix from REST: parked there, no trip", vin, substrate=True
        )

    async def _open_trip(self, vin: str, now: datetime, *, parked_until: datetime | None) -> None:
        """Start a trip, dated when the drive began rather than when we noticed.

        ``parked_until`` is the wall-clock of the last fix that still showed the
        car parked -- the last moment it is known not to have been driving. It
        bounds how far the start may be backdated (see :meth:`_trip_start_seed`);
        ``None`` means there is no such bound, not "use the current fix", so the
        caller must decide rather than let a just-updated fix time stand in.
        """

        self._host._peek(vin).trip.take("held_since")
        self._host._peek(vin).trip.take("door_arrival")
        # Moving again: a reading still pending after the last close is this drive's.
        self.settle_late_reading(vin, moved=True)
        cut = self._restart_cut(vin, now)
        if cut is not None:
            self._resume_trip(vin, cut)
            return
        seed, started_at = self._trip_start_seed(vin, now, parked_until)
        # A car that drives is unplugged: its plug-in is over (#369).
        self._host._drive_started(vin, started_at)
        # Resolve the start place from the seed (the parked/door-close spot), not
        # the ~hundreds-of-metres-later fix that first registered as movement.
        start_place = await self.resolve_place(
            vin, seed[0] if seed else None, seed[1] if seed else None
        )
        mileage_start, soc_start = self._trip_start_readings(vin)
        builder = self._host._car(vin).trip.builder = TripBuilder(
            vin,
            started_at,
            start_place=start_place,
            soc_start=soc_start,
            mileage_start=mileage_start,
            location_assumed=start_place is None or start_place.get("label") == "Unknown",
            record_track=self._host.trip_settings_for(vin).record_track,
            fuel_start_l=self._trip_start_fuel(vin),
        )
        # Seed the route from where the drive actually started (see
        # _trip_start_seed), stamped t=0 -- the seed is that moment's position, so
        # it carries the start's own time, not detection time. A no-op when route
        # recording is off or no position is available.
        self._host.weather.trip_opened(vin)
        if seed is not None:
            builder.add_track_point(seed[0], seed[1], started_at)
            self._host.weather.note_fix(vin, seed[0], seed[1], started_at)
        # Where "left a zone" is measured from: the parked spot, not the first
        # fix that registered as movement (already on its way out).
        self._host._car(vin).trip.zone_left_fired = False
        self._host._peek(vin).trip.take("start_zone")
        if seed is not None:
            start_zone = self._host.places.ha_zone(seed[0], seed[1])
            if start_zone is not None:
                self._host._car(vin).trip.start_zone = start_zone
        # Start the per-trip capture stats (a no-op cost when capture is off, but
        # cheap and it means _note_capture_fix needn't check the mode).
        self._host._car(vin).trip.capture = {
            "fixes": 0,
            "moves": 0,
            "holds": 0,
            "max_gap": 0.0,
            "odo_start": builder.mileage_start,
        }
        self._host.trip_log.cap(
            "[trip] %s OPEN at %s (detected %s) place=%s soc=%s odo=%s",
            vin,
            started_at.isoformat(),
            now.isoformat(),
            (start_place or {}).get("label"),
            builder.soc_start,
            builder.mileage_start,
        )
        async_dispatcher_send(self._host.hass, self._host.signal_trip_active, vin)

    async def _close_trip(
        self,
        vin: str,
        now: datetime,
        *,
        reason: str = "stationary",
        announce: bool = True,
        cut_by_restart: bool = False,
        stood_at: tuple[float, float] | None = None,
    ) -> None:
        """Close the open trip. ``announce=False`` (the stop flush) fires no events.

        ``stood_at`` is where the drive ended, for a close that only a later fix
        settled; without it, the car's current position is.
        """

        builder = self._host._peek(vin).trip.take("builder")
        if builder is not None:
            # Where the next trip starts, should it open before a parked fix.
            self._host._car(vin).trip.parked_reading = (
                self._host.odometer_km(vin),
                self._host._current_soc(vin),
            )
            self._host._car(vin).trip.parked_fuel = self._fuel_now(vin)
        waypoints = self._host.weather.take_waypoints(vin)
        cap_stats = self._host._peek(vin).trip.take("capture")
        start_zone = self._host._peek(vin).trip.take("start_zone")
        left_fired = self._host._peek(vin).trip.zone_left_fired
        self._host._car(vin).trip.zone_left_fired = False
        self._cancel_trip_close_timer(vin)
        self._host._peek(vin).trip.take("close_due")
        self._host._peek(vin).trip.take("held_since")
        if builder is not None:
            # The drive is over whatever happens to the record below -- including
            # the no-history and dropped-as-noise paths, which never reach
            # ``signal_trips`` -- so the "under way" flag has to be told here.
            async_dispatcher_send(self._host.hass, self._host.signal_trip_active, vin)
            if announce:
                self._host.events.evaluate_situations(vin, now)
        if builder is None or self._host.history is None:
            self._host._peek(vin).trip.take("door_arrival")
            return

        # Everything the record holds is read before the address lookup: a
        # timer's close runs beside the stream, and while the geocoder answers,
        # the next trip's readings arrive (review T7).
        soc_end = self.trip_soc_end(vin, builder.start)
        stats, travelled_km = self._read_trip_segment(vin, builder.start)
        if builder.fuel_start_l is not None:
            stats = {**stats, **fuel_stats(builder.fuel_start_l, self._fuel_now(vin))}
        energy_kwh = self.trip_energy_kwh(vin, builder.soc_start, soc_end)
        ended_at = self._trip_end_time(vin, now, builder.start, reason)
        mileage_end = self._host.odometer_km(vin)
        end = stood_at or self._host.places.position(vin)
        self._host._peek(vin).trip.take("door_arrival")
        end_place = await self.resolve_place(vin, *(end or (None, None)))

        trip = builder.close(
            ended_at,
            end_place=end_place,
            soc_end=soc_end,
            mileage_end=mileage_end,
            energy_kwh=energy_kwh,
            travelled_km=travelled_km,
            stats=stats,
            hybrid=self._host.is_plug_in_hybrid(vin),
        )
        trip.cut_by_restart = cut_by_restart
        dropped = is_noise_trip(trip)
        self._host.trip_log.cap(
            "[trip] %s CLOSE(%s) %s -> %s dist=%s (bmw=%s) soc=%s->%s energy=%s stats=%s",
            vin,
            reason,
            (trip.start_place or {}).get("label"),
            (trip.end_place or {}).get("label"),
            trip.distance_km,
            travelled_km,
            trip.soc_start,
            trip.soc_end,
            trip.energy_kwh,
            stats,
        )
        # One-line post-mortem: the distance signals side by side and the fix
        # cadence, so a bad trip can be diagnosed without scrolling the capture.
        if self._host.trip_debug:
            odo_start = (cap_stats or {}).get("odo_start")
            odo_end = mileage_end
            odo_delta = (
                round(odo_end - odo_start, 1)
                if odo_start is not None and odo_end is not None
                else None
            )
            self._host.trip_log.cap(
                "[trip.post] %s reason=%s dropped=%s fixes=%s moves=%s holds=%s "
                "maxGap=%ss odoΔ=%s gpsKm=%.2f bmwKm=%s dist=%s dur=%ss",
                vin,
                reason,
                dropped,
                (cap_stats or {}).get("fixes"),
                (cap_stats or {}).get("moves"),
                (cap_stats or {}).get("holds"),
                int((cap_stats or {}).get("max_gap", 0.0)),
                odo_delta,
                builder.gps_km,
                travelled_km,
                trip.distance_km,
                trip.duration_s,
                substrate=True,
            )
        self.store_trip(
            vin, trip, start_zone=start_zone, left_fired=left_fired, announce=announce, end=end
        )
        # Not on the way out (the stop flush): the backfill fills that trip in
        # after the restart, from its ends.
        self._host.weather.trip_stored(vin, trip, waypoints if announce else None, end)
        self._host._peek(vin).trip.take("late_reading_at")
        if dropped or not announce:
            self._host._peek(vin).trip.take("closed")
        else:
            self._host._car(vin).trip.closed = ClosedTrip(
                trip=trip,
                mileage_start=builder.mileage_start,
                odometer=mileage_end,
                soc=trip.soc_end,
                closed_at=now,
            )

    def _stopped_for_door(self, vin: str, now: datetime) -> bool:
        """Whether the car last moved long enough ago for an open door to end the drive."""

        last_move = self._host._peek(vin).gps.last_move
        return last_move is None or (now - last_move).total_seconds() >= DOOR_ARRIVAL_STOP_S

    def _drop_door_arrival_on_move(self, vin: str, now: datetime) -> None:
        """Forget an early door-open once the car has clearly moved on.

        Movement within ``DOOR_ARRIVAL_STOP_S`` of the door doesn't count: the
        door and the final fix arrive within a second or two of each other, in
        either order, and a fix only completes when its second half arrives.
        """

        opened = self._host._peek(vin).trip.door_arrival
        if opened is not None and (now - opened).total_seconds() > DOOR_ARRIVAL_STOP_S:
            del self._host._peek(vin).trip.door_arrival

    def _hold_close_on_silence(self, vin: str, now: datetime) -> bool:
        """True when a due close has no evidence behind it and must wait.

        The stationary debounce fires ``TRIP_CLOSE_DEBOUNCE_S`` after the last
        movement -- but "no movement seen" has two very different causes. If a fix
        arrived showing the car standing still (or the car said ``isMoving:
        false``), the car stopped and the trip really is over. If nothing arrived
        at all, only the *stream* stopped, and closing here splits a drive through
        a tunnel or a cell-coverage hole into two trips -- the detector's known
        worst failure mode.

        So a close with no stop evidence newer than the last movement is held off,
        up to ``TRIP_SILENT_HOLD_MAX_S`` from when the hold began. Cars that stream
        no position at all (detection then runs off motion/ignition) are never
        held: there is no cadence to have gone quiet.
        """

        last_move = self._host._peek(vin).gps.last_move
        if last_move is None:
            return False
        evidence = self._host._peek(vin).trip.last_stop_evidence
        if evidence is not None and evidence >= last_move:
            return False  # the car was seen standing still: a real stop
        if self._host._peek(vin).trip.door_arrival is not None:
            return False  # the driver got out and the car never moved on
        trip = self._host._car(vin).trip
        if trip.held_since is None:
            trip.held_since = now
        held_since = trip.held_since
        if (now - held_since).total_seconds() >= TRIP_SILENT_HOLD_MAX_S:
            return False  # the stream never came back; close on what we have
        self._host.trip_log.cap(
            "[trip.timer] %s HOLD (stream silent %ds, no stop evidence)",
            vin,
            int((now - last_move).total_seconds()),
            substrate=True,
        )
        return True

    def _arm_trip_close_timer(
        self, vin: str, *, quiet: bool = False, delay_s: float = TRIP_CLOSE_DEBOUNCE_S
    ) -> None:
        if self._host._peek(vin).trip.close_timer is not None:
            return

        # @callback so HA runs it inline on the event loop; an undecorated timer
        # action is dispatched to the executor thread, where async_create_task is
        # not thread-safe.
        @callback
        def _fire(_now: datetime) -> None:
            self._host._peek(vin).trip.take("close_timer")
            self._host._peek(vin).trip.take("close_due")
            now = datetime.now(UTC)
            if self._hold_close_on_silence(vin, now):
                # Nothing says the car stopped -- only that the stream did. Keep
                # the trip open and look again after another debounce.
                self._arm_trip_close_timer(vin, quiet=True)
                return
            reason = "silent" if self._host._peek(vin).trip.take("held_since") else "stationary"
            self._host.trip_log.cap(
                "[trip.timer] %s FIRE -> closing (%s, %ds)",
                vin,
                reason,
                delay_s,
                substrate=True,
            )
            self._host.hass.async_create_task(self._close_trip(vin, now, reason=reason))

        self._host._car(vin).trip.close_due = datetime.now(UTC) + timedelta(seconds=delay_s)
        self._host._car(vin).trip.close_timer = async_call_later(self._host.hass, delay_s, _fire)
        # Only the first arm (car goes stationary) is worth a line; the per-fix
        # reset while moving would otherwise log every fix (the countdown is
        # already shown on each [trip.gps] line).
        if not quiet:
            self._host.trip_log.cap(
                "[trip.timer] %s ARM due_in=%ds",
                vin,
                delay_s,
                substrate=True,
            )

    def _reset_trip_close_timer(self, vin: str) -> None:
        """Restart the debounce from now -- used on every moving GPS fix.

        Unlike :meth:`_arm_trip_close_timer`, which leaves a running countdown
        alone, this pushes the close out so a moving car never times out; the
        timer then fires ``TRIP_CLOSE_DEBOUNCE_S`` after the *last* movement.
        """

        self._cancel_trip_close_timer(vin)
        self._arm_trip_close_timer(vin, quiet=True)

    def _cancel_trip_close_timer(self, vin: str) -> None:
        cancel = self._host._peek(vin).trip.take("close_timer")
        self._host._peek(vin).trip.take("close_due")
        if cancel is not None:
            cancel()
