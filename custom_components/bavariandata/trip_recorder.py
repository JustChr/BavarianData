"""A closed trip, stored: late readings, the arrival, the commute chain.

Mixed into :class:`vehicle_trips.VehicleTrips` (review G: the engine was
1,600 lines). Detection decides when a drive ends; this files it.
"""

from __future__ import annotations


import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any
from collections.abc import Collection

from homeassistant.helpers.dispatcher import async_dispatcher_send

from .car_signals import (
    LATE_READING_MAX_S,
)
from .const import EVENT_TRIP_ENDED, EVENT_ZONE_ARRIVED
from .debug import mask_vin
from .event_payloads import TripEndedEvent, ZoneArrivedEvent
from .history.classify import COMMUTE_CHAIN_MAX_LEGS, classify_trip, commute_chain
from .vehicle_report import fuel_stats
from .history.trip_builder import (
    is_noise_trip,
)
from .history.trips import CLASS_COMMUTE, SOURCE_AUTO, Trip

if TYPE_CHECKING:
    from .history.store import HistoryStore


if TYPE_CHECKING:
    from .vehicle_trips import TripHost

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")


class TripRecorder:
    """Part of the trip engine (see the module docstring)."""

    if TYPE_CHECKING:
        _host: TripHost

        def _fuel_now(self, vin: str) -> float | None: ...
        def trip_energy_kwh(
            self, vin: str, soc_start: float | None, soc_end: float | None
        ) -> float | None: ...

    def note_late_reading(self, vin: str, now: datetime) -> None:
        """Remember when a reading past the last trip's close came in.

        Only an odometer that went on or a SoC that went down counts, and only
        while no trip is open, the car hasn't moved since and the close is recent.
        Whose it is gets decided by what comes next (``_settle_late_reading``).
        """

        closed = self._host._peek(vin).trip.closed
        if (
            closed is None
            or self._host._peek(vin).trip.builder is not None
            or self._host._peek(vin).trip.late_reading_at is not None
        ):
            return
        if (now - closed.closed_at).total_seconds() > LATE_READING_MAX_S:
            self._host._peek(vin).trip.take("closed")
            return
        odometer, soc = self._host.odometer_km(vin), self._host._current_soc(vin)
        went_on = (
            odometer is not None and closed.odometer is not None and odometer > closed.odometer
        )
        went_down = soc is not None and closed.soc is not None and soc < closed.soc
        if went_on or went_down:
            self._host._car(vin).trip.late_reading_at = now

    def settle_late_reading(self, vin: str, *, moved: bool) -> None:
        """Hand a late reading to the trip just closed, unless the car moved on.

        The i5 has sent the last km of a drive 52 s after the door ended it, so
        the stored trip lacked it and the next one started past it: a kilometre
        no trip owned. A snapshot car leaving again sends its odometer ahead of
        the fix that shows it moving, so a moving fix gives the reading to the
        new drive instead (its start is the parked reading from before it).
        """

        at = self._host._peek(vin).trip.take("late_reading_at")
        closed = (
            self._host._peek(vin).trip.take("closed")
            if moved
            else self._host._peek(vin).trip.closed
        )
        if moved or at is None or closed is None or self._host.history is None:
            return
        odometer, soc = self._host.odometer_km(vin), self._host._current_soc(vin)
        trip = closed.trip
        before = (trip.distance_km, trip.soc_end, trip.fuel_used_l)
        if (
            odometer is not None
            and closed.mileage_start is not None
            and closed.odometer is not None
            and odometer > closed.odometer
        ):
            trip.distance_km = round(odometer - closed.mileage_start, 1)
            trip.odometer_end_km = odometer
            closed.odometer = odometer
        if soc is not None and trip.soc_end is not None and soc < trip.soc_end:
            trip.soc_end = soc
            trip.energy_kwh = self.trip_energy_kwh(vin, trip.soc_start, soc)
            closed.soc = soc
        fuel = self._fuel_now(vin)
        fuel_end = (trip.stats or {}).get("fuel_end_l")
        if fuel is not None and fuel_end is not None and fuel < fuel_end:
            trip.stats = {**trip.stats, **fuel_stats(trip.stats.get("fuel_start_l"), fuel)}
        if (trip.distance_km, trip.soc_end, trip.fuel_used_l) == before:
            return
        self._host._car(vin).trip.parked_reading = (odometer, soc)
        self._host._car(vin).trip.parked_fuel = fuel
        self._host.trip_log.cap(
            "[trip] %s LATE reading -> %s: dist %s -> %s, soc_end %s -> %s",
            vin,
            trip.id,
            before[0],
            trip.distance_km,
            before[1],
            trip.soc_end,
        )
        try:
            self._host.history.add_trip(trip)
        except Exception:  # noqa: BLE001 - bookkeeping must not break the stream
            _LOGGER.exception("Could not amend trip for %s", mask_vin(vin))
            return
        async_dispatcher_send(self._host.hass, self._host.signal_trips, vin)

    def release_closed(self, vin: str, trip_ids: Collection[str]) -> None:
        """Stop amending the trip just closed: the user deleted or merged it.

        A late reading would otherwise store it again.
        """

        closed = self._host._peek(vin).trip.closed
        if closed is not None and closed.trip.id in trip_ids:
            self._host._car(vin).trip.closed = None

    def store_trip(
        self,
        vin: str,
        trip: Trip,
        *,
        start_zone: tuple[str, str] | None,
        left_fired: bool,
        announce: bool,
        end: tuple[float, float] | None = None,
    ) -> None:
        """Drop a noise trip, else classify it, announce the arrival and store it.

        Shared by the live detector's close and the report trips, so a trip is
        dropped, classified and chained by the same rules whichever built it.
        ``end`` is where the drive ended; without it, where the car is now.
        """

        if self._host.history is None:
            return
        if is_noise_trip(trip):
            # A parking manoeuvre or a spurious blip, not a drive worth logging.
            self._host.trip_log.cap(
                "[trip] %s DROPPED as noise (dist=%s, duration=%ss)",
                vin,
                trip.distance_km,
                trip.duration_s,
            )
            return

        home_zone = self._host.places.home_zone_name()
        work_zone = self._host.places.work_zone_name(vin)
        classification = classify_trip(
            trip.start_place,
            trip.end_place,
            home=home_zone,
            work=work_zone,
            default_class=self._host.trip_settings_for(vin).default_class,
        )
        # Not a commute on its own: it may still be the last leg of one that a
        # stop on the way split in two (groceries between home and work).
        chain: list[Any] | None = None
        if classification != CLASS_COMMUTE:
            chain = self._commute_chain(vin, trip, home=home_zone, work=work_zone)
            if chain is not None:
                classification = CLASS_COMMUTE
        if classification is not None:
            trip.classification = classification
            trip.classification_source = SOURCE_AUTO
        if announce:
            self._announce_arrival(vin, trip, start_zone, left_fired, end)
        self._host.trip_log.cap(
            "[trip] %s RECORDED id=%s class=%s chain=%s track=%d pts (home=%s work=%s)",
            vin,
            trip.id,
            classification,
            "no" if chain is None else f"{len(chain) + 1} legs",
            len(trip.track),
            home_zone,
            work_zone,
        )

        try:
            self._host.history.add_trip(trip)
            if chain:
                self._promote_chain_legs(self._host.history, vin, chain)
        except Exception:  # noqa: BLE001 - bookkeeping must not break the stream
            _LOGGER.exception("Could not record trip for %s", mask_vin(vin))
            return
        async_dispatcher_send(self._host.hass, self._host.signal_trips, vin)

    def _announce_arrival(
        self,
        vin: str,
        trip: Trip,
        start_zone: tuple[str, str] | None,
        left_fired: bool,
        end: tuple[float, float] | None,
    ) -> None:
        """Fire "left" (if the fixes were too sparse to catch it), "arrived" and "ended"."""

        try:
            places = self._host.places
            end_zone = places.current_ha_zone(vin) if end is None else places.ha_zone(*end)
            if start_zone is not None and not left_fired:
                if end_zone is None or end_zone[1] != start_zone[1]:
                    self._host.events.fire_zone_left(vin, start_zone)
            payload: ZoneArrivedEvent = {
                "vin": vin,
                "entry_id": self._host.entry_id,
                "zone": None if end_zone is None else end_zone[0],
                "zone_entity_id": None if end_zone is None else end_zone[1],
                "trip_id": trip.id,
                "trip_start": trip.start.isoformat(),
                "distance_km": trip.distance_km,
                "duration_s": trip.duration_s,
                "energy_kwh": trip.energy_kwh,
                "soc": trip.soc_end,
                "from": (trip.start_place or {}).get("label"),
            }
            if end_zone is not None:
                self._host._fire(EVENT_ZONE_ARRIVED, payload)
            self._host._fire(
                EVENT_TRIP_ENDED,
                TripEndedEvent(
                    **payload,
                    trip_end=None if trip.end is None else trip.end.isoformat(),
                    to=(trip.end_place or {}).get("label"),
                    soc_start=trip.soc_start,
                    classification=trip.classification,
                    odometer_start_km=trip.odometer_start_km,
                    odometer_end_km=trip.odometer_end_km,
                ),
            )
        except Exception:  # noqa: BLE001 - a trigger must never break the stream
            _LOGGER.exception("Arrival trigger failed for %s", mask_vin(vin))

    def _commute_chain(
        self,
        vin: str,
        trip: Any,
        *,
        home: str | None,
        work: str | None,
    ) -> list[Any] | None:
        """Earlier legs that make this trip the end of a commute, or ``None``.

        Thin wrapper over :func:`history.classify.commute_chain`: it only reads
        back as many recent trips as a chain may span, and never lets a lookup
        failure block the record being written.
        """

        gap_s = self._host.trip_settings_for(vin).commute_gap_s
        if self._host.history is None or gap_s <= 0:
            return None
        try:
            previous = self._host.history.trips(vin, limit=COMMUTE_CHAIN_MAX_LEGS + 1)
        except Exception:  # noqa: BLE001 - classification is best-effort
            _LOGGER.exception("Could not read trip history for %s", mask_vin(vin))
            return None
        return commute_chain(
            trip,
            previous,
            home=home,
            work=work,
            gap_s=gap_s,
        )

    def _promote_chain_legs(self, history: HistoryStore, vin: str, legs: list[Any]) -> None:
        """Re-label the earlier legs of a completed commute chain.

        Those legs were stored when the chain's destination wasn't known yet, so
        each got the default type. Only automatic classifications are rewritten --
        a leg the user classified by hand keeps their answer (``commute_chain``
        filters those out). Writing them back through ``add_trip`` replaces each
        record by id, so this stays idempotent.
        """

        for leg in legs:
            leg.classification = CLASS_COMMUTE
            leg.classification_source = SOURCE_AUTO
            history.add_trip(leg)
            self._host.trip_log.cap("[trip] %s chain leg %s -> commute", vin, leg.id)
