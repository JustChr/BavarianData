"""The month's figures to the last digit: rounding, boundaries, every key.

``test_history.py`` and ``test_trips.py`` say what the month summary is for;
with round kilometres and one trip at a time, a wrong rounding, a limit off by
one or a renamed key went unnoticed there (mutation testing). Here the figures
are uneven, whole results are compared, and each limit is tried from both
sides. The expected figures are worked out by hand.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

models = load_module("history.models")
summary = load_module("history.summary")
trips_mod = load_module("history.trips")

DAY = datetime(2026, 9, 7, 8, 0, tzinfo=UTC)  # a Monday, ISO week 37


def _trip(day: float, km: float | None, to: str | None = None, **more):
    start = DAY + timedelta(days=day)
    return trips_mod.Trip(
        vin="V",
        start=start,
        end=start + timedelta(minutes=30),
        distance_km=km,
        end_place=None if to is None else {"label": to},
        **more,
    )


def _charge(day: float, km: float | None, soc: float | None, **more):
    start = DAY + timedelta(days=day)
    return models.ChargingSession(
        vin="V", start=start, end=start + timedelta(hours=2), mileage_km=km, soc_end=soc, **more
    )


def test_the_month_in_review_to_the_last_digit():
    office = _trip(
        0, 12.34, "Office", classification="business", soc_start=80, soc_end=75, energy_kwh=2.5,
        stats={"accel_stars": 4, "brake_stars": 3, "recuperation_kwh_per_100km": 5.0},
    )  # fmt: skip
    shop = _trip(
        1, 20.47, "Shop", classification="private", soc_start=75, soc_end=70, energy_kwh=3.3,
        stats={"accel_stars": 5, "recuperation_kwh_per_100km": 8.0},
    )  # fmt: skip
    month = [
        office,
        shop,
        _trip(2, 7.77, "Office", classification="commute", stats={"brake_stars": 4}),
        _trip(8, 5.55, "Park", stats={"accel_stars": 2, "brake_stars": 3}),
        _trip(9, 1.26, "Lake"),
        _trip(10, None, "Unknown"),
    ]
    review = summary.driving_summary(
        month,
        prev_trips=[_trip(-30, 30.07), _trip(-29, None)],
        cost_per_100km=7.77,
        currency="EUR",
    )

    assert review == {
        "total_km": 47.4,  # 47.39
        "trip_count": 6,
        "avg_trip_km": 7.9,
        "split": {
            "business_km": 12.3,
            "private_km": 20.5,
            "commute_km": 7.8,
            "unclassified_km": 6.8,  # 5.55 + 1.26
            "business_percent": 26.0,
            "private_percent": 43.2,
            "commute_percent": 16.4,
            "unclassified_percent": 14.4,
        },
        # 5.8 kWh over 32.81 km, not the mean of the two trips' figures.
        "avg_consumption_kwh_per_100km": 17.7,
        "energy_balance": None,
        "best_trip": {
            "id": shop.id,
            "label": "Shop",
            "consumption": 16.1,
            "distance_km": 20.47,
        },
        "worst_trip": {
            "id": office.id,
            "label": "Office",
            "consumption": 20.3,
            "distance_km": 12.34,
        },
        "recuperation_kwh_per_100km": 6.9,  # weighted by distance
        "style_score": 3.75,  # 3.5, 5, 4 and 2.5
        "style_trend": [{"week": "2026-W37", "score": 4.17}, {"week": "2026-W38", "score": 2.5}],
        # Three at most, the most driven to first.
        "top_destinations": [
            {"label": "Office", "count": 2},
            {"label": "Shop", "count": 1},
            {"label": "Park", "count": 1},
        ],
        "longest_trip_km": 20.5,
        "prev_total_km": 30.1,
        "mom_delta_km": 17.3,
        "mom_delta_percent": 57.5,
        "estimated_cost": {"amount": 3.68, "currency": "EUR"},
    }


def test_a_month_without_trips_shows_nothing_rather_than_zeroes():
    review = summary.driving_summary([], cost_per_100km=7.77, currency="EUR")

    assert review["estimated_cost"] is None
    assert review["avg_trip_km"] is None
    assert review["longest_trip_km"] is None
    assert review["mom_delta_percent"] is None
    assert set(review["split"].values()) == {0.0, None}


def test_a_month_of_one_short_trip_still_has_its_shares_and_cost():
    """0.8 km is a distance: only none at all has no share."""

    review = summary.driving_summary(
        [_trip(0, 0.8, classification="private")],
        prev_trips=[_trip(-30, 0.5)],
        cost_per_100km=10.0,
    )

    assert review["split"]["private_percent"] == 100.0
    assert review["mom_delta_percent"] == 60.0
    assert review["estimated_cost"] == {"amount": 0.08, "currency": None}
    assert review["best_trip"] is None


def test_a_best_trip_to_nowhere_known_is_called_unknown():
    trip = _trip(0, 20, "Unknown", soc_start=80, soc_end=75, energy_kwh=3.0)

    assert summary.driving_summary([trip])["best_trip"]["label"] == "Unknown"


def test_fleet_consumption_skips_what_it_cannot_use_and_no_more():
    usable = _trip(0, 30.3, soc_start=80, soc_end=74, energy_kwh=4.47)
    hybrid = _trip(1, 30, soc_start=80, soc_end=74, energy_kwh=4.5, hybrid=True)

    # A trip in between that has no figure ends nothing.
    assert summary.fleet_consumption_kwh_per_100km([hybrid, usable]) == 14.8
    assert summary.fleet_consumption_kwh_per_100km([hybrid]) is None
    assert summary.fleet_consumption_kwh_per_100km([]) is None


def test_recuperation_counts_a_trip_without_a_distance_once():
    stats = {"recuperation_kwh_per_100km": 10.0}
    month = [_trip(0, 5.0), _trip(1, None, stats=stats), _trip(2, 3.0, stats={"recuperation_kwh": 2.0})]  # fmt: skip

    assert summary.driving_summary(month)["recuperation_kwh_per_100km"] == 4.0  # (10 + 6) / 4
    alone = [_trip(0, 0.5, stats=stats)]
    assert summary.driving_summary(alone)["recuperation_kwh_per_100km"] == 10.0


# --- the charging month ---------------------------------------------------------


def test_the_charging_month_to_the_last_digit():
    euros = {"currency": "EUR"}
    month = [
        _charge(0, 1000.04, 80, energy_kwh=10.0004, cost={"amount": 3.001, **euros}),
        _charge(
            5, None, None, energy_kwh=4.0, preconditioning_only=True, cost={"amount": 1, **euros}
        ),  # fmt: skip
        _charge(9, 1200.3, 80, energy_kwh=20.1113, cost={"amount": 6.1111, **euros}),
    ]
    totals = summary.summarise(month)

    assert totals == {
        "sessions": 3,
        "energy_kwh": 34.112,
        "cost": 10.11,
        "currency": "EUR",
        "partial": False,
        "distance_km": 200.3,
        "cost_per_100km": None,  # no battery size known
        "energy_mix": None,
        "preconditioning_kwh": 4.0,
    }


def test_two_unpriced_charges_make_the_total_a_floor_too():
    priced = _charge(0, None, None, energy_kwh=5, cost={"amount": 2.0, "currency": "EUR"})
    unpriced = [_charge(day, None, None, energy_kwh=5) for day in (1, 2)]

    totals = summary.summarise([priced, *unpriced])
    assert (totals["cost"], totals["partial"]) == (2.0, True)
    assert summary.summarise(unpriced)["cost"] is None


def test_a_cost_without_a_currency_is_still_a_cost():
    totals = summary.summarise([_charge(0, None, None, energy_kwh=5, cost={"amount": 2.0})])

    assert (totals["cost"], totals["currency"]) == (2.0, None)


@pytest.mark.parametrize(
    ("first", "last", "distance"), [(1000, 1000, None), (1000, 1000.7, 0.7), (1000, None, None)]
)
def test_the_months_distance_needs_the_odometer_to_move(first, last, distance):
    month = [_charge(0, first, 80, energy_kwh=5), _charge(1, last, 80, energy_kwh=5)]

    assert summary.summarise(month)["distance_km"] == distance


def _window(km: float, *, kwh: float, soc: tuple[float, float] = (80, 80), cost: float = 4.0):
    paid = {"amount": cost, "currency": "EUR"}
    return [
        _charge(0, 1000, soc[0], energy_kwh=30, cost={"amount": 9.0, "currency": "EUR"}),
        _charge(5, 1000 + km, soc[1], energy_kwh=kwh, cost=paid),
    ]


@pytest.mark.parametrize(
    ("km", "capacity", "expected"),
    [
        (50, 75, 8.0),  # the shortest window that counts
        (49.9, 75, None),
        (100, 0.9, 4.0),  # any size above none is a size
        (100, 0, None),
        (100, -5, None),
        (100, None, None),
    ],
)
def test_cost_per_100km_at_its_limits(km, capacity, expected):
    totals = summary.summarise(_window(km, kwh=10), battery_capacity_kwh=capacity)

    assert totals["cost_per_100km"] == expected


def test_cost_per_100km_values_what_the_battery_kept():
    """10 % of 80 kWh at the month's 13 € for 40 kWh is 2.60 € not driven on."""

    totals = summary.summarise(_window(100, kwh=10, soc=(70, 80)), battery_capacity_kwh=80)
    assert totals["cost_per_100km"] == 1.4
    # An empty battery at one end is a level like any other.
    totals = summary.summarise(_window(100, kwh=10, soc=(10, 0)), battery_capacity_kwh=80)
    assert totals["cost_per_100km"] == 6.6
    totals = summary.summarise(_window(100, kwh=10, soc=(0, 10)), battery_capacity_kwh=80)
    assert totals["cost_per_100km"] == 1.4


