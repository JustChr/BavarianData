"""A range sent in miles reaches the sensor in kilometres (issue #62).

A UK iX1 streamed ``remainingElectricRange`` as ``miles`` while its neighbours
stayed ``km``. The sensor's unit is pinned to km by the catalogue, so the raw
number used to be shown as kilometres.

REST answers the same readings with the number as text: a UK X3 in miles sent
its odometer as ``"21295.0"`` and its range as ``"360.39"``, both ``miles``.
"""

from __future__ import annotations

import pytest

from .conftest import load_module
from .harness import CoordinatorHarness

units = load_module("units")

RANGE = "vehicle.drivetrain.electricEngine.remainingElectricRange"
LAST_RANGE = "vehicle.drivetrain.lastRemainingRange"
TOTAL_RANGE = "vehicle.drivetrain.totalRemainingRange"
ODOMETER = "vehicle.vehicle.travelledDistance"


@pytest.fixture
def h():
    harness = CoordinatorHarness()
    yield harness
    harness.close()


def _stream(h: CoordinatorHarness, data: dict, *, rest: bool = False) -> None:
    stamp = h.at(h.minute).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    payload = {path: {**body, "timestamp": stamp} for path, body in data.items()}
    message = {"vin": h.vin, "data": payload}
    if rest:
        message["source"] = "rest"
    h._run(h.coordinator.async_handle_message(message))


def test_a_range_in_miles_is_stored_in_kilometres(h) -> None:
    _stream(
        h,
        {RANGE: {"value": 100, "unit": "miles"}, LAST_RANGE: {"value": 160, "unit": "km"}},
    )
    miles = h.coordinator.get_state(h.vin, RANGE)
    assert (miles.value, miles.unit) == (160.934, "km")
    # A neighbour that already says km is left alone.
    km = h.coordinator.get_state(h.vin, LAST_RANGE)
    assert (km.value, km.unit) == (160, "km")


def test_a_rest_answer_in_miles_is_stored_in_kilometres(h) -> None:
    _stream(
        h,
        {
            ODOMETER: {"value": "21295.0", "unit": "miles"},
            TOTAL_RANGE: {"value": "360.39", "unit": "miles"},
        },
        rest=True,
    )
    odometer = h.coordinator.get_state(h.vin, ODOMETER)
    assert (odometer.value, odometer.unit) == (34270.98, "km")
    total = h.coordinator.get_state(h.vin, TOTAL_RANGE)
    assert (total.value, total.unit) == (579.991, "km")


def test_a_rest_answer_in_km_is_stored_as_a_number(h) -> None:
    # REST sends every number as text; the stream sends numbers. A reading
    # is the same value whichever way it came.
    _stream(h, {ODOMETER: {"value": "34271", "unit": "km"}}, rest=True)
    odometer = h.coordinator.get_state(h.vin, ODOMETER)
    assert (odometer.value, odometer.unit) == (34271, "km")
    assert type(odometer.value) is int


@pytest.mark.parametrize("unit", ["mi", "mile", "Miles", " MILES "])
def test_every_spelling_of_miles_converts(unit) -> None:
    assert units.miles_to_km(10, unit) == (16.093, "km")


@pytest.mark.parametrize("value", ["10", "10.0", " 10 "])
def test_a_number_sent_as_text_converts(value) -> None:
    assert units.miles_to_km(value, "miles") == (16.093, "km")


@pytest.mark.parametrize(
    "value, unit",
    [
        (10, "km"),
        ("10", "km"),
        (10, None),
        ("n/a", "miles"),
        ("-", "miles"),
        ("", "miles"),
        ("nan", "miles"),
        ("inf", "miles"),
        (float("nan"), "miles"),
        (True, "miles"),
        (None, "miles"),
        ([1], "miles"),
    ],
)
def test_anything_else_passes_through(value, unit) -> None:
    assert units.miles_to_km(value, unit) == (value, unit)
