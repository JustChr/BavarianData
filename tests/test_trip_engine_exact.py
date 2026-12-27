"""The trip engine's decisions, each called on its own with every limit tried.

The scenarios drive whole days through the engine; a limit off by one second or
a fallback nobody needed on those days stays unseen there, as mutation testing
showed. Here the same methods of a harness coordinator's engine are asked
directly.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import types

import pytest

from .conftest import load_module
from .harness import DESCRIPTORS, CoordinatorHarness

SocTracking = load_module("soc_tracking").SocTracking
builder_mod = load_module("history.trip_builder")
car_state = load_module("car_state")
signals = load_module("car_signals")
trip_settings = load_module("trip_settings")
trips = load_module("history.trips")

HOME = (48.1, 11.5)
WORK = (48.2, 11.6)
AWAY = (48.3, 11.7)


@pytest.fixture
def h():
    with CoordinatorHarness() as harness:
        harness.hass.add_zone("Home", *HOME, radius_m=150)
        harness.hass.add_zone("Work", *WORK, radius_m=150)
        harness.hass.entity_states["zone.work"] = types.SimpleNamespace(
            entity_id="zone.work", state="0", attributes={}, name="Work"
        )
        harness.coordinator.trip_settings = trip_settings.TripSettings(
            work_zone_entity="zone.work", commute_gap_s=600, default_class="business"
        )
        harness.advance_to(60)
        yield harness


def _car(h):
    return h.coordinator._car(h.vin)


def _set(h, **more):
    h.coordinator.trip_settings = replace(h.coordinator.trip_settings, **more)


def _hold(h, descriptor, value, stamped=None, unit=None):
    """Put a value into the coordinator as BMW sent it, without a step."""

    stamp = None if stamped is None else h.at(stamped).isoformat()
    h.coordinator.data.setdefault(h.vin, {})[descriptor] = car_state.DescriptorState(
        value, unit, stamp
    )


def _hold_short(h, stamped=None, **values):
    if "soc" in values:
        _car(h).charge.tracking = SocTracking(last_soc_percent=values.pop("soc"))
    for short, value in values.items():
        path, unit = DESCRIPTORS[short]
        _hold(h, path, value, stamped, unit)


# --- where and when a trip began ----------------------------------------------


def test_a_trip_starts_where_the_driver_got_in(h):
    engine, now = h.coordinator.trips, h.clock.now
    _car(h).gps.last_position = AWAY
    for age_s, seen in ((300, True), (301, False)):
        marked = now - timedelta(seconds=age_s)
        _car(h).trip.pending_start = (marked, HOME)
        expected = (HOME, marked) if seen else (AWAY, now)
        assert engine._trip_start_seed(h.vin, now) == expected
        assert _car(h).trip.pending_start is None


@pytest.mark.parametrize(("parked", "start"), [(None, 58), (57, 58), (59, 59), (61, 60)])
def test_sitting_in_the_car_is_not_driving(h, parked, start):
    _car(h).trip.pending_start = (h.at(58), None)
    until = None if parked is None else h.at(parked)
    _car(h).gps.last_position = AWAY
    found = h.coordinator.trips._trip_start_seed(h.vin, h.clock.now, until)
    assert found == (AWAY, h.at(start))


def test_without_a_parked_position_the_current_one_counts(h):
    engine, now = h.coordinator.trips, h.clock.now
    assert engine._trip_start_seed(h.vin, now) == (None, now)
    _hold_short(h, lat=48.3)
    assert engine._trip_start_seed(h.vin, now) == (None, now)
    _hold_short(h, lon=11.7)
    assert engine._trip_start_seed(h.vin, now) == (AWAY, now)


@pytest.mark.parametrize(
    ("live", "parked", "start"),
    [
        ((103, 70), (100, 72), (100, 72)),
        ((103, 70), (104, 65), (103, 70)),  # not ahead, and charged since
        ((103, 70), (None, None), (103, 70)),
        ((None, None), (100, 72), (100, 72)),
        ((103, 70), None, (103, 70)),
    ],
)
def test_a_trip_starts_from_the_parked_readings(h, live, parked, start):
    if live[0] is not None:
        _hold_short(h, odometer=live[0], soc=live[1])
    _car(h).trip.parked_reading = parked
    assert h.coordinator.trips._trip_start_readings(h.vin) == start
    assert _car(h).trip.parked_reading is None


@pytest.mark.parametrize(
    ("now", "parked", "start"),
    [(40.0, 42.0, 42.0), (40.0, 30.0, 40.0), (40.0, None, 40.0), (None, 42.0, 42.0),
     (None, None, None)],
)  # fmt: skip
def test_a_trip_starts_from_the_parked_tank(h, now, parked, start):
    h.coordinator.is_combustion_only = lambda vin: True
    h.coordinator._fuel_litres = lambda vin: now
    _car(h).trip.parked_fuel = parked
    assert h.coordinator.trips._trip_start_fuel(h.vin) == start
    assert _car(h).trip.parked_fuel is None


# --- when a trip ended --------------------------------------------------------


@pytest.mark.parametrize(
    ("reason", "door", "moved", "ended"),
    [
        ("stationary", None, 50, 50),
        ("segment", None, 50, 50),
        ("silent", None, 50, 50),
        ("door", None, 50, 60),
        ("unload", None, 50, 60),
        ("segment", None, None, 60),
        ("segment", None, 20, 30),  # never before it began
        ("segment", None, 70, 60),  # never after now
        ("door", 45, None, 45),
        ("door", 45, 46, 46),
        ("silent", 45, 44, 45),
        ("unload", 45, 44, 60),
        ("door", 20, None, 30),
        ("door", 70, None, 60),
    ],
)
def test_a_trip_ends_when_the_car_arrived(h, reason, door, moved, ended):
    _car(h).trip.door_arrival = None if door is None else h.at(door)
    _car(h).gps.last_move = None if moved is None else h.at(moved)
    found = h.coordinator.trips._trip_end_time(h.vin, h.clock.now, h.at(30), reason)
    assert found == h.at(ended)


def test_a_hybrids_level_counts_only_when_read_on_the_way(h):
    engine = h.coordinator.trips
    _hold_short(h, soc=38)
    assert engine.trip_soc_end(h.vin, h.at(30)) == 38
    h.coordinator.is_plug_in_hybrid = lambda vin: True
    _car(h).charge.tracking = None
    assert engine.trip_soc_end(h.vin, h.at(30)) is None
    _car(h).charge.tracking = tracking = SocTracking()
    assert engine.trip_soc_end(h.vin, h.at(30)) is None
    tracking.last_soc_percent = 38
    for minute, soc in ((29, None), (30, None), (31, 38)):
        tracking.last_update = h.at(minute)
        assert engine.trip_soc_end(h.vin, h.at(30)) == soc


@pytest.mark.parametrize(
    ("start", "end", "capacity", "energy"),
    [(80, 73.5, 71.23, 4.63), (80, 79.5, 71.23, 0.356), (80, 80, 71, None), (80, 70, None, None),
     (None, 70, 71, None), (80, None, 71, None)],
)  # fmt: skip
def test_the_energy_of_a_trip(h, start, end, capacity, energy):
    h.coordinator.battery_capacity_kwh = lambda vin: capacity
    assert h.coordinator.trips.trip_energy_kwh(h.vin, start, end) == energy


# --- BMW's own figures --------------------------------------------------------


def test_bmws_figures_of_a_drive_and_only_of_this_one(h):
    fields = (
        signals.DESC_SEG_RECUP, signals.DESC_SEG_ACCEL_STARS, signals.DESC_SEG_BRAKE_STARS,
        signals.DESC_SEG_ECO, signals.DESC_SEG_ELECTRIC, signals.DESC_SEG_CONSUMPTION,
        signals.DESC_SEG_DISTANCE,
    )  # fmt: skip
    engine, since = h.coordinator.trips, h.at(30)
    assert engine._read_trip_segment(h.vin, since) == ({}, None)
    for number, field in enumerate(fields, 1):
        _hold(h, field, str(number), 29)  # a minute before still counts
    whole = {
        "recuperation_kwh_per_100km": 1.0,
        "accel_stars": 2.0,
        "brake_stars": 3.0,
        "eco_fraction": 4.0,
        "electric_fraction": 5.0,
        "bmw_consumption": 6.0,
    }
    assert engine._read_trip_segment(h.vin, since) == (whole, 7.0)

    _hold(h, signals.DESC_SEG_ECO, 4, 29 - 0.5 / 60)
    _hold(h, signals.DESC_SEG_RECUP, 1)
    _hold(h, signals.DESC_SEG_ELECTRIC, None, 30)
    _hold(h, signals.DESC_SEG_DISTANCE, "far", 30)
    assert engine._read_trip_segment(h.vin, since) == (
        {"accel_stars": 2.0, "brake_stars": 3.0, "bmw_consumption": 6.0},
        None,
    )


# --- a position, whole and once -----------------------------------------------


def test_half_a_position_waits_two_minutes_for_its_mate(h):
    engine, gps = h.coordinator.trips, _car(h).gps
    assert engine._gps_fix_ready(h.vin, h.at(60), {"lat"}) is False
    assert (gps.pending_parts, gps.pending_since) == ({"lat"}, h.at(60))
    assert engine._gps_fix_ready(h.vin, h.at(62) - timedelta(seconds=1), {"lat"}) is False
    assert gps.pending_since == h.at(60)
    assert engine._gps_fix_ready(h.vin, h.at(62), {"lat"}) is True
    assert (gps.pending_parts, gps.pending_since) == (None, None)

    assert engine._gps_fix_ready(h.vin, h.at(63), {"lat"}) is False
    assert engine._gps_fix_ready(h.vin, h.at(63), {"lon"}) is True


def test_the_same_position_is_taken_once(h):
    engine, both = h.coordinator.trips, {"lat", "lon"}
    assert engine._gps_fix_timestamp(h.vin) is None
    _hold_short(h, 50, lat=48.1)
    assert engine._gps_fix_timestamp(h.vin) == h.at(50)
    _hold_short(h, 51, lon=11.5)
    assert engine._gps_fix_timestamp(h.vin) == h.at(51)
    assert engine._gps_fix_ready(h.vin, h.at(60), both) is True
    assert _car(h).gps.last_fix_ts == h.at(51)
    assert engine._gps_fix_ready(h.vin, h.at(61), both) is False
    _hold_short(h, 52, lon=11.5)
    assert engine._gps_fix_ready(h.vin, h.at(62), both) is True


@pytest.mark.parametrize(
    ("moved_s_ago", "held", "moving"),
    [(299, False, True), (300, False, False), (None, False, False), (None, True, True)],
)
def test_how_long_a_car_counts_as_under_way(h, moved_s_ago, held, moving):
    now = h.clock.now
    if moved_s_ago is not None:
        _car(h).gps.last_move = now - timedelta(seconds=moved_s_ago)
    _car(h).trip.held_since = now if held else None
    assert h.coordinator.trips._gps_recently_moving(h.vin, now) is moving


def test_what_a_trip_keeps_about_its_positions(h):
    engine = h.coordinator.trips
    engine._note_capture_fix(h.vin, h.clock.now, 0.1, True, 5.0)  # no trip: nothing to note
    _car(h).trip.capture = stats = {"fixes": 0, "moves": 0, "holds": 0, "max_gap": 0.0}
    for moving, gap in ((True, None), (True, 7.5), (False, 7.0)):
        engine._note_capture_fix(h.vin, h.clock.now, 0.1, moving, gap)
    assert stats == {"fixes": 3, "moves": 2, "holds": 1, "max_gap": 7.5}


def test_the_line_logged_for_a_position(h):
    lines = []
    h.coordinator.trip_log.cap = lambda text, *args, **more: lines.append((text % args, more))
    engine, now = h.coordinator.trips, h.clock.now
    bare = "[trip.gps] {} fix=(48.12346,11.50000) step=51m gap=Nones lat=Nones moving=True "
    bare += "sinceMove=Nones odo=None soc=None gpsKm=0.00 open=False timer=none "
    bare += "fixState=None sats=None hdg=None"
    engine._log_gps_fix(h.vin, now, 48.123456, 11.5, 0.0512, True, None, None, False)

    _hold_short(h, odometer=1234.5, soc=61)
    _hold(h, signals.DESC_GPS_FIX, "GPS_FIX")
    _hold(h, signals.DESC_GPS_SATS, 9)
    _hold(h, signals.DESC_GPS_HEADING, 270)
    _car(h).gps.last_move = now - timedelta(seconds=65.5)
    _car(h).trip.close_due = now + timedelta(seconds=234.5)
    _car(h).trip.builder = builder_mod.TripBuilder(h.vin, h.at(30))
    _car(h).trip.builder.gps_km = 3.456
    stamp = now - timedelta(seconds=2.5)
    engine._log_gps_fix(h.vin, now, 48.1, 11.5, 0.01, False, 12.5, stamp, True)
    full = "[trip.gps] {} fix=(48.10000,11.50000) step=10m gap=12s lat=2s moving=False "
    full += "sinceMove=65s odo=1234.5 soc=61 gpsKm=3.46 open=True timer=armed(234s) "
    full += "fixState=GPS_FIX sats=9 hdg=270"
    assert lines == [
        (bare.format(h.vin), {"substrate": True}),
        (full.format(h.vin), {"substrate": True}),
    ]


# --- storing a trip -----------------------------------------------------------


def _trip(h, start, end, origin, target, **more):
    return trips.Trip(
        vin=h.vin, start=h.at(start), end=None if end is None else h.at(end), distance_km=12.0,
        start_place=trips.place(zone=origin), end_place=trips.place(zone=target), **more,
    )  # fmt: skip


def _store(h, trip, *, start_zone=None, left_fired=False, announce=False):
    h.coordinator.trips.store_trip(
        h.vin, trip, start_zone=start_zone, left_fired=left_fired, announce=announce
    )


@pytest.mark.parametrize(
    ("origin", "target", "kind"),
    [("Home", "Work", "commute"), ("Work", "Home", "commute"), ("Home", "Shop", "business"),
     ("Shop", "Work", "business")],
)  # fmt: skip
def test_what_a_stored_trip_counts_as(h, origin, target, kind):
    _store(h, _trip(h, 30, 50, origin, target))
    [stored] = h.trips()
    assert (stored.classification, stored.classification_source) == (kind, "auto")


@pytest.mark.parametrize(("gap_s", "stop_min", "kind"), [(600, 10, "commute"), (600, 10.1, "business"),
                                                       (1, 0, "commute"), (0, 0, "business")])  # fmt: skip
def test_a_stop_on_the_way_to_work(h, gap_s, stop_min, kind):
    _set(h, commute_gap_s=gap_s)
    _store(h, _trip(h, 10, 20, "Home", "Shop"))
    _store(h, _trip(h, 20 + stop_min, 40, "Shop", "Work"))
    assert {trip.classification for trip in h.trips()} == {kind}


def test_a_commute_of_five_legs_is_still_found(h):
    stops = ["Home", "S1", "S2", "S3", "S4", "Work"]
    for leg, (origin, target) in enumerate(zip(stops, stops[1:], strict=False)):
        _store(h, _trip(h, 10 * leg, 10 * leg + 9, origin, target))
    assert {trip.classification for trip in h.trips()} == {"commute"}


def _arrivals(h):
    return [(name.removeprefix("bavariandata_"), data) for name, data in h.events("bavariandata_")]


@pytest.mark.parametrize(
    ("start_zone", "left_fired", "now_at", "names"),
    [
        (("Home", "zone.home"), False, WORK, ["zone_left", "zone_arrived", "trip_ended"]),
        (("Home", "zone.home"), False, AWAY, ["zone_left", "trip_ended"]),
        (("Home", "zone.home"), False, HOME, ["zone_arrived", "trip_ended"]),  # a round trip
        (("Home", "zone.home"), True, WORK, ["zone_arrived", "trip_ended"]),
        (None, False, WORK, ["zone_arrived", "trip_ended"]),
    ],
)
def test_leaving_arriving_and_the_end_of_a_trip(h, start_zone, left_fired, now_at, names):
    _hold_short(h, lat=now_at[0], lon=now_at[1], soc=70)
    before = len(_arrivals(h))
    _store(
        h,
        _trip(h, 30, 50, "Home", "Work", soc_start=80, soc_end=71, energy_kwh=6.5,
              odometer_start_km=100.0, odometer_end_km=112.0),
        start_zone=start_zone, left_fired=left_fired, announce=True,
    )  # fmt: skip
    fired = _arrivals(h)[before:]
    assert [name for name, _ in fired] == names
    if "zone_left" in names:
        left = fired[0][1]
        assert (left["zone"], left["zone_entity_id"], left["soc"]) == ("Home", "zone.home", 70)
    zone = {WORK: ("Work", "zone.work"), HOME: ("Home", "zone.home"), AWAY: (None, None)}[now_at]
    arrived = {
        "vin": h.vin,
        "vehicle": None,
        "entry_id": "entry",
        "zone": zone[0],
        "zone_entity_id": zone[1],
        "trip_id": h.trips()[0].id,
        "trip_start": h.at(30).isoformat(),
        "distance_km": 12.0,
        "duration_s": 1200,
        "energy_kwh": 6.5,
        "soc": 71,
        "from": "Home",
    }
    if zone[0] is not None:
        assert fired[-2][1] == arrived
    assert fired[-1][1] == {
        **arrived,
        "trip_end": h.at(50).isoformat(),
        "to": "Work",
        "soc_start": 80,
        "classification": "commute",
        "odometer_start_km": 100.0,
        "odometer_end_km": 112.0,
    }


def test_a_trip_without_an_end_is_announced_without_one(h):
    _store(h, _trip(h, 30, None, "Home", "Work"), announce=True)
    assert _arrivals(h)[-1][1]["trip_end"] is None


# --- a drive across a restart -------------------------------------------------


@pytest.mark.parametrize(
    ("moved_s_ago", "stood_s_ago", "more", "driving"),
    [
        (299, None, {}, True),
        (300, None, {}, False),
        (None, None, {}, False),
        (100, 100, {}, True),
        (100, 99, {}, False),
        (100, 200, {}, True),
        (100, None, {"driver_door_open": True}, False),
        (100, None, {"driver_door_open": False}, True),
        (100, None, {"door_arrival": True}, False),
    ],
)
def test_whether_a_restart_cuts_a_drive(h, moved_s_ago, stood_s_ago, more, driving):
    now, car = h.clock.now, _car(h)
    if moved_s_ago is not None:
        car.gps.last_move = now - timedelta(seconds=moved_s_ago)
    if stood_s_ago is not None:
        car.trip.last_stop_evidence = now - timedelta(seconds=stood_s_ago)
    for name, value in more.items():
        setattr(car.trip, name, now if name == "door_arrival" else value)
    assert h.coordinator.trips._still_driving(h.vin, now) is driving


@pytest.mark.parametrize(
    ("ended", "cut", "stood", "found"),
    [
        (60, True, None, True),
        (50, True, None, True),
        (50 - 1 / 60, True, None, False),
        (61, True, None, False),
        (50, False, None, False),
        (None, True, None, False),
        (55, True, 56, False),
        (55, True, 55, True),
        (55 + 1 / 60, True, 56, True),
    ],
)
def test_which_drive_goes_on_after_a_restart(h, ended, cut, stood, found):
    _store(h, _trip(h, 1, 20, "Home", "Shop", cut_by_restart=True))
    _store(h, _trip(h, 30, ended, "Home", "Shop", cut_by_restart=cut))
    _car(h).trip.last_stop_evidence = None if stood is None else h.at(stood)
    engine = h.coordinator.trips
    trip = engine._restart_cut(h.vin, h.clock.now)
    assert (trip is not None) is found
    if found:
        assert trip.start == h.at(30)
    _car(h).trip.pending_start = (h.at(59), None)  # the driver got in again
    assert engine._restart_cut(h.vin, h.clock.now) is None


def test_no_history_no_drive_to_go_on():
    with CoordinatorHarness(history=False) as h:
        assert h.coordinator.trips._restart_cut(h.vin, h.clock.now) is None


@pytest.mark.parametrize("record_track", [True, False])
def test_a_resumed_drive_is_as_it_was(h, record_track):
    _set(h, record_track=record_track)
    trip = _trip(h, 30, 55, "Home", "Shop", soc_start=80, location_assumed=True,
                 stats={"fuel_start_l": 41.5}, track=[[48.1, 11.5, 0]])  # fmt: skip
    car = _car(h)
    car.trip.zone_left_fired = True
    car.trip.start_zone = ("Home", "zone.home")
    car.trip.parked_reading, car.trip.parked_fuel = (1.0, 2.0), 3.0
    h.coordinator.trips._resume_trip(h.vin, trip)
    kept = vars(car.trip.builder)
    assert {name: kept[name] for name in (
        "vin", "start", "start_place", "soc_start", "mileage_start", "location_assumed",
        "record_track", "fuel_start_l", "gps_km", "track",
    )} == {
        "vin": h.vin,
        "start": h.at(30),
        "start_place": trip.start_place,
        "soc_start": 80,
        "mileage_start": None,
        "location_assumed": True,
        "record_track": record_track,
        "fuel_start_l": 41.5,
        "gps_km": 12.0,
        "track": [[48.1, 11.5, 0]] if record_track else [],
    }  # fmt: skip
    assert car.trip.capture == {
        "fixes": 0,
        "moves": 0,
        "holds": 0,
        "max_gap": 0.0,
        "odo_start": None,
    }
    left_over = (car.trip.start_zone, car.trip.parked_reading, car.trip.parked_fuel)
    assert (left_over, car.trip.zone_left_fired) == ((None, None, None), False)

    trip.odometer_start_km, trip.stats = 100.0, {}
    h.coordinator.trips._resume_trip(h.vin, trip)
    assert (car.trip.builder.mileage_start, car.trip.builder.gps_km) == (100.0, 0.0)
    assert car.trip.builder.fuel_start_l is None


# --- the driver's door --------------------------------------------------------


def _drive(h, *, moved_s_ago=None, stood_s_ago=None):
    """A drive under way since 08:30, now 09:00, at AWAY."""
    now, car = h.clock.now, _car(h)
    car.trip.builder = builder_mod.TripBuilder(h.vin, h.at(30), mileage_start=100.0)
    car.trip.driver_door_open = False
    car.gps.last_position = AWAY
    _hold_short(h, lat=AWAY[0], lon=AWAY[1], odometer=110.0, soc=61)
    if moved_s_ago is not None:
        car.gps.last_move = now - timedelta(seconds=moved_s_ago)
    if stood_s_ago is not None:
        car.trip.last_stop_evidence = now - timedelta(seconds=stood_s_ago)
    return car


def _door(h, is_open):
    h._run(h.coordinator.trips.process_door_signal(h.vin, h.clock.now, is_open))


@pytest.mark.parametrize(
    ("moved_s_ago", "stood_s_ago", "outcome"),
    [
        (None, None, "closed"),
        (20, 20, "closed"),
        (20, 19, "closed"),
        (20, 21, "settling"),
        (20, None, "settling"),
        (19, 19, "marked"),
    ],
)
def test_what_an_opened_door_does(h, moved_s_ago, stood_s_ago, outcome):
    car = _drive(h, moved_s_ago=moved_s_ago, stood_s_ago=stood_s_ago)
    ended = []
    close = h.coordinator.trips._close_trip

    async def spy(vin, now, *, reason):
        ended.append(reason)
        await close(vin, now, reason=reason)

    h.coordinator.trips._close_trip = spy
    _door(h, True)
    assert ended == (["door"] if outcome == "closed" else [])
    assert len(h.trips()) == len(ended)
    assert car.trip.door_arrival == (None if outcome == "closed" else h.clock.now)
    due = h.clock.now + timedelta(seconds=10) if outcome == "settling" else None
    assert car.trip.close_due == due


def test_a_door_that_opened_before_closes_the_drive_the_second_time(h):
    car = _drive(h, moved_s_ago=20)
    car.trip.door_arrival = h.at(59.9)
    _door(h, True)
    assert [trip.end for trip in h.trips()] == [h.at(59.9)]
    assert car.trip.door_arrival is None


def test_a_door_closed_while_parked_marks_the_next_start(h):
    car = _drive(h)
    car.trip.builder = None
    _door(h, False)
    assert car.trip.pending_start is None  # it was closed already
    car.trip.driver_door_open = None
    _door(h, False)
    assert car.trip.pending_start is None  # the first word on it says nothing
    car.trip.driver_door_open = True
    _door(h, False)
    assert car.trip.pending_start == (h.clock.now, AWAY)


@pytest.mark.parametrize(("opened_s_ago", "kept"), [(20, True), (21, False)])
def test_a_car_moving_on_takes_the_arrival_back(h, opened_s_ago, kept):
    opened = h.clock.now - timedelta(seconds=opened_s_ago)
    _car(h).trip.door_arrival = opened
    h.coordinator.trips._drop_door_arrival_on_move(h.vin, h.clock.now)
    assert _car(h).trip.door_arrival == (opened if kept else None)


# --- holding a close open -----------------------------------------------------


@pytest.mark.parametrize(
    ("moved_s_ago", "stood_s_ago", "held_s", "door", "hold"),
    [
        (400, None, None, False, True),
        (None, None, None, False, False),
        (400, 400, None, False, False),
        (400, 401, None, False, True),
        (400, None, None, True, False),
        (400, None, 1799, False, True),
        (400, None, 1800, False, False),
    ],
)
def test_when_a_silent_stream_keeps_a_drive_open(h, moved_s_ago, stood_s_ago, held_s, door, hold):
    car, now = _drive(h, moved_s_ago=moved_s_ago, stood_s_ago=stood_s_ago), h.clock.now
    car.trip.door_arrival = now if door else None
    if held_s is not None:
        car.trip.held_since = now - timedelta(seconds=held_s)
    assert h.coordinator.trips._hold_close_on_silence(h.vin, now) is hold
    if hold:
        assert car.trip.held_since == now - timedelta(seconds=held_s or 0)


# --- opening and closing ------------------------------------------------------


def _open(h, parked_until=None):
    h._run(h.coordinator.trips._open_trip(h.vin, h.clock.now, parked_until=parked_until))
    return _car(h)


def test_an_opened_drive_in_full(h):
    _set(h, record_track=True)
    car = _car(h)
    car.trip.pending_start = (h.at(58), HOME)
    car.trip.parked_reading = (100.0, 80)
    car.trip.held_since = car.trip.door_arrival = h.at(20)
    car.trip.zone_left_fired = True
    noted = []
    h.coordinator.weather.note_fix = lambda *args: noted.append(args)
    _open(h, h.at(59))
    kept = vars(car.trip.builder)
    assert (kept["start"], kept["start_place"]["label"], kept["location_assumed"]) == (
        h.at(59),
        "Home",
        False,
    )
    assert (kept["mileage_start"], kept["soc_start"]) == (100.0, 80)
    assert kept["track"] == [[*HOME, 0]]
    assert noted == [(h.vin, *HOME, h.at(59))]
    assert car.trip.start_zone == ("Home", "zone.home")
    assert car.trip.zone_left_fired is False
    assert (car.trip.held_since, car.trip.door_arrival) == (None, None)
    assert car.trip.capture == {
        "fixes": 0,
        "moves": 0,
        "holds": 0,
        "max_gap": 0.0,
        "odo_start": 100.0,
    }


def test_a_drive_that_begins_nowhere(h):
    car = _open(h)
    builder = car.trip.builder
    assert (builder.start_place, builder.location_assumed, builder.track) == (None, True, [])
    assert car.trip.start_zone is None


def test_a_reading_the_moving_car_sent_belongs_to_the_new_drive(h):
    """The i4 sends its odometer ahead of the fix that shows it moving."""
    trip = _trip(h, 30, 50, "Home", "Shop", odometer_start_km=100.0)
    _store(h, trip)
    car = _car(h)
    car.trip.closed = car_state.ClosedTrip(
        trip=trip, mileage_start=100.0, odometer=112.0, soc=70, closed_at=h.at(50)
    )
    _hold_short(h, odometer=115.0)
    car.trip.late_reading_at = h.at(55)
    _open(h)
    assert h.trips()[0].distance_km == 12.0
    assert (car.trip.closed, car.trip.late_reading_at) == (None, None)


def _close(h, **more):
    h._run(h.coordinator.trips._close_trip(h.vin, h.clock.now, **more))


def test_a_closed_drive_leaves_the_parked_readings_and_nothing_else(h):
    car = _drive(h, moved_s_ago=120)
    h.coordinator.is_combustion_only = lambda vin: True
    h.coordinator._fuel_litres = lambda vin: 41.5
    car.trip.start_zone, car.trip.zone_left_fired = ("Home", "zone.home"), True
    car.trip.held_since = car.trip.late_reading_at = h.at(59)
    _close(h)
    assert (car.trip.parked_reading, car.trip.parked_fuel) == ((110.0, 61), 41.5)
    assert (car.trip.start_zone, car.trip.zone_left_fired) == (None, False)
    assert (car.trip.held_since, car.trip.late_reading_at, car.trip.capture) == (None, None, None)
    [trip] = h.trips()
    assert trip.end == h.at(58)  # stationary unless said otherwise: when it last moved
    assert car.trip.closed == car_state.ClosedTrip(
        trip=trip, mileage_start=100.0, odometer=110.0, soc=61, closed_at=h.clock.now
    )


def test_the_zone_left_is_announced_at_the_close_when_no_fix_showed_it(h):
    car = _drive(h)
    car.trip.start_zone = ("Home", "zone.home")
    before = len(_arrivals(h))
    _close(h)
    assert [name for name, _ in _arrivals(h)[before:]] == ["zone_left", "trip_ended"]


def test_a_close_with_nothing_open_changes_only_the_door(h):
    car = _car(h)
    car.trip.parked_reading, car.trip.door_arrival = (1.0, 2.0), h.at(59)
    _close(h)
    assert (car.trip.parked_reading, car.trip.door_arrival) == ((1.0, 2.0), None)
    assert h.trips() == []


@pytest.mark.parametrize("missing", ["lat", "lon"])
def test_a_close_without_a_whole_position_has_no_place(h, missing):
    car = _drive(h)
    del h.coordinator.data[h.vin][DESCRIPTORS[missing][0]]
    seen = []
    h.coordinator.weather.trip_stored = lambda *args: seen.append(args[2:])
    car.trip.waypoints = object()
    h.coordinator.weather.take_waypoints = lambda vin: "points"
    _close(h)
    assert h.trips()[0].end_place is None
    assert seen == [("points", None)]


@pytest.mark.parametrize("announce", [True, False])
def test_only_an_announced_close_waits_for_late_readings(h, announce):
    car = _drive(h)
    car.trip.closed = car_state.ClosedTrip(
        trip=None, mileage_start=None, odometer=None, soc=None, closed_at=h.at(1)
    )
    seen = []
    h.coordinator.weather.trip_stored = lambda *args: seen.append(args[2:])
    h.coordinator.weather.take_waypoints = lambda vin: "points"
    _close(h, announce=announce)
    assert seen == [("points" if announce else None, AWAY)]
    assert (car.trip.closed is not None) is announce


def test_a_drive_dropped_as_noise_waits_for_nothing(h):
    car = _drive(h)
    car.trip.builder.mileage_start = 109.8
    _close(h)
    assert (h.trips(), car.trip.closed) == ([], None)


def test_the_summary_logged_for_a_capture(h):
    lines = []
    h.coordinator.trip_log.cap = lambda text, *args, **more: lines.append(text % args)
    h.coordinator.trip_debug = True
    car = _drive(h)
    car.trip.builder.gps_km = 9.876
    car.trip.capture = {"fixes": 9, "moves": 7, "holds": 2, "max_gap": 65.7, "odo_start": 99.96}
    _hold(h, signals.DESC_SEG_DISTANCE, 11.5, 60)
    _close(h, reason="door")
    post = [line for line in lines if line.startswith("[trip.post]")]
    assert post == [
        f"[trip.post] {h.vin} reason=door dropped=False fixes=9 moves=7 holds=2 maxGap=65s "
        "odoΔ=10.0 gpsKm=9.88 bmwKm=11.5 dist=10.0 dur=1800s"
    ]
    assert any("dist=10.0 (bmw=11.5)" in line for line in lines)

    lines.clear()
    car = _drive(h)
    car.trip.capture = {"odo_start": None}
    _close(h, reason="door")
    bare = "fixes=None moves=None holds=None maxGap=0s odoΔ=None"
    assert any(bare in line for line in lines)


# --- positions that open nothing ----------------------------------------------


@pytest.mark.parametrize("missing", ["lat", "lon", None])
def test_a_position_from_the_rest_answer_only_parks_the_car(h, missing):
    values = {"lat": AWAY[0], "lon": AWAY[1]}
    values.pop(missing, None)
    _hold_short(h, 55, odometer=110.0, soc=61, **values)
    h.coordinator.is_combustion_only = lambda vin: True
    h.coordinator._fuel_litres = lambda vin: 41.5
    h.coordinator.trips.note_stored_fix(h.vin, h.clock.now, {"lat", "lon"})
    car = _car(h)
    if missing:
        assert (car.gps.last_position, car.trip.parked_reading) == (None, None)
        return
    assert (car.gps.last_position, car.gps.last_fix_at) == (AWAY, h.clock.now)
    assert (car.gps.tracker.last_lat, car.gps.tracker.last_lon) == AWAY
    assert (car.trip.parked_reading, car.trip.parked_fuel) == ((110.0, 61), 41.5)


def test_half_a_position_from_the_rest_answer_waits(h):
    _hold_short(h, 55, lat=AWAY[0], lon=AWAY[1])
    h.coordinator.trips.note_stored_fix(h.vin, h.clock.now, {"lat"})
    assert _car(h).gps.pending_since == h.clock.now
    assert _car(h).gps.last_position is None


def test_a_live_position_needs_both_halves(h):
    _hold_short(h, 55, lat=AWAY[0])
    h._run(h.coordinator.trips.process_gps_signal(h.vin, h.clock.now))
    assert _car(h).gps.tracker is None
