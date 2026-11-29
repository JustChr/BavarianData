"""Which stored trips the *Trips that can't be real* repair offers (#407).

The cases are real ones: @FrankBesseling's 170.3 km "in 0 min" ghost, and the
i5's two short hops stored with a late start (1 km in 0 s, 2 km in 26 s),
which are real drives and must never be offered.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

from .conftest import load_module

trips_mod = load_module("history.trips")
impossible = load_module("history.impossible_trips")

VIN = "WBATEST0000000001"
START = datetime(2026, 11, 23, 12, 44, tzinfo=UTC)


def _trip(km, seconds, *, vin=VIN, start=START, **fields):
    return trips_mod.Trip(
        vin=vin,
        start=start,
        end=start + timedelta(seconds=seconds),
        start_place={"label": "Home"},
        end_place={"label": "Home"},
        distance_km=km,
        **fields,
    )


def test_the_407_ghost_is_impossible():
    assert impossible.is_impossible(_trip(170.3, 0))


def test_short_hops_with_a_late_start_are_never_offered():
    assert not impossible.is_impossible(_trip(1.0, 0))
    assert not impossible.is_impossible(_trip(2.0, 26))
    assert not impossible.is_impossible(_trip(9.9, 0))


def test_a_drive_at_a_possible_pace_is_not_offered():
    assert not impossible.is_impossible(_trip(94.0, 60 * 60))
    assert not impossible.is_impossible(_trip(250.0, 3600))
    assert impossible.is_impossible(_trip(251.0, 3600))


def test_a_trip_without_a_known_duration_or_distance_is_not_offered():
    assert not impossible.is_impossible(_trip(170.3, 0, duration_unknown=True))
    assert not impossible.is_impossible(_trip(None, 0))
    open_trip = _trip(170.3, 0)
    open_trip.end = None
    assert not impossible.is_impossible(open_trip)


def test_kept_trips_are_not_offered_again_and_the_rest_come_newest_first():
    older = _trip(120.0, 0, start=START - timedelta(days=2))
    newer = _trip(170.3, 0)
    kept = _trip(80.0, 0, start=START - timedelta(days=1))
    real = _trip(30.0, 1800, start=START - timedelta(days=3))

    found = impossible.impossible_trips([older, real, kept, newer], {kept.id})

    assert found == [newer, older]


def test_a_trip_is_named_by_its_local_time_places_distance_and_duration():
    trip = _trip(170.3, 0)
    local = lambda at: at + timedelta(hours=1)  # noqa: E731

    assert impossible.trip_label(trip, local=local) == (
        "2026-11-23 13:44 · Home → Home · 170.3 km · 0 min"
    )
    assert impossible.trip_label(trip, local=local, car="i5").startswith("i5 · 2026-11-23")


def test_a_trip_without_places_still_gets_a_line():
    trip = _trip(170.3, 125)
    trip.start_place = None
    trip.end_place = {}

    assert impossible.trip_label(trip, local=lambda at: at) == (
        "2026-11-23 12:44 · ? → ? · 170.3 km · 2 min"
    )
