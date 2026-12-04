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
    # Timed drives around them, as on any car that streams while it drives.
    real = [_trip(30.0, 1800, start=START - timedelta(days=3, hours=h)) for h in range(4)]

    found = impossible.impossible_trips([older, *real, kept, newer], {kept.id})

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


def test_a_trip_the_odometer_confirms_is_never_offered():
    # #426: told in one burst on arrival, 31 km in 0 s, the odometer moved 31 km.
    assert not impossible.is_impossible(
        _trip(31.0, 0, odometer_start_km=20_000.0, odometer_end_km=20_031.0)
    )
    # The #407 ghost left the odometer standing.
    assert impossible.is_impossible(
        _trip(170.3, 0, odometer_start_km=20_000.0, odometer_end_km=20_000.0)
    )


def test_a_car_that_tells_its_trips_in_bursts_has_its_0_s_trips_left_alone():
    bursts = [_trip(31.0, 0, start=START + timedelta(hours=hour)) for hour in range(4)]
    assert impossible.impossible_trips(bursts, set()) == []
    # Another car's ghost among its timed drives is still offered.
    other = "WBATEST0000000002"
    timed = [_trip(20.0, 1800, vin=other, start=START + timedelta(hours=h)) for h in range(5)]
    ghost = _trip(170.3, 0, vin=other, start=START + timedelta(hours=9))
    assert impossible.impossible_trips([*bursts, *timed, ghost], set()) == [ghost]


def test_two_ghosts_alone_are_not_bursts():
    ghosts = [_trip(170.3, 0, start=START + timedelta(hours=hour)) for hour in range(2)]
    assert len(impossible.impossible_trips(ghosts, set())) == 2


def test_diagnostics_count_how_a_cars_trips_are_timed():
    # #426: an i3 and a 218d tell each drive on arrival, so every trip is 0 s;
    # the download should say so without anyone reading the trips themselves.
    bursts = [_trip(30.0 + n, 0, start=START - timedelta(days=n)) for n in range(3)]
    bursts[0].odometer_start_km, bursts[0].odometer_end_km = 1000.0, 1030.0
    report = _trip(12.0, 0, duration_unknown=True)
    timed = _trip(20.0, 1500)

    counts = impossible.duration_counts([*bursts, report, timed])

    assert counts == {
        "stored": 5,
        "no_duration": 1,
        "zero_seconds": 3,
        "timed": 1,
        "with_odometer": 1,
        "tells_in_bursts": True,
    }


def test_a_car_that_streams_while_it_drives_does_not_tell_in_bursts():
    trips = [_trip(30.0, 1800, start=START - timedelta(days=n)) for n in range(4)]
    trips.append(_trip(1.0, 0))

    counts = impossible.duration_counts(trips)

    assert counts["tells_in_bursts"] is False
    assert (counts["zero_seconds"], counts["timed"]) == (1, 4)
    assert impossible.duration_counts([])["stored"] == 0
