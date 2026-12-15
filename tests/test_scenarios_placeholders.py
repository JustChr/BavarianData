"""BMW's "no reading" zero, run through the real coordinator.

Issue #100, a petrol MINI Countryman JCW: BMW sent the trip-end high-voltage
battery charge once, as 0, stamped six days earlier. The car has no such
battery. Shown as a battery sensor at 0 %, it read as a flat battery and raised
the user's low-battery alert. No car with that battery ends a trip at 0 %, so a
zero there is BMW's placeholder: it creates no entity, clears one that already
holds a value, and does not come back from a restart.

The battery's as-new size is the second: an i5 eDrive40 sends
``batterySizeMax`` as 0.0, shown as a battery of 0.0 kWh. Every rule below
runs for both.
"""

from __future__ import annotations

import pytest

from .conftest import load_module
from .harness import CoordinatorHarness

placeholders = load_module("placeholders")

TRIP_END_SOC = "vehicle.trip.segment.end.drivetrain.batteryManagement.hvSoc"
BATTERY_SIZE = "vehicle.drivetrain.batteryManagement.batterySizeMax"
# (descriptor, a real reading, its unit)
ZEROS = pytest.mark.parametrize(
    ("descriptor", "real", "unit"),
    [(TRIP_END_SOC, 64, "%"), (BATTERY_SIZE, 84.3, "kWh")],
    ids=["trip-end hvSoc", "batterySizeMax"],
)


@pytest.fixture
def h():
    harness = CoordinatorHarness(capacity_kwh=None)
    yield harness
    harness.close()


def _state(h: CoordinatorHarness, descriptor: str):
    return h.coordinator.get_state(h.vin, descriptor)


@ZEROS
def test_a_zero_creates_no_entity(h, descriptor, real, unit):
    h.send(10, extra={descriptor: 0}, step="a zero")

    assert _state(h, descriptor) is None
    assert descriptor not in h.coordinator.seen_descriptors(h.vin)


@ZEROS
def test_a_zero_clears_a_reading_the_entity_already_holds(h, descriptor, real, unit):
    h.send(10, extra={descriptor: real}, step="a real reading")
    assert _state(h, descriptor).value == real

    h.send(90, extra={descriptor: 0}, step="a zero")

    assert _state(h, descriptor) is not None and _state(h, descriptor).value is None


@ZEROS
def test_a_saved_zero_does_not_come_back_from_a_restart(h, descriptor, real, unit):
    # An install from before the rule saved the zero; HA hands it back as text.
    h.coordinator.restore_descriptor_state(
        h.vin, descriptor, "0.0", unit, "2026-10-06T16:08:58.089Z"
    )

    assert _state(h, descriptor) is None


@ZEROS
def test_a_real_reading_survives_a_restart(h, descriptor, real, unit):
    h.send(10, extra={descriptor: real}, step="a real reading")
    h.restart()

    assert _state(h, descriptor).value == real


def test_a_battery_without_its_size_has_no_as_new_figure(h):
    h.send(10, extra={BATTERY_SIZE: 0.0}, step="batterySizeMax 0.0")
    assert h.coordinator.battery_nominal_kwh(h.vin) is None

    h.send(20, extra={BATTERY_SIZE: 84.3}, step="batterySizeMax 84.3")
    assert h.coordinator.battery_nominal_kwh(h.vin) == 84.3


def test_the_size_entered_stands_in_while_the_car_sends_none(h):
    """#381: a car that sends 0 gets the size its owner entered under Car details."""

    h.coordinator.car_details = {h.vin: {"battery_nominal_kwh": 81.2}}
    h.send(10, extra={BATTERY_SIZE: 0.0}, step="batterySizeMax 0.0")
    assert h.coordinator.bmw_battery_nominal_kwh(h.vin) is None
    assert h.coordinator.battery_nominal_kwh(h.vin) == 81.2


def test_the_size_entered_wins_over_the_cars_own(h):
    """#472: an i3s 120Ah sends 36.7 kWh; its owner's 37.9 is what health compares with."""

    h.send(10, extra={BATTERY_SIZE: 36.7}, step="batterySizeMax 36.7")
    assert h.coordinator.battery_nominal_kwh(h.vin) == 36.7

    h.coordinator.car_details = {h.vin: {"battery_nominal_kwh": 37.9}}
    h.send(20, extra={BATTERY_SIZE: 36.7}, step="batterySizeMax 36.7 again")
    assert h.coordinator.bmw_battery_nominal_kwh(h.vin) == 36.7
    assert h.coordinator.battery_nominal_kwh(h.vin) == 37.9


@pytest.mark.parametrize("descriptor", [TRIP_END_SOC, BATTERY_SIZE])
@pytest.mark.parametrize("value", [0, 0.0, "0", "0.0"])
def test_zero_in_any_spelling_is_a_placeholder(descriptor, value):
    assert placeholders.is_placeholder(descriptor, value)


@pytest.mark.parametrize("descriptor", [TRIP_END_SOC, BATTERY_SIZE])
@pytest.mark.parametrize("value", [1, 64, "64", None, False, "", "n/a"])
def test_anything_else_is_a_reading(descriptor, value):
    assert not placeholders.is_placeholder(descriptor, value)


