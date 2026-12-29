"""Battery health, consumption and range to the last digit.

The stories are in ``test_history.py``. These use uneven figures and try each
limit on both sides, because mutation testing showed that a limit off by one, a
wrong rounding or a renamed key went unseen there. Expected figures are worked
out by hand; 0.3 kW is the car's own draw while it charges.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

models = load_module("history.models")
health = load_module("history.health")
efficiency = load_module("history.efficiency")

START = datetime(2026, 9, 7, 20, 0, tzinfo=UTC)


def _at(hours: float) -> datetime:
    return START + timedelta(hours=hours)


def _charge(energy, soc=(10, 60), hours=4.0, **more):
    return models.ChargingSession(
        vin="V",
        start=START,
        end=_at(hours),
        energy_kwh=energy,
        soc_start=soc[0],
        soc_end=soc[1],
        **more,
    )


def _run(start, end, energy, soc=(None, None), **more):
    return models.ChargeRun(
        start=_at(start), end=_at(end), energy_kwh=energy, soc_start=soc[0], soc_end=soc[1], **more
    )


# --- usable capacity ----------------------------------------------------------


def test_the_usable_capacity_weighs_every_charge_by_its_rise():
    found = health.usable_capacity(
        [
            _charge(40.3, power_curve=[[0, 10.0]]),  # 39.1 stored over 50 %
            _charge(24.6, (20, 50), 2.0, power_curve=[[0, 12.0]]),  # 24.0 over 30 %
            _charge(9.0, (20, 40)),  # too small a rise
        ],
        nominal_kwh=84.3,
    )
    assert found.as_dict() == {
        "usable_kwh": 78.9,  # 63.1 / 80 %
        "samples": 2,
        "confident": False,
        "nominal_kwh": 84.3,
        "vs_new_percent": 93.6,
        "suspicious": False,
    }


def test_no_usable_charge_still_names_the_battery():
    found = health.usable_capacity([], nominal_kwh=84.3)
    assert found == health.BatteryHealth(None, 0, False, nominal_kwh=84.3)


def test_charges_that_contradict_each_other_give_no_figure():
    found = health.usable_capacity([_charge(25), _charge(50)], nominal_kwh=84.3)
    assert found == health.BatteryHealth(None, 2, False, nominal_kwh=84.3)


def test_a_charge_exactly_at_the_band_still_counts():
    found = health.usable_capacity([_charge(42.5), _charge(50), _charge(50)])
    assert (found.samples, found.usable_kwh) == (3, 95.0)


@pytest.mark.parametrize(
    ("nominal", "sanity", "suspicious"),
    [
        (None, None, False),
        (80, None, False),  # exactly a quarter off
        (79, None, True),
        (None, 79, True),
        (79, 100, False),  # the second figure is the one to compare with
        (None, 1.0, True),
        (0, 0, False),
    ],
)
def test_when_a_capacity_is_suspicious(nominal, sanity, suspicious):
    found = health.usable_capacity([_charge(50)], nominal_kwh=nominal, sanity_kwh=sanity)
    assert found.usable_kwh == 100.0
    assert found.suspicious is suspicious


def test_half_the_charges_in_doubt_is_not_yet_too_many():
    # 42.7 kWh for 50 % of 100 is less than the rise proves
    half = [_charge(50), _charge(50), _charge(42.7), _charge(42.7)]
    assert health.usable_capacity(half, sanity_kwh=100).suspicious is False
    assert health.usable_capacity(half[1:], sanity_kwh=100).suspicious is True


# --- an implausible charge ----------------------------------------------------


@pytest.mark.parametrize(
    ("energy", "gained", "capacity", "doubted"),
    [
        (44.0, 51, 100, False),  # 88 % of the 50 kWh a 51 % rise proves
        (43.9, 51, 100, True),
        (None, 51, 100, True),
        (0.1, 51, 1, True),
        (0.1, 51, 0, False),
        (0.1, 51, None, False),
    ],
)
def test_a_charge_must_carry_what_its_rise_proves(energy, gained, capacity, doubted):
    assert health._implausible(_charge(energy), gained, capacity) is doubted


@pytest.mark.parametrize(
    ("drawn", "warm_up", "doubted"),
    [(75.9, 0, False), (76.3, 0, True), (77.9, 2.0, False), (78.3, 2.0, True)],
)
def test_a_curve_may_not_draw_half_again_as_much_as_was_stored(drawn, warm_up, doubted):
    """Four hours: 1.2 kWh the car used itself, 75 kWh at most for 50 % of 100."""
    # A folded record lists every run: the warm-up, then the charge itself.
    warm = [_run(0, 1, warm_up, preconditioning_only=True), _run(1, 4, 60)]
    runs = warm if warm_up else []
    charge = _charge(60 + warm_up, power_curve=[[0, drawn / 4]], runs=runs)
    assert health._implausible(charge, 50, 100) is doubted
    charge.grid_source = "meter"
    assert health._implausible(charge, 50, 100) is False


def test_the_energy_under_a_curve():
    curve = [[0, 10.0], [1800, 2.0], [5400, 4.0]]
    assert health._curve_kwh(_charge(1, hours=2, power_curve=curve)) == 9.0
    # the last sample came after the end: nothing after it, nothing taken back
    assert health._curve_kwh(_charge(1, hours=1, power_curve=curve)) == 7.0


# --- energy that reached the battery ------------------------------------------


@pytest.mark.parametrize(
    ("energy", "stored"), [(None, None), (0, None), (-1, None), (0.6, None), (1.6, 1.0)]
)
def test_the_stored_energy_is_what_the_car_did_not_use(energy, stored):
    charge = _charge(energy, hours=2, power_curve=[[0, 5.0]])
    assert health._stored_kwh(charge) == (None if stored is None else pytest.approx(stored))


@pytest.mark.parametrize(("warm_up", "stored"), [(2.0, 9.4), (0.0, 11.4), (None, None)])
def test_a_warm_up_is_neither_energy_nor_charging_time(warm_up, stored):
    charge = _charge(
        12.0,
        hours=3,
        power_curve=[[0, 5.0]],
        runs=[_run(0, 1, warm_up, preconditioning_only=True), _run(1, 3, 10.0)],
    )
    assert health._stored_kwh(charge) == (
        None if stored is None else pytest.approx(stored, abs=1e-6)
    )


def test_measured_runs_add_up_and_the_others_are_skipped():
    charge = _charge(
        99,
        hours=9,
        power_curve=[[0, 5.0]],
        runs=[
            _run(0, 1, 2.0, (10, 10), measured=True, preconditioning_only=True),
            _run(1, 2, 4.0, (10, 15), measured=False),
            _run(2, 3, 10.3, (15, 27), measured=True),
            _run(3, 4, 5.0, (None, 30), measured=True),
            _run(4, 6, 20.6, (30, 54.5), measured=True),
        ],
    )
    assert health._measured_runs(charge) == pytest.approx((30.0, 36.5))
    assert health._sample_kwh(charge) == pytest.approx(35.9)


@pytest.mark.parametrize(("energy", "parts"), [(0.0, None), (0.5, (0.5, 30))])
def test_measured_runs_need_some_energy(energy, parts):
    charge = _charge(1, runs=[_run(0, 1, energy, (10, 40), measured=True)])
    assert health._measured_runs(charge) == parts


def test_the_energy_of_a_sample():
    warm = _run(0, 1, 2.0, preconditioning_only=True)
    nothing = _run(1, 2, None, preconditioning_only=True)
    assert health._sample_kwh(_charge(10.0, runs=[warm, nothing])) == 8.0
    assert health._sample_kwh(_charge(None)) == 0.0
    part = _charge(10.0, late_start=True, runs=[_run(0, 1, None, measured=True), warm])
    assert health._sample_kwh(part) == 0.0


# --- hours of charging --------------------------------------------------------


@pytest.mark.parametrize(
    ("curve", "run", "seconds"),
    [
        ([[0, 10.0], [600, 0.0], [1200, 10.0]], None, 1200),
        ([[0, 10.0], [600, 0.0], [1200, 10.0]], (1200, 1800), 600),
        ([[0, 10.0], [600, 0.0], [1200, 10.0]], (0, 600), 600),
        ([[0, 10.0], [600, 0.0]], None, 600),  # stopped long before the end
        ([[0, 1.0]], None, 1800),
    ],
)
def test_the_hours_power_flowed(curve, run, seconds):
    window = None if run is None else _run(run[0] / 3600, run[1] / 3600, 1.0)
    charge = _charge(5, hours=0.5, power_curve=curve)
    assert health.charging_hours(charge, window) == pytest.approx(seconds / 3600, abs=1e-9)


def test_an_open_charge_has_no_last_stretch():
    charge = _charge(5, power_curve=[[0, 10.0], [600, 10.0]])
    charge.end = None
    assert health.charging_hours(charge) == 600 / 3600


# --- the capacity over the kilometres -----------------------------------------


def test_the_capacity_over_the_kilometres():
    charges = [
        _charge(5, (10, 15), mileage_km=100),  # no sample, and not the end of the list
        _charge(39.11, mileage_km=12345.678),
        _charge(40),  # no odometer
        _charge(45, mileage_km=12000),
        _charge(40, mileage_km=12000),
    ]
    points = [[12000, 90.0], [12000, 80.0], [12345.7, 78.2]]
    assert health.degradation_series(charges) == points
    assert health.degradation_series(charges, limit=2) == points[1:]


# --- range --------------------------------------------------------------------


def test_the_range_in_full():
    assert efficiency.real_range(
        kwh_per_100km=17.3, capacity_kwh=81.234, soc_percent=54.321, bmw_range_km=271.828
    ) == {
        "full_km": 469.6,  # 469.561
        "kwh_per_100km": 17.3,
        "capacity_kwh": 81.2,
        "soc_percent": 54.3,
        "now_km": 255.1,  # 255.070
        "bmw_km": 271.8,
        "bmw_full_km": 500.4,  # 500.411
        "vs_bmw_percent": -6.2,
    }


def test_the_range_with_only_a_battery_and_a_consumption():
    assert efficiency.real_range(kwh_per_100km=1, capacity_kwh=1) == {
        "full_km": 100.0,
        "kwh_per_100km": 1,
        "capacity_kwh": 1,
        "soc_percent": None,
        "now_km": None,
        "bmw_km": None,
        "bmw_full_km": None,
        "vs_bmw_percent": None,
    }


@pytest.mark.parametrize(
    ("soc", "now_km"), [(-0.1, None), (0, 0.0), (0.5, 2.5), (100, 500.0), (100.5, None)]
)
def test_a_charge_level_must_be_one(soc, now_km):
    found = efficiency.real_range(kwh_per_100km=16, capacity_kwh=80, soc_percent=soc)
    assert found["now_km"] == now_km


@pytest.mark.parametrize(
    ("soc", "bmw", "full"), [(20, 90, 450.0), (19.9, 90, None), (50, 0, None), (50, 0.5, 1.0)]
)
def test_bmws_full_range_needs_a_fifth_of_a_battery(soc, bmw, full):
    found = efficiency.real_range(
        kwh_per_100km=16, capacity_kwh=80, soc_percent=soc, bmw_range_km=bmw
    )
    assert found["bmw_full_km"] == full
    assert (found["bmw_km"] is None) is (bmw == 0)


# --- consumption --------------------------------------------------------------

NOW = datetime(2027, 2, 20, 12, 0, tzinfo=UTC)


def _stop(days_ago, km, energy, grid, soc=80):
    """A charge that ended so many days before NOW."""
    end = NOW - timedelta(days=days_ago)
    return models.ChargingSession(
        vin="V", start=end - timedelta(hours=2), end=end, mileage_km=km, soc_end=soc,
        energy_kwh=energy, grid_kwh=grid,
    )  # fmt: skip


RECENT = [_stop(30, 1000, 9, 10), _stop(15, 1123.4, 20, 23), _stop(1, 1300, 33, 36)]


def test_the_profile_of_a_car_in_full():
    profile = efficiency.efficiency_profile(
        RECENT,
        battery_capacity_kwh=80,
        usable_capacity_kwh=77.77,
        soc_percent=50,
        bmw_range_km=200,
        now=NOW,
        months=2,
    )
    balance = {
        "distance_km": 300.0,
        "battery_delta_kwh": 0.0,
        "soc_start": 80,
        "soc_end": 80,
        "from": "2027-01-21T12:00:00+00:00",  # thirty days ago to the second
        "to": "2027-02-19T12:00:00+00:00",
        "window_days": 30,
    }
    assert profile == {
        "status": "ok",
        "consumption": {
            **balance, "kwh_per_100km": 17.7, "source": "battery",
            "used_kwh": 53, "charged_kwh": 53,
        },
        "grid_consumption": {
            **balance, "kwh_per_100km": 19.7, "source": "grid", "used_kwh": 59, "charged_kwh": 59,
        },
        "measured_loss_percent": 10.2,
        "capacity_kwh": 77.8,
        "capacity_source": "measured",
        "range": {
            "full_km": 439.4,
            "kwh_per_100km": 17.7,
            "capacity_kwh": 77.8,
            "soc_percent": 50,
            "now_km": 219.7,
            "bmw_km": 200,
            "bmw_full_km": 400.0,
            "vs_bmw_percent": 9.8,
        },
        "trend": [
            {
                "month": "2027-02", "kwh_per_100km": 18.7, "distance_km": 176.6,
                "source": "battery",
            },
        ],
    }  # fmt: skip


def test_the_grid_looks_back_as_far_as_the_battery_did():
    """An older charge outside the 30 days must not enter the grid's figure."""
    older = _stop(60, 500, 80, 200)
    profile = efficiency.efficiency_profile([older, *RECENT], battery_capacity_kwh=80, now=NOW)
    assert profile["grid_consumption"]["distance_km"] == 300.0


