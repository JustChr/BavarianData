"""Golden renders of every card view, for each drivetrain.

The card is the part of this integration users actually look at, and it is the
part nothing could review: a layout change is a diff in a 5,600-line template
string, and the only way to see what it did was to open Home Assistant and
squint. So every view is rendered here under Node and pinned to a snapshot,
which turns "did this move something" into a readable diff in the change
itself.

These are deliberately *not* assertions about correctness -- the behavioural
card tests next door already own that. A snapshot's job is to make an
unintended change impossible to miss, and an intended one easy to approve
(``pytest --snapshot-update``).

Two things are pinned so a re-run cannot drift:

* **The clock.** Three places in the card render relative times from
  ``Date.now()``; without freezing it the snapshots would rot daily.
* **The language.** Rendering is forced to English, as the docs screenshots are.

The drivetrain fixtures come from ``test_card_drivetrain.py`` rather than being
copied, so an electric/petrol/hybrid/unproven car means the same thing in both
files.
"""

from __future__ import annotations

import json
import re
import os
import shutil
import subprocess

import pytest

from .test_card_drivetrain import I5, M2, MINI, PHEV
from .card_source import evaluable_card
from datetime import UTC

_CARD = evaluable_card()

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

# Renders through the card's own dispatch (``_render``) rather than calling a
# view method directly, so the view-vs-cluster routing is covered too. The
# device lookup is stubbed because it needs a real Home Assistant registry.
_HARNESS = r"""
const fs = require("fs");
const FIXED = Date.parse("2026-09-09T12:00:00Z");
const RealDate = Date;
class FrozenDate extends RealDate {
  constructor(...a) { if (a.length === 0) super(FIXED); else super(...a); }
  static now() { return FIXED; }
}
globalThis.Date = FrozenDate;
globalThis.HTMLElement = class {};
globalThis.customElements = { define() {}, get() {}, whenDefined() {} };
globalThis.window = globalThis;
// Node has no Image: a picture the card preloads "loads" a tick later.
globalThis.Image = globalThis.Image || class {
  set src(url) { Promise.resolve().then(() => this.onload && this.onload()); }
};
console.info = () => {};
const src = fs.readFileSync(process.argv[1], "utf8");
const Card = new Function(src + "\nreturn BavarianDataCard;")();
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const card = Object.create(Card.prototype);
card.setConfig(input.config);
card._hass = {
  states: input.states,
  language: "en",
  locale: { language: "en" },
  devices: { device: { id: "device", name: "Car", identifiers: [["bavariandata", "WBS1"]] } },
  callService: () => new Promise(() => {}),
};
if (input.display_units || input.account) {
  // Configure -> Units (and the account's other attributes), the way the
  // integration publishes them: on the account device's connection sensor,
  // found through the car's config entry.
  card._hass.devices.device.config_entry_id = "entry1";
  card._hass.devices.account = {
    id: "account",
    name: "Account",
    identifiers: [["bavariandata", "entry1"]],
    config_entry_id: "entry1",
  };
  card._hass.entities = {
    "sensor.connection": { platform: "bavariandata", device_id: "account" },
  };
  card._hass.states = {
    ...input.states,
    "sensor.connection": {
      state: "connected",
      attributes: { display_units: input.display_units || {}, ...(input.account || {}) },
    },
  };
}
card.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
card.attachShadow = () => card.shadowRoot;
card._wireTaps = () => {};
card._styles = () => "";
card._resolveDeviceId = () => "device";
card._deviceEntities = () => Object.keys(input.states);
if (input.mileage && input.config.view === "car") {
  card._mil = { vin: "WBS1", trigger: "", data: input.mileage, loading: false };
  card._ensureMileage = () => {};
} else if (input.mileage) {
  // A view whose figures come from a service: paint it with a response, since
  // the stubbed callService never answers.
  card._mil = { vin: "WBS1", trigger: "", data: input.mileage, loading: false };
  card._render = () => { card._sig = null; card._paintMileage("device", input.unit || "km"); };
}
if (input.fuel) {
  card._fuel = { vin: "WBS1", trigger: "", data: input.fuel, loading: false };
  card._render = () => {
    card._sig = null;
    card._fuExpanded = input.refuelExpanded || null;
    card._paintFuel("device", input.unit || "km", input.fuel_unit || "l");
  };
}
if (input.places) {
  card._chgTab = "places";
  card._plc = { vin: "WBS1", trigger: "", data: input.places, loading: false };
  card._plcExpanded = input.placesExpanded || null;
  card._render = () => { card._sig = null; card._paintPlaces("device"); };
}
if (input.mapTab) card._trpTab = "map";
if (input.carWheel) card._carWheel = input.carWheel;
if (input.sessions) {
  card._chgMonth = input.month || "2026-09";
  card._chg = { vin: "WBS1", trigger: "", month: card._chgMonth, data: input.sessions, loading: false };
  card._chgExpanded = input.sessionsExpanded || null;
  card._render = () => { card._sig = null; card._paintCharging("device", Object.keys(input.states)); };
}
if (input.trips) {
  card._trp = { vin: "WBS1", trigger: "", loading: false, ...input.trips };
  card._trpExpanded = input.tripsExpanded || null;
  card._trpFilter = input.tripsFilter || null;
  card._trpEdit = input.tripsEdit || null;
  card._render = () => {
    card._sig = null;
    card._paintTrips("device", Object.keys(input.states));
  };
}
if (input.efficiency) {
  card._eff = { vin: "WBS1", trigger: "", data: input.efficiency, loading: false };
  card._render = () => { card._sig = null; card._paintEfficiency("device", input.realRange || null); };
}
// A period other than a month (D#543), and the period menu open.
if (input.period) {
  card._chgPeriod = input.period;
  card._trpPeriod = input.period;
}
if (input.periodMenu) {
  card._pdMenu = input.periodMenu.kind;
  card._pdCustom = input.periodMenu.custom ? input.periodMenu.kind : null;
}
// The Export button's menu, open.
if (input.exportMenu) card._exMenu = input.exportMenu;
// A second car of the account, for the car switch (D#542).
if (input.secondCar) {
  card._hass.devices.second = { id: "second", name: "Second car", identifiers: [["bavariandata", "WBS2"]] };
}
// A hub room is opened the way a tap opens it; the render below repeats it,
// so an error there is caught and reported like any other.
if (input.room) { try { card._enterRoom(input.room); } catch (e) {} }
let error = null;
try { card._render(); } catch (e) { error = String((e && e.message) || e); }
process.stdout.write(JSON.stringify({ html: card.shadowRoot.innerHTML, error }));
"""

