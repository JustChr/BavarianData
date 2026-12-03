"""A DC charge with no position is filed *location unknown* (D#180, 2026-12-02)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from .conftest import load_module

models = load_module("history.models")
sessions = load_module("history.sessions")

START = datetime(2026, 11, 30, 9, 23, tzinfo=UTC)


def _charge(minutes: float, soc=(38.0, 100.0), **fields):
    record = {
        "vin": "WBY1",
        "start": START,
        "end": START + timedelta(minutes=minutes),
        "soc_start": soc[0],
        "soc_end": soc[1],
        "location": None,
        "location_assumed": True,
        "energy_mix": {"grid": 5.0, "solar_percent": 0.0},
        "cost": {"amount": 1.5, "currency": "EUR", "source": "tariff"},
    }
    record.update(fields)
    return models.ChargingSession(**record)


def test_the_cars_word_files_it_unknown_and_strips_the_house_figures():
    session = _charge(61, charge_method="dc", grid_kwh=5.0, grid_source="meter")
    assert sessions.file_dc_without_position(session)
    assert session.location == {"zone": None, "unknown": True}
    assert not session.location_assumed
    assert (session.energy_mix, session.cost, session.grid_kwh, session.grid_source) == (
        None,
        None,
        None,
        None,
    )


def test_a_charge_too_fast_for_ac_is_dc_by_its_rate():
    # 62 % of 78 kWh in 61 minutes: about 48 kW.
    assert sessions.file_dc_without_position(_charge(61), capacity_kwh=78.0)


def test_a_slow_charge_or_an_unknown_capacity_stays_home_assumed():
    assert not sessions.file_dc_without_position(_charge(600), capacity_kwh=78.0)
    assert not sessions.file_dc_without_position(_charge(61))
    assert not sessions.file_dc_without_position(_charge(61, soc=(None, 100.0)), capacity_kwh=78.0)
    assert not sessions.file_dc_without_position(
        _charge(0), capacity_kwh=78.0
    )  # no duration to divide by


def test_a_short_run_or_a_small_rise_says_nothing_by_its_rate():
    # One SoC tick in 2.5 minutes of a 105 kWh pack reads as 25 kW.
    assert not sessions.charged_like_dc(_charge(2.5, soc=(50.0, 51.0)), capacity_kwh=105.0)
    # Four points in 9 minutes: 28 kW, still too little to tell.
    assert not sessions.charged_like_dc(_charge(9, soc=(50.0, 54.0)), capacity_kwh=105.0)
    # Ten points in 12 minutes: 52 kW, a fast charge.
    assert sessions.charged_like_dc(_charge(12, soc=(50.0, 60.0)), capacity_kwh=105.0)


def test_a_charge_with_a_place_keeps_it():
    placed = _charge(61, charge_method="dc", location={"zone": "Home"}, location_assumed=False)
    assert not sessions.file_dc_without_position(placed)
    assert placed.location == {"zone": "Home"}


def test_bmws_own_cost_stays():
    session = _charge(
        61, charge_method="dc", cost={"amount": 12.0, "currency": "EUR", "source": "bmw"}
    )
    sessions.file_dc_without_position(session)
    assert session.cost == {"amount": 12.0, "currency": "EUR", "source": "bmw"}


def test_an_open_end_is_no_rate():
    assert not sessions.charged_like_dc(_charge(61, end=None), capacity_kwh=78.0)
