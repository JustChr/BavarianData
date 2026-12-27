"""The charge level estimate step by step: what each reading changes, exactly.

``test_soc_tracking.py`` replays real charges. Here every step names all the
fields it changed, and every limit is tried on both sides, because mutation
testing showed that a field left stale or a limit off by one went unseen.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

soc = load_module("soc_tracking")

START = datetime(2026, 9, 26, 8, 0, tzinfo=UTC)


def _at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


class TwoPoints:
    """A wallbox kWh is worth two points; the car itself uses nothing."""

    def points(self, kwh: float, _hours: float) -> float:
        return 2.0 * kwh


MODEL = TwoPoints()


def _tracking(**fields):
    """A 50 kWh car charging with 5 kW (10 points an hour), 40 % at START."""
    given = {
        "max_energy_kwh": 50.0, "energy_kwh": 20.0, "last_soc_percent": 40.0,
        "last_update": START, "last_reading_stamp": START, "last_power_w": 5000.0,
        "last_power_time": START, "charging_active": True, "rate_per_hour": 10.0,
        "estimated_percent": 40.0, "last_estimate_time": START, **fields,
    }  # fmt: skip
    return soc.SocTracking(**given)


def _metered(**fields):
    """The same car on a wallbox that stood at 100 kWh at START."""
    return _tracking(**{"meter_model": MODEL, "meter_kwh": 100.0, "meter_at": START, **fields})


def _changes(tracking, step, *args, **kwargs):
    """The fields a step changed, by name, with their new values."""
    before = dict(vars(tracking))
    getattr(tracking, step)(*args, **kwargs)
    return {
        name: value
        for name, value in vars(tracking).items()
        if value != before[name] or type(value) is not type(before[name])
    }


# --- BMW's reading ------------------------------------------------------------


def test_a_reading_while_parked_sets_everything():
    tracking = soc.SocTracking(max_energy_kwh=50.0, meter_kwh=1.0, meter_at=START, meter_dip=1.0,
                               meter_dip_at=START)  # fmt: skip
    assert _changes(tracking, "update_actual_soc", 40.0, _at(1)) == {
        "energy_kwh": 20.0,
        "last_soc_percent": 40.0,
        "last_update": _at(1),
        "last_reading_stamp": _at(1),
        "reading_km_pending": True,
        "soc_before_charge": 40.0,
        "estimated_percent": 40.0,
        "last_estimate_time": _at(1),
        "meter_kwh": None,
        "meter_at": None,
        "meter_dip": None,
        "meter_dip_at": None,
    }


def test_a_reading_of_a_car_of_unknown_size_has_no_energy():
    tracking = soc.SocTracking(energy_kwh=5.0)
    assert _changes(tracking, "update_actual_soc", 40.0, _at(1))["energy_kwh"] is None


def test_a_reading_while_charging_leaves_the_level_before_it():
    tracking = _tracking(soc_before_charge=35.0)
    assert _changes(tracking, "update_actual_soc", 45.0, _at(6)) == {
        "energy_kwh": 22.5,
        "last_soc_percent": 45.0,
        "last_update": _at(6),
        "last_reading_stamp": _at(6),
        "reading_km_pending": True,
        "estimated_percent": 45.25,  # the estimate was behind: just inside the point
        "last_estimate_time": _at(6),
    }


@pytest.mark.parametrize("percent", [-0.1, 100.1])
def test_a_reading_out_of_range_is_ignored(percent):
    assert _changes(_tracking(), "update_actual_soc", percent, _at(1)) == {}


def test_the_same_reading_twice_is_one_reading():
    assert _changes(_tracking(), "update_actual_soc", 55.0, START) == {}
    assert _changes(_tracking(), "update_actual_soc", 55.0, _at(-1)) == {}
    assert _tracking(last_reading_stamp=None).last_reading_stamp is None


def test_a_reading_without_a_time_counts_as_now():
    tracking = soc.SocTracking()
    before = datetime.now(UTC)
    changed = _changes(tracking, "update_actual_soc", 40.0, None)
    assert before <= changed["last_update"] <= datetime.now(UTC)
    assert "last_reading_stamp" not in changed


@pytest.mark.parametrize(
    ("restored", "adopted_at", "moved"),
    [(True, 11, False), (True, 10, True), (False, 11, True), (True, None, True)],
)
def test_a_restored_reading_gives_way_to_a_newer_estimate(restored, adopted_at, moved):
    adopted = None if adopted_at is None else _at(adopted_at)
    tracking = _tracking(restored_estimate_at=adopted, charging_active=False)
    changed = _changes(tracking, "update_actual_soc", 60.0, _at(10), restored=restored)
    assert ("estimated_percent" in changed) is moved


def test_a_reading_is_live_unless_said_otherwise():
    tracking = _tracking(restored_estimate_at=_at(11), charging_active=False)
    assert _changes(tracking, "update_actual_soc", 60.0, _at(10))["estimated_percent"] == 60.0


@pytest.mark.parametrize(("lag_s", "moved"), [(10, True), (10.5, False)])
def test_a_reading_from_before_the_last_meter_step_is_too_old(lag_s, moved):
    tracking = _metered(meter_at=_at(10))
    stamp = _at(10) - timedelta(seconds=lag_s)
    changed = _changes(tracking, "update_actual_soc", 60.0, stamp)
    assert ("estimated_percent" in changed) is moved


@pytest.mark.parametrize(
    ("estimate", "reading", "target", "anchored"),
    [
        (50.0, 50.0, None, 50.0),  # within the point BMW rounded to: ours stays
        (50.9, 50.0, None, 50.9),
        (51.0, 50.0, None, 50.75),  # a whole point ahead
        (49.0, 50.0, None, 50.25),
        (49.0, 50.0, 50.0, 50.0),  # never past the target
        (49.0, 50.0, 50.2, 50.2),
        (52.0, 50.0, 51.0, 50.75),
        (49.0, 50.0, 49.0, 50.25),
        (99.0, 100.0, None, 100.0),
    ],
)
def test_where_a_reading_puts_the_estimate(estimate, reading, target, anchored):
    tracking = _tracking(
        estimated_percent=estimate, target_soc_percent=target, conditioning=True
    )  # conditioning: the estimate stands still meanwhile
    tracking.update_actual_soc(reading, _at(1))
    assert tracking.estimated_percent == anchored


# --- size, target, power ------------------------------------------------------


def test_the_size_of_the_battery_gives_the_reading_its_energy():
    tracking = soc.SocTracking(last_soc_percent=40.0)
    assert _changes(tracking, "update_max_energy", 80.0) == {
        "max_energy_kwh": 80.0,
        "energy_kwh": 32.0,
    }
    assert _changes(_tracking(), "update_max_energy", 100.0) == {
        "max_energy_kwh": 100.0,
        "rate_per_hour": 5.0,
    }
    assert _changes(_tracking(), "update_max_energy", 1.0)["rate_per_hour"] == 500.0


@pytest.mark.parametrize(
    ("reading", "estimate", "target", "capped"),
    [
        (40.0, 55.0, 50.0, True),
        (50.0, 55.0, 50.0, True),
        (51.0, 55.0, 50.0, False),
        (40.0, 50.0, 50.0, False),
        (40.0, None, 50.0, False),
    ],
)
def test_a_lower_target_caps_the_estimate(reading, estimate, target, capped):
    tracking = _tracking(last_soc_percent=reading, estimated_percent=estimate)
    changed = _changes(tracking, "update_target_soc", target, _at(3))
    expected = {"target_soc_percent": target}
    if capped:
        expected |= {"estimated_percent": target, "last_estimate_time": _at(3)}
    assert changed == expected


def test_a_target_without_a_time_counts_from_now():
    tracking = _tracking(estimated_percent=55.0)
    tracking.update_target_soc(50.0)
    assert (datetime.now(UTC) - tracking.last_estimate_time).total_seconds() < 60


def test_new_power_settles_the_estimate_first():
    assert _changes(_tracking(), "update_power", 2500.0, _at(6)) == {
        "last_power_w": 2500.0,
        "last_power_time": _at(6),
        "rate_per_hour": 5.0,
        "estimated_percent": 41.0,
        "last_estimate_time": _at(6),
    }
    tracking = _tracking()
    tracking.update_power(1.0, None)
    assert (datetime.now(UTC) - tracking.last_power_time).total_seconds() < 60
    assert tracking.rate_per_hour == pytest.approx(0.002)


@pytest.mark.parametrize(
    ("before", "power", "stepped"),
    [
        (5000.0, 0.0, False),
        (5000.0, 0.5, True),
        (None, 5000.0, True),
        (0.0, 5000.0, True),
        (1.0, 1.1, False),
        (8000.0, 6000.0, False),  # exactly a quarter
        (8000.0, 5999.0, True),
        (6000.0, 8001.0, True),
    ],
)
def test_a_step_in_power_restarts_the_meters_rate(before, power, stepped):
    tracking = _metered(
        last_power_w=before, meter_window_points=1.0, meter_window_hours=0.1,
        meter_rate_per_hour=9.0,
    )  # fmt: skip
    changed = _changes(tracking, "update_power", power, _at(1))
    window = {name: value for name, value in changed.items() if name.startswith("meter_")}
    assert window == (
        {
            "meter_window_points": 0.0,
            "meter_window_hours": 0.0,
            "meter_window_quick": True,
            "meter_window_skip": True,
        }
        if stepped
        else {}
    )


@pytest.mark.parametrize(
    ("before", "filed", "after"),
    [(40.0, 45.0, 45.0), (40.0, 39.0, 40.0), (None, 0.5, 0.5), (40.0, None, 40.0)],
)
def test_a_filed_charge_moves_the_level_before_the_next(before, filed, after):
    tracking = _tracking(soc_before_charge=before)
    tracking.note_charge_filed(filed)
    assert tracking.soc_before_charge == after


def test_a_restored_status_that_was_not_charging_has_no_start():
    tracking = _tracking(charging_since=START)
    assert _changes(tracking, "restore_status", "NOCHARGING", _at(1)) == {
        "charging_active": False,
        "charging_since": None,
        "rate_per_hour": None,
    }


def test_the_kilometres_since_a_reading():
    tracking = _tracking(reading_km_pending=True)
    assert tracking.driven_since_reading(1000.0) is None
    assert _changes(tracking, "anchor_reading_km", 1000.0) == {
        "reading_km": 1000.0,
        "reading_km_pending": False,
    }
    assert tracking.driven_since_reading(None) is None
    assert tracking.driven_since_reading(1000.5) == 0.5
    assert tracking.driven_since_reading(999.0) == 0.0


# --- the estimate between readings --------------------------------------------


def test_the_first_estimate_is_the_reading():
    tracking = _tracking(estimated_percent=None, last_estimate_time=None)
    assert tracking.estimate(_at(30)) == 40.0
    assert (tracking.estimated_percent, tracking.last_estimate_time) == (40.0, START)
    undated = _tracking(estimated_percent=None, last_update=None)
    undated.estimate(_at(30))
    assert undated.last_estimate_time == _at(30)
    assert soc.SocTracking().estimate(_at(30)) is None


@pytest.mark.parametrize(
    ("fields", "minutes", "estimate", "counted_to"),
    [
        ({}, 30, 45.0, 30),
        ({}, 0.01, 40.0 + 1 / 600, 0.01),
        ({}, -5, 40.0, 0),
        ({"last_estimate_time": None}, 30, 40.0, 30),
        ({"conditioning": True}, 30, 40.0, 30),
        ({"charging_active": False}, 30, 40.0, 30),
        ({"charging_since": _at(12)}, 30, 43.0, 30),
        ({"charging_since": _at(-12)}, 30, 45.0, 30),
        ({"rate_per_hour": 1.0}, 30, 40.5, 30),
        ({"rate_per_hour": 0.5}, 60, 40.5, 60),
        ({"target_soc_percent": 44.0}, 30, 44.0, 30),
        ({"target_soc_percent": 40.25, "rate_per_hour": 0.5}, 60, 40.25, 60),
        ({"target_soc_percent": 39.0}, 30, 45.0, 30),
        ({"estimated_percent": 0.0}, 30, 5.0, 30),
        ({"estimated_percent": 98.0}, 30, 100.0, 30),
        # a car that gives energy back
        ({"rate_per_hour": -10.0, "target_soc_percent": 40.0}, 30, 35.0, 30),
        ({"rate_per_hour": -10.0, "estimated_percent": 5.5}, 30, 0.5, 30),
        ({"rate_per_hour": -10.0, "estimated_percent": 3.0}, 30, 0.0, 30),
    ],
)
def test_the_estimate_moves_with_the_power(fields, minutes, estimate, counted_to):
    tracking = _tracking(**fields)
    assert tracking.estimate(_at(minutes)) == pytest.approx(estimate, abs=1e-9)
    assert tracking.last_estimate_time == _at(counted_to)


# --- the wallbox meter --------------------------------------------------------


def test_the_first_meter_reading_only_marks_the_start():
    tracking = _tracking(meter_rate_per_hour=3.0, meter_window_points=1.0)
    assert _changes(tracking, "follow_meter", 100.0, MODEL, _at(6)) == {
        "estimated_percent": 41.0,  # the power counted up to here
        "last_estimate_time": _at(6),
        "meter_model": MODEL,
        "meter_kwh": 100.0,
        "meter_at": _at(6),
        "meter_window_points": 0.0,
    }


def test_a_meter_reading_whose_time_was_lost_starts_again():
    tracking = _metered(meter_at=None)
    changed = _changes(tracking, "follow_meter", 105.0, MODEL, _at(6))
    assert (changed["meter_kwh"], changed["meter_at"]) == (105.0, _at(6))
    assert "estimated_percent" not in changed


@pytest.mark.parametrize("missing", ["meter", "model", "estimate"])
def test_without_a_meter_everything_about_it_goes(missing):
    tracking = _metered(meter_dip=99.0, meter_dip_at=START, meter_rate_per_hour=3.0,
                        meter_window_points=1.0, meter_window_hours=1.0,
                        meter_window_quick=True, meter_window_skip=True)  # fmt: skip
    if missing == "estimate":
        tracking.estimated_percent = None
    meter = None if missing == "meter" else 101.0
    model = None if missing == "model" else MODEL
    gone = {
        "last_estimate_time": _at(6),
        "meter_model": None,
        "meter_kwh": None,
        "meter_at": None,
        "meter_dip": None,
        "meter_dip_at": None,
        "meter_rate_per_hour": None,
        "meter_window_points": 0.0,
        "meter_window_hours": 0.0,
        "meter_window_quick": False,
        "meter_window_skip": False,
    }
    assert _changes(tracking, "follow_meter", meter, model, _at(6)) == gone
    del gone["last_estimate_time"]  # never followed: the power's count goes on
    never = _tracking()
    assert _changes(never, "follow_meter", None, MODEL, _at(6)) == {}


def test_a_meter_step_moves_the_estimate_and_its_rate():
    tracking = _metered()
    assert _changes(tracking, "follow_meter", 100.5, MODEL, _at(4)) == {
        "estimated_percent": 41.0,
        "last_estimate_time": _at(4),
        "meter_kwh": 100.5,
        "meter_at": _at(4),
        "meter_window_points": 1.0,
        "meter_window_hours": 4 / 60,
    }
    changed = _changes(tracking, "follow_meter", 101.0, MODEL, _at(6))
    rate = changed.pop("meter_rate_per_hour")
    assert rate == pytest.approx(20.0)
    assert changed == {
        "estimated_percent": 42.0,
        "last_estimate_time": _at(6),
        "meter_kwh": 101.0,
        "meter_at": _at(6),
        "meter_window_points": 0.0,
        "meter_window_hours": 0.0,
    }


@pytest.mark.parametrize(
    ("quick", "seconds", "known"),
    [(False, 300, True), (False, 299.95, False), (True, 60, True), (True, 59.99, False)],
)
def test_how_long_a_rate_takes(quick, seconds, known):
    tracking = _metered(meter_window_quick=quick)
    tracking.follow_meter(100.1, MODEL, START + timedelta(seconds=seconds))
    assert (tracking.meter_rate_per_hour is not None) is known
    assert tracking.meter_window_quick is (quick and not known)


def test_the_step_that_spans_a_change_in_power_is_not_a_rate():
    tracking = _metered(meter_window_skip=True)
    changed = _changes(tracking, "follow_meter", 101.0, MODEL, _at(6))
    assert changed["meter_window_skip"] is False
    assert "meter_rate_per_hour" not in changed
    assert "meter_window_points" not in changed


@pytest.mark.parametrize(
    ("step", "target", "estimate"),
    [
        (1.0, None, 42.0),
        (1.0, 41.5, 41.5),
        (1.0, 42.0, 42.0),
        (1.0, 40.0, 40.0),
        (1.0, 39.0, 42.0),
        (2.0, None, 44.0),
    ],
)
def test_a_meter_step_stops_at_the_target(step, target, estimate):
    tracking = _metered(target_soc_percent=target)
    tracking.follow_meter(100.0 + step, MODEL, _at(10))
    assert tracking.estimated_percent == estimate


def test_a_meter_step_never_passes_full():
    tracking = _metered(estimated_percent=99.0)
    tracking.follow_meter(102.0, MODEL, _at(10))
    assert tracking.estimated_percent == 100.0


@pytest.mark.parametrize(
    ("step", "minutes", "believed"),
    [(22.5, 60, True), (22.6, 60, False), (0.5, 0, True), (0.505, 0, False), (0.5, -1, True)],
)
def test_a_meter_cannot_jump_further_than_a_wallbox_delivers(step, minutes, believed):
    tracking = _metered(meter_rate_per_hour=3.0, meter_window_points=1.0)
    changed = _changes(tracking, "follow_meter", 100.0 + step, MODEL, _at(minutes))
    assert ("estimated_percent" in changed) is believed
    if not believed:
        expected = {"meter_kwh": 100.0 + step, "meter_window_points": 0.0}
        if minutes:
            expected |= {"meter_at": _at(minutes), "last_estimate_time": _at(minutes)}
        assert changed == expected  # its rate is kept


def test_energy_for_warming_moves_the_meter_but_not_the_level():
    tracking = _metered(conditioning=True, meter_rate_per_hour=3.0)
    assert _changes(tracking, "follow_meter", 101.0, MODEL, _at(6)) == {
        "last_estimate_time": _at(6),
        "meter_kwh": 101.0,
        "meter_at": _at(6),
        "meter_rate_per_hour": None,
        "meter_window_skip": True,
    }
    assert _changes(_metered(conditioning=True), "follow_meter", 100.0, MODEL, _at(6)) == {
        "last_estimate_time": _at(6)
    }


@pytest.mark.parametrize(("seconds", "idle"), [(899, False), (900, True)])
def test_a_meter_that_stands_still_for_a_quarter_of_an_hour(seconds, idle):
    tracking = _metered(meter_rate_per_hour=3.0, meter_window_points=1.0)
    now = START + timedelta(seconds=seconds)
    changed = _changes(tracking, "follow_meter", 100.0, MODEL, now)
    expected = {"last_estimate_time": now}
    if idle:
        expected |= {"meter_rate_per_hour": 0.0, "meter_window_points": 0.0}
    assert changed == expected


def test_a_meter_that_restarted_counts_from_its_new_zero():
    tracking = _metered(meter_rate_per_hour=3.0, meter_window_points=1.0)
    assert _changes(tracking, "follow_meter", 0.0, MODEL, _at(2)) == {
        "last_estimate_time": _at(2),
        "meter_dip": 0.0,
        "meter_dip_at": _at(2),
    }
    assert _changes(tracking, "follow_meter", 0.0, MODEL, _at(3)) == {"last_estimate_time": _at(3)}
    assert _changes(tracking, "follow_meter", 0.5, MODEL, _at(6)) == {
        "estimated_percent": 41.0,
        "last_estimate_time": _at(6),
        "meter_kwh": 0.5,
        "meter_at": _at(6),
        "meter_dip": None,
        "meter_dip_at": None,
        "meter_window_hours": 4 / 60,
    }


def test_an_estimate_of_another_run_brings_its_meter():
    tracking = _metered(meter_dip=99.0, meter_dip_at=START)
    assert tracking.adopt_estimate(45.0, START, meter_kwh=104.0) is False
    assert _changes(tracking, "adopt_estimate", 45.0, _at(5), meter_kwh=104.0) == {
        "estimated_percent": 45.0,
        "last_estimate_time": _at(5),
        "restored_estimate_at": _at(5),
        "meter_kwh": 104.0,
        "meter_at": _at(5),
        "meter_dip": None,
        "meter_dip_at": None,
    }


@pytest.mark.parametrize(("rate", "minutes"), [(20.0, 30.0), (0.5, 1200.0), (0.0, None)])
def test_the_minutes_left_to_the_target(rate, minutes):
    tracking = _metered(meter_rate_per_hour=rate, target_soc_percent=50.0)
    assert tracking.minutes_to_target() == minutes
