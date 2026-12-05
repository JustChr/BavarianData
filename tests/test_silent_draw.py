"""The meter's climb between runs, read as a silent run (#369)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from .conftest import load_module

silent_draw = load_module("history.silent_draw")
SilentDraw = silent_draw.SilentDraw

T0 = datetime(2026, 12, 2, 5, 0, tzinfo=UTC)


def _at(minute: float) -> datetime:
    return T0 + timedelta(minutes=minute)


def _bill(cost, kwh, split):
    cost.add(kwh, 0.30)


def _feed(draw, *readings, soc=80.0, shares=None):
    """Readings as (minute, kWh); the runs that closed along the way."""

    closed = []
    for minute, kwh in readings:
        run = draw.observe(_at(minute), kwh, soc=soc, shares=shares, bill=_bill)
        if run is not None:
            closed.append(run)
    return closed


def test_a_climb_then_an_hour_still_is_one_run():
    draw = SilentDraw()
    closed = _feed(
        draw, (0, 100.0), (1, 100.0), (2, 100.3), (12, 100.6), (22, 100.79), (90, 100.79)
    )

    (run,) = closed
    assert run.kwh == 0.79
    assert (run.start, run.end) == (_at(1), _at(22))
    assert run.cost.as_cost()["amount"] == round(0.79 * 0.30, 2)
    assert not run.gained  # 80 -> 80: a warm-up


def test_a_meter_wobbling_in_its_last_digit_opens_nothing():
    draw = SilentDraw()
    assert _feed(draw, (0, 100.0), (1, 100.05), (2, 100.0), (90, 100.08)) == []
    assert draw.stop() is None


def test_a_slow_trickle_counts_once_it_adds_up():
    draw = SilentDraw()
    _feed(draw, (0, 100.0), (10, 100.06), (20, 100.12), (30, 100.24))
    run = draw.stop()
    assert run is not None and run.kwh == 0.24


def test_less_than_the_meters_smallest_figure_is_noise():
    draw = SilentDraw()
    assert _feed(draw, (0, 100.0), (1, 100.15), (90, 100.15)) == []


def test_a_meter_that_resets_is_measured_from_its_new_count():
    draw = SilentDraw()
    _feed(draw, (0, 100.0), (1, 0.0), (2, 0.5))
    run = draw.stop()
    assert run is not None and run.kwh == 0.5


def test_a_meter_that_dips_and_comes_back_opens_nothing():
    """Review G4: #197's go-e read 15611.155 once between two 15625.4s.

    Measured from the dip, the climb back was a 14.3 kWh run (4.29 EUR). A dip is
    held until the next reading says what it was, as a run's own meter is.
    """

    draw = SilentDraw()
    readings = (0, 15625.427), (0.5, 15625.427), (1, 15611.155), (1.5, 15625.461), (2, 15625.461)
    assert _feed(draw, *readings) == []
    assert draw.stop() is None


def test_an_unreadable_meter_changes_nothing():
    draw = SilentDraw()
    _feed(draw, (0, 100.0), (1, None), (2, 100.4))
    run = draw.stop()
    assert run is not None and run.kwh == 0.4


def test_stop_files_the_open_run_and_forgets_the_cursor():
    draw = SilentDraw()
    _feed(draw, (0, 100.0), (1, 100.5))
    assert draw.stop().kwh == 0.5
    # A fresh watch: the next reading is a baseline, not a climb.
    assert _feed(draw, (5, 200.0)) == [] and draw.stop() is None


def test_a_charge_the_car_kept_quiet_about_is_no_warm_up():
    draw = SilentDraw()
    draw.observe(_at(0), 100.0, soc=60.0, shares=None, bill=_bill)
    draw.observe(_at(1), 102.0, soc=60.0, shares=None, bill=_bill)
    draw.observe(_at(30), 110.0, soc=72.0, shares=None, bill=_bill)
    run = draw.stop()
    assert run.gained


def test_an_unknown_soc_counts_as_a_charge():
    run = silent_draw.SilentRun(
        start=_at(0), end=_at(1), kwh=1.0, cost=None, mix=None, soc_start=None, soc_end=80.0
    )
    assert run.gained


def test_the_mix_is_sampled_as_the_meter_climbs():
    draw = SilentDraw()
    _feed(draw, (0, 100.0), (1, 101.0), shares={"pv": 0.5, "grid": 0.5})
    _feed(draw, (2, 102.0), shares=None)
    run = draw.stop()
    assert run.mix.as_record() == {"pv": 0.5, "grid": 0.5, "unknown": 1.0, "solar_percent": 50.0}


def test_a_climb_right_before_the_cars_word_is_that_runs_start():
    draw = SilentDraw()
    _feed(draw, (0, 100.0), (1, 100.4))
    assert draw.climbing_since(_at(2), 120)
    assert not draw.climbing_since(_at(5), 120)
    assert not SilentDraw().climbing_since(_at(2), 120)


def test_a_warm_up_still_climbing_at_the_cars_word_is_its_own_run():
    draw = SilentDraw()
    _feed(draw, (0, 100.0), *[(minute, 100.0 + 0.04 * minute) for minute in range(1, 31)])
    assert not draw.climbing_since(_at(31), 120)
