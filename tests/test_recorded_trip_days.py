"""Whole days of driving, recorded line by line (``day_record.py``).

Each day strings together the ways a drive can begin, pause and end, on a car
of one kind. What is snapshot is what came out of it: the events with their
data, the timers, the debug log a bug report is read from, and the stored trips
field by field. The asserts name the point of each day; the snapshot holds the
rest, and a change to it is approved by reading its diff.
"""

from __future__ import annotations

import types

import pytest

from .conftest import load_module
from .day_record import DayRecord
from .harness import CoordinatorHarness
from .test_scenarios_route_weather import _FakeWeather
from .test_scenarios_trips import FUEL, HOME, STEP, _Geocoder

pytestmark = pytest.mark.solo  # the log and the timers are the account's

trip_settings = load_module("trip_settings")
WORK = (HOME[0] + 10 * STEP, HOME[1] + 10 * STEP)
SEGMENT = "vehicle.trip.segment."


@pytest.fixture
def h():
    harness = CoordinatorHarness(home=HOME, trip_debug=True)
    harness.hass.add_zone("Home", *HOME, radius_m=150)
    harness.hass.add_zone("Work", *WORK, radius_m=150)
    harness.hass.entity_states["zone.work"] = types.SimpleNamespace(
        entity_id="zone.work", state="0", attributes={}, name="Work"
    )
    harness.coordinator.trip_settings = trip_settings.TripSettings(
        work_zone_entity="zone.work", record_track=True, commute_gap_s=1800
    )
    yield harness
    harness.close()


def _leg(h: CoordinatorHarness, start: float, origin, steps: int, *, km: float, soc: float, way=1):
    """``steps`` fixes two minutes apart, odometer and SoC moving with them."""

    here = origin
    for i in range(1, steps + 1):
        here = (origin[0] + way * i * STEP, origin[1] + way * i * STEP)
        h.send(start + 2 * i - 0.1, odometer=km + i, soc=soc - i)
        h.fix(start + 2 * i, *here)
    return here


def test_a_commute_with_a_stop_on_the_way(h, snapshot):
    """Home, bakery, work: the door at every end, a route, weather and BMW's figures."""

    h.coordinator.geocoder = _Geocoder()
    h.coordinator.route_weather = _FakeWeather()
    day = DayRecord(h)
    h.send(1, odometer=100, soc=80, door=True)
    h.fix(1.5, *HOME)
    h.send(3, door=False)
    bakery = _leg(h, 3, HOME, 5, km=100, soc=80)
    h.send(
        14,
        extra={
            f"{SEGMENT}accumulated.drivetrain.electricEngine.recuperationTotal": 3.5,
            f"{SEGMENT}accumulated.acceleration.starsAverage": 4,
        },
    )
    h.send(15, door=True)  # two minutes after the last fix: settle, then close
    h.fix(15.2, *bakery)
    h.send(15.5, door=False)
    h.send(16, odometer=106, soc=74)  # the last km, late
    h.fix(16.5, *bakery)
    h.send(20, door=True)
    h.send(20.2, door=False)
    work = _leg(h, 21, bakery, 5, km=106, soc=74)
    h.fix(33, *work)
    h.advance_to(45)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert (first.classification, second.classification) == ("commute", "commute")
    assert (first.odometer_end_km, second.odometer_start_km) == (106, 106)
    assert day.text() == snapshot


def test_a_day_of_silences(h, snapshot):
    """A tunnel, a garage that swallows the fix, a stop only a fix confirms, and no word at all."""

    day = DayRecord(h)
    h.send(1, odometer=100, soc=80)
    h.fix(2, *HOME)
    here = _leg(h, 3, HOME, 3, km=100, soc=80)
    # Ten silent minutes, far on afterwards: one drive.
    here = _leg(h, 19, (here[0] + 6 * STEP, here[1] + 6 * STEP), 2, km=108, soc=72)
    # Silent after parking, then a fix that barely moved: it stood there.
    h.fix(43, here[0] + 0.003, here[1])
    here = _leg(h, 43, here, 3, km=110, soc=70)
    # Held, then seen standing.
    h.fix(65, *here)
    h.advance_to(80)
    # Set off once more and never heard of again.
    here = _leg(h, 80, here, 3, km=113, soc=67)
    h.advance_to(150)

    assert len(h.trips()) == 3
    assert day.text() == snapshot


