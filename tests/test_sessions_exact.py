"""The charging session to the last digit: what is kept, and every limit.

``test_history.py`` tells the stories. Here each limit is tried on both sides,
each stored field is named, and the figures are uneven, because mutation testing
showed that a renamed key, a limit off by one or a wrong rounding went unseen.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC
import json

import pytest

from .conftest import load_module

models = load_module("history.models")
sessions = load_module("history.sessions")

START = datetime(2026, 9, 7, 20, 0, tzinfo=UTC)


def _at(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


def _session(**more):
    more.setdefault("end", _at(7200))
    return models.ChargingSession(vin="V", start=START, **more)


# --- the builder and what a restart keeps -------------------------------------


def _busy_builder():
    builder = sessions.SessionBuilder(
        "V",
        START,
        soc_start=41.5,
        target_soc=80,
        location={"zone": "zone.home"},
        location_assumed=True,
        soc_before=38.0,
    )
    builder.sample(_at(0), 7.12345)
    builder.sample(_at(30), 7.98765)
    builder.charge_method = "dc"
    builder.note_soc(55.5)
    builder.note_grid_meter(100.5)
    builder.note_grid_meter(107.25)
    builder.note_pause(61.9)
    builder.note_pause(30)
    builder.note_pause(0.5)
    return builder


STORED = {
    "vin": "V",
    "start": "2026-09-07T20:00:00+00:00",
    "soc_start": 41.5,
    "soc_end": 55.5,
    "target_soc": 80,
    "location": {"zone": "zone.home"},
    "location_assumed": True,
    "late_start": True,
    "interrupted": False,
    "peak_power_kw": 7.988,
    "charge_method": "dc",
    "curve": [[0, 7.123]],
    "interval": 60,
    "last_offset": 30,
    "last_power": 7.988,
    "last_sample_at": "2026-09-07T20:00:30+00:00",
    "grid_meter_start": 100.5,
    "grid_meter_last": 107.25,
    "meter_shared": False,
    "paused_s": 91,
}


def test_an_open_session_is_stored_field_by_field():
    assert _busy_builder().to_dict() == STORED


def test_a_restart_gives_back_every_field_and_marks_the_cut():
    restored = sessions.SessionBuilder.from_dict(json.loads(json.dumps(STORED)))
    assert restored.to_dict() == {**STORED, "interrupted": True}

    shared = sessions.SessionBuilder.from_dict({**STORED, "meter_shared": True})
    assert shared.meter_shared is True


def test_a_restart_with_next_to_nothing_stored_starts_clean():
    restored = sessions.SessionBuilder.from_dict(
        {"vin": "V", "start": STORED["start"], "interval": "often", "charge_method": "wireless"}
    )
    kept = {name: value for name, value in restored.to_dict().items() if value not in (None, [])}
    assert kept == {
        "vin": "V",
        "start": STORED["start"],
        "location_assumed": False,
        "late_start": False,
        "interrupted": True,
        "interval": 60,
        "meter_shared": False,
    }


@pytest.mark.parametrize("method", ["ac", "dc"])
def test_the_charge_method_survives_a_restart(method):
    stored = {**STORED, "charge_method": method}
    assert sessions.SessionBuilder.from_dict(stored).charge_method == method


def test_a_new_builder_knows_nothing_yet():
    fresh = sessions.SessionBuilder("V", START)
    assert fresh.location_assumed is False
    assert fresh.meter_shared is False
    assert (fresh._last_power, fresh.grid_meter_last, fresh.grid_meter_dip) == (None, None, None)


def test_a_shared_meter_forgets_its_readings_for_good():
    builder = _busy_builder()
    builder.grid_meter_dip = 90.0
    builder.note_meter_shared()
    builder.note_grid_meter(110)
    assert builder.meter_shared is True
    assert (builder.grid_meter_start, builder.grid_meter_last, builder.grid_meter_dip) == (
        None,
        None,
        None,
    )
    assert builder.metered_so_far_kwh() is None


def test_the_meter_so_far_needs_both_readings():
    builder = sessions.SessionBuilder("V", START)
    builder.grid_meter_start = 100.0
    assert builder.metered_so_far_kwh() is None


# --- the curve -----------------------------------------------------------------


def test_closing_carries_the_last_power_to_the_end():
    session = _busy_builder().close(_at(3600), energy_kwh=6.54321, reason="done")
    assert session.power_curve == [[0, 7.123], [3600, 7.988]]
    assert (session.energy_kwh, session.grid_kwh, session.grid_source) == (6.543, 6.75, "meter")


def test_closing_adds_no_second_point_at_the_same_second():
    builder = sessions.SessionBuilder("V", START)
    builder.sample(_at(0), 7.0)
    builder.sample(_at(120), 6.0)
    charge = builder.close(_at(120))
    assert charge.power_curve == [[0, 7.0], [120, 6.0]]


def test_a_charge_closed_in_its_first_seconds_keeps_one_point():
    """At offset 3 a power of 7 kW must not be mistaken for the time."""
    builder = sessions.SessionBuilder("V", START)
    builder.sample(_at(3), 1.0)
    charge = builder.close(_at(3))
    assert charge.power_curve == [[3, 1.0]]


def test_closing_without_any_sample_leaves_the_curve_empty():
    charge = sessions.SessionBuilder("V", START).close(_at(600))
    assert charge.power_curve == []


def test_a_session_whose_curve_was_lost_still_ends_with_its_last_power():
    restored = sessions.SessionBuilder.from_dict({**STORED, "curve": []})
    charge = restored.close(_at(3600))
    assert charge.power_curve == [[3600, 7.988]]


def test_a_full_curve_is_halved_and_then_sampled_half_as_often():
    builder = sessions.SessionBuilder("V", START)
    for minute in range(480):
        builder.sample(_at(60 * minute), 7.0)
    assert (len(builder._curve), builder._interval) == (480, 60)
    builder.sample(_at(60 * 480), 7.0)
    assert (len(builder._curve), builder._interval) == (241, 120)
    assert [point[0] for point in builder._curve[:3]] == [0, 120, 240]


def test_running_is_noted_forward_only():
    builder = sessions.SessionBuilder("V", START)
    builder.sample(_at(600), 7.0)
    builder.note_running(_at(300))
    assert builder.last_sample_at == _at(600)
    builder.note_running(_at(900))
    assert builder.last_sample_at == _at(900)


# --- the meter against the battery --------------------------------------------


@pytest.mark.parametrize(
    ("battery", "metered", "kept"),
    [
        (10.0, 7.5, 7.5),  # 0.9 x 10 - 1.5, just enough
        (10.0, 7.4, None),
        (10.0, 18.0, 18.0),  # 1.8 x 10, just not too much
        (10.0, 18.1, None),
        (0.2, 5.0, None),  # 0.2 kWh is enough to compare with
        (0.1, 5.0, 5.0),  # less is not
        (10.0, 11.23456, 11.235),
    ],
)
def test_the_meter_must_fit_the_battery(battery, metered, kept):
    assert sessions.measured_grid_kwh(0.0, metered, battery_kwh=battery) == kept


@pytest.mark.parametrize(("flag", "kept"), [(None, None), ("late_start", 30), ("interrupted", 30)])
def test_a_charge_seen_in_part_is_not_compared_with_its_meter(flag, kept):
    builder = sessions.SessionBuilder("V", START)
    builder.grid_meter_start, builder.grid_meter_last = 100, 130
    if flag:
        setattr(builder, flag, True)
    assert builder.measured_grid_kwh(battery_kwh=10.0) == kept
    charge = builder.close(_at(3600), energy_kwh=10.0)
    assert charge.grid_kwh == kept


@pytest.mark.parametrize(
    ("metered", "bound"),
    [(None, None), (0, None), (0.5, None), (7.35, None), (7.4, 7.4), (9.0, 9.0)],
)
def test_the_meter_bounds_the_energy_once_it_covers_the_rise(metered, bound):
    # 40 to 50.5 %, less the point BMW may have rounded, of 77.4: 7.353
    assert sessions.meter_energy_bound_kwh(metered, 40, 50.5, 77.4) == bound
    assert sessions.meter_energy_bound_kwh(metered, 40, 50.5, None) == (metered or None)


def test_a_meter_that_covers_the_rise_exactly_is_believed():
    assert sessions.meter_energy_bound_kwh(5.0, 40, 51, 50) == 5.0


@pytest.mark.parametrize("capacity", [0, -5, None])
def test_without_a_capacity_nothing_is_bounded(capacity):
    assert sessions.energy_ceiling_kwh(40, 50, capacity) is None
    assert sessions.proven_energy_kwh(40, 50, capacity) is None


def test_a_capacity_of_one_is_still_a_capacity():
    assert sessions.energy_ceiling_kwh(40, 50, 1) == pytest.approx(0.12)
    assert sessions.proven_energy_kwh(40, 50, 1) == pytest.approx(0.09)


# --- times and charge levels --------------------------------------------------


@pytest.mark.parametrize(
    ("age", "resumable"), [(-1, False), (0, True), (0.5, True), (3600, True), (3601, False)]
)
def test_how_old_an_open_session_may_be(age, resumable):
    assert sessions.open_session_is_resumable(START, _at(age)) is resumable


@pytest.mark.parametrize(("early", "belongs"), [(0, True), (120, True), (121, False)])
def test_a_charge_level_may_be_two_minutes_older_than_the_session(early, belongs):
    assert sessions.soc_is_from_session(_at(-early), START) is belongs


@pytest.mark.parametrize(("soc_start", "late"), [(43.0, False), (43.1, True), (None, False)])
def test_a_jump_of_more_than_three_points_is_a_late_start(soc_start, late):
    builder = sessions.SessionBuilder("V", START, soc_start=soc_start, soc_before=40.0)
    assert builder.late_start is late


@pytest.mark.parametrize(
    ("soc_start", "soc_end", "only_warm"),
    [(50, 50, True), (50, 51, False), (None, 50, False), (50, None, False)],
)
def test_warming_only_needs_a_level_that_is_known_not_to_have_risen(soc_start, soc_end, only_warm):
    builder = sessions.SessionBuilder("V", START, soc_start=soc_start)
    builder.preconditioning_seen = True
    charge = builder.close(_at(600), soc_end=soc_end)
    assert charge.preconditioning_only is only_warm


# --- where it charged ---------------------------------------------------------

HOME = {"latitude": 48.1, "longitude": 11.5, "radius": 100}


@pytest.mark.parametrize(
    ("home", "there"),
    [
        (HOME, True),
        (None, False),
        ({"latitude": 48.1, "longitude": 11.5}, False),
        ({**HOME, "radius": "wide"}, False),
        ({**HOME, "latitude": 48.102}, False),  # 222 m
        ({**HOME, "latitude": 48.102, "radius": 5000}, False),  # a wide zone is not the house
    ],
)
def test_who_stands_at_the_house(home, there):
    assert sessions.at_the_house(48.1, 11.5, home) is there


@pytest.mark.parametrize(
    ("location", "dropped"),
    [
        ({"zone": None}, True),
        ({"zone": None, "lat": 48.1}, False),
        ({"zone": None, "lon": 11.5}, False),
        ({"zone": "zone.home"}, False),
        (None, False),
    ],
)
def test_house_figures_leave_a_charge_that_was_elsewhere(location, dropped):
    session = _session(location=location, energy_mix={"grid": 5.0})
    assert sessions.drop_house_figures_elsewhere(session) is dropped
    assert (session.energy_mix is None) is dropped


def test_only_the_house_tariff_is_dropped():
    tariff = _session(location={"zone": None}, cost={"source": "tariff", "amount": 3})
    assert sessions.drop_house_figures_elsewhere(tariff) is True
    assert tariff.cost is None
    bmw = _session(location={"zone": None}, cost={"source": "bmw", "amount": 3})
    assert sessions.drop_house_figures_elsewhere(bmw) is False
    assert bmw.cost == {"source": "bmw", "amount": 3}


@pytest.mark.parametrize(
    ("seconds", "soc_start", "soc_end", "capacity", "fast"),
    [
        (600, 40, 45, 100, True),  # 5 kWh in ten minutes: 30 kW, both limits just met
        (599, 40, 45, 100, False),
        (600, 40, 44.9, 100, False),
        (3600, 40, 62, 100, False),  # 22 kW is still what a wallbox can do
        (3600, 40, 62.01, 100, True),
        (3600, 40, 62.01, 99.9, False),
        (3600, None, 62, 100, False),
    ],
)
def test_a_rise_too_fast_for_a_wallbox_was_fast_charging(
    seconds, soc_start, soc_end, capacity, fast
):
    session = _session(end=_at(seconds), soc_start=soc_start, soc_end=soc_end)
    assert sessions.charged_like_dc(session, capacity) is fast


def test_a_car_that_said_dc_is_filed_as_somewhere_unknown():
    session = _session(
        location={"zone": None, "unknown": True},
        location_assumed=True,
        grid_kwh=20.0,
        grid_source="meter",
        energy_mix={"grid": 20.0},
    )
    assert sessions.file_dc_without_position(session) is True
    assert session.location == {"zone": None, "unknown": True}
    assert session.location_assumed is False
    assert (session.grid_kwh, session.grid_source, session.energy_mix) == (None, None, None)


@pytest.mark.parametrize(
    ("location", "assumed", "filed"),
    [
        ({"zone": "zone.home"}, False, False),
        ({"zone": "zone.home"}, True, True),
        (None, False, True),
    ],
)
def test_a_known_place_wins_over_the_fast_charge(location, assumed, filed):
    session = _session(location=location, location_assumed=assumed, charge_method="dc")
    assert sessions.file_dc_without_position(session) is filed


# --- energy nobody billed -----------------------------------------------------


def _billed(kwh, *, metered=20.0, **cost):
    return _session(
        grid_kwh=metered,
        grid_source="meter",
        energy_mix={"grid": kwh, "solar_percent": 0},
        cost={"source": "tariff", "amount": 5.0, **cost},
    )


def test_unbilled_energy_is_flagged_with_its_amount():
    session = _billed(15.12345)
    assert sessions.flag_unbilled_meter_energy(session) is True
    assert session.cost == {
        "source": "tariff",
        "amount": 5.0,
        "partial": True,
        "unpriced_kwh": 4.877,
    }
    assert sessions.flag_unbilled_meter_energy(session) is False  # said once


def test_a_small_unpriced_part_is_not_rounded_up_to_a_kilowatt_hour():
    session = _billed(1.5, metered=2.0)
    assert sessions.flag_unbilled_meter_energy(session) is True
    assert session.cost["unpriced_kwh"] == 0.5


def test_a_larger_unpriced_amount_already_known_stays():
    session = _billed(15.0, unpriced_kwh=7.5)
    assert sessions.flag_unbilled_meter_energy(session) is True
    assert session.cost["unpriced_kwh"] == 7.5


def test_the_tolerance_itself_is_not_flagged():
    share = sessions.PARTIAL_TOLERANCE
    assert sessions.flag_unbilled_meter_energy(_billed(100 - 100 * share, metered=100.0)) is False
    assert sessions.flag_unbilled_meter_energy(_billed(99 - 100 * share, metered=100.0)) is True
