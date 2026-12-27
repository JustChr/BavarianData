"""Charging places and stored charges, whole and at every limit.

The reasons are in ``test_stations.py`` and ``test_history.py``. Here complete
descriptions are compared and limits are tried on both sides, because mutation
testing showed renamed keys and limits off by one going unseen.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC
import json

import pytest

from .conftest import load_module

models = load_module("history.models")
stations = load_module("history.stations")

START = datetime(2026, 9, 7, 20, 0, tzinfo=UTC)


def _visit(day, location, minutes=30, **more):
    start = START + timedelta(days=day)
    return models.ChargingSession(
        vin="V", start=start, end=start + timedelta(minutes=minutes), location=location, **more
    )


def _one(sessions, **more):
    [found] = stations.charging_places(sessions, **more)
    return found


FAST = {"zone": None, "lat": 48.123456, "lon": 11.654321, "address": "A 1", "provider": "Ionity"}


def test_a_charging_place_in_full():
    """Two fast visits, one slow, one of unknown kind; the fast ones lead."""
    curve = [[0, 150.0], [600, 80.0]]
    visits = [
        _visit(0, FAST, energy_kwh=41.23, peak_power_kw=151, soc_start=20, soc_end=60,
               preconditioned=True, power_curve=curve),
        _visit(1, {**FAST, "address": "A 2"}, 20, energy_kwh=30.46, peak_power_kw=120,
               soc_start=30, soc_end=50, preconditioned=False),
        _visit(2, FAST, 120, energy_kwh=20.0, peak_power_kw=11),
        _visit(3, FAST, 45, energy_kwh=30.0),
    ]  # fmt: skip
    assert _one(visits) == {
        "id": "point:1",
        "zone": None,
        "address": "A 1",
        "provider": "Ionity",
        "latitude": 48.12346,
        "longitude": 11.65432,
        "assumed": False,
        "unnamed": False,
        "kind": "mixed",
        "visits": 4,
        "first_visit": "2026-09-07T20:00:00+00:00",
        "last_visit": "2026-09-10T20:00:00+00:00",
        "energy_kwh": 121.7,
        "last_energy_kwh": 30.0,
        "typical_minutes": 38,
        "avg_kw": 82.5,
        "power_visits": 3,
        "best_kw": 91.4,
        "minutes_per_10": 8.8,  # 7.5 and 10
        "rate_visits": 2,
        "preconditioning": {
            "on": {
                "visits": 1, "avg_kw": 82.5, "power_visits": 1, "minutes_per_10": 7.5,
                "rate_visits": 1,
            },
            "off": {
                "visits": 1, "avg_kw": 91.4, "power_visits": 1, "minutes_per_10": 10.0,
                "rate_visits": 1,
            },
        },
        "curves": [{"start": "2026-09-07T20:00:00+00:00", "kind": "dc", "points": curve}],
    }  # fmt: skip


def test_a_place_without_a_name_in_full():
    visit = _visit(0, {"zone": None, "unknown": True}, 0)
    assert _one([visit]) == {
        "id": "unnamed",
        "zone": None,
        "address": None,
        "provider": None,
        "latitude": None,
        "longitude": None,
        "assumed": False,
        "unnamed": True,
        "kind": None,
        "visits": 1,
        "first_visit": "2026-09-07T20:00:00+00:00",
        "last_visit": "2026-09-07T20:00:00+00:00",
        "energy_kwh": None,
        "last_energy_kwh": None,
        "typical_minutes": None,
        "avg_kw": None,
        "power_visits": 0,
        "best_kw": None,
        "minutes_per_10": None,
        "rate_visits": 0,
        "preconditioning": None,
        "curves": [],
    }


def test_as_many_slow_visits_as_fast_ones_describe_a_slow_place():
    visits = [
        _visit(0, FAST, 60, energy_kwh=100, peak_power_kw=150),
        _visit(1, FAST, 60, energy_kwh=10, peak_power_kw=11),
    ]
    found = _one(visits)
    assert (found["kind"], found["avg_kw"], found["best_kw"]) == ("mixed", 10.0, None)


def test_places_apart_from_the_named_ones():
    """No position at all is home; an unnamed place does not end the grouping."""
    found = stations.charging_places(
        [
            _visit(0, None),
            _visit(1, {"address": "B 2"}),
            _visit(2, {"zone": None, "lat": 48.1}),
            _visit(3, {"zone": "zone.work"}),
        ]
    )
    assert [(place["id"], place["assumed"]) for place in found] == [
        ("zone:zone.work", False),
        ("address:B 2", False),
        ("zone:home", True),
        ("unnamed", False),
    ]


@pytest.mark.parametrize(
    ("names", "winner"),
    [
        (["B", "A", "A"], "A"),
        (["A", "B", "B", "B", "A"], "B"),
        (["B", "A"], "B"),
        (["", None], None),
    ],
)
def test_the_name_most_visits_give_a_place(names, winner):
    visits = [_visit(i, {**FAST, "address": name}) for i, name in enumerate(names)]
    assert _one(visits)["address"] == winner


@pytest.mark.parametrize(
    ("minutes", "energy", "kw"), [(60, 7.25, 7.2), (60, 0.5, 0.5), (60, 0, None), (60, None, None),
                                  (0, 5, None)]
)  # fmt: skip
def test_the_power_of_one_visit(minutes, energy, kw):
    found = _one([_visit(0, FAST, minutes, energy_kwh=energy)])
    assert (found["avg_kw"], found["power_visits"]) == (kw, int(kw is not None))


def test_the_power_of_a_visit_is_not_rounded_before_the_median():
    assert stations._visit_power_kw(_visit(0, FAST, 60, energy_kwh=7.25)) == 7.25


@pytest.mark.parametrize(
    ("start", "end", "minutes", "rate"),
    [
        (60, 80, 30, 15.0),  # both limits just met
        (60.1, 80, 30, None),
        (60, 80.1, 30, None),
        (None, 80, 30, None),
        (60, None, 30, None),
        (60, 80, 0, None),
    ],
)
def test_the_speed_is_read_from_a_real_rise_below_eighty(start, end, minutes, rate):
    assert stations._minutes_per_10(_visit(0, FAST, minutes, soc_start=start, soc_end=end)) == rate


@pytest.mark.parametrize(("points", "kept"), [(60, 60), (61, 31), (120, 60), (121, 41)])
def test_a_curve_is_thinned_to_sixty_points(points, kept):
    assert len(stations._thin([[i, 7.0] for i in range(points)])) == kept


# --- stored charges -----------------------------------------------------------


def _full():
    run = models.ChargeRun(
        start=START, end=START + timedelta(hours=1), energy_kwh=5.0, grid_kwh=5.5, cost=1.5,
        soc_start=40.0, soc_end=47.0, measured=True,
    )  # fmt: skip
    return models.ChargingSession(
        vin="V", start=START, end=START + timedelta(hours=2), soc_start=40, soc_end=50,
        target_soc=80, energy_kwh=7.5, grid_kwh=8.0, peak_power_kw=11, power_curve=[[0, 11.0]],
        location={"zone": "zone.home"}, location_assumed=True, cost={"amount": 2},
        end_reason="full", mileage_km=1234.5, enriched=True, late_start=True, interrupted=True,
        resumed=True, energy_mix={"grid": 8.0}, grid_source="meter", charge_method="dc",
        preconditioned=False, preconditioning_only=True, energy_floored=True, paused_s=600,
        runs=[run],
    )  # fmt: skip


def test_a_charge_survives_being_stored_field_by_field():
    stored = json.loads(json.dumps(_full().to_dict()))
    assert stored["late_start"] is True
    assert models.ChargingSession.from_dict(stored) == _full()


def test_a_stored_charge_with_next_to_nothing_is_a_plain_one():
    stored = {"vin": "V", "start": "2026-09-07T20:00:00+00:00"}
    assert models.ChargingSession.from_dict(stored) == models.ChargingSession("V", START)
    odd = {**stored, "charge_method": "wireless", "preconditioned": "yes"}
    assert models.ChargingSession.from_dict(odd) == models.ChargingSession("V", START)


@pytest.mark.parametrize(
    ("stored", "source"),
    [
        ({"grid_source": "meter", "enriched": True}, "meter"),
        ({"grid_source": "bmw", "grid_kwh": 5}, "bmw"),
        ({"grid_source": "guess"}, None),
        ({"grid_kwh": 5}, "meter"),  # stored before the source was
        ({"grid_kwh": 5, "enriched": True}, None),
    ],
)
def test_who_measured_a_stored_charge(stored, source):
    record = {"vin": "V", "start": "2026-09-07T20:00:00+00:00", **stored}
    assert models.ChargingSession.from_dict(record).grid_source == source


def test_a_run_may_be_as_short_as_nothing():
    instant = {"start": "2026-09-07T20:00:00+00:00", "end": "2026-09-07T20:00:00+00:00"}
    assert models.ChargeRun.from_dict(instant) == models.ChargeRun(START, START)


@pytest.mark.parametrize(("battery", "agrees"), [(98.0, True), (97.9, False), (102.0, True)])
def test_the_meter_agrees_within_two_percent(battery, agrees):
    charge = _visit(0, None, energy_kwh=battery, grid_kwh=100.0, grid_source="meter")
    assert charge._agrees_with_meter() is agrees


def test_old_charges_are_dropped_after_months_of_thirty_days():
    now = START + timedelta(days=60)
    kept = [_visit(1, None), _visit(0, None)]
    found = models.prune_sessions(
        [_visit(-0.001, None), *reversed(kept)], now=now, retain_months=2, max_entries=9
    )
    assert found == kept


def test_a_merged_charge_takes_its_place_newest_first():
    old, new = _visit(0, None), _visit(2, None)
    corrected = _visit(0, None, energy_kwh=5)
    assert models.merge_session([new, old], _visit(1, None)) == [new, _visit(1, None), old]
    assert models.merge_session([new, old], corrected) == [new, corrected]
