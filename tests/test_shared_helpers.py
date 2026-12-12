"""The small helpers the review made shared (#498): each now serves several modules.

One distance formula (``geo``, review T11), one reader for a Home Assistant
state as a number (``readings.state_number``, G13), one way a record's time is
written (``readings.iso_utc``) and one stand-in for a VIN (``short_digest``).
Each had a copy per module before; a change to the one left now changes all
of its callers at once, so its contract is pinned here rather than only
through them.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from .conftest import load_module

geo = load_module("geo")
readings = load_module("readings")
privacy = load_module("diagnostics_privacy")

_VIN = "WBA00000000000001"


# ── geo ──────────────────────────────────────────────────────────────────────


def test_one_degree_of_latitude_is_about_111_km() -> None:
    assert geo.haversine_km(48.0, 11.0, 49.0, 11.0) == pytest.approx(111.2, abs=0.1)


def test_munich_to_berlin_is_the_great_circle() -> None:
    # Marienplatz to the Brandenburg Gate: 504 km as the crow flies.
    assert geo.haversine_km(48.1374, 11.5755, 52.5163, 13.3777) == pytest.approx(504, abs=1)


def test_a_distance_is_the_same_both_ways_and_zero_on_the_spot() -> None:
    there = geo.haversine_km(48.1, 11.5, 47.3, 12.9)

    assert geo.haversine_km(47.3, 12.9, 48.1, 11.5) == pytest.approx(there)
    assert geo.haversine_km(48.1, 11.5, 48.1, 11.5) == 0.0


def test_the_far_side_of_the_earth_does_not_leave_the_formula() -> None:
    # Rounding can push the haversine's root a hair over 1 at the antipode;
    # ``asin`` would raise there without the clamp.
    half_way_round = geo.haversine_km(0.0, 0.0, 0.0, 180.0)

    assert half_way_round == pytest.approx(geo.EARTH_RADIUS_KM * 3.141592653589793)


def test_metres_are_the_kilometres_times_a_thousand() -> None:
    km = geo.haversine_km(48.1, 11.5, 48.1005, 11.5)

    assert geo.distance_m(48.1, 11.5, 48.1005, 11.5) == pytest.approx(km * 1000)
    assert geo.distance_m(48.1, 11.5, 48.1005, 11.5) == pytest.approx(55.6, abs=0.1)


# ── readings.state_number ────────────────────────────────────────────────────


def _state(value: str, unit: str | None = None) -> SimpleNamespace:
    attributes = {} if unit is None else {"unit_of_measurement": unit}
    return SimpleNamespace(state=value, attributes=attributes)


@pytest.mark.parametrize("value", ["unknown", "unavailable", "", "on", "12,5", "abc"])
def test_a_state_that_is_no_number_reads_as_none(value: str) -> None:
    assert readings.state_number(_state(value)) is None


def test_no_state_at_all_reads_as_none() -> None:
    assert readings.state_number(None) is None


def test_a_number_without_conversions_is_taken_as_it_is() -> None:
    assert readings.state_number(_state("11.04", "kW")) == 11.04


_TO_KW = {"w": lambda value: value / 1000, "kw": lambda value: value}


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        ("3480", "W", 3.48),
        ("3480", " w ", 3.48),
        ("3.48", "kW", 3.48),
        # A unit nobody converts is taken as it is, and so is none.
        ("3.48", "MW", 3.48),
        ("3.48", None, 3.48),
    ],
)
def test_the_unit_picks_the_conversion_whatever_its_case(value, unit, expected) -> None:
    assert readings.state_number(_state(value, unit), _TO_KW) == pytest.approx(expected)


def test_a_unit_attribute_set_to_none_is_no_unit() -> None:
    state = SimpleNamespace(state="5", attributes={"unit_of_measurement": None})

    assert readings.state_number(state, _TO_KW) == 5.0


# ── readings.iso_utc ─────────────────────────────────────────────────────────


def test_no_time_is_written_as_none() -> None:
    assert readings.iso_utc(None) is None


def test_a_time_is_written_in_utc_whatever_zone_it_came_in() -> None:
    vienna = timezone(timedelta(hours=1))
    at = datetime(2026, 12, 12, 9, 30, tzinfo=vienna)

    assert readings.iso_utc(at) == "2026-12-12T08:30:00+00:00"
    assert readings.iso_utc(at.astimezone(UTC)) == "2026-12-12T08:30:00+00:00"


def test_what_iso_utc_writes_parse_time_reads_back() -> None:
    at = datetime(2026, 7, 1, 18, 0, 5, 250000, tzinfo=UTC)

    assert readings.parse_time(readings.iso_utc(at)) == at


# ── short_digest ─────────────────────────────────────────────────────────────


def test_a_digest_is_twelve_hex_digits_and_never_the_vin() -> None:
    digest = privacy.short_digest(_VIN)

    assert len(digest) == 12
    assert int(digest, 16) >= 0
    assert _VIN not in digest
    assert digest == privacy.short_digest(_VIN)


def test_two_cars_get_two_digests() -> None:
    assert privacy.short_digest(_VIN) != privacy.short_digest(_VIN[:-1] + "2")


def test_the_digest_is_the_start_of_the_vins_sha256() -> None:
    # Repair ids and the diagnostics' fingerprints are built from it: a change
    # orphans every repair already raised and every fingerprint a user posted.
    assert privacy.short_digest(_VIN) == hashlib.sha256(_VIN.encode()).hexdigest()[:12]
