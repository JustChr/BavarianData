"""Merging trips and separating them again (``history/trip_edit.py``)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

trips_mod = load_module("history.trips")
models = load_module("history.models")
trip_edit = load_module("history.trip_edit")

VIN = "WBATEST0000000001"
START = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)


def _at(minute: float) -> datetime:
    return START + timedelta(minutes=minute)


def _trip(begin: float, end: float | None, **fields):
    return trips_mod.Trip(
        vin=VIN,
        start=_at(begin),
        end=None if end is None else _at(end),
        **{"distance_km": 10.0, **fields},
    )


def _blocker(selected, stored=None, *, charges=(), refuels=(), open_start=None):
    return trip_edit.merge_blocker(
        selected,
        selected if stored is None else stored,
        sessions=[
            models.ChargingSession(vin=VIN, start=_at(a), end=None if b is None else _at(b))
            for a, b in charges
        ],
        refuels=[{"t": _at(m).isoformat()} for m in refuels],
        open_start=open_start,
    )


# --- what may be merged ------------------------------------------------------


def test_neighbors_can_be_merged_in_any_order():
    one, two, three = _trip(0, 20), _trip(30, 50), _trip(60, 80)
    assert _blocker([three, one, two], [three, two, one]) is None
    assert _blocker([two, three], [three, two, one]) is None


def test_one_trip_alone_has_nothing_to_merge_with():
    assert _blocker([_trip(0, 20)]) == trip_edit.NEEDS_TWO


def test_a_trip_in_between_must_be_picked_too():
    one, two, three = _trip(0, 20), _trip(30, 50), _trip(60, 80)
    assert _blocker([one, three], [three, two, one]) == trip_edit.NOT_ADJACENT


def test_a_stop_of_two_hours_is_the_longest():
    assert _blocker([_trip(0, 20), _trip(140, 150)]) is None
    assert _blocker([_trip(0, 20), _trip(140.1, 150)]) == trip_edit.STOP_TOO_LONG
    # The second stop counts as much as the first.
    parts = [_trip(0, 20), _trip(30, 40), _trip(161, 170)]
    assert _blocker(parts) == trip_edit.STOP_TOO_LONG


def test_a_trip_without_an_end_stands_from_its_start():
    assert _blocker([_trip(0, None), _trip(120, 130)]) is None
    assert _blocker([_trip(0, None), _trip(121, 130)]) == trip_edit.STOP_TOO_LONG


@pytest.mark.parametrize(
    ("charge", "blocked"),
    [
        ((22, 28), True),
        ((19, 21), True),  # began as the trip was closing
        ((29, 31), True),
        ((22, None), True),
        ((10, 20), False),
        ((30, 40), False),
        ((-60, -1), False),
        ((60, 90), False),
    ],
)
def test_a_charge_at_the_stop_blocks_it(charge, blocked):
    reason = _blocker([_trip(0, 20), _trip(30, 50)], charges=[charge])
    assert reason == (trip_edit.CHARGED_BETWEEN if blocked else None)


@pytest.mark.parametrize(
    ("minute", "blocked"), [(20, False), (21, True), (45, True), (45.1, False)]
)
def test_a_refuel_at_the_stop_blocks_it(minute, blocked):
    """The tank says so only once the car drives on: up to 15 minutes later."""

    reason = _blocker([_trip(0, 20), _trip(30, 50)], refuels=[minute])
    assert reason == (trip_edit.CHARGED_BETWEEN if blocked else None)


def test_a_refuel_without_a_time_is_ignored():
    parts = [_trip(0, 20), _trip(30, 50)]
    assert trip_edit.merge_blocker(parts, parts, sessions=[], refuels=[{"t": None}, {}]) is None


def test_the_drive_under_way_is_left_alone():
    parts = [_trip(0, 20), _trip(30, 50)]
    assert _blocker(parts, open_start=_at(30)) == trip_edit.IN_PROGRESS
    assert _blocker(parts, open_start=_at(60)) is None
    assert trip_edit.is_under_way(parts[1], _at(30))
    assert not trip_edit.is_under_way(parts[1], None)


# --- what comes out ----------------------------------------------------------


def test_a_merged_trip_runs_from_the_first_start_to_the_last_end():
    first = _trip(
        0,
        20,
        start_place=trips_mod.place("Home"),
        end_place=trips_mod.place("Bakery"),
        soc_start=80.0,
        soc_end=76.0,
        energy_kwh=3.1,
        odometer_start_km=100.0,
        odometer_end_km=110.0,
    )
    second = _trip(
        30,
        60,
        distance_km=30.0,
        start_place=trips_mod.place("Bakery"),
        end_place=trips_mod.place("Work"),
        soc_start=76.0,
        soc_end=68.0,
        energy_kwh=6.2,
        odometer_start_km=110.0,
        odometer_end_km=140.0,
        hybrid=False,
    )
    merged = trip_edit.merge([second, first])
    assert (merged.id, merged.vin, merged.end) == (first.id, VIN, second.end)
    assert (merged.start_place["label"], merged.end_place["label"]) == ("Home", "Work")
    assert (merged.distance_km, merged.duration_s) == (40.0, 3600)
    assert (merged.soc_start, merged.soc_end, merged.energy_kwh) == (80.0, 68.0, 9.3)
    assert merged.consumption_kwh_per_100km == 23.2
    assert (merged.odometer_start_km, merged.odometer_end_km) == (100.0, 140.0)
    assert merged.parts == [first, second]
    assert not (merged.hybrid or merged.location_assumed or merged.duration_unknown)
    assert not merged.cut_by_restart


def test_a_hop_that_moved_no_percent_does_not_cost_the_consumption():
    long = _trip(0, 40, distance_km=50.0, soc_start=80.0, soc_end=70.0, energy_kwh=8.0)
    hop = _trip(50, 53, distance_km=1.0, soc_start=70.0, soc_end=70.0)
    merged = trip_edit.merge([long, hop])
    assert (merged.distance_km, merged.energy_kwh) == (51.0, 8.0)
    # The percent the hop ended on counts at the other trip's kWh per percent.
    hop.soc_end = 69.0
    assert trip_edit.merge([long, hop]).energy_kwh == 8.8


def test_without_the_battery_at_both_ends_the_energy_stays_open():
    known = {"soc_start": 80.0, "soc_end": 70.0, "energy_kwh": 8.0}
    assert trip_edit.merge([_trip(0, 9, **known), _trip(20, 30)]).energy_kwh is None
    assert trip_edit.merge([_trip(0, 9), _trip(20, 30, **known)]).energy_kwh is None
    assert trip_edit.merge([_trip(0, 9), _trip(20, 30)]).energy_kwh is None
    # Fuller at the end than at the start: something charged it.
    fuller = _trip(20, 30, soc_start=81.0, soc_end=80.0)
    assert trip_edit.merge([_trip(0, 9, **known), fuller]).energy_kwh is None


def test_kilometers_driven_in_between_belong_to_the_merged_trip():
    first = _trip(
        0, 20, soc_start=80.0, soc_end=78.0, energy_kwh=1.6, odometer_start_km=0.0,
        odometer_end_km=10.0,
    )  # fmt: skip
    second = _trip(
        30, 50, soc_start=77.0, soc_end=75.0, energy_kwh=1.6, odometer_start_km=14.0,
        odometer_end_km=24.0,
    )  # fmt: skip
    merged = trip_edit.merge([first, second])
    assert (merged.distance_km, merged.energy_kwh) == (24.0, 4.0)
    # A reading that went backwards takes nothing off.
    second.odometer_start_km = 9.0
    assert trip_edit.merge([first, second]).distance_km == 20.0


def test_unknown_distances_stay_unknown():
    assert trip_edit.merge([_trip(0, 9, distance_km=None)] * 2).distance_km is None
    assert trip_edit.merge([_trip(0, 9, distance_km=None), _trip(20, 30)]).distance_km == 10.0


def test_the_users_own_class_wins_else_the_longer_trips():
    short = _trip(0, 9, distance_km=2.0, classification="business", classification_source="auto")
    long = _trip(20, 60, distance_km=40.0, classification="private", classification_source="auto")
    assert trip_edit.merge([short, long]).classification == "private"
    short.classification_source = "user"
    merged = trip_edit.merge([short, long])
    assert (merged.classification, merged.classification_source) == ("business", "user")


def test_figures_are_averaged_by_distance_and_the_tank_runs_end_to_end():
    first = _trip(
        0, 9, distance_km=10.0,
        stats={"accel_stars": 5.0, "note": "x", "fuel_start_l": 40.0, "fuel_end_l": 39.0},
    )  # fmt: skip
    second = _trip(
        20, 60, distance_km=30.0,
        stats={"accel_stars": 3.0, "eco_fraction": 50.0, "fuel_start_l": 39.0, "fuel_end_l": 36.5},
    )  # fmt: skip
    assert trip_edit.merge([first, second]).stats == {
        "accel_stars": 3.5,
        "eco_fraction": 50.0,
        "fuel_start_l": 40.0,
        "fuel_end_l": 36.5,
        "fuel_used_l": 3.5,
    }
    first.distance_km = second.distance_km = None
    assert trip_edit.merge([first, second]).stats["accel_stars"] == 4.0


def test_the_routes_join_and_their_times_run_on():
    first = _trip(0, 9, track=[[48.1, 11.5, 0], [48.2, 11.5, 60]])
    second = _trip(20, 60, track=[[48.2, 11.5, 0], [48.3, 11.5, 30]], track_source="phone")
    merged = trip_edit.merge([first, second])
    assert merged.track == [
        [48.1, 11.5, 0],
        [48.2, 11.5, 60],
        [48.2, 11.5, 1200],
        [48.3, 11.5, 1230],
    ]
    assert merged.track_source == "phone"
    # A route from before times were kept takes them off the other.
    first.track = [[48.1, 11.5]]
    assert {len(point) for point in trip_edit.merge([first, second]).track} == {2}


def _weather(temp, low=None, high=None, source="route"):
    return {
        "source": source,
        "temp_c": temp,
        "temp_min_c": low,
        "temp_max_c": high,
        "samples": [{"t": 60, "temp_c": temp}],
    }


def test_the_weather_is_weighted_by_the_time_driven():
    first = _trip(0, 10, weather=_weather(0.0, -1.0, 1.0))
    second = _trip(20, 50, weather=_weather(4.0, 3.0, 5.0))
    merged = trip_edit.merge([first, second]).weather
    assert merged == {
        "source": "route",
        "temp_c": 3.0,
        "temp_min_c": -1.0,
        "temp_max_c": 5.0,
        "samples": [{"t": 60, "temp_c": 0.0}, {"t": 1260, "temp_c": 4.0}],
    }
    second.weather = _weather(None, source="home")
    merged = trip_edit.merge([first, second]).weather
    assert (merged["temp_c"], merged["source"]) == (0.0, "track")
    first.weather = _weather(None)
    assert trip_edit.merge([first, second]).weather["temp_min_c"] is None
    # One part still without: the backfill asks for the whole drive.
    second.weather = None
    assert trip_edit.merge([first, second]).weather is None


def test_a_range_without_edges_falls_back_to_the_temperature():
    parts = [_trip(0, 10, weather=_weather(2.0)), _trip(20, 30, weather=_weather(6.0))]
    merged = trip_edit.merge(parts).weather
    assert (merged["temp_min_c"], merged["temp_max_c"]) == (2.0, 6.0)


def test_doubts_about_one_part_are_doubts_about_the_whole():
    for doubt in ("hybrid", "location_assumed", "duration_unknown"):
        merged = trip_edit.merge([_trip(0, 9), _trip(20, 30, **{doubt: True})])
        assert getattr(merged, doubt) is True


# --- and back ----------------------------------------------------------------


def test_merging_a_merged_trip_keeps_every_original():
    one, two, three = _trip(0, 20), _trip(30, 50), _trip(60, 80)
    merged = trip_edit.merge([trip_edit.merge([one, two]), three])
    assert merged.parts == [one, two, three]


def test_the_originals_survive_the_store_and_stay_out_of_the_answer():
    merged = trip_edit.merge([_trip(0, 20, soc_start=80.0), _trip(30, 50)])
    stored = json.loads(json.dumps(merged.to_dict()))
    assert trips_mod.Trip.from_dict(stored) == merged
    public = merged.public_dict()
    assert public["merged_from"] == 2 and "parts" not in public
    plain = _trip(0, 20)
    assert "parts" not in plain.to_dict() and "merged_from" not in plain.public_dict()


def test_originals_that_cannot_all_be_read_back_are_not_offered():
    stored = trip_edit.merge([_trip(0, 20), _trip(30, 50)]).to_dict()
    stored["parts"][1]["start"] = "nonsense"
    assert trips_mod.Trip.from_dict(stored).parts == []
    assert trips_mod.Trip.from_dict({**stored, "parts": "x"}).parts == []
    assert trips_mod.Trip.from_dict({**stored, "parts": [1]}).parts == []