def test_with_only_old_charges_both_look_at_everything():
    old = [_stop(900, 1000, 9, 10), _stop(500, 1300, 53, 59)]
    profile = efficiency.efficiency_profile(old, battery_capacity_kwh=80, now=NOW)
    assert profile["consumption"]["window_days"] is None
    assert profile["consumption"]["source"] == "battery"
    assert profile["grid_consumption"]["kwh_per_100km"] == 19.7


def test_no_loss_where_grid_and_battery_agree():
    level = [_stop(20, 1000, 9, 9), _stop(1, 1300, 53, 53)]
    profile = efficiency.efficiency_profile(level, battery_capacity_kwh=80, now=NOW)
    assert profile["grid_consumption"]["kwh_per_100km"] == 17.7
    assert profile["measured_loss_percent"] is None


def test_a_car_without_history_or_capacity():
    profile = efficiency.efficiency_profile([], now=NOW)
    assert profile == {
        "status": "not_enough_history",
        "consumption": None,
        "grid_consumption": None,
        "measured_loss_percent": None,
        "capacity_kwh": None,
        "capacity_source": None,
        "range": None,
        "trend": [],
    }


def test_the_trend_crosses_the_year_in_local_months():
    """Two charges at 23:30 UTC on the last day of a month belong to the next."""
    zone = timedelta(hours=1)

    def stop(year, month, day, km, energy):
        start = datetime(year, month, day, 23, 30, tzinfo=UTC)
        return models.ChargingSession(
            vin="V", start=start, end=start + zone, mileage_km=km, soc_end=80,
            energy_kwh=energy, grid_kwh=energy + 5,
        )  # fmt: skip

    charges = [
        stop(2026, 11, 30, 0, 10),
        stop(2026, 12, 20, 250, 50),
        stop(2026, 12, 31, 400, 10),
        stop(2027, 1, 20, 600, 32),
        stop(2027, 1, 31, 900, 10),
        stop(2027, 2, 10, 1100, 38),
    ]

    def trend(months, localize=lambda value: value + zone):
        return [
            (row["month"], row["kwh_per_100km"], row["source"])
            for row in efficiency.monthly_consumption(
                charges, battery_capacity_kwh=80, now=NOW, months=months, localize=localize
            )
        ]

    assert trend(3) == [
        ("2026-12", 20.0, "battery"),
        ("2027-01", 16.0, "battery"),
        ("2027-02", 19.0, "battery"),
    ]
    assert trend(1) == [("2027-02", 19.0, "battery")]
    assert trend(0) == []
    profile = efficiency.efficiency_profile(
        charges, battery_capacity_kwh=80, now=NOW, months=2, localize=lambda value: value + zone
    )
    assert [row["month"] for row in profile["trend"]] == ["2027-01", "2027-02"]
