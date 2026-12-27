"""When a trip's weather is looked up, and where it is written.

The trip engine hands this one the drive's fixes (:meth:`TripWeather.note_fix`)
and, once the trip is stored, its end (:meth:`TripWeather.trip_stored`). The
waypoints live on the car's trip state only while the drive is open; after the
close they go to Open-Meteo once (``route_weather.RouteWeather``), and the
answer is written onto the stored trip. A failed lookup is tried once more
:data:`RETRY_S` later; after that the waypoints are dropped, since they are the
one thing never kept.

Trips without a lookup of their own -- stored before the switch was turned on,
built from a vehicle report, or whose lookup failed twice -- are filled in by
:meth:`TripWeather.async_backfill`, a few at a time: along their stored route
where they have one, else at their two ends where those are zones, else at the
home location. Each record says which (``source``).

Once a day, :meth:`TripWeather.async_check_day` asks for each car's day where
it is parked (or at home, for a car that never sent a position), so the card
can mark today's band on its chart by temperature. The reading is kept on the
car in memory only, and asked again on the next local day.

Reaches the coordinator only through :class:`WeatherHost`, and imports the same
few HA helpers the other engines do, so it runs under ``tests/fake_ha.py``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, UTC
from typing import TYPE_CHECKING, Any, Protocol
from collections.abc import Callable, Coroutine, Sequence

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .car_state import Vehicle
from .debug import mask_vin
from .route_weather import (
    RouteWeather,
    WaypointSampler,
    WeatherPoint,
    points_from_ends,
    points_from_track,
)

if TYPE_CHECKING:
    from .places import Places
    from homeassistant.core import HomeAssistant

    from .history.store import HistoryStore
    from .history.trips import Trip

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")

# A failed lookup is tried once more after this long.
RETRY_S = 900
# A trip is left to its own lookup this long before the backfill takes it.
BACKFILL_AFTER = timedelta(minutes=30)
# Open-Meteo's archive of past forecasts reaches back to 2022; older trips stay empty.
BACKFILL_OLDEST = datetime(2022, 1, 1, tzinfo=UTC)
# Trips one backfill pass asks for, and the pause before the next pass.
BACKFILL_BATCH = 10
BACKFILL_PAUSE_S = 120
# A trip the backfill asked about in vain waits this long before it is asked
# again, so the trips behind it get their turn (review T4).
BACKFILL_FAILED_WAIT = timedelta(days=1)
# The day's temperature: first asked this soon after a start, then checked
# this often; each car is asked once per local day.
DAY_FIRST_S = 180
DAY_CHECK_S = 3600


class WeatherHost(Protocol):
    """What the weather lookup reads and does, from the coordinator."""

    hass: HomeAssistant
    history: HistoryStore | None
    route_weather: RouteWeather | None

    @property
    def signal_trips(self) -> str: ...

    @property
    def signal_history(self) -> str: ...

    def _car(self, vin: str) -> Vehicle: ...
    def _peek(self, vin: str) -> Vehicle: ...
    def _vins_where(self, test: Callable[[Vehicle], Any]) -> list[str]: ...

    places: Places


class TripWeather:
    """Collects a drive's waypoints and writes the weather onto its trip."""

    def __init__(self, host: WeatherHost) -> None:
        self._host = host
        self._backfill_timer: Any | None = None
        self._day_timer: Any | None = None
        # Each trip's one retry: cancelled with the entry, or it wrote through
        # a history store already unloaded (T3). A lookup already under way
        # may finish, but writes nothing once ``_closed`` is set.
        self._retries: set[Any] = set()
        self._closed = False
        # Trips the backfill asked about in vain, by id, and when.
        self._failed: dict[str, datetime] = {}

    @property
    def enabled(self) -> bool:
        client = self._host.route_weather
        return client is not None and client.enabled

    # --- during the drive -----------------------------------------------------

    def trip_opened(self, vin: str) -> None:
        self._host._car(vin).trip.waypoints = WaypointSampler() if self.enabled else None

    def note_fix(self, vin: str, latitude: float, longitude: float, at: datetime) -> None:
        sampler = self._host._peek(vin).trip.waypoints
        if sampler is not None:
            sampler.add(latitude, longitude, at)

    def trip_resumed(self, vin: str, trip: Trip) -> None:
        """Start a drive carried on after a restart from what survived of it.

        The waypoints before the restart lived in memory and are gone. Its
        stored route gives them back, where one was recorded; otherwise the
        zone it set off from stands in for its start. Nothing else of where it
        went was kept, by design, so nothing else is guessed.
        """

        self.trip_opened(vin)
        sampler = self._host._peek(vin).trip.waypoints
        if sampler is None:
            return
        points = points_from_track(trip.track, trip.start, trip.end) if trip.track else []
        if points:
            for point in points:
                sampler.add(point.lat, point.lon, point.at)
            return
        place = trip.start_place
        if isinstance(place, dict) and place.get("zone"):
            location = self._host.places.zone_location(place["zone"])
            if location is not None:
                sampler.add(location[0], location[1], trip.start)

    def take_waypoints(self, vin: str) -> WaypointSampler | None:
        sampler: WaypointSampler | None = self._host._peek(vin).trip.take("waypoints")
        return sampler

    # --- after the close ------------------------------------------------------

    def trip_stored(
        self,
        vin: str,
        trip: Trip,
        sampler: WaypointSampler | None,
        end: tuple[float, float] | None,
    ) -> None:
        """Look the weather up for a trip just stored, from its own waypoints.

        A new trip is also when the backfill takes up older trips again: one
        that stopped on a failing lookup waits for it, not for a restart.
        """

        if not self.enabled or self._host.history is None:
            return
        self.schedule_backfill()
        if sampler is None:
            return
        if self._host.history.find_trip(vin, trip.id) is None:
            return  # dropped as noise
        lat, lon = end if end is not None else (None, None)
        points = sampler.finish(lat, lon, trip.end or trip.start)
        if points:
            self._start(self._look_up(vin, trip.id, trip.start, points, "route", retry=True))

    def _start(self, lookup: Coroutine[Any, Any, bool]) -> None:
        if self._closed:
            lookup.close()
            return
        self._host.hass.async_create_task(lookup)

    def close(self) -> None:
        """The entry is going: stop every timer and retry; nothing writes after this."""

        self._closed = True
        self.cancel_backfill()
        self.cancel_day()
        for cancel in list(self._retries):
            cancel()
        self._retries.clear()

    async def _look_up(
        self,
        vin: str,
        trip_id: str,
        start: datetime,
        points: Sequence[WeatherPoint],
        source: str,
        *,
        retry: bool,
    ) -> bool:
        client = self._host.route_weather
        if client is None or not client.enabled:
            return False
        weather = await client.lookup(points, start, source=source, now=datetime.now(UTC))
        if weather is None:
            if retry:
                held = list(points)

                # @callback keeps the timer on the loop; without it HA runs it in
                # the executor, where async_create_task refuses.
                @callback
                def _again(_now: datetime) -> None:
                    self._retries.discard(cancel)
                    self._start(self._look_up(vin, trip_id, start, held, source, retry=False))

                if not self._closed:
                    cancel = async_call_later(self._host.hass, RETRY_S, _again)
                    self._retries.add(cancel)
            return False
        return self._write(vin, trip_id, weather)

    def _write(self, vin: str, trip_id: str, weather: dict[str, Any]) -> bool:
        history = self._host.history
        if history is None or self._closed:
            return False
        trip = history.find_trip(vin, trip_id)
        if trip is None:
            return False
        if trip.parts and weather.get("source") == "route":
            # Asked for the first part, merged since: not the whole drive's.
            return False
        trip.weather = weather
        try:
            history.add_trip(trip)
        except Exception:  # noqa: BLE001 - bookkeeping must not break the stream
            _LOGGER.exception("Could not store the weather of a trip for %s", mask_vin(vin))
            return False
        async_dispatcher_send(self._host.hass, self._host.signal_trips, vin)
        return True

    # --- trips without a lookup of their own ----------------------------------

    def schedule_backfill(self, delay_s: float = BACKFILL_PAUSE_S) -> None:
        """Fill in older trips soon, unless a pass is already due."""

        if not self.enabled or self._backfill_timer is not None:
            return

        @callback
        def _run(_now: datetime) -> None:
            self._backfill_timer = None
            self._host.hass.async_create_task(self.async_backfill())

        self._backfill_timer = async_call_later(self._host.hass, delay_s, _run)

    def cancel_backfill(self) -> None:
        if self._backfill_timer is not None:
            self._backfill_timer()
            self._backfill_timer = None

    def _waiting(self, now: datetime) -> list[Trip]:
        history = self._host.history
        if history is None:
            return []
        return [
            trip
            for trip in history.trips()
            if trip.weather is None
            and trip.start >= BACKFILL_OLDEST
            and (trip.end or trip.start) <= now - BACKFILL_AFTER
            and now - self._failed.get(trip.id, BACKFILL_OLDEST) >= BACKFILL_FAILED_WAIT
        ]

    def _points_for(self, trip: Trip) -> tuple[list[WeatherPoint], str]:
        if trip.track:
            points = points_from_track(trip.track, trip.start, trip.end)
            if points:
                return points, "track"
        ends = [
            self._host.places.zone_location(place["zone"])
            if isinstance(place, dict) and place.get("zone")
            else None
            for place in (trip.start_place, trip.end_place)
        ]
        if ends[0] is not None or ends[1] is not None:
            return points_from_ends(ends[0], ends[1], trip.start, trip.end), "ends"
        home = self._host.places.home_location()
        if home is not None:
            return points_from_ends(home, None, trip.start, None), "home"
        return [], "home"

    async def async_backfill(self) -> int:
        """Look up one batch of waiting trips; schedule the next if more wait."""

        if not self.enabled:
            return 0
        now = datetime.now(UTC)
        waiting = self._waiting(now)
        done = asked = 0
        for trip in waiting:
            if asked >= BACKFILL_BATCH:
                break
            points, source = self._points_for(trip)
            if not points:
                continue  # nowhere to ask about; left as it is
            asked += 1
            if await self._look_up(trip.vin, trip.id, trip.start, points, source, retry=False):
                done += 1
                self._failed.pop(trip.id, None)
            else:
                self._failed[trip.id] = now
        # Another pass while this one got answers; a failing service is left be
        # until the next start or the next trip (``trip_stored``).
        if done and asked >= BACKFILL_BATCH:
            self.schedule_backfill()
        return done

    # --- the day's temperature where each car is parked -----------------------

    def schedule_day(self, delay_s: float = DAY_FIRST_S) -> None:
        """Check each car's day soon, unless a check is already due."""

        if not self.enabled or self._day_timer is not None:
            return

        @callback
        def _run(_now: datetime) -> None:
            self._day_timer = None
            self._host.hass.async_create_task(self.async_check_day())

        self._day_timer = async_call_later(self._host.hass, delay_s, _run)

    def cancel_day(self) -> None:
        if self._day_timer is not None:
            self._day_timer()
            self._day_timer = None

    async def async_check_day(self) -> int:
        """Ask for today at each car not yet asked about today; check again later."""

        client = self._host.route_weather
        if client is None or not client.enabled:
            return 0
        today = dt_util.as_local(datetime.now(UTC)).date()
        done = 0
        for vin in self._host._vins_where(lambda car: True):
            car = self._host._peek(vin)
            if car.outside is not None and car.outside.get("date") == today.isoformat():
                continue
            history = self._host.history
            stored = history.outside(vin) if history is not None else None
            if stored is not None and stored.get("date") == today.isoformat():
                # Asked before a restart: today's answer is already known.
                self._host._car(vin).outside = stored
                async_dispatcher_send(self._host.hass, self._host.signal_history, vin)
                continue
            where, source = car.gps.last_position, "car"
            if where is None:
                where, source = self._host.places.home_location(), "home"
            if where is None:
                continue
            reading = await client.day(where[0], where[1], today)
            if reading is None:
                continue  # asked again at the next check
            self._host._car(vin).outside = {**reading, "source": source}
            if history is not None:
                history.async_set_outside(vin, {**reading, "source": source})
            async_dispatcher_send(self._host.hass, self._host.signal_history, vin)
            done += 1
        self.schedule_day(DAY_CHECK_S)
        return done
