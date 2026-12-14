"""The card's state-of-charge gauge must land on the high-voltage battery.

The overview's ring takes the first battery-class ``%`` sensor it finds, and a
car carries several that are not the HV state of charge: the 12 V battery
(``electricalSystem.battery.stateOfCharge``, streamed by every car) and, until
the metadata was fixed, the fuel tank (``fuelSystem.level`` -- tagged
``battery`` because its name contains ``.level``). With no preference among
them, entity-registry order decided, so a plug-in hybrid could show its tank as
its charge and a petrol car its 12 V battery.

Unlike the rest of the suite this runs the shipped card itself, under Node, on
synthetic ``hass.states`` -- picking is behaviour, and a text match would pass
on a rewrite that no longer works. Skipped where Node is not installed; GitHub's
``ubuntu-latest`` runners ship it.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from .card_source import evaluable_card

_CARD = evaluable_card()

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

# Loads the card with just enough DOM stubbed to define its classes, then runs
# the overview's entity picks without constructing an element.
_HARNESS = r"""
const fs = require("fs");
globalThis.HTMLElement = class {};
globalThis.customElements = { define() {}, get() {}, whenDefined() {} };
globalThis.window = globalThis;
console.info = () => {};  // the card's version banner would precede the JSON
const src = fs.readFileSync(process.argv[1], "utf8");
const Card = new Function(src + "\nreturn BavarianDataCard;")();
const card = Object.create(Card.prototype);
card._config = {};
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const states = input.states;
card._hass = { states };
process.stdout.write(JSON.stringify(card._overviewEntities(Object.keys(states), input.vehicle || "")));
"""

HV_SOC = "sensor.car_hv_soc"
TWELVE_VOLT = "sensor.car_12v_battery"
TANK = "sensor.car_tank_level"
ESTIMATE = "sensor.car_soc_estimate"


def _sensor(descriptor: str, *, battery: bool = True, name: str = "", state: str = "50") -> dict:
    attrs = {"descriptor": descriptor, "unit_of_measurement": "%", "friendly_name": name}
    if battery:
        attrs["device_class"] = "battery"
    return {"state": state, "attributes": attrs}


_TWELVE_VOLT = _sensor("vehicle.electricalSystem.battery.stateOfCharge", name="Battery")
# Tagged battery the way every install before the metadata fix had it: the card
# must not depend on that fix having reached the entity.
_TANK = _sensor("vehicle.drivetrain.fuelSystem.level", name="Range Tank level (%)")
_HV = _sensor("vehicle.drivetrain.batteryManagement.header", name="HV battery state of charge")
_ESTIMATE = _sensor("soc_estimate", name="State of charge estimate")


def _picks(states: dict, vehicle: str = "") -> dict:
    result = subprocess.run(
        [NODE, "-e", _HARNESS, str(_CARD)],
        input=json.dumps({"states": states, "vehicle": vehicle}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout)


def test_electric_car_gauge_skips_the_12v_battery_registered_first():
    # Dict order is registry order: the impostors come first on purpose.
    picks = _picks({TWELVE_VOLT: _TWELVE_VOLT, HV_SOC: _HV})
    assert picks.get("soc") == HV_SOC


def test_the_gauge_shows_the_estimate_so_a_silent_charge_still_climbs():
    """26 September 2026: the ring sat on BMW's 38 % while the car reached 47 %.

    BMW's measured SoC stops moving whenever the car goes quiet mid-charge; the
    integration's estimate keeps climbing, and while parked it equals the last
    reading anyway.
    """

    measured = _sensor("vehicle.drivetrain.batteryManagement.header", state="38")
    estimate = _sensor("soc_estimate", state="45.8")
    picks = _picks({TWELVE_VOLT: _TWELVE_VOLT, HV_SOC: measured, ESTIMATE: estimate})
    assert picks.get("soc") == ESTIMATE


def test_the_gauge_falls_back_to_the_measured_soc_without_an_estimate():
    estimate = _sensor("soc_estimate", state="unavailable")
    picks = _picks({TWELVE_VOLT: _TWELVE_VOLT, ESTIMATE: estimate, HV_SOC: _HV})
    assert picks.get("soc") == HV_SOC


def test_hybrid_gauge_shows_the_battery_not_the_tank():
    picks = _picks({TANK: _TANK, TWELVE_VOLT: _TWELVE_VOLT, HV_SOC: _HV})
    assert picks.get("soc") == HV_SOC


def test_combustion_car_gauge_shows_neither_tank_nor_12v_battery():
    picks = _picks({TANK: _TANK, TWELVE_VOLT: _TWELVE_VOLT, ESTIMATE: _ESTIMATE})
    assert picks.get("soc") == ESTIMATE


def test_gauge_does_not_blank_on_a_measured_soc_that_has_not_reported_yet():
    # beta.8 on the maintainer's i5: the header entity was re-enabled, had nothing
    # to restore, and the ring read "—" while the estimate held 85 %. The
    # estimate's English name says "Predicted", which the avoid-list rejects, so
    # it must still be reachable by its descriptor.
    hv_unknown = _sensor("vehicle.drivetrain.batteryManagement.header", state="unknown")
    estimate = _sensor(
        "soc_estimate", name="State Of Charge (Predicted on Integration side)", state="85.0"
    )
    picks = _picks({HV_SOC: hv_unknown, TWELVE_VOLT: _TWELVE_VOLT, ESTIMATE: estimate})
    assert picks.get("soc") == ESTIMATE


def test_gauge_binds_to_the_measured_soc_when_nothing_has_a_value():
    # A brand-new install: the ring waits on the real SoC, not the 12 V battery.
    hv_unknown = _sensor("vehicle.drivetrain.batteryManagement.header", state="unknown")
    estimate = _sensor("soc_estimate", state="unknown")
    picks = _picks({ESTIMATE: estimate, TWELVE_VOLT: _TWELVE_VOLT, HV_SOC: hv_unknown})
    assert picks.get("soc") == HV_SOC


def test_combustion_car_fallback_pick_skips_the_12v_battery():
    # With no battery-class candidate left, the keyword fallback ("charge") would
    # otherwise match "state of charge" in the 12 V battery's descriptor.
    twelve_volt = _sensor("vehicle.electricalSystem.battery.stateOfCharge", battery=False)
    tank = _sensor("vehicle.drivetrain.fuelSystem.level", battery=False)
    picks = _picks({TWELVE_VOLT: twelve_volt, TANK: tank})
    assert picks.get("soc") is None


def test_vehicle_name_does_not_hide_the_charging_sensor():
    """Issue #51: an "iX3 M Sport" lost its charging status to the avoid-list.

    The entity id and friendly name both lead with the vehicle's name, and
    "sport" contains "port" -- the avoid-list word for the charging *port*.
    """

    status = _sensor(
        "vehicle.drivetrain.electricEngine.charging.status",
        battery=False,
        name="iX3 M Sport Charging status",
        state="chargingactive",
    )
    status["attributes"].pop("unit_of_measurement")
    states = {"sensor.ix3_m_sport_charging_status": status}
    assert _picks(states, "iX3 M Sport").get("charging") == "sensor.ix3_m_sport_charging_status"


def test_charging_port_sensor_is_still_not_the_charging_status():
    port = _sensor(
        "vehicle.body.chargingPort.status", battery=False, name="Charging port status", state="x"
    )
    port["attributes"].pop("unit_of_measurement")
    assert _picks({"sensor.car_charging_port_status": port}, "Car").get("charging") is None


_TARGET = _sensor(
    "vehicle.powertrain.electric.battery.stateOfCharge.target",
    battery=False,
    name="Battery EV Target state of charge",
    state="80",
)
_TARGET_MIN = _sensor(
    "vehicle.powertrain.electric.battery.stateOfCharge.targetMin",
    battery=False,
    name="Battery EV Target state of charge (min)",
    state="20",
)
_TARGET_PRO = _sensor(
    "vehicle.powertrain.electric.battery.stateOfCharge.targetSoCForProfessionalMode",
    battery=False,
    name="Battery EV Target state of charge (professional mode)",
    state="90",
)


def test_the_minimum_charge_level_is_not_the_target():
    """Issue #519: an iX4 sent only ``targetMin``: the card showed "Target 20 %".

    That is the floor the car always charges to, not where it stops. With no
    real target, the card shows none rather than the floor.
    """

    states = {"sensor.car_target_min": _TARGET_MIN, "sensor.car_target_pro": _TARGET_PRO}
    assert _picks(states).get("target") is None


def test_the_target_wins_over_the_minimum_registered_first():
    # Dict order is registry order: the minimum comes first on purpose.
    states = {
        "sensor.car_target_min": _TARGET_MIN,
        "sensor.car_target_pro": _TARGET_PRO,
        "sensor.car_target": _TARGET,
    }
    assert _picks(states).get("target") == "sensor.car_target"