def test_cost_per_100km_of_next_to_nothing_and_of_nothing():
    assert summary.summarise(_window(100, kwh=10, cost=0.5), battery_capacity_kwh=75)["cost_per_100km"] == 0.5  # fmt: skip
    assert summary.summarise(_window(100, kwh=10, cost=0.0), battery_capacity_kwh=75)["cost_per_100km"] is None  # fmt: skip


def test_cost_per_100km_passes_over_a_session_that_took_nothing():
    """Plugged in, no energy, no cost: no hole in the window, nor its end."""

    first, last = _window(100, kwh=10)
    empty = _charge(2, None, None)
    late = _charge(3, None, None, energy_kwh=5, cost={"amount": 1.0, "currency": "EUR"})
    totals = summary.summarise([first, empty, late, last], battery_capacity_kwh=75)
    assert totals["cost_per_100km"] == 5.0


def test_the_battery_price_falls_back_to_the_grid_figure():
    """An imported charge carries only its grid figure; a free one still counts."""

    imported = _charge(0, None, None, grid_kwh=20, cost={"amount": 6.0})
    unpriced = _charge(1, None, None, energy_kwh=7)
    small = _charge(2, None, None, energy_kwh=0.5, cost={"amount": 0.2})

    assert summary._price_per_battery_kwh([unpriced, imported]) == 0.3
    assert summary._price_per_battery_kwh([small]) == 0.4
    assert summary._price_per_battery_kwh([unpriced]) is None


