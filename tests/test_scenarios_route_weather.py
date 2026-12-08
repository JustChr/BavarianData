"""The weather along a trip, run through the real coordinator.

Open-Meteo is played by :class:`_FakeWeather`: it notes what it is asked and
answers with one sample per point (or fails, when told to). What the scenarios
pin is the part the coordinator owns -- waypoints only while the switch is on,
one lookup after the close, one retry, the backfill for older trips, and no
coordinate ever on the stored record.
"""

from __future__ import annotations

import json

import pytest

from .conftest import load_module
from .harness import CoordinatorHarness

rw = load_module("route_weather")
trip_weather = load_module("trip_weather")

HOME = (48.1000, 16.3000)
WORK = (48.2000, 16.4000)
STEP = 0.01  # degrees per fix, ~1.3 km


class _FakeWeather:
    """Answers each lookup with a sample per point, unless ``failing``."""

    def __init__(self, *, failing: int = 0) -> None:
        self.enabled = True
        self.failing = failing
        self.calls: list[dict] = []

    async def lookup(self, points, start, *, source, now):
        self.calls.append({"points": list(points), "source": source})
        if self.failing:
            self.failing -= 1
            return None
        samples = [
            {"t": int((p.at - start).total_seconds()), "temp_c": 4.0 + i, "heading": p.heading}
            for i, p in enumerate(points)
        ]
        return rw.summarize(samples, source)


@pytest.fixture
def h():
    harness = CoordinatorHarness(home=HOME)
    harness.hass.add_zone("Home", *HOME, radius_m=150)
    harness.hass.add_zone("Work", *WORK, radius_m=150)
    yield harness
    harness.close()


def _drive(h: CoordinatorHarness, start: float, fixes: int, *, every: float = 2):
    for i in range(1, fixes + 1):
        h.fix(start + i * every, HOME[0] + i * STEP, HOME[1] + i * STEP)
    here = (HOME[0] + fixes * STEP, HOME[1] + fixes * STEP)
    h.fix(start + fixes * every + 2, *here)  # parked, still reporting
    return here


@pytest.mark.solo  # counts the account's weather lookups, every car's
def test_a_drive_is_looked_up_once_along_its_route(h):
    weather = h.coordinator.route_weather = _FakeWeather()
    _drive(h, 5, 10)  # 20 minutes, ~13 km
    h.advance_to(40)

    (call,) = weather.calls
    assert call["source"] == "route"
    points = call["points"]
    # The start, a waypoint every five minutes or so, and where it stopped.
    assert len(points) >= 4
    assert points[0].at == h.trips()[0].start
    assert (points[-1].lat, points[-1].lon) == (48.2, 16.4)
    (trip,) = h.trips()
    assert trip.weather["source"] == "route"
    assert trip.weather["temp_c"] is not None
    # The record holds the weather, never where it was looked up.
    stored = json.dumps(trip.to_dict()["weather"])
    assert "48.1" not in stored and "16.3" not in stored


def test_nothing_is_kept_or_asked_while_the_switch_is_off(h):
    weather = h.coordinator.route_weather = _FakeWeather()
    weather.enabled = False
    _drive(h, 5, 10)
    h.advance_to(40)

    assert weather.calls == []
    assert h.trips()[0].weather is None


@pytest.mark.solo  # counts the account's weather lookups, every car's
def test_a_failed_lookup_is_tried_once_more_then_left(h):
    weather = h.coordinator.route_weather = _FakeWeather(failing=5)
    _drive(h, 5, 10)
    h.advance_to(40)
    assert len(weather.calls) == 1
    h.advance_to(40 + trip_weather.RETRY_S / 60 + 1)
    assert len(weather.calls) == 2
    h.advance_to(200)
    assert len(weather.calls) == 2
    assert h.trips()[0].weather is None


@pytest.mark.solo  # counts the account's weather lookups, every car's
def test_an_unloaded_entry_asks_nothing_more(h):
    """Review T3: the retry outlived the entry and wrote through its old store."""

    weather = h.coordinator.route_weather = _FakeWeather(failing=1)
    _drive(h, 5, 10)
    h.advance_to(40)
    assert len(weather.calls) == 1

    h._run(h.coordinator.async_flush_trips())  # what unload and HA's stop do
    h.advance_to(40 + trip_weather.RETRY_S / 60 + 1)

    assert len(weather.calls) == 1
    assert h.trips()[0].weather is None


@pytest.mark.solo  # counts the account's weather lookups, every car's
def test_an_older_trip_is_filled_in_at_its_zones(h):
    _drive(h, 5, 10)  # Home -> Work, stored while the switch was off
    h.advance_to(90)
    assert h.trips()[0].weather is None

    weather = h.coordinator.route_weather = _FakeWeather()
    h.coordinator.weather.schedule_backfill()
    h.advance_to(90 + trip_weather.BACKFILL_PAUSE_S / 60 + 1)

    (call,) = weather.calls
    assert call["source"] == "ends"
    assert [(p.lat, p.lon) for p in call["points"]] == [(48.1, 16.3), (48.2, 16.4)]
    assert h.trips()[0].weather["source"] == "ends"


@pytest.mark.solo  # counts the account's weather lookups, every car's
def test_a_trip_just_closed_is_left_to_its_own_lookup(h):
    weather = h.coordinator.route_weather = _FakeWeather(failing=1)
    _drive(h, 5, 10)
    h.advance_to(40)  # closed, its own lookup failed, the retry not yet due
    assert len(weather.calls) == 1
    h.coordinator.weather.schedule_backfill(0)
    h.advance_to(41)
    # Not yet half an hour since the close: the backfill doesn't take it over.
    assert len(weather.calls) == 1


