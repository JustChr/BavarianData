"""A drive across a Home Assistant restart: the stop flush, the cut, the resume.

Mixed into :class:`vehicle_trips.VehicleTrips` (review G). Also seeds the
position and the parked readings from the entities' restored states.
"""

from __future__ import annotations


import logging
from contextlib import suppress
from datetime import datetime, UTC
from typing import TYPE_CHECKING

from homeassistant.helpers.dispatcher import async_dispatcher_send

from .car_signals import (
    DESC_GPS_LAT,
    DESC_GPS_LON,
    TRIP_CLOSE_DEBOUNCE_S,
)
from .history.trip_builder import (
    GpsTracker,
    TripBuilder,
)
from .history.trips import Trip

if TYPE_CHECKING:
    pass


if TYPE_CHECKING:
    from .vehicle_trips import TripHost

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")

# How long after a restart cut a drive the next one may still be its
# continuation. A restart takes a minute or two; the first fix that reads as
# movement can come a few minutes after that.
RESUME_AFTER_RESTART_S = 600


class TripRestart:
    """Part of the trip engine (see the module docstring)."""

    if TYPE_CHECKING:
        _host: TripHost

        async def _close_trip(
            self,
            vin: str,
            now: datetime,
            *,
            reason: str = "stationary",
            announce: bool = True,
            cut_by_restart: bool = False,
        ) -> None: ...
        def _fuel_now(self, vin: str) -> float | None: ...
        def _gps_fix_timestamp(self, vin: str) -> datetime | None: ...

    async def async_flush_trips(self) -> None:
        """Close and persist any in-progress trips (called on unload/reload).

        A trip left open when Home Assistant restarts would otherwise be lost;
        closing it here captures whatever end state we have. Timers are cancelled
        first so a pending debounce can't fire against a stale builder.

        A trip being held open through stream silence is flushed as ``silent`` so
        its end is still backdated to the last movement -- for those, "whatever we
        have, now" could be half an hour past the arrival.
        """

        for car in self._host._cars.values():
            if car.trip.close_timer is not None:
                car.trip.close_timer()
                car.trip.close_timer = None
        # A pending vehicle report is dropped, not fired: the reading is newer
        # than the persisted record, so the first batch after the restart -- the
        # stream's or the REST catch-up's -- re-arms it.
        for vin in self._host._vins_where(lambda car: car.report.timer is not None):
            self._host.reports.cancel_report_timer(vin)
        for vin in self._host._vins_where(lambda car: car.trip.builder is not None):
            now = datetime.now(UTC)
            reason = "silent" if self._host._peek(vin).trip.held_since is not None else "unload"
            with suppress(Exception):
                await self._close_trip(
                    vin,
                    now,
                    reason=reason,
                    announce=False,
                    cut_by_restart=reason == "unload" and self._still_driving(vin, now),
                )

    def _still_driving(self, vin: str, now: datetime) -> bool:
        """Whether the drive was under way when Home Assistant stopped.

        Moving within the close debounce, with no fix since showing the car
        standing and no driver door opened: a trip only waiting out its
        debounce after an arrival is over, and the next drive must not be glued
        onto it.
        """

        car = self._host._peek(vin)
        if car.trip.door_arrival is not None or car.trip.driver_door_open:
            return False
        last_move = car.gps.last_move
        if last_move is None or (now - last_move).total_seconds() >= TRIP_CLOSE_DEBOUNCE_S:
            return False
        # A fix since that showed the car standing: it had already arrived.
        stopped = car.trip.last_stop_evidence
        return stopped is None or stopped <= last_move

    def _restart_cut(self, vin: str, now: datetime) -> Trip | None:
        """The drive a restart cut off, if the one opening now carries it on.

        The newest stored trip, marked by the stop flush, ended no more than
        :data:`RESUME_AFTER_RESTART_S` ago -- and the driver did not get in
        again since (a door close marks a fresh start). A fix since the restart
        that showed the car standing ends it too once the close debounce has
        passed: a running Home Assistant would have closed the trip then, so
        the drive starting now is a new one (review T1).
        """

        car = self._host._peek(vin)
        history = self._host.history
        if history is None or car.trip.pending_start is not None:
            return None
        newest = next(iter(history.trips(vin, limit=1)), None)
        if newest is None or not newest.cut_by_restart or newest.end is None:
            return None
        gap_s = (now - newest.end).total_seconds()
        if not 0 <= gap_s <= RESUME_AFTER_RESTART_S:
            return None
        stopped = car.trip.last_stop_evidence
        if stopped is not None and stopped > newest.end and gap_s >= TRIP_CLOSE_DEBOUNCE_S:
            return None
        return newest

    def _resume_trip(self, vin: str, trip: Trip) -> None:
        """Carry on the drive ``trip`` holds, as it was when the restart cut it.

        The record stays stored until the close writes the whole drive over it
        (same start, same id), so a crash before then still keeps the first
        part. Its route, where one was recorded, carries on; its distance comes
        from the odometer, which spans the gap.
        """

        builder = self._host._car(vin).trip.builder = TripBuilder(
            vin,
            trip.start,
            start_place=trip.start_place,
            soc_start=trip.soc_start,
            mileage_start=trip.odometer_start_km,
            location_assumed=trip.location_assumed,
            record_track=self._host.trip_settings_for(vin).record_track,
            fuel_start_l=(trip.stats or {}).get("fuel_start_l"),
        )
        if builder.mileage_start is None and trip.distance_km:
            builder.gps_km = trip.distance_km
        if builder.record_track:
            builder.track = [list(point) for point in trip.track]
        self._host._peek(vin).trip.take("pending_start")
        self._host._peek(vin).trip.take("parked_reading")
        self._host._peek(vin).trip.take("parked_fuel")
        self._host.weather.trip_resumed(vin, trip)
        # "Left a zone" was the first part's to fire; this one starts nowhere.
        self._host._peek(vin).trip.take("start_zone")
        self._host._car(vin).trip.zone_left_fired = False
        self._host._car(vin).trip.capture = {
            "fixes": 0,
            "moves": 0,
            "holds": 0,
            "max_gap": 0.0,
            "odo_start": builder.mileage_start,
        }
        self._host.trip_log.cap(
            "[trip] %s RESUME the drive from %s cut by a restart",
            vin,
            trip.start.isoformat(),
        )
        async_dispatcher_send(self._host.hass, self._host.signal_trip_active, vin)

    def seed_gps_from_restore(self, vin: str) -> None:
        """Start GPS tracking from where the car stood when we last stopped.

        Without it, the first fix after a restart is only a starting point: a
        car that set off meanwhile has its trip opened one fix late, from that
        already-moved-on fix -- so a drive out of the Home zone no longer starts
        at Home, and commute classification loses it. Only a fresh tracker is
        seeded; a live fix always wins over a restored one.
        """

        if self._host._peek(vin).gps.tracker is not None:
            return
        try:
            latitude = float(self._host.get_state(vin, DESC_GPS_LAT).value)
            longitude = float(self._host.get_state(vin, DESC_GPS_LON).value)
        except AttributeError, TypeError, ValueError:
            return  # the other half has not been restored yet
        tracker = self._host._car(vin).gps.tracker = GpsTracker()
        tracker.last_lat, tracker.last_lon = latitude, longitude
        gps = self._host._car(vin).gps
        if gps.last_position is None:
            gps.last_position = (latitude, longitude)
        # The fix's own stamp too: the jump gate (#407) judges the first fix
        # after the restart against it, as it would have live (review T6).
        if gps.last_fix_ts is None:
            gps.last_fix_ts = self._gps_fix_timestamp(vin)

    def seed_parked_from_restore(self, vin: str) -> None:
        """Remember the restored odometer, SoC and tank as the parked car's.

        A standing fix records them live; after a restart a car that streams in
        snapshots sends nothing until it is already driving, and its first
        snapshot is the moving car's (issue #183). Without this, the first drive
        after any restart starts from there and loses its first kilometres
        (review T2). A trip already open keeps its own start.
        """

        if self._host._peek(vin).trip.builder is not None:
            return
        trip = self._host._car(vin).trip
        trip.parked_reading = (self._host.odometer_km(vin), self._host._current_soc(vin))
        trip.parked_fuel = self._fuel_now(vin)