# --- the energy balance ---------------------------------------------------------


def test_the_balance_to_the_last_digit():
    first = _charge(0, 1000.04, 81, energy_kwh=30)
    last = _charge(5, 1123.49, 78, energy_kwh=19.96)
    # A session with only one of the two readings bounds nothing.
    stray = [_charge(-1, 900, None, energy_kwh=5), _charge(6, None, 50, energy_kwh=5)]

    assert summary.energy_balance([first, last, *stray], battery_capacity_kwh=70.5) == {
        "kwh_per_100km": 17.9,
        "source": "battery",
        "used_kwh": 22.1,  # 19.96 + 3 % of 70.5
        "charged_kwh": 20.0,
        "battery_delta_kwh": -2.1,
        "distance_km": 123.5,  # 123.45
        "soc_start": 81,
        "soc_end": 78,
        "from": "2026-09-07T10:00:00+00:00",  # each reading is from the charge's end
        "to": "2026-09-12T10:00:00+00:00",
    }


def _balance(km: float, kwh: float, capacity: float | None = 75, soc=(80, 80)):
    sessions = [_charge(0, 1000, soc[0], energy_kwh=30), _charge(5, 1000 + km, soc[1], energy_kwh=kwh)]  # fmt: skip
    found = summary.energy_balance(sessions, battery_capacity_kwh=capacity)
    return None if found is None else found["kwh_per_100km"]