# --- the day's temperature where the car is parked --------------------------


class _FakeDay(_FakeWeather):
    """Also answers the day's lookup: low 2, high 8, unless ``failing_days``."""

    def __init__(self, *, failing_days: int = 0) -> None:
        super().__init__()
        self.failing_days = failing_days
        self.days: list[tuple] = []

    async def day(self, lat, lon, day):
        self.days.append((round(lat, 2), round(lon, 2), day.isoformat()))
        if self.failing_days:
            self.failing_days -= 1
            return None
        return {"date": day.isoformat(), "temp_c": 5.0, "temp_min_c": 2.0, "temp_max_c": 8.0}


@pytest.mark.solo  # counts the account's lookups, every car's
def test_the_day_is_asked_once_where_the_car_is_parked(h):
    weather = h.coordinator.route_weather = _FakeDay()
    here = _drive(h, 5, 3)
    h.coordinator.weather.schedule_day()
    h.advance_to(40)

    # Asked once, at the parked car's position, for today.
    assert weather.days == [(round(here[0], 2), round(here[1], 2), "2026-09-26")]
    reading = h.coordinator.outside_temperature(h.vin)
    assert reading == {
        "date": "2026-09-26",
        "temp_c": 5.0,
        "temp_min_c": 2.0,
        "temp_max_c": 8.0,
        "source": "car",
    }
    # The reading holds the weather, never where it was looked up.
    assert "lat" not in json.dumps(reading) and str(here[0]) not in json.dumps(reading)

    # The hourly checks leave the day alone ...
    h.advance_to(900)
    assert len(weather.days) == 1
    # ... and the next day is asked again.
    h.advance_to(960 + trip_weather.DAY_CHECK_S / 60 + 1)
    assert [d for _, _, d in weather.days] == ["2026-09-26", "2026-09-27"]
    assert h.coordinator.outside_temperature(h.vin)["date"] == "2026-09-27"


@pytest.mark.solo  # counts the account's lookups, every car's
def test_the_day_survives_a_restart_without_asking_again(h):
    """Real Range lost its outside temperature for three minutes after every
    restart, until the day's first check asked Open-Meteo again."""

    weather = h.coordinator.route_weather = _FakeDay()
    _drive(h, 5, 3)
    h.coordinator.weather.schedule_day()
    h.advance_to(40)
    before = h.coordinator.outside_temperature(h.vin)
    assert before is not None and len(weather.days) == 1

    h.restart()
    # At once, before the day's first check ...
    assert h.coordinator.outside_temperature(h.vin) == before
    # ... and that check adopts it rather than asking again.
    h.coordinator.route_weather = weather
    h.coordinator.weather.schedule_day()
    h.advance_to(50)
    assert len(weather.days) == 1
    assert h.coordinator.outside_temperature(h.vin) == before


@pytest.mark.solo
def test_a_failed_day_is_asked_again_at_the_next_check(h):
    weather = h.coordinator.route_weather = _FakeDay(failing_days=1)
    _drive(h, 5, 3)
    h.coordinator.weather.schedule_day()
    h.advance_to(40)
    assert len(weather.days) == 1 and h.coordinator.outside_temperature(h.vin) is None

    h.advance_to(40 + trip_weather.DAY_CHECK_S / 60 + 1)
    assert len(weather.days) == 2
    assert h.coordinator.outside_temperature(h.vin)["temp_c"] == 5.0


def test_nothing_is_asked_about_the_day_while_the_switch_is_off(h):
    weather = h.coordinator.route_weather = _FakeDay()
    weather.enabled = False
    _drive(h, 5, 3)
    h.coordinator.weather.schedule_day()
    h.advance_to(200)

    assert weather.days == []
    assert h.coordinator.outside_temperature(h.vin) is None


# -- a drive a restart cut in two ------------------------------------------------


def _drive_through_a_restart(h: CoordinatorHarness, *, track: bool) -> None:
    """Five fixes out of Home, a restart, five more, parked. One trip."""

    settings = load_module("trip_settings").TripSettings(record_track=track)
    h.coordinator.trip_settings = settings
    for i in range(1, 6):
        h.fix(5 + i * 2, HOME[0] + i * STEP, HOME[1] + i * STEP)
    h.restart(downtime_s=60)
    h.coordinator.trip_settings = settings
    weather = h.coordinator.route_weather = _FakeWeather()
    start = h.minute
    for i in range(6, 11):
        h.fix(start + (i - 5) * 2, HOME[0] + i * STEP, HOME[1] + i * STEP)
    h.fix(h.minute + 2, HOME[0] + 10 * STEP, HOME[1] + 10 * STEP)
    h.advance_to(h.minute + 20)
    return weather


@pytest.mark.solo  # counts the account's weather lookups, every car's
def test_a_resumed_drive_without_a_route_starts_its_weather_at_home(h):
    # The waypoints before the restart were in memory only; the zone it left
    # from stands in for them -- no coordinate was kept to do it.
    weather = _drive_through_a_restart(h, track=False)

    (trip,) = h.trips()
    (call,) = weather.calls
    first = call["points"][0]
    assert (first.lat, first.lon) == (48.1, 16.3)
    assert first.at == trip.start
    assert trip.weather["source"] == "route"


@pytest.mark.solo  # counts the account's weather lookups, every car's
def test_a_resumed_drive_with_a_route_keeps_its_weather_points_from_before(h):
    weather = _drive_through_a_restart(h, track=True)

    (trip,) = h.trips()
    (call,) = weather.calls
    before = [p for p in call["points"] if p.at < h.at(20)]
    # The start and the waypoints the route held from before the restart.
    assert len(before) >= 2
    assert call["points"][0].at == trip.start