# "mini" is the fourth case: a car that proves no drivetrain at all (issue
# #23), which gets its own bare overview and must never be shown a battery.
CARS = {"i5": I5, "m2": M2, "phev": PHEV, "mini": MINI}

# Every screen the card can show, addressed the way a user's YAML addresses it.
SCREENS = {
    "overview": {},
    "charging": {"view": "charging"},
    "trips": {"view": "trips"},
    "map": {"view": "map"},
    "health": {"view": "health"},
    "efficiency": {"view": "efficiency"},
    "mileage": {"view": "mileage"},
    "fuel": {"view": "fuel"},
    "equipment": {"view": "equipment"},
    "car": {"view": "car"},
    "hub": {"hub": True},
    "all": {"view": "all"},
    "glance": {"view": "glance"},
    "row": {"view": "row"},
    "garage": {"view": "garage"},
    "cluster-tire": {"cluster": "tire"},
    "cluster-closures": {"cluster": "closures"},
    "cluster-electric": {"cluster": "electric"},
}


def _render(states: dict, config: dict, **extra) -> str:
    """The card's shadow-root HTML, one tag per line so a diff reads."""

    states = {entity_id: {**st, "entity_id": entity_id} for entity_id, st in states.items()}
    result = subprocess.run(
        [NODE, "-e", _HARNESS, str(_CARD)],
        input=json.dumps({"states": states, "config": config, **extra}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
        # Times render in the machine's zone; pinned, or a snapshot taken in
        # Vienna fails on CI's UTC runner.
        env={**os.environ, "TZ": "UTC"},
    )
    payload = json.loads(result.stdout)
    assert payload["error"] is None, f"the card threw while rendering: {payload['error']}"
    return payload["html"].replace("><", ">\n<").strip()


@pytest.mark.parametrize("car", sorted(CARS))
@pytest.mark.parametrize("screen", sorted(SCREENS))
def test_the_card_renders_what_it_rendered_before(car: str, screen: str, snapshot) -> None:
    assert _render(CARS[car], SCREENS[screen]) == snapshot


@pytest.mark.parametrize("room", ["charging", "car"])
def test_a_room_opened_from_the_hub_has_a_way_back(room: str, snapshot) -> None:
    assert _render(I5, {"hub": True}, room=room) == snapshot


# What ``get_mileage_report`` answers for a car with a lease, and for one
# without an allowance whose log is three weeks old.
_MONTHS = [{"month": f"2025-{m:02d}", "km": None, "partial": False} for m in (10, 11, 12)] + [
    {"month": f"2026-{m:02d}", "km": km, "partial": m == 1 or m == 9}
    for m, km in zip(
        range(1, 10), (310, 1150, 1240, 1320, 1400, 1180, 1600, 2100, 380), strict=True
    )
]
MILEAGE = {
    "lease": {
        "odometer_km": 23412.0,
        "since": "2026-01-12",
        "this_month": {"km": 380, "partial": False},
        "this_year": {"km": 10680, "partial": True, "estimated_km": 10910},
        "km_per_day": 41.2,
        "projected_year_km": 15038,
        "months": _MONTHS,
        "allowance": {
            "kind": "lease",
            "start": "2025-09-01",
            "end": "2028-08-31",
            "allowance_km": 45000,
            "per_year_km": 15000,
            "status": "ok",
            "used_km": 23400,
            "plan_km": 24220,
            "balance_km": 820,
            "remaining_km": 21600,
            "days_left": 722,
            "km_per_day_left": 29.9,
            "projected_km": 44100,
            "projected_over_km": -900,
            # #325: the contract refunds unused km past a 500 km tolerance.
            "lease_cost": {
                "amount": -20.0,
                "currency": "EUR",
                "extra_km": 0,
                "unused_km": 400,
                "tolerance_km": 500,
                "price_per_km": 0.08,
                "refund_per_km": 0.05,
            },
        },
    },
    "young": {
        "odometer_km": 812.0,
        "since": "2026-08-20",
        "this_month": {"km": 380, "partial": False},
        "this_year": {"km": 790, "partial": True},
        "km_per_day": None,
        "projected_year_km": None,
        "months": [{"month": "2026-08", "km": 410, "partial": True}]
        + [{"month": "2026-09", "km": 380, "partial": True}],
        "allowance": None,
    },
}


@pytest.mark.parametrize("case", sorted(MILEAGE))
@pytest.mark.parametrize("unit", ["km", "mi"])
def test_the_mileage_view_with_figures(case: str, unit: str, snapshot) -> None:
    assert _render(I5, SCREENS["mileage"], mileage=MILEAGE[case], unit=unit) == snapshot


def _sensor(descriptor: str, state: str, **attrs) -> dict:
    return {"state": state, "attributes": {"descriptor": descriptor, **attrs}}


def _tire(axle: str, side: str, metric: str, state: str, descriptor: str) -> dict:
    return {
        "state": state,
        "attributes": {
            "descriptor": descriptor,
            "cluster": "tire",
            "tire_axle": axle,
            "tire_side": side,
            "tire_metric": metric,
            "unit_of_measurement": "kPa",
        },
    }


# One car with a little of everything the car view says: a door open, the rear
# right tire low, a Check Control message, a service item, battery health still
# learning and a lease.
def _busy_car() -> dict:
    states = dict(I5)
    for axle, row in (("row1", "row1"), ("row2", "row2")):
        for side in ("left", "right"):
            low = axle == "row2" and side == "right"
            base = f"vehicle.chassis.axle.{row}.wheel.{side}.tire"
            states[f"sensor.tire_{axle}_{side}"] = _tire(
                axle, side, "pressure", "220" if low else "260", f"{base}.pressure"
            )
            states[f"sensor.tire_{axle}_{side}_target"] = _tire(
                axle, side, "pressureTarget", "260", f"{base}.pressureTarget"
            )
    states["binary_sensor.door"] = _sensor(
        "vehicle.cabin.door.row1.driver.isOpen", "on", device_class="door"
    )
    states["sensor.lock"] = _sensor("vehicle.cabin.door.status", "SECURED")
    states["sensor.cc"] = _sensor(
        "vehicle.status.checkControlMessages",
        "1",
        items=[{"id": 229, "text": "Washer fluid low", "messageType": "MEDIUM"}],
        resolved=[],
    )
    states["sensor.cbs"] = _sensor(
        "vehicle.status.conditionBasedServices",
        "2",
        items=[
            # BMW's "-" is no distance, never "in 0 km".
            {
                "type": "BRAKE_FLUID",
                "title": "Brake fluid",
                "date": "2027-03",
                "unitOfLengthRemaining": "-",
                "status": "OK",
            },
            {
                "type": "VEHICLE_CHECK",
                "title": "Vehicle check",
                "date": "2027-07",
                "unitOfLengthRemaining": "14000",
                "status": "OK",
            },
        ],
    )
    states["sensor.health"] = _sensor("battery_health", "learning_3", samples=3, samples_needed=10)
    return states


def test_the_car_view_says_what_needs_you_first(snapshot) -> None:
    html = _render(_busy_car(), SCREENS["car"], mileage=MILEAGE["lease"])
    # The open door outranks the low tire and the message in the banner.
    assert "carv__banner--alert" in html
    # The drawing is the car's own silhouette, with the door lit and each
    # tire's state on its wheel; the four pressures sit at its corners.
    assert "cldiag__lit" in html and "carsvg__wheel--lit" in html
    assert html.count('data-car-wheel="') == 4
    assert 'data-car-wheel="rr"' in html
    # A line each: doors, Check Control, service, battery health, the lease.
    for line in (
        "Doors, windows, lock",
        "Washer fluid low",
        "Brake fluid",
        "in 14,000 km",
        "Learning (3/10)",
        "23,400 km of 45,000 km",
        "820 km under plan",
    ):
        assert line in html, line
    assert "in 0 km" not in html
    assert html == snapshot


def test_a_car_with_nothing_wrong_says_all_good() -> None:
    states = _busy_car()
    for key in [k for k in states if k.startswith("sensor.tire_") and not k.endswith("_target")]:
        states[key] = {**states[key], "state": "260"}
    states.pop("binary_sensor.door")
    states["sensor.cc"] = {
        **states["sensor.cc"],
        "attributes": {**states["sensor.cc"]["attributes"], "items": []},
    }
    html = _render(states, SCREENS["car"], mileage=MILEAGE["lease"])
    assert "carv__banner--ok" in html and "All good" in html


def test_a_tapped_tire_opens_its_detail() -> None:
    html = _render(_busy_car(), {**SCREENS["car"]}, mileage=MILEAGE["lease"], carWheel="rr")
    assert 'data-car-wheel="rr" aria-pressed="true"' in html
    assert 'class="carv__wheel"' in html and "wlabel" in html


# What ``get_fuel_history`` answers for a diesel with three refuels on record,
# BMW's lifetime counters among them, and for one that has never refuelled here.
FUEL = {
    "logged": {
        "refuels": [
            {
                "t": "2026-09-08T17:40:00+00:00",
                "km": 23_900.0,
                "added_l": 47.0,
                "added_percent": None,
                "after_l": 63.0,
                "after_percent": None,
                "l_per_100km": 7.1,
                "window_km": 480.0,
            },
            {
                "t": "2026-09-01T08:10:00+00:00",
                "km": 23_420.0,
                "added_l": 36.0,
                "added_percent": None,
                "after_l": 61.0,
                "after_percent": None,
                "l_per_100km": None,
                "window_km": None,
            },
        ],
        "average": {"l_per_100km": 7.1, "km": 480.0, "litres": 34.0, "windows": 1},
        "since_refuel": {"km": 120.0, "litres": 9.0, "l_per_100km": None},
        "tank": {"litres": 54.0, "percent": None, "range_km": 720.0},
        "bmw_lifetime": {"fuel_l_per_100km": 7.4, "distance_km": 23_000.0},
    },
    "empty": {
        "refuels": [],
        "average": None,
        "since_refuel": None,
        "tank": {"litres": 38.0, "percent": None, "range_km": 510.0},
        "bmw_lifetime": None,
    },
}


# Distance and fuel unit (Configure -> Units): a metric car, a UK car (miles,
# litres, imperial mpg), a US one (miles, US gallons, US mpg) and one rated in
# km/l (kilometres, litres).
FUEL_UNITS = {
    "km": ("km", "l"),
    "kml": ("km", "km_l"),
    "mi": ("mi", "l_mpg_uk"),
    "us": ("mi", "gal_us"),
}


@pytest.mark.parametrize("case", sorted(FUEL))
@pytest.mark.parametrize("unit", sorted(FUEL_UNITS))
def test_the_fuel_view_with_figures(case: str, unit: str, snapshot) -> None:
    distance, fuel = FUEL_UNITS[unit]
    assert _render(M2, SCREENS["fuel"], fuel=FUEL[case], unit=distance, fuel_unit=fuel) == snapshot


# A plug-in hybrid's efficiency view, from BMW's lifetime counters.
HYBRID_EFFICIENCY = {
    "status": "plug_in_hybrid",
    "bmw_lifetime": {
        "fuel_l_per_100km": 1.5,
        "distance_km": 20_000.0,
        "electric_kwh_per_100km": 20.0,
        "electric_km": 9_000.0,
        "grid_kwh_per_100km": 10.0,
        "electric_share_percent": 45.0,
    },
}


def test_a_hybrid_shows_bmws_lifetime_figures(snapshot) -> None:
    assert _render(PHEV, SCREENS["efficiency"], efficiency=HYBRID_EFFICIENCY) == snapshot


def _paid_refuel() -> dict:
    newest = {
        **FUEL["logged"]["refuels"][0],
        "cost": {"amount": 82.25, "currency": "EUR", "source": "user"},
        "cost_per_l": 1.75,
        "on_the_way": {
            "temp_c": 14.2,
            "temp_min_c": 8.0,
            "temp_max_c": 21.0,
            "avg_speed_kmh": 58,
        },
    }
    older = FUEL["logged"]["refuels"][1]
    return {**FUEL["logged"], "currency": "EUR", "refuels": [newest, older]}


@pytest.mark.parametrize("unit", sorted(FUEL_UNITS))
def test_an_opened_refuel_shows_its_price_and_the_drive_it_closed(unit: str, snapshot) -> None:
    """D#579: the amount paid, per liter, and how the tank was driven empty."""

    distance, volume = FUEL_UNITS[unit]
    fuel = _paid_refuel()
    opened = fuel["refuels"][0]["t"]
    html = _render(
        M2, SCREENS["fuel"], fuel=fuel, unit=distance, fuel_unit=volume, refuelExpanded=opened
    )
    price = "€6.62 per gallon" if volume == "gal_us" else "€1.75 per liter"
    assert f"€82.25 · about {price}" in html
    assert ("36 mph" if distance == "mi" else "58 km/h") in html
    assert 'value="82.25"' in html and "data-fuel-cost-clear" in html
    assert html == snapshot


def test_an_opened_refuel_without_a_cost_offers_the_field() -> None:
    fuel = _paid_refuel()
    opened = fuel["refuels"][1]["t"]
    html = _render(M2, SCREENS["fuel"], fuel=fuel, refuelExpanded=opened)
    assert f'data-fuel-cost-in="{opened}"' in html and ">EUR<" in html
    assert "data-fuel-cost-clear" not in html and "per liter" not in html


@pytest.mark.parametrize("unit", ["km", "mi"])
def test_a_charge_shows_the_drive_it_closed(unit: str) -> None:
    """D#579: distance and consumption since the last charge, weather and speed."""

    charge = {
        **_month_of_charging()[0],
        "since_last_charge": {
            "km": 164.0,
            "kwh_per_100km": 20.5,
            "temp_c": 3.0,
            "temp_min_c": -2.0,
            "temp_max_c": 8.0,
            "avg_speed_kmh": 47,
        },
    }
    shown = {
        "sessions": [charge],
        "sessionsExpanded": charge["start"],
        "display_units": UNITS[unit],
    }
    html = _render(I5, SCREENS["charging"], **shown)
    if unit == "km":
        assert "164 km · 20.5 kWh/100 km" in html and "47 km/h" in html
    else:
        assert "102 mi · 33 kWh/100 mi" in html and "29 mph" in html
    assert "3 °C (-2–8 °C)" in html

    # A plug-in hybrid or a short hop: the distance alone.
    charge["since_last_charge"] = {"km": 12.0, "kwh_per_100km": None}
    html = _render(I5, SCREENS["charging"], **shown)
    assert "Since the last charge" in html and "km/h" not in html and "mph" not in html


def test_a_kwh_is_priced_without_the_fees() -> None:
    """D#579: €23.40 with €4.50 of parking on 40 kWh is 47 cents a kWh."""

    charge = {**_month_of_charging()[0], "grid_kwh": 40.0}
    charge["cost"] = {"amount": 23.4, "currency": "EUR", "source": "user", "fees": 4.5}
    shown = {"sessions": [charge], "sessionsExpanded": charge["start"]}
    assert "€23.40 · entered · of which fees €4.50 · €0.47 per kWh" in _render(
        I5, SCREENS["charging"], **shown
    )
    charge["cost"] = {"amount": 9.0, "currency": "EUR", "source": "tariff", "partial": True}
    assert "€9.00 · at least €0.23 per kWh" in _render(I5, SCREENS["charging"], **shown)
    # Rounding decides the price of a sip: none is shown.
    charge["grid_kwh"] = 0.4
    assert "€9.00<" in _render(I5, SCREENS["charging"], **shown)


def test_the_fuel_figures_render_in_every_language() -> None:
    for case in FUEL.values():
        result = subprocess.run(
            [NODE, "-e", _EVERY_LANGUAGE, str(_CARD)],
            input=json.dumps({"states": {}, "config": SCREENS["fuel"], "fuel": case}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=60,
        )
        assert json.loads(result.stdout) == {}


def test_rendering_is_deterministic() -> None:
    """A snapshot is only worth having if a second run agrees with the first.

    The clock is frozen in the harness; this is what proves nothing else
    (ordering, an id counter, a locale default) leaks in.
    """

    first = _render(I5, SCREENS["overview"])
    second = _render(I5, SCREENS["overview"])
    assert first == second


# The snapshots above are English only, so a translated table is never rendered
# by them. This renders every screen in every language the card ships and only
# asserts that nothing throws: a locale-dependent formatter (a month label, a
# number) is the kind of thing that works in "en" and breaks in "pt".
_EVERY_LANGUAGE = _HARNESS.replace(
    "let error = null;\ntry { card._render(); } catch (e) { error = String((e && e.message) || e); }\n"
    "process.stdout.write(JSON.stringify({ html: card.shadowRoot.innerHTML, error }));",
    'const T = new Function(src + "\\nreturn TRANSLATIONS;")();\n'
    "const errors = {};\n"
    "for (const lang of Object.keys(T)) {\n"
    "  card._hass.language = lang;\n"
    "  card._hass.locale = { language: lang };\n"
    "  try { card._render(); } catch (e) { errors[lang] = String((e && e.message) || e); }\n"
    "}\n"
    "process.stdout.write(JSON.stringify(errors));",
)


def test_the_mileage_figures_render_in_every_language() -> None:
    for case in MILEAGE.values():
        result = subprocess.run(
            [NODE, "-e", _EVERY_LANGUAGE, str(_CARD)],
            input=json.dumps({"states": {}, "config": SCREENS["mileage"], "mileage": case}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=60,
        )
        assert json.loads(result.stdout) == {}


@pytest.mark.parametrize("car", sorted(CARS))
@pytest.mark.parametrize("screen", sorted(SCREENS))
def test_every_screen_renders_in_every_language(car: str, screen: str) -> None:
    assert _EVERY_LANGUAGE != _HARNESS, "the harness changed; update the replacement"
    states = {eid: {**st, "entity_id": eid} for eid, st in CARS[car].items()}
    result = subprocess.run(
        [NODE, "-e", _EVERY_LANGUAGE, str(_CARD)],
        input=json.dumps({"states": states, "config": SCREENS[screen]}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    assert json.loads(result.stdout) == {}


@pytest.mark.parametrize("screen", sorted(SCREENS))
def test_a_refused_login_says_so_on_every_screen(screen: str) -> None:
    """The car's entities are unavailable then, and carry no attributes to find."""

    html = _render(CARS["i5"], SCREENS[screen], account={"login_refused": True})
    assert "BMW refused the sign-in" in html
    assert "Settings → Devices &amp; services" in html or "Settings → Devices & services" in html


def test_a_working_login_shows_the_car() -> None:
    html = _render(CARS["i5"], SCREENS["overview"], account={"login_refused": False})
    assert "BMW refused the sign-in" not in html


# What ``get_charging_places`` answers, built by the server's own code from
# stored sessions, so the card is pinned against the real response shape.
def _places(remembered: bool) -> list:
    from datetime import datetime, timedelta

    from .conftest import load_module

    models = load_module("history.models")
    stations = load_module("history.stations")
    t0 = datetime(2026, 9, 1, 8, 0, tzinfo=UTC)

    def point(lat, lon):
        return {"lat": lat, "lon": lon} if remembered else {}

    def charge(day, location, minutes, kwh, soc, peak, **extra):
        start = t0 + timedelta(days=day)
        curve = [[0, peak * 0.9], [minutes * 20, peak], [minutes * 60, peak * 0.4]]
        return models.ChargingSession(
            vin="WBS1",
            start=start,
            end=start + timedelta(minutes=minutes),
            soc_start=soc[0],
            soc_end=soc[1],
            energy_kwh=kwh,
            peak_power_kw=peak,
            power_curve=curve,
            location=location,
            **extra,
        )

    ionity = {"zone": None, "address": "A9 Holledau", "provider": "Ionity", **point(48.6, 11.6)}
    sessions = [
        charge(0, {"zone": "Home", **point(48.1, 11.5)}, 190, 33.0, (40, 80), 11.0),
        charge(2, {"zone": "Home", **point(48.1, 11.5)}, 180, 31.0, (42, 80), 11.0),
        charge(4, ionity, 18, 42.0, (20, 60), 180.0, preconditioned=True),
        charge(6, ionity, 24, 41.0, (22, 62), 160.0, preconditioned=False),
        charge(7, {"zone": None, "address": "Rosenheim"}, 60, 10.9, (50, 64), 11.0),
        charge(8, {"zone": None}, 30, 6.0, (60, 70), 11.0),
    ]
    return stations.charging_places(sessions, home_zone="Home")


# A month of charging as ``get_charging_sessions`` answers it, built by the
# server's own model: home charges with and without the sun, one with the house
# battery, one priced partly, one away; newest first, as the service sorts them.
def _month_of_charging() -> list:
    from datetime import datetime, timedelta

    from .conftest import load_module

    models = load_module("history.models")
    t0 = datetime(2026, 9, 1, 8, 0, tzinfo=UTC)

    def charge(day, hours, kwh, soc, location, cost=None, mix=None, peak=11.0):
        start = t0 + timedelta(days=day)
        curve = [[0, 0.0], [60, peak], [hours * 3000, peak], [hours * 3600, peak * 0.3]]
        return models.ChargingSession(
            vin="WBS1",
            start=start,
            end=start + timedelta(hours=hours),
            soc_start=soc[0],
            soc_end=soc[1],
            energy_kwh=kwh,
            peak_power_kw=peak,
            power_curve=curve,
            location=location,
            cost=cost,
            energy_mix=mix,
        )

    home = {"zone": "Home"}
    eur = lambda amount, **extra: {"amount": amount, "currency": "EUR", "source": "tariff", **extra}  # noqa: E731
    sessions = [
        charge(
            0, 3, 16.4, (60, 80), home, eur(2.85), {"pv": 13.3, "grid": 3.1, "solar_percent": 81.1}
        ),
        charge(1, 2, 19.7, (45, 70), {"zone": None, "address": "A9 Holledau"}, peak=164.0),
        charge(
            3,
            2.5,
            22.6,
            (52, 80),
            home,
            eur(6.10),
            {"battery": 9.0, "grid": 13.6, "solar_percent": 0.0},
        ),
        charge(
            5,
            5.7,
            49.8,
            (18, 80),
            home,
            eur(13.45, partial=True, unpriced_kwh=2.0),
            {"battery": 14.4, "grid": 35.4, "solar_percent": 0.0},
        ),
    ]
    # As ``get_charging_sessions`` answers: with the id ``set_charge_cost`` takes.
    return [{"id": session.id, **session.to_dict()} for session in reversed(sessions)]


def test_a_month_of_charging(snapshot) -> None:
    sessions = _month_of_charging()
    html = _render(
        I5, SCREENS["charging"], sessions=sessions, sessionsExpanded=sessions[0]["start"]
    )
    # The month's figures come from its sessions, whatever month it is.
    assert "108.5" in html and "€22.40" in html
    # One charge was priced only in part: the price per kWh is a floor, and
    # says so (Chris, 2026-11-09: show it, marked, rather than hide it).
    assert re.search(r"at least €0\.\d\d per kWh", html) and "partial price" in html
    assert "Sessions, 1 away" in html
    # Where the energy came from, the away charge included.
    assert "Where it came from" in html and "PV <b>13.3</b>" in html
    # A bar per day of September, the days still to come flat.
    assert html.count("spark__bar") == 30 and "is-future" in html
    # The expanded charge carries its dashed average.
    assert "chg__chart-avg" in html
    assert html == snapshot


def test_a_charge_that_waited_for_its_start_time_counts_its_charging_time() -> None:
    """#369: plugged in at 18:20, charged from 01:00. The wait is not charging."""

    sessions = _month_of_charging()
    waited = {
        **sessions[0],
        "start": "2026-09-29T16:20:00+00:00",
        "end": "2026-09-30T03:00:00+00:00",
        "energy_kwh": 40.0,
        "paused_s": int(6.666666 * 3600),
    }
    html = _render(I5, SCREENS["charging"], sessions=[waited], sessionsExpanded=waited["start"])

    # 10 h 40 min on the clock, 6 h 40 min of it waiting: 4 h at 10 kW.
    assert re.search(r'Duration</span>\s*<span class="chg__fact-val">4 h<', html)
    assert re.search(r'Average \(dashed\)</span>\s*<span class="chg__fact-val">10 kW<', html)


def test_a_charge_takes_the_amount_paid() -> None:
    """#324: an expanded charge offers the amount paid; an entered one says so
    and can be removed, which brings back the figure it replaced."""

    sessions = _month_of_charging()
    away = next(s for s in sessions if s["location"].get("zone") is None)
    away["cost"] = {"amount": 9.87, "currency": "EUR", "source": "user"}
    html = _render(I5, SCREENS["charging"], sessions=sessions, sessionsExpanded=away["start"])
    assert f'data-cost-in="{away["id"]}"' in html and 'value="9.87"' in html
    assert "€9.87 · entered" in html and "data-cost-clear" in html

    # A charge priced by the tariff: an empty field, no Remove.
    home = sessions[0]
    html = _render(I5, SCREENS["charging"], sessions=sessions, sessionsExpanded=home["start"])
    assert 'value=""' in html and "data-cost-save" in html and "data-cost-clear" not in html
    assert "EUR" in html  # the currency the amount is in


def test_a_home_zone_with_its_own_name_is_still_home() -> None:
    """#320: Home Assistant names the home zone after the location, "Thuis" on a
    Dutch install, and the sessions store that name. The month's figures and the
    badges must read it as home, as the server, the price and the Places tab do."""

    sessions = _month_of_charging()
    for s in sessions:
        if s["location"].get("zone") == "Home":
            s["location"] = {**s["location"], "zone": "Thuis"}
    states = {
        **I5,
        "zone.home": {"state": "0", "attributes": {"friendly_name": "Thuis"}},
    }
    html = _render(states, SCREENS["charging"], sessions=sessions)
    assert "Sessions, 1 away" in html
    assert "PV <b>13.3</b>" in html
    assert html.count('class="chg__badge chg__badge--home"') == 3


def test_a_charge_split_by_a_restart_counts_its_gap_as_unattributed() -> None:
    """#320: a restart mid-charge leaves kWh in the charge's total that no step
    attributed (or priced). The month's bar and the charge's own breakdown count
    them as unattributed, so both add up to what was charged, and the charge
    says a restart happened."""

    sessions = _month_of_charging()
    split = next(s for s in sessions if s["energy_kwh"] == 49.8)
    split["energy_mix"] = {"grid": 20.0, "unknown": 5.0, "solar_percent": 0.0}
    split["interrupted"] = True
    html = _render(I5, SCREENS["charging"], sessions=sessions, sessionsExpanded=split["start"])
    # 5.0 measured as unknown plus the 24.8 kWh no step saw.
    assert "Unattributed <b>29.8</b>" in html
    assert "Grid <b>36.7</b>" in html
    assert "Grid 20 · Unattributed 29.8 kWh" in html
    assert "Home Assistant or BavarianData restarted during this charge" in html
    # Only the charge that was split says so.
    assert html.count("BavarianData restarted") == 1


def test_the_charge_in_progress_sits_on_top() -> None:
    session = {
        "state": "16.2",
        "attributes": {
            "descriptor": "charged_energy_session",
            "unit_of_measurement": "kWh",
            "last_reset": "2026-09-09T09:05:00+00:00",
            "soc_start": 41,
            "cost_so_far": 1.32,
            "currency": "EUR",
            "solar_percent": 64,
        },
    }
    charging = {
        "state": "chargingactive",
        "attributes": {"descriptor": "vehicle.drivetrain.electricEngine.charging.status"},
    }
    states = {
        **I5,
        "sensor.session": session,
        "sensor.i5_charging": {**I5["sensor.i5_charging"], **charging},
    }
    html = _render(states, SCREENS["charging"], sessions=_month_of_charging())
    assert "chg__session is-live" in html
    assert "+16.2 kWh" in html and "€1.32" in html
    # Before the first stored charge, not among them.
    assert html.index("is-live") < html.index('data-session="')


@pytest.mark.parametrize("remembered", [False, True], ids=["list", "map"])
def test_the_places_tab(remembered: bool, snapshot) -> None:
    places = _places(remembered)
    ionity = next(p for p in places if p["provider"] == "Ionity")
    assert _render(I5, SCREENS["charging"], places=places, placesExpanded=ionity["id"]) == snapshot


# A month of trips with every per-distance figure the view can show, and the
# efficiency profile of a car with enough history, rendered in kilometres and
# in miles (Configure -> Units, #183). Miles comes through the account's
# published choice, so the card's lookup is covered end to end.
TRIPS = {
    "summary": {
        "total_km": 482.0,
        "mom_delta_percent": 12.0,
        "trip_count": 2,
        "avg_consumption_kwh_per_100km": 17.2,
        "recuperation_kwh_per_100km": 3.1,
        "energy_balance": {"kwh_per_100km": 19.4, "source": "grid"},
        "split": {
            "business_km": 120.0,
            "commute_km": 300.0,
            "private_km": 62.0,
            "business_percent": 24.9,
            "commute_percent": 62.2,
            "private_percent": 12.9,
        },
    },
    "trips": [
        {
            "start": "2026-09-08T06:10:00+00:00",
            "end": "2026-09-08T06:31:00+00:00",
            "start_place": {"label": "Work"},
            "end_place": {"label": "Home"},
            "distance_km": 22.5,
            "duration_s": 1260,
            "soc_start": 74.0,
            "soc_end": 67.0,
            "energy_kwh": 5.6,
            "consumption_kwh_per_100km": 24.9,
            "classification": "commute",
            "classification_source": "auto",
            "stats": {"recuperation_kwh_per_100km": 2.4},
            "weather": {"source": "route", "temp_c": 3.4, "temp_min_c": 1.2, "temp_max_c": 5.0},
        }
    ],
    "open": None,
}

EFFICIENCY = {
    "status": "ok",
    "range": {
        "now_km": 311.0,
        "full_km": 412.0,
        "soc_percent": 75.0,
        "bmw_km": 395.0,
        "vs_bmw_percent": 4.3,
    },
    "consumption": {"kwh_per_100km": 18.2, "source": "grid", "window_days": 90},
    "grid_consumption": {"kwh_per_100km": 20.1},
    "measured_loss_percent": 9.0,
    "capacity_kwh": 75.0,
    "capacity_source": "measured",
    "cost_per_100km": 4.1,
    "currency": "EUR",
    "trend": [
        {"month": "2026-07", "kwh_per_100km": 16.4},
        {"month": "2026-08", "kwh_per_100km": 17.0},
        {"month": "2026-09", "kwh_per_100km": 18.2},
    ],
}

UNITS = {"km": None, "mi": {"distance": "mi", "fuel": "auto"}}
# Configure -> Units -> Electric consumption (D#536): distance per kWh.
CONS_UNITS = {
    **UNITS,
    "mi_kwh": {"distance": "mi", "fuel": "auto", "electric": "mi_kwh"},
    "km_kwh": {"distance": "auto", "fuel": "auto", "electric": "km_kwh"},
}

# Route weather on: consumption per outside-temperature band and the cold penalty.
BY_TEMPERATURE = {
    "status": "ok",
    "bands": [
        {"from_c": None, "to_c": 0, "trips": 2, "km": 18.0, "kwh_per_100km": None},
        {"from_c": 0, "to_c": 5, "trips": 9, "km": 240.0, "kwh_per_100km": 23.1},
        {"from_c": 5, "to_c": 10, "trips": 6, "km": 130.0, "kwh_per_100km": 20.4},
        {"from_c": 10, "to_c": 15, "trips": 0, "km": 0.0, "kwh_per_100km": None},
        {"from_c": 15, "to_c": 20, "trips": 12, "km": 410.0, "kwh_per_100km": 16.2},
        {"from_c": 20, "to_c": 25, "trips": 4, "km": 95.0, "kwh_per_100km": 15.8},
        {"from_c": 25, "to_c": None, "trips": 0, "km": 0.0, "kwh_per_100km": None},
    ],
    "cold_penalty_percent": 43,
    "cold_kwh_per_100km": 23.0,
    "mild_kwh_per_100km": 16.1,
    "trips": 33,
}

# Units for the same view in °C and in °F.
TEMP_UNITS = {"c": None, "f": {"distance": "mi", "fuel": "auto", "temperature": "f"}}


@pytest.mark.parametrize("unit", sorted(CONS_UNITS))
def test_the_trips_view_with_figures(unit: str, snapshot) -> None:
    extra = {"display_units": CONS_UNITS[unit]} if CONS_UNITS[unit] else {}
    html = _render(
        I5,
        SCREENS["trips"],
        trips=TRIPS,
        tripsExpanded=TRIPS["trips"][0]["start"],
        **extra,
    )
    assert html == snapshot
    # Recuperation stays per 100 of the distance unit: energy won back.
    assert ("kWh/100 mi" in html) == (unit in ("mi", "mi_kwh"))
    assert ("kWh/100 km" in html) == (unit in ("km", "km_kwh"))
    assert ("mi/kWh" in html) == (unit == "mi_kwh")
    assert ("km/kWh" in html) == (unit == "km_kwh")


# A fuel car's month (D#427): no kWh anywhere, the tank's fall per trip instead.
FUEL_TRIPS = {
    "summary": {"total_km": 45.0, "trip_count": 1},
    "trips": [
        {
            "start": "2026-09-08T06:10:00+00:00",
            "end": "2026-09-08T06:50:00+00:00",
            "start_place": {"label": "Home"},
            "end_place": {"label": "Work"},
            "distance_km": 45.0,
            "duration_s": 2400,
            "consumption_kwh_per_100km": None,
            "fuel_l_per_100km": 6.7,
            "classification": "commute",
            "classification_source": "auto",
            "stats": {"fuel_start_l": 50.0, "fuel_end_l": 47.0, "fuel_used_l": 3.0},
        }
    ],
    "open": None,
}


# A fuel car's trips also in km/l (Configure -> Units: Liters, km/l).
FUEL_TRIP_UNITS = {**UNITS, "kml": {"distance": "auto", "fuel": "km_l"}}


@pytest.mark.parametrize("unit", sorted(FUEL_TRIP_UNITS))
def test_a_fuel_cars_trip_shows_its_fuel(unit: str, snapshot) -> None:
    extra = {"display_units": FUEL_TRIP_UNITS[unit]} if FUEL_TRIP_UNITS[unit] else {}
    html = _render(
        M2,
        SCREENS["trips"],
        trips=FUEL_TRIPS,
        tripsExpanded=FUEL_TRIPS["trips"][0]["start"],
        **extra,
    )
    assert html == snapshot
    assert "Fuel used" in html
    assert ("6.7 l/100 km" in html) == (unit == "km")
    assert ("14.9 km/l" in html) == (unit == "kml")


def test_a_trip_type_filters_the_list() -> None:
    rows = 'class="tr__dot tr__seg--commute" title'
    assert rows in _render(I5, SCREENS["trips"], trips=TRIPS)
    # Private: none of the month's listed trips, so no rows, but the summary stays.
    html = _render(I5, SCREENS["trips"], trips=TRIPS, tripsFilter="private")
    assert rows not in html and "tr__review" in html
    assert 'data-trip-filter="private" aria-pressed="true"' in html


# The month above with a second drive after the first, itself merged before.
TWO_TRIPS = {
    **TRIPS,
    "trips": [
        {
            **TRIPS["trips"][0],
            "start": "2026-09-08T07:05:00+00:00",
            "end": "2026-09-08T07:20:00+00:00",
            "start_place": {"label": "Home"},
            "end_place": {"label": "Shop"},
            "merged_from": 3,
        },
        TRIPS["trips"][0],
    ],
}


def _edit(sel: int, **fields) -> dict:
    picked = [trip["start"] for trip in TWO_TRIPS["trips"][:sel]]
    return {"sel": picked, "ask": None, "busy": False, "check": None, **fields}


def _merge_answer() -> dict:
    last, first = TWO_TRIPS["trips"]
    merged = {**first, "end": last["end"], "end_place": last["end_place"], "merged_from": 2}
    return {"key": f"{first['start']}|{last['start']}", "trip": merged, "reason": None}


@pytest.mark.parametrize("what", ["nothing", "one", "two", "merge", "delete"])
def test_editing_the_trips(what: str, snapshot) -> None:
    edit = {
        "nothing": lambda: _edit(0),
        "one": lambda: _edit(1),
        "two": lambda: _edit(2, check=_merge_answer()),
        "merge": lambda: _edit(2, check=_merge_answer(), ask="merge"),
        "delete": lambda: _edit(2, ask="delete"),
    }[what]()
    html = _render(I5, SCREENS["trips"], trips=TWO_TRIPS, tripsEdit=edit)
    assert html.count('aria-checked="true"') == len(edit["sel"])
    assert html == snapshot


@pytest.mark.parametrize("view", ["trips", "charging"])
def test_the_export_menu(view: str, snapshot) -> None:
    figures = {"trips": TRIPS} if view == "trips" else {"sessions": _month_of_charging()}
    html = _render(I5, SCREENS[view], exportMenu=view, **figures)
    assert 'data-export="csv"' in html and 'data-export="html"' in html
    assert html == snapshot


def test_the_trips_view_switches_to_its_map() -> None:
    listed = _render(I5, SCREENS["trips"], trips=TRIPS)
    assert 'data-trp-tab="map"' in listed
    # The Map tab is the trip map, drawn inside the trips card under its header.
    html = _render(I5, {**SCREENS["trips"]}, mapTab=True)
    assert 'data-trp-tab="map" aria-pressed="true"' in html and "Trips" in html
    # Alone, the map view has no switch.
    assert "data-trp-tab" not in _render(I5, SCREENS["map"])


@pytest.mark.parametrize("unit", sorted(TEMP_UNITS))
def test_the_efficiency_view_by_outside_temperature(unit: str, snapshot) -> None:
    extra = {"display_units": TEMP_UNITS[unit]} if TEMP_UNITS[unit] else {}
    efficiency = {**EFFICIENCY, "by_temperature": BY_TEMPERATURE}
    html = _render(I5, SCREENS["efficiency"], efficiency=efficiency, **extra)
    assert html == snapshot
    assert "43% more" in html
    assert ("°F" in html) == (unit == "f")
    # The real range against the car's and against mild weather, on one scale.
    assert "The way you drive" in html and "Car&#39;s estimate" in html or "Car's estimate" in html
    assert "At 15–25 °C" in html or "At 59–77 °F" in html
    # Mild weather drawn across the temperature chart, to read each band against.
    assert "bars__line" in html


def test_today_is_marked_where_the_car_is_parked() -> None:
    """The day's reading (route weather on) lights today's band and says it;
    yesterday's is no "today"."""

    efficiency = {**EFFICIENCY, "by_temperature": BY_TEMPERATURE}

    def real_range(day: str) -> dict:
        return {
            "entity_id": "sensor.i5_real_range",
            "state": "298",
            "attributes": {
                "descriptor": "real_range",
                "outside_temp_c": 2.4,
                "outside_temp_date": day,
            },
        }

    html = _render(
        I5, SCREENS["efficiency"], efficiency=efficiency, realRange=real_range("2026-09-09")
    )
    assert html.count("bars__bar--today") == 1
    assert "Today about 2 °C where the car is" in html
    stale = _render(
        I5, SCREENS["efficiency"], efficiency=efficiency, realRange=real_range("2026-09-08")
    )
    assert "bars__bar--today" not in stale and "Today about" not in stale


def test_the_efficiency_view_waits_for_cold_and_mild_trips() -> None:
    waiting = {**BY_TEMPERATURE, "cold_penalty_percent": None, "mild_kwh_per_100km": None}
    html = _render(I5, SCREENS["efficiency"], efficiency={**EFFICIENCY, "by_temperature": waiting})
    assert "needs 100 km of trips below 5 °C" in html


@pytest.mark.parametrize("unit", sorted(CONS_UNITS))
def test_the_efficiency_view_with_figures(unit: str, snapshot) -> None:
    extra = {"display_units": CONS_UNITS[unit]} if CONS_UNITS[unit] else {}
    html = _render(I5, SCREENS["efficiency"], efficiency=EFFICIENCY, **extra)
    assert html == snapshot
    assert ("kWh/100 mi" in html) == (unit == "mi")
    assert ("kWh/100 km" in html) == (unit == "km")
    assert ("mi/kWh" in html) == (unit == "mi_kwh")
    assert ("km/kWh" in html) == (unit == "km_kwh")


# --- the period menu (D#543) ------------------------------------------------
# The clock stands at 9 September 2026.


def test_a_year_of_charging_charts_by_month(snapshot) -> None:
    html = _render(
        I5,
        SCREENS["charging"],
        sessions=_month_of_charging(),
        period={"mode": "year", "key": "2026"},
        exportMenu="charging",
    )
    assert "Per month" in html
    # A bar per month of 2026, the ones still to come flat.
    assert html.count("spark__bar") == 12 and html.count("is-future") == 3
    assert 'aria-label="Previous year"' in html
    # The printed report is a month's: a year exports as CSV only.
    assert 'data-export="csv"' in html and 'data-export="html"' not in html
    assert html == snapshot


def test_dates_of_ones_own_chart_by_day(snapshot) -> None:
    html = _render(
        I5,
        SCREENS["charging"],
        sessions=_month_of_charging(),
        period={"mode": "custom", "from": "2026-08-20", "to": "2026-09-09"},
    )
    assert html.count("spark__bar") == 21 and "is-future" not in html
    # Nothing to step to: the period is the viewer's own.
    assert "data-month-step" not in html
    assert "20 Aug – 9 Sept 2026" in html
    assert html == snapshot


def test_the_period_menu_with_its_dates(snapshot) -> None:
    html = _render(
        I5,
        SCREENS["charging"],
        sessions=_month_of_charging(),
        periodMenu={"kind": "charging", "custom": True},
    )
    assert 'aria-expanded="true"' in html
    for label in (
        "Month",
        "Year",
        "Last 12 months",
        "All time",
        "Choose dates",
        "From",
        "To",
        "Show",
    ):
        assert f">{label}<" in html or f"<span>{label}</span>" in html
    assert 'type="date"' in html
    assert html == snapshot


def test_a_period_with_no_charging_says_so() -> None:
    html = _render(I5, SCREENS["charging"], sessions=[], period={"mode": "year", "key": "2025"})
    assert "No charging in this period." in html


def test_places_over_all_time(snapshot) -> None:
    html = _render(I5, SCREENS["charging"], places=_places(False), period={"mode": "all"})
    assert ">All time<" in html and "data-month-step" not in html
    assert html == snapshot


def test_trips_over_the_last_twelve_months(snapshot) -> None:
    summary = {**TRIPS["summary"], "mom_delta_percent": None}
    html = _render(
        I5, SCREENS["trips"], trips={**TRIPS, "summary": summary}, period={"mode": "last12"}
    )
    # "This month" says the truth of a month only.
    assert "Driven" in html and "This month" not in html
    assert ">Last 12 months<" in html
    assert html == snapshot


@pytest.mark.parametrize("view", ["charging", "all"])
def test_the_car_switch_bar(view: str, snapshot) -> None:
    html = _render(I5, {"view": view, "device": "device", "car_switch": True}, secondCar=True)
    assert 'data-car-pick aria-label="Car"' in html
    assert '<option value="device" selected>Car</option>' in html
    assert ">Second car<" in html
    assert ("data-all-pick" in html) is (view == "all")
    assert html == snapshot