@pytest.mark.parametrize(
    ("km", "kwh", "capacity", "rate"),
    [
        (50, 10, 75, 20.0),
        (49.9, 10, 75, None),
        (100, 5, 75, 5.0),  # the least and the most a car can plausibly use
        (100, 4.9, 75, None),
        (100, 80, 75, 80.0),
        (100, 80.1, 75, None),
        (100, 20, 0.9, 20.0),
        (100, 20, 0, None),
        (100, 20, -1, None),
    ],
)
def test_the_balance_at_its_limits(km, kwh, capacity, rate):
    assert _balance(km, kwh, capacity) == rate


def test_a_balance_that_used_nothing_is_none():
    assert _balance(100, 7.5, 75, soc=(70, 80)) is None  # all of it is still aboard
    assert _balance(100, 0) is None


def test_a_side_only_answers_when_every_charge_can():
    grid_only = _charge(3, 1050, 80, grid_kwh=10)
    both = _charge(5, 1100, 80, energy_kwh=9, grid_kwh=10)
    month = [_charge(0, 1000, 80, energy_kwh=30), grid_only, both]

    assert summary.energy_balance(month, battery_capacity_kwh=75, side="battery") is None
    grid = summary.energy_balance(month, battery_capacity_kwh=75, side="grid")
    assert (grid["source"], grid["kwh_per_100km"]) == ("grid", 20.0)


def test_a_warm_up_counts_on_the_side_it_is_asked_for():
    run = models.ChargeRun
    warm = {"start": DAY, "end": DAY + timedelta(hours=1), "preconditioning_only": True}
    charge = {**warm, "preconditioning_only": False}
    folded = _charge(
        1, 1100, 80, energy_kwh=22, grid_kwh=25,
        runs=[run(energy_kwh=20, grid_kwh=22, **charge), run(energy_kwh=2, grid_kwh=3, **warm)],
    )  # fmt: skip
    alone = _charge(1, 1100, 80, energy_kwh=2, grid_kwh=3, preconditioning_only=True)

    for session in (folded, alone):
        assert summary.preconditioning_kwh(session) == 3
        assert summary.preconditioning_kwh(session, "battery") == 2
        assert summary.preconditioning_kwh(session, "grid") == 3
    unmeasured = _charge(1, 1100, 80, energy_kwh=2, preconditioning_only=True)
    assert summary.preconditioning_kwh(unmeasured) == 2
    assert summary.preconditioning_kwh(unmeasured, "grid") == 0.0
    # Battery-side the warm-up never left the battery; grid-side it was paid for.
    month = [_charge(0, 1000, 80, energy_kwh=30), folded]
    rates = {
        side: summary.energy_balance(month, battery_capacity_kwh=75, side=side)["kwh_per_100km"]
        for side in ("battery", "grid", "auto")
    }
    assert rates == {"battery": 20.0, "grid": 25.0, "auto": 25.0}


def test_a_warm_up_in_an_unmeasured_plug_in_is_left_out_of_the_balance():
    run = models.ChargeRun
    span = {"start": DAY, "end": DAY + timedelta(hours=1)}
    folded = _charge(
        1, 1100, 80, energy_kwh=22,
        runs=[run(energy_kwh=20, **span), run(energy_kwh=2, preconditioning_only=True, **span)],
    )  # fmt: skip
    found = summary.energy_balance([_charge(0, 1000, 80, energy_kwh=30), folded], battery_capacity_kwh=75)  # fmt: skip
    assert found["charged_kwh"] == 20.0
