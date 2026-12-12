"""What a trip records at its ends: SoC, energy, fuel, place, BMW's segment figures.

Mixed into :class:`vehicle_trips.VehicleTrips` (review G). Reads only; the
detection and the recorder call it.
"""

from __future__ import annotations


import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any


from .car_signals import (
    DESC_SEG_ACCEL_STARS,
    DESC_SEG_BRAKE_STARS,
    DESC_SEG_CONSUMPTION,
    DESC_SEG_DISTANCE,
    DESC_SEG_ECO,
    DESC_SEG_ELECTRIC,
    DESC_SEG_RECUP,
    PENDING_START_MAX_S,
)
from .history.trips import place

if TYPE_CHECKING:
    pass


if TYPE_CHECKING:
    from .vehicle_trips import TripHost

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")


class TripReadings:
    """Part of the trip engine (see the module docstring)."""

    if TYPE_CHECKING:
        _host: TripHost

    def _trip_start_seed(
        self, vin: str, now: datetime, parked_until: datetime | None = None
    ) -> tuple[tuple[float, float] | None, datetime]:
        """Where *and when* the trip actually began, not where we noticed it.

        Position prefers a recent driver-door-close spot (the driver got in
        there), then the last known parked position, so the route connects from
        where the car was rather than the already-moved-on fix that triggered
        detection. Falls back to the current fix when neither is available.

        The time matters just as much: detection can lag the real departure by
        minutes when the stream goes quiet mid-pull-away, and stamping the trip
        with that lag misreports both its start and its duration. A recent
        door-close is the earliest the drive can have begun, so it backdates the
        start -- but only as far as ``parked_until``, the last fix that still
        showed the car parked, because sitting in the car before pulling away is
        not driving. Without a door-close there is nothing trustworthy to
        backdate to (a car that stops streaming while parked would drag the start
        back hours), so detection time stands.
        """

        started_at = now
        marked_pos: tuple[float, float] | None = None
        pending = self._host._peek(vin).trip.take("pending_start")
        if pending is not None:
            marked_at, pos = pending
            if (now - marked_at).total_seconds() <= PENDING_START_MAX_S:
                marked_pos = pos
                started_at = marked_at
                if parked_until is not None and parked_until > started_at:
                    started_at = min(parked_until, now)
        if marked_pos:
            return marked_pos, started_at
        parked = self._host._peek(vin).gps.last_position
        if parked is not None:
            return parked, started_at
        latitude = self._host.places.coordinate(vin, "latitude")
        longitude = self._host.places.coordinate(vin, "longitude")
        if latitude is not None and longitude is not None:
            return (latitude, longitude), started_at
        return None, started_at

    def _trip_start_readings(self, vin: str) -> tuple[float | None, float | None]:
        """The odometer and SoC a new trip starts from: the parked car's.

        The live readings are already the moving car's on a car that streams in
        snapshots: the i4 sends its odometer and SoC ahead of the fix that first
        shows it moving, three minutes of driving on (issue #183). An odometer
        only grows by driving, so the parked one wins whenever it is not ahead.
        The SoC is kept only where it is higher: a lower parked SoC means the car
        charged since, and that charge is not the trip's.
        """

        odometer, soc = self._host.odometer_km(vin), self._host._current_soc(vin)
        parked = self._host._peek(vin).trip.take("parked_reading")
        if parked is None:
            return odometer, soc
        parked_odometer, parked_soc = parked
        if parked_odometer is not None and (odometer is None or parked_odometer <= odometer):
            odometer = parked_odometer
        if parked_soc is not None and (soc is None or parked_soc > soc):
            soc = parked_soc
        return odometer, soc

    def _fuel_now(self, vin: str) -> float | None:
        """The tank in litres, for a car with an engine; ``None`` for a battery car.

        An iX3 streams a tank level too, and on it any figure is noise.
        """

        if not (self._host.is_combustion_only(vin) or self._host.is_plug_in_hybrid(vin)):
            return None
        return self._host._fuel_litres(vin)

    def _trip_start_fuel(self, vin: str) -> float | None:
        """The tank a new trip starts from: the parked car's, as for the SoC.

        A car that streams in snapshots sends its tank ahead of the fix that
        shows it moving, already lower. A tank only falls by driving, so the
        parked reading wins where it is higher; a lower one means the car was
        refuelled since, and the current one counts.
        """

        now = self._fuel_now(vin)
        parked: float | None = self._host._peek(vin).trip.take("parked_fuel")
        if parked is not None and (now is None or parked > now):
            return parked
        return now

    def _trip_end_time(self, vin: str, now: datetime, start: datetime, reason: str) -> datetime:
        """When the drive ended, as opposed to when the close was decided.

        A stationary close fires a full ``TRIP_CLOSE_DEBOUNCE_S`` *after* the last
        movement, and a segment close is gated on the car having already stopped,
        so ``now`` overstates the arrival by up to five minutes in both cases --
        inflating the trip's duration and everything derived from it. The last fix
        that showed movement is the arrival, clamped into the trip's own span so a
        stale reading can never end a trip before it began.

        A driver-door close is exempt: the door opening *is* the arrival, observed
        directly and usually within seconds of it, which beats a movement fix that
        may be minutes old on a sparse stream. So is an unload, which is simply
        "whatever we have, now".

        A ``silent`` close -- one that was held while the stream was quiet and then
        settled -- backdates as well, and matters more than the others: the hold can
        run for half an hour, so ``now`` would be wildly wrong.

        A door that opened too soon to close on (see ``_process_door_signal``) and
        was never followed by the car moving on is the arrival for any close,
        including the door close that comes when the driver gets back in to leave.
        """

        arrival = self._host._peek(vin).trip.door_arrival
        last_move = self._host._peek(vin).gps.last_move
        if arrival is not None and reason != "unload":
            # The final fix can land a moment after the door; take the later.
            ended = arrival if last_move is None else max(arrival, last_move)
            return max(start, min(ended, now))
        if reason not in ("stationary", "segment", "silent"):
            return now
        if last_move is None:
            return now
        return max(start, min(last_move, now))

    async def resolve_place(
        self,
        vin: str,
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> dict[str, Any] | None:
        """A trip endpoint as a named place -- never coordinates.

        Prefers the resolved HA zone (free, local, private). Only a point with no
        matching zone is offered to the optional geocoder, and only the resulting
        string is kept. ``None`` means no GPS was available at all. Explicit
        coordinates override the current fix (used to place a trip's *start* at
        the parked/door-close point rather than where movement was first seen).
        """

        if latitude is None or longitude is None:
            latitude = self._host.places.coordinate(vin, "latitude")
            longitude = self._host.places.coordinate(vin, "longitude")
        if latitude is None or longitude is None:
            return None
        zone = self._host.places.zone_name(latitude, longitude)
        if zone:
            return place(zone=zone)
        address = None
        if self._host.geocoder is not None:
            address = await self._host.geocoder.resolve(latitude, longitude)
        return place(address=address) if address else place()

    def trip_soc_end(self, vin: str, started: datetime) -> float | None:
        """The SoC at the end of a drive; on a hybrid, only if read during it.

        Issue #25's X3 30e never streams its SoC (it arrives only with a REST
        catch-up), so the reading from before a drive was still the latest at its
        end, and every trip was stored as a battery that never moved: "38 → 38 %".
        Only on a plug-in hybrid, though. A battery car streams its SoC on
        change, so no reading during a short hop means it genuinely didn't drop
        a whole percent -- about half the i5's trips -- and that end is true.
        """

        if self._host.is_plug_in_hybrid(vin):
            tracking = self._host._peek(vin).charge.tracking
            if tracking is None or tracking.last_update is None or tracking.last_update <= started:
                return None
        return self._host._current_soc(vin)

    def trip_energy_kwh(
        self, vin: str, soc_start: float | None, soc_end: float | None
    ) -> float | None:
        """Energy used on a trip, from the SoC drop and the pack capacity.

        Battery-side by construction (SoC × capacity), which is what "energy the
        drive consumed" should mean. Returns ``None`` when either the SoC delta
        or the capacity is unknown rather than guessing.
        """

        if soc_start is None or soc_end is None:
            return None
        drop = soc_start - soc_end
        if drop <= 0:
            return None
        capacity = self._host.battery_capacity_kwh(vin)
        if not capacity:
            return None
        return round(drop / 100.0 * capacity, 3)

    def _read_trip_segment(self, vin: str, since: datetime) -> tuple[dict[str, Any], float | None]:
        """BMW's per-segment statistics and its own travelled distance.

        The statistics ride the trip record (served via ``get_trips``) rather
        than becoming entities; the distance is a fallback for when the odometer
        didn't tick over the trip window.

        Only what BMW stamped since the trip began (``since``) is this trip's:
        the segment fields stay stored from the previous drive until BMW sends
        new ones, and a short hop that never ticked the odometer took that
        drive's whole distance as its own.
        """

        def _num(descriptor: str) -> float | None:
            state = self._host.get_state(vin, descriptor)
            if state is None or state.value is None:
                return None
            stamped = state.at
            if stamped is None or stamped < since - timedelta(seconds=60):
                return None
            try:
                return float(state.value)
            except TypeError, ValueError:
                return None

        stats: dict[str, Any] = {}
        for key, descriptor in (
            # BMW documents ``recuperationTotal`` as an average per 100 km, not a
            # kWh total -- the key says so, because the earlier name led the
            # month-in-review to add the figures together (see summary.py).
            ("recuperation_kwh_per_100km", DESC_SEG_RECUP),
            ("accel_stars", DESC_SEG_ACCEL_STARS),
            ("brake_stars", DESC_SEG_BRAKE_STARS),
            ("eco_fraction", DESC_SEG_ECO),
            ("electric_fraction", DESC_SEG_ELECTRIC),
            ("bmw_consumption", DESC_SEG_CONSUMPTION),
        ):
            value = _num(descriptor)
            if value is not None:
                stats[key] = value
        return stats, _num(DESC_SEG_DISTANCE)
