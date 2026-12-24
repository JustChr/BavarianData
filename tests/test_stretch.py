"""The driving between two charges, or two refuels (``history/stretch.py``, D#579)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from .conftest import load_module

stretch = load_module("history.stretch")
models = load_module("history.models")
trips_mod = load_module("history.trips")

START = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)


def _at(hours: float) -> datetime:
    return START + timedelta(hours=hours)


def _charge(hours: float, km: float | None, soc: tuple, **fields):
    return models.ChargingSession(
        vin="WBY1",
        start=_at(hours),
        end=_at(hours + 2),
        mileage_km=km,
        soc_start=soc[0],
        soc_end=soc[1],
        **fields,
    )


def _trip(hours: float, km: float, minutes: float, temp=None, **fields):
    weather = None
    if temp is not None:
        low, mean, high = temp
        weather = {"temp_c": mean, "temp_min_c": low, "temp_max_c": high}
    return trips_mod.Trip(
        vin="WBY1",
        start=_at(hours),
        end=_at(hours) + timedelta(minutes=minutes),
        distance_km=km,
        weather=weather,
        **fields,
    )


def _closed(before, charge, trips=(), **options):
    options = {"capacity_kwh": 80.0, **options}
    return stretch.since_last_charge([charge, before], list(trips), **options).get(charge.id)


def test_a_charge_closes_the_drive_since_the_last():
    before, charge = _charge(0, 10_000, (20, 80)), _charge(24, 10_200, (30, 80))
    drives = [_trip(4, 50, 60, (-3, 0, 2)), _trip(8, 150, 90, (3, 4, 6))]

    assert _closed(before, charge, drives) == {
        "km": 200,
        "kwh_per_100km": 20.0,  # 50 % of 80 kWh over 200 km
        "temp_c": 3.0,  # by the kilometres, not one vote a trip
        "temp_min_c": -3,
        "temp_max_c": 6,
        "avg_speed_kmh": 80,  # 200 km in 2.5 h
    }


@pytest.mark.parametrize(
    ("before", "charge", "options"),
    [
        ({}, {"km": 10_049}, {}),  # too short to divide by
        ({}, {"soc": (79, 90)}, {}),  # 0.4 kWh/100 km: a charge we missed
        ({}, {"late_start": True}, {}),  # its first SoC is already part-charged
        ({"soc": (20, None)}, {}, {}),
        ({}, {"soc": (None, 80)}, {}),
        ({}, {}, {"capacity_kwh": None}),
        ({}, {}, {"hybrid": True}),  # the engine drove part of it
    ],
)
def test_a_consumption_nothing_supports_is_withheld(before, charge, options):
    first = _charge(0, **{"km": 10_000, "soc": (20, 80), **before})
    second = _charge(24, **{"km": 10_200, "soc": (30, 80), **charge})
    closed = _closed(first, second, **options)
    assert closed["km"] > 0
    assert closed["kwh_per_100km"] is None


@pytest.mark.parametrize(("km_before", "km"), [(None, 10_200), (10_000, None), (10_000, 10_000)])
def test_without_a_distance_there_is_no_stretch(km_before, km):
    assert _closed(_charge(0, km_before, (20, 80)), _charge(24, km, (80, 90))) is None


def test_a_warm_up_on_the_cable_is_no_stop():
    before, charge = _charge(0, 10_000, (20, 80)), _charge(24, 10_200, (30, 80))
    warm_up = _charge(12, 10_100, (55, 55), preconditioning_only=True)
    found = stretch.since_last_charge([before, warm_up, charge], [], capacity_kwh=80.0)
    assert {key: value["km"] for key, value in found.items()} == {charge.id: 200}


def test_trips_that_miss_part_of_the_way_say_nothing_about_it():
    """150 of 200 km recorded: the missing drive may be the motorway one."""

    before, charge = _charge(0, 10_000, (20, 80)), _charge(24, 10_200, (30, 80))
    closed = _closed(before, charge, [_trip(4, 150, 90, (1, 2, 3))])
    assert (closed["temp_c"], closed["avg_speed_kmh"]) == (None, None)
    assert closed["kwh_per_100km"] == 20.0


def test_only_the_drives_between_the_two_count():
    before, charge = _charge(0, 10_000, (20, 80)), _charge(24, 10_200, (30, 80))
    others = [_trip(-3, 300, 60, (30, 30, 30)), _trip(30, 300, 60, (30, 30, 30))]
    closed = _closed(before, charge, [*others, _trip(4, 200, 120, (1, 2, 3))])
    assert (closed["temp_c"], closed["avg_speed_kmh"]) == (2, 100)


def test_a_car_that_reports_only_once_parked_has_no_speed():
    before, charge = _charge(0, 10_000, (20, 80)), _charge(24, 10_200, (30, 80))
    closed = _closed(before, charge, [_trip(4, 200, 0, (1, 2, 3), duration_unknown=True)])
    assert (closed["temp_c"], closed["avg_speed_kmh"]) == (2, None)


def test_a_weather_record_without_its_range_or_its_mean():
    only_mean = _trip(4, 100, 60)
    only_mean.weather = {"temp_c": 5.0}
    broken = _trip(6, 100, 60)
    broken.weather = {"temp_c": True}
    way = stretch.on_the_way([only_mean, broken], _at(2), _at(24), 110)
    assert (way["temp_c"], way["temp_min_c"], way["temp_max_c"]) == (5.0, 5.0, 5.0)
    assert stretch.on_the_way([only_mean], _at(2), _at(24), 0)["temp_c"] is None