def test_a_zero_elsewhere_is_a_reading():
    # The rule is this one descriptor's: a 0 % live charge is real on an empty car.
    assert not placeholders.is_placeholder("vehicle.drivetrain.batteryManagement.header", 0)


# kvanbiesen#512, a BMW 120i (no hybrid): BMW sends ``-5`` for the plug-in
# hybrid's lifetime counters, every one stamped the same old day. A lifetime
# counter only ever grows, so no negative value is a measurement; HA also logs
# a warning for a negative ``total_increasing`` state.
FUEL_ENGINE_ON = "vehicle.drivetrain.fuelSystem.consumptionOverLifeTime.inChargeDepleting.referenceDistanceEngineOn"
GRID_ENGINE_OFF = (
    "vehicle.drivetrain.electricEngine.charging.consumptionOverLifeTime.engineOff.gridEnergy"
)
# #521, an iX4 50: its average electric consumption came over REST as
# -999.99976 (BMW's -1000 as a 32-bit float). No car averages below zero.
AVG_CONSUMPTION = "vehicle.drivetrain.avgElectricRangeConsumption"
NEGATIVES = pytest.mark.parametrize(
    ("descriptor", "real", "unit"),
    [
        (FUEL_ENGINE_ON, 1234.0, "km"),
        (GRID_ENGINE_OFF, 410.5, "kWh"),
        (AVG_CONSUMPTION, 18.7, None),
    ],
    ids=["fuel counter", "grid counter", "average consumption"],
)


def test_bmws_minus_thousand_is_no_average_consumption(h):
    h.send(10, extra={AVG_CONSUMPTION: -999.99976}, step="-999.99976")

    assert _state(h, AVG_CONSUMPTION) is None
    assert AVG_CONSUMPTION not in h.coordinator.seen_descriptors(h.vin)


@pytest.mark.parametrize("marker", [999.99976, 1000, 500])
def test_bmws_plus_thousand_is_no_average_consumption(h, marker):
    # #521 again: after the -1000 fix the same iX4 sent +1000 over REST.
    h.send(10, extra={AVG_CONSUMPTION: marker}, step=str(marker))

    assert _state(h, AVG_CONSUMPTION) is None
    assert AVG_CONSUMPTION not in h.coordinator.seen_descriptors(h.vin)


def test_a_held_average_consumption_clears_on_plus_thousand(h):
    h.send(10, extra={AVG_CONSUMPTION: 18.7}, step="18.7")
    assert _state(h, AVG_CONSUMPTION).value == 18.7

    h.send(10, extra={AVG_CONSUMPTION: 999.99976}, step="+1000")

    assert _state(h, AVG_CONSUMPTION).value is None


def test_a_high_but_real_average_consumption_stays(h):
    h.send(10, extra={AVG_CONSUMPTION: 499.9}, step="499.9")

    assert _state(h, AVG_CONSUMPTION).value == 499.9


@NEGATIVES
def test_a_negative_lifetime_counter_creates_no_entity(h, descriptor, real, unit):
    h.send(10, extra={descriptor: -5}, step="-5")

    assert _state(h, descriptor) is None
    assert descriptor not in h.coordinator.seen_descriptors(h.vin)


@NEGATIVES
def test_a_negative_lifetime_counter_clears_a_reading(h, descriptor, real, unit):
    h.send(10, extra={descriptor: real}, step="a real reading")
    h.send(90, extra={descriptor: -5}, step="-5")

    assert _state(h, descriptor) is not None and _state(h, descriptor).value is None


@NEGATIVES
def test_a_saved_negative_counter_does_not_come_back(h, descriptor, real, unit):
    h.coordinator.restore_descriptor_state(
        h.vin, descriptor, "-5", unit, "2026-06-29T13:36:54.132Z"
    )

    assert _state(h, descriptor) is None


@NEGATIVES
@pytest.mark.parametrize("value", [-5, -5.0, "-5", "-0.1"])
def test_a_negative_counter_in_any_spelling_is_a_placeholder(descriptor, real, unit, value):
    assert placeholders.is_placeholder(descriptor, value)


@NEGATIVES
@pytest.mark.parametrize("value", [0, 0.0, "0", 12.5, None, "n/a"])
def test_zero_and_up_are_counter_readings(descriptor, real, unit, value):
    # A new car's counter starts at 0; that one is real.
    assert not placeholders.is_placeholder(descriptor, value)


def test_every_lifetime_counter_takes_the_rule():
    meta = load_module("descriptor_metadata").DESCRIPTOR_META
    counters = {d for d, m in meta.items() if m.get("state_class") == "total_increasing"}
    assert counters, "the catalogue lost its lifetime counters"
    for descriptor in counters:
        assert placeholders.is_placeholder(descriptor, -5), descriptor


def test_a_negative_elsewhere_is_a_reading():
    # Outside temperature, a current flowing back: negatives are real there.
    assert not placeholders.is_placeholder("vehicle.drivetrain.batteryManagement.header", -5)
