"""The trip builder at its limits: distances, the track, and what is noise.

``test_trips.py`` tells why each rule exists. Here every limit is tried on both
sides and the records are compared whole, because mutation testing showed limits
off by one and renamed keys going unseen.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

builder_mod = load_module("history.trip_builder")
trips = load_module("history.trips")

START = datetime(2026, 9, 7, 8, 0, tzinfo=UTC)


def _at(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


def _builder(**more):
    return builder_mod.TripBuilder("V", START, **more)


def test_a_closed_trip_in_full():
    trip = _builder(
        start_place={"label": "Home"}, soc_start=80, mileage_start=1000.04, record_track=True
    )
    trip.add_track_point(48.1234567, 11.7654321, _at(-5))
    trip.add_track_point(48.2, 11.8, _at(61.9))
    closed = trip.close(
        _at(1800),
        end_place={"label": "Office"},
        soc_end=71,
        mileage_end=1020.3,
        energy_kwh=6.54321,
        stats={"brake_stars": 4},
        classification="commute",
        classification_source="zones",
    )
    assert closed == trips.Trip(
        vin="V",
        start=START,
        end=_at(1800),
        start_place={"label": "Home"},
        end_place={"label": "Office"},
        distance_km=20.3,
        soc_start=80,
        soc_end=71,
        energy_kwh=6.543,
        classification="commute",
        classification_source="zones",
        stats={"brake_stars": 4},
        location_assumed=False,
        track=[[48.12346, 11.76543, 0], [48.2, 11.8, 61]],
        hybrid=False,
        odometer_start_km=1000.04,
        odometer_end_km=1020.3,
    )


@pytest.mark.parametrize(
    ("place", "known_start", "assumed"),
    [
        ({"label": "Office"}, True, False),
        ({"label": "Office"}, False, True),
        ({"label": "Unknown"}, True, True),
        (None, True, True),
    ],
)
def test_when_the_places_of_a_trip_are_assumed(place, known_start, assumed):
    trip = _builder(location_assumed=not known_start)
    closed = trip.close(_at(600), end_place=place)
    assert closed.location_assumed is assumed


@pytest.mark.parametrize(("end", "kept"), [(1000.0, 1000.0), (999.9, None), (1001.0, 1001.0)])
def test_an_odometer_never_runs_backwards(end, kept):
    closed = _builder(mileage_start=1000.0).close(_at(600), mileage_end=end)
    assert closed.odometer_end_km == kept


def test_the_progress_of_a_trip_in_full():
    trip = _builder(start_place={"label": "Home"}, soc_start=80, mileage_start=1000)
    assert trip.progress(_at(300.9), mileage_now=1000.5, soc_now=78) == {
        "vin": "V",
        "start": "2026-09-07T08:00:00+00:00",
        "start_place": {"label": "Home"},
        "distance_km": 0.5,
        "duration_s": 300,
        "soc_start": 80,
        "soc_end": 78,
        "location_assumed": False,
        "in_progress": True,
    }


# --- which distance -----------------------------------------------------------


@pytest.mark.parametrize(
    ("travelled", "start", "end", "seconds", "km"),
    [
        (0.54, None, None, 3600, 0.5),
        (0, None, None, 3600, None),
        (-1, None, None, 3600, None),
        # a counter that never reset: what it stood at is taken off
        (1012.34, 1000, None, 3600, 12.3),
        (1000, 1000, None, 3600, None),
        # with only the end known, a figure that is the odometer itself says nothing
        (1019, None, 1020, 3600, None),
        (1018.9, None, 1020, 99999, 1018.9),
        # nobody drives faster than 250 km/h
        (250, None, None, 3600, 250.0),
        (250.05, None, None, 3600, None),
        (0.05, None, None, 0.5, None),
    ],
)
def test_bmws_own_distance_when_it_can_be_one(travelled, start, end, seconds, km):
    trip = _builder(mileage_start=start)
    assert trip._distance_km(end, travelled, _at(seconds)) == km


def test_the_positions_count_only_forwards():
    trip = _builder()
    trip.add_gps_km(0)
    trip.add_gps_km(-3)
    trip.add_gps_km(1.26)
    trip.add_gps_km(2)
    assert trip.gps_km == 3.26
    assert trip.progress_km() == 3.3


def test_the_tracker_needs_a_whole_first_position():
    tracker = builder_mod.GpsTracker()
    tracker.last_lat = 48.0
    assert tracker.step(48.1, 11.5) == 0.0
    assert tracker.step(48.1, 11.5) == 0.0
    assert tracker.step(48.2, 11.5) == pytest.approx(11.12, abs=0.01)


# --- movement, jumps and silence ----------------------------------------------


@pytest.mark.parametrize(
    ("step", "span", "moved", "jumped"),
    [
        (0.049, 0.1, False, False),
        (0.05, 1, True, False),  # 180 km/h
        (0.07, 1, True, True),  # 252 km/h
        (0.07, 0.2, True, True),  # less than a second counts as one
        (0.05, 0.2, True, False),
        (0.1, 1.5, True, False),
        (250, 3600, True, False),
        (250.05, 3600, True, True),
        (9, None, True, False),
    ],
)
def test_steps_that_are_movement_or_too_far(step, span, moved, jumped):
    assert builder_mod.is_gps_movement(step) is moved
    assert builder_mod.is_gps_jump(step, span) is jumped


@pytest.mark.parametrize(
    ("gap", "step", "least", "stopped"),
    [
        (600, 0.1, 600, False),  # not longer than it has to be
        (601, 0.1, 600, True),
        (3600, 3.0, 600, False),  # three kilometres an hour is still moving
        (3600, 2.9999, 600, True),
        (0, 0, -1, False),
        (0.5, 0, -1, True),
        (None, 0, 600, False),
        (900, None, 600, False),
    ],
)
def test_when_silence_was_a_stop(gap, step, least, stopped):
    assert builder_mod.silence_implies_stop(gap, step, min_gap_s=least) is stopped


# --- the track ----------------------------------------------------------------


def test_a_long_track_is_halved_and_then_taken_half_as_often():
    trip = _builder(record_track=True)

    def drive(first, last):
        for index in range(first, last):
            trip.add_track_point(48 + index / 1000, 11.5, _at(index))

    drive(0, 2000)
    assert len(trip.track) == 2000
    drive(2000, 2001)
    assert [point[2] for point in trip.track[:3]] == [0, 2, 4]
    assert len(trip.track) == 1001
    drive(2001, 4000)
    assert len(trip.track) == 2000
    drive(4000, 4001)
    assert [point[2] for point in trip.track[:3]] == [0, 4, 8]
    drive(4001, 4013)
    assert [point[2] for point in trip.track[-3:]] == [4004, 4008, 4012]


# --- noise --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("km", "seconds", "noise"),
    [
        (0.5, 60, False),
        (0.49, 6000, True),
        (None, 119, True),
        (None, 120, False),
        (None, None, False),
    ],
)
def test_what_is_too_little_for_a_trip(km, seconds, noise):
    end = None if seconds is None else _at(seconds)
    assert builder_mod.is_noise_trip(trips.Trip("V", START, end, distance_km=km)) is noise