def test_a_drive_cut_by_a_restart(h, snapshot):
    """Restarted on the road (carried on), then parked (left alone)."""

    h.coordinator.route_weather = _FakeWeather()
    day = DayRecord(h)
    h.send(1, odometer=100, soc=80)
    h.fix(2, *HOME)
    here = _leg(h, 3, HOME, 4, km=100, soc=80)
    settings = h.coordinator.trip_settings
    h.restart(downtime_s=60)
    h.coordinator.trip_settings = settings
    m = h.minute
    here = _leg(h, m, here, 3, km=105, soc=75)
    h.fix(m + 8, *here)
    h.advance_to(m + 20)
    h.restart(downtime_s=60)
    h.coordinator.trip_settings = settings
    m = h.minute
    here = _leg(h, m, here, 3, km=108, soc=72, way=-1)
    h.fix(m + 8, *here)
    h.advance_to(m + 20)

    whole, back = sorted(h.trips(), key=lambda t: t.start)
    assert (whole.odometer_start_km, whole.odometer_end_km, whole.cut_by_restart) == (
        100,
        108,
        False,
    )
    assert back.odometer_start_km == 108
    assert day.text() == snapshot


def test_a_hybrid_that_says_it_moves(h, snapshot):
    """Motion, ignition and BMW's segment batch, a tank and a battery on one drive."""

    day = DayRecord(h)
    tank = "vehicle.drivetrain.fuelSystem.remainingFuel"
    h.send(1, odometer=100, soc=60, moving=False, extra={**FUEL, tank: 40})
    h.fix(1.5, *HOME)
    h.send(3, ignition=True)
    h.send(3.5, moving=True)
    here = _leg(h, 3.5, HOME, 5, km=100, soc=60)
    h.send(14, moving=False, extra={tank: 38})
    h.send(14.5, moving=True)  # a traffic light
    here = _leg(h, 14.5, here, 2, km=105, soc=55)
    h.send(19, moving=False, ignition=False, extra={tank: 37})
    h.send(
        25,
        extra={
            f"{SEGMENT}end.travelledDistance": 9.4,
            f"{SEGMENT}end.time": h.at(19).isoformat(),
        },
    )
    h.advance_to(27)
    h.send(27.5, odometer=108, soc=52, extra={tank: 36})
    h.fix(28, *here)
    h.advance_to(45)

    (trip,) = h.trips()
    assert (trip.soc_start, trip.fuel_used_l) == (60, 4)
    assert day.text() == snapshot


def test_a_day_of_odd_fixes(h, snapshot):
    """A wild fix, a hop too short to keep, a stored copy over REST, a half fix, a door at a barrier."""

    day = DayRecord(h)
    h.send(1, odometer=100, soc=80, door=False)
    h.fix(2, *HOME)
    h.fix(3, HOME[0] + 0.5, HOME[1] + 0.9)
    h.fix(3.3, *HOME)
    h.fix(5, HOME[0] + 0.002, HOME[1])
    h.fix(5.5, *HOME)
    h.fix(6, *HOME)
    h.advance_to(20)
    # Driven unseen: BMW's stored copy has it parked elsewhere.
    away = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.send(80, stamped=60, rest=True, lat=away[0], lon=away[1], odometer=107, soc=72)
    here = _leg(h, 90, away, 2, km=107, soc=72)
    h.send(94 + 3 / 60, door=True)  # a barrier: too soon to be an arrival
    h.fix(94 + 8 / 60, *here)
    h.send(94.3, door=False)
    here = _leg(h, 95, here, 2, km=109, soc=70)
    h.send(100, lat=here[0] + STEP)  # its longitude never comes
    h.send(100.5, lat=here[0] + STEP)
    h.fix(102, *here)
    h.advance_to(120)

    trips = h.trips()
    assert len(trips) == 1
    assert trips[0].odometer_start_km == 107
    assert day.text() == snapshot
