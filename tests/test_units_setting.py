"""The account's Units setting (Configure -> Units, discussion #183).

One choice per quantity -- distance, fuel, temperature, tire pressure -- each
"auto" by default, where the rules from before apply unchanged. An explicit
choice wins everywhere values are shown: the card, the settings screens, the
service calendar, the month report and Assist, and the sensors' own display
unit in Home Assistant. Nothing recorded changes: trips, the ledger and the
odometer log stay in km, and a sensor keeps its native unit, so switching never
splits a history.

The card applies the same rules in JavaScript; the Node tests at the bottom hold
it to them.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from .conftest import load_module
from .test_card_snapshots import _CARD, NODE

units = load_module("units")
const = load_module("const")


def test_everything_is_automatic_until_the_user_picks_a_unit():
    assert units.unit_choices({}) == {
        "distance": "auto",
        "fuel": "auto",
        "electric": "auto",
        "temperature": "auto",
        "pressure": "auto",
    }
    # A value a later version might drop reads as Automatic, not as an error.
    assert units.unit_choices({const.OPTION_UNIT_DISTANCE: "furlong"})["distance"] == "auto"
    stored = {
        const.OPTION_UNIT_DISTANCE: "mi",
        const.OPTION_UNIT_FUEL: "l_mpg_uk",
        const.OPTION_UNIT_ELECTRIC: "mi_kwh",
        const.OPTION_UNIT_TEMPERATURE: "f",
        const.OPTION_UNIT_PRESSURE: "psi",
    }
    assert units.unit_choices(stored) == {
        "distance": "mi",
        "fuel": "l_mpg_uk",
        "electric": "mi_kwh",
        "temperature": "f",
        "pressure": "psi",
    }


@pytest.mark.parametrize(
    ("sensors", "car", "system", "choice", "expected"),
    [
        # An explicit choice beats every automatic input.
        (["km"], "kilometers", "km", "mi", "mi"),
        (["mi"], "miles", "mi", "km", "km"),
        # Automatic (or nothing stored) is the rule from issue #126.
        (["mi"], None, "km", "auto", "mi"),
        ([], "miles", "km", None, "mi"),
        ([], None, "mi", "auto", "mi"),
        ([], None, "km", "auto", "km"),
    ],
)
def test_an_explicit_distance_wins(sensors, car, system, choice, expected):
    assert units.distance_unit(sensors, car, system, choice) == expected


@pytest.mark.parametrize(
    ("choice", "distance", "system", "expected"),
    [
        ("auto", "km", "km", "l"),  # metric
        ("auto", "mi", "km", "l_mpg_uk"),  # the UK: litres at the pump, imperial mpg
        ("auto", "mi", "mi", "gal_us"),  # US customary
        ("auto", "km", "mi", "gal_us"),
        ("l", "mi", "mi", "l"),  # an explicit choice wins
        ("gal_us", "km", "km", "gal_us"),
        ("l_mpg_uk", "km", "km", "l_mpg_uk"),
        ("km_l", "mi", "mi", "km_l"),  # km/l is only ever chosen, never automatic
        (None, "km", "km", "l"),
    ],
)
def test_fuel_follows_the_distance_unless_chosen(choice, distance, system, expected):
    assert units.fuel_unit(choice, distance, system) == expected


@pytest.mark.parametrize(
    ("choice", "distance", "expected"),
    [
        ("auto", "km", "100km"),  # the rule from before the setting
        ("auto", "mi", "100mi"),
        (None, "mi", "100mi"),
        ("km_kwh", "mi", "km_kwh"),  # an explicit choice wins over the distance
        ("mi_kwh", "km", "mi_kwh"),
        ("furlong", "km", "100km"),
    ],
)
def test_consumption_follows_the_distance_unless_chosen(choice, distance, expected):
    assert units.consumption_unit(choice, distance) == expected


@pytest.mark.parametrize(
    ("kwh_per_100km", "unit", "expected"),
    [
        (20.0, "100km", 20.0),
        (20.0, "100mi", 32.18688),  # more per longer unit
        (20.0, "km_kwh", 5.0),  # the inverse: higher is better
        (20.0, "mi_kwh", 3.106856),
        (0, "km_kwh", None),  # no consumption has no distance per kWh
        (-1, "mi_kwh", None),
        (None, "100km", None),
        ("x", "km_kwh", None),
        (True, "100km", None),
    ],
)
def test_consumption_is_converted_for_display_only(kwh_per_100km, unit, expected):
    shown = units.consumption_in(kwh_per_100km, unit)
    assert shown == (None if expected is None else pytest.approx(expected, rel=1e-6))


def test_each_sensor_kind_takes_the_unit_its_choice_names():
    choices = {"distance": "mi", "fuel": "gal_us", "temperature": "f", "pressure": "psi"}
    assert units.sensor_display_unit("distance", choices) == "mi"
    assert units.sensor_display_unit("speed", choices) == "mph"
    assert units.sensor_display_unit("volume_storage", choices) == "gal"
    assert units.sensor_display_unit("temperature", choices) == "°F"
    assert units.sensor_display_unit("pressure", choices) == "psi"
    # Home Assistant has no imperial gallon: UK fuel stays in litres on the sensor.
    assert units.sensor_display_unit("volume_storage", {"fuel": "l_mpg_uk"}) == "L"
    # km/l rates the consumption only: the tank stays in litres.
    assert units.sensor_display_unit("volume_storage", {"fuel": "km_l"}) == "L"
    # BMW's average consumption, as energy distance (D#536).
    assert units.sensor_display_unit("energy_distance", {"electric": "mi_kwh"}) == "mi/kWh"
    assert units.sensor_display_unit("energy_distance", {"electric": "km_kwh"}) == "km/kWh"
    # Home Assistant has no kWh/100 mi: Automatic leaves the sensor as BMW sent it.
    assert units.sensor_display_unit("energy_distance", {"electric": "auto"}) is None
    assert units.sensor_display_unit("energy_distance", choices) is None
    # Automatic, or a kind the setting does not cover, leaves the sensor alone.
    assert units.sensor_display_unit("distance", {"distance": "auto"}) is None
    assert units.sensor_display_unit("energy", choices) is None
    assert units.sensor_display_unit(None, choices) is None


def test_switching_back_to_automatic_takes_back_only_what_we_set():
    miles = {"distance": "mi"}
    auto = {"distance": "auto"}
    update = units.sensor_unit_update

    # Miles chosen: the sensor is set and marked as ours.
    assert update("distance", miles, None, None) == ("mi", "mi")
    # Applied already: nothing to write on the next start.
    assert update("distance", miles, "mi", "mi") is None
    # Automatic again: our unit comes off, and so does the mark.
    assert update("distance", auto, "mi", "mi") == (None, None)
    # ... unless the user picked a unit on the entity since: theirs stays.
    assert update("distance", auto, "km", "mi") == ("km", None)
    # A unit the user set before we ever touched the sensor is never undone.
    assert update("distance", auto, "mi", None) is None
    # An explicit choice wins over the user's own pick (it is the newer word).
    assert update("distance", miles, "km", None) == ("mi", "mi")
    # Kinds the setting does not cover are never touched.
    assert update("energy", miles, "Wh", None) is None


def test_only_road_distances_follow_the_distance_choice():
    miles = {"distance": "mi"}
    update = units.sensor_unit_update

    # The GPS altitude is a distance sensor in metres: miles would read 0.11.
    assert units.sensor_display_unit("distance", miles, "m") is None
    assert update("distance", miles, None, None, "m") is None
    # Set on it by an earlier build: taken back even while miles stay chosen.
    assert update("distance", miles, "mi", "mi", "m") == (None, None)
    # Road distances convert, and so do derived sensors whose unit is not known.
    assert update("distance", miles, None, None, "km") == ("mi", "mi")
    assert update("distance", miles, None, None, None) == ("mi", "mi")
    assert units.sensor_display_unit("speed", miles, "km/h") == "mph"
    assert units.sensor_display_unit("speed", miles, "m/s") is None


# --- the card applies the same rules ----------------------------------------------

_HARNESS = r"""
const fs = require("fs");
globalThis.HTMLElement = class {};
globalThis.customElements = { define() {}, get() {}, whenDefined() {} };
globalThis.window = globalThis;
console.info = () => {};
const src = fs.readFileSync(process.argv[1], "utf8");
const Card = new Function(
  src + "\nreturn [BavarianDataCard, _fuelUnitRule, _consumptionUnitRule, _consumptionIn];"
)();
const [CardClass, fuelRule, consRule, consInRule] = Card;
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const fuel = input.fuel.map(([choice, distance, system]) => fuelRule(choice, distance, system));
const card = Object.create(CardClass.prototype);
const distance = input.distance.map(([choice, system]) => {
  card._hass = {
    config: { unit_system: { length: system } },
    states: { "sensor.connection": { state: "x", attributes: { display_units: { distance: choice } } } },
    devices: {
      car: { identifiers: [["bavariandata", "WBS1"]], config_entry_id: "entry1" },
      account: { identifiers: [["bavariandata", "entry1"]], config_entry_id: "entry1" },
    },
    entities: { "sensor.connection": { platform: "bavariandata", device_id: "account" } },
  };
  return card._distUnit("car", []);
});
card._hass = { config: { unit_system: { length: "km" } }, locale: { number_format: "none" } };
const rates = (input.rates || []).map(([rate, unit]) => card._fuelRate(rate, unit));
const cons = (input.cons || []).map(([choice, dist]) => consRule(choice, dist));
const consIn = (input.consIn || []).map(([v, unit]) => {
  const n = consInRule(v, unit);
  return Number.isFinite(n) ? n : null;
});
const consShown = (input.consIn || []).map(([v, unit]) => card._cons(v, unit));
process.stdout.write(JSON.stringify({ fuel, distance, rates, cons, consIn, consShown }));
"""

FUEL_CASES = [
    [choice, distance, system]
    for choice in ("auto", "l", "km_l", "l_mpg_uk", "gal_us", None)
    for distance in ("km", "mi")
    for system in ("km", "mi")
]
DISTANCE_CASES = [[choice, system] for choice in ("auto", "km", "mi") for system in ("km", "mi")]


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_the_card_resolves_units_like_the_integration():
    result = subprocess.run(
        [NODE, "-e", _HARNESS, str(_CARD)],
        input=json.dumps({"fuel": FUEL_CASES, "distance": DISTANCE_CASES}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    card = json.loads(result.stdout)
    assert card["fuel"] == [units.fuel_unit(*case) for case in FUEL_CASES]
    # The card reads the choice off the account's connection sensor; with no
    # sensors of the car's own, Automatic falls through to the unit system.
    assert card["distance"] == [
        units.distance_unit([], None, system, choice) for choice, system in DISTANCE_CASES
    ]


# A consumption recorded in l/100 km, shown in each fuel unit. km/l and mpg grow
# as consumption falls, so none at all (or a negative) has nothing to show.
RATES = [
    ([6.7, "l"], "6.7 l/100 km"),
    ([6.7, "km_l"], "14.9 km/l"),
    ([5.0, "km_l"], "20 km/l"),
    ([6.7, "l_mpg_uk"], "42.2 mpg"),
    ([6.7, "gal_us"], "35.1 mpg"),
    ([0, "l"], "0 l/100 km"),
    ([0, "km_l"], "—"),
    ([0, "gal_us"], "—"),
    ([-1, "km_l"], "—"),
    ([None, "km_l"], "—"),
]


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_the_card_shows_consumption_in_each_fuel_unit():
    result = subprocess.run(
        [NODE, "-e", _HARNESS, str(_CARD)],
        input=json.dumps({"fuel": [], "distance": [], "rates": [case for case, _ in RATES]}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    assert json.loads(result.stdout)["rates"] == [shown for _, shown in RATES]


CONS_CASES = [
    [choice, distance] for choice in ("auto", "km_kwh", "mi_kwh", None) for distance in ("km", "mi")
]
CONS_IN = [[20.0, unit] for unit in ("100km", "100mi", "km_kwh", "mi_kwh")] + [
    [0, "km_kwh"],
    [-2, "mi_kwh"],
    [None, "mi_kwh"],
]


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_the_card_converts_consumption_like_the_integration():
    """Configure -> Units -> Electric consumption (D#536), display only."""

    result = subprocess.run(
        [NODE, "-e", _HARNESS, str(_CARD)],
        input=json.dumps({"fuel": [], "distance": [], "cons": CONS_CASES, "consIn": CONS_IN}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    card = json.loads(result.stdout)
    assert card["cons"] == [units.consumption_unit(*case) for case in CONS_CASES]
    for shown, case in zip(card["consIn"], CONS_IN, strict=True):
        expected = units.consumption_in(*case)
        assert shown == (None if expected is None else pytest.approx(expected))
    assert card["consShown"] == [
        "20 kWh/100 km",
        "32.2 kWh/100 mi",
        "5 km/kWh",
        "3.1 mi/kWh",
        "— km/kWh",
        "— mi/kWh",
        "— mi/kWh",
    ]
