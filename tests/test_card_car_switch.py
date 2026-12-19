"""The car switch (D#542): `car_switch: true` lets whoever views the card pick
another car of the account.

It is offered only with two or more cars, never on the small sizes. The bar at
the card's top holds the car picker (beside the view switcher on `view: all`);
the picked car's card is under it, configured as the card is but for that car.
Every card in a browser shares the pick, so a household member chooses their car
once.

The harness gives the card a stand-in document, child cards and local storage,
and feeds the picker's `change` the way a browser hands it to the listener on
the shadow root.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from .card_source import evaluable_card
from .test_card_drivetrain import I5

_CARD = evaluable_card()

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

_HARNESS = r"""
const fs = require("fs");
globalThis.HTMLElement = class {};
globalThis.customElements = { define() {}, get() {}, whenDefined() {} };
globalThis.window = globalThis;
console.info = () => {};
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const kept = { ...(input.stored || {}) };
globalThis.localStorage = {
  getItem: (k) => (k in kept ? kept[k] : null),
  setItem: (k, v) => { kept[k] = String(v); },
};
const children = [];
globalThis.document = {
  createElement: (tag) => {
    const child = { tag, parentNode: null, dataset: {}, configs: [], setConfig(c) { this.configs.push(c); }, set hass(_h) {} };
    children.push(child);
    return child;
  },
};
const src = fs.readFileSync(process.argv[1], "utf8");
const [Card, Editor] = new Function(src + "\nreturn [BavarianDataCard, BavarianDataCardEditor];")();
const devices = {};
for (const [id, name] of input.cars) {
  devices[id] = { id, name, config_entry_id: "entry", identifiers: [["bavariandata", "VIN" + id]] };
}
const hass = {
  states: input.states,
  entities: {},
  language: "en",
  locale: { language: "en" },
  devices,
  callService: () => new Promise(() => {}),
};

(() => {
if (input.editor) {
  const ed = Object.create(Editor.prototype);
  ed._hass = hass;
  ed._config = { type: "custom:bavariandata-card" };
  ed._form = {};
  const out = [];
  ed.dispatchEvent = (ev) => out.push(ev.detail.config);
  const schemas = [];
  for (const value of input.editor) {
    ed._valueChanged({ stopPropagation() {}, detail: { value } });
    schemas.push(ed._schema().map((s) => s.name));
  }
  process.stdout.write(JSON.stringify({ configs: out, schemas }));
  return;
}

const card = Object.create(Card.prototype);
const listeners = {};
const host = {
  appendChild(c) { c.parentNode = host; },
  removeChild(c) { c.parentNode = null; },
};
const root = {
  innerHTML: "",
  querySelectorAll: () => [],
  querySelector: (sel) => (sel === ".allview" ? host : null),
  addEventListener: (type, fn) => { listeners[type] = fn; },
};
card.shadowRoot = root;
card.attachShadow = () => root;
card._styles = () => "";
card._deviceEntities = () => Object.keys(input.states);
card._accountAttribute = () => undefined;
card.setConfig(input.config);
card.hass = hass;
const pages = [root.innerHTML];
for (const [attr, value] of input.picks || []) {
  const select = { value, hasAttribute: (a) => a === attr };
  listeners.change({ composedPath: () => [select, root, card], stopPropagation() {} });
  pages.push(root.innerHTML);
}
card.hass = hass; // a later tick
process.stdout.write(JSON.stringify({
  pages,
  kept,
  switchCars: card._switchCars(),
  children: children.map((c) => ({ configs: c.configs, mounted: c.parentNode === host })),
}));
})();
"""

TWO = [["a", "i5"], ["b", "iX1"]]


def _run(payload: dict) -> dict:
    result = subprocess.run(
        [NODE, "-e", _HARNESS, str(_CARD)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout)


def _card(config: dict, cars=TWO, **extra) -> dict:
    states = {eid: {**st, "entity_id": eid} for eid, st in I5.items()}
    return _run({"states": states, "cars": cars, "config": config, **extra})


def _cars(html: str) -> list[str]:
    m = re.search(r"<select[^>]*data-car-pick[^>]*>(.*?)</select>", html, re.S)
    return re.findall(r'<option value="(\w+)"[^>]*>([^<]*)<', m.group(1)) if m else []


def _picked_car(html: str) -> str:
    m = re.search(r"<select[^>]*data-car-pick[^>]*>(.*?)</select>", html, re.S)
    return re.search(r'<option value="(\w+)" selected>', m.group(1)).group(1)


def test_the_bar_lists_every_car_and_starts_on_the_cards_own():
    out = _card({"view": "charging", "device": "b", "car_switch": True, "page_size": 20})
    page = out["pages"][0]
    assert _cars(page) == [("a", "i5"), ("b", "iX1")]
    assert _picked_car(page) == "b"
    assert 'aria-label="Car"' in page
    # The car's card under it, as the card is configured but for the switch.
    assert out["children"] == [
        {"configs": [{"view": "charging", "device": "b", "page_size": 20}], "mounted": True}
    ]


def test_picking_a_car_shows_a_fresh_card_for_it_and_keeps_the_pick():
    out = _card(
        {"view": "trips", "vin": "VINb", "car_switch": True}, picks=[["data-car-pick", "a"]]
    )
    assert [_picked_car(page) for page in out["pages"]] == ["b", "a"]
    # A new card, so nothing the last car's views fetched shows for this one.
    assert out["children"] == [
        {"configs": [{"view": "trips", "device": "b"}], "mounted": False},
        {"configs": [{"view": "trips", "device": "a"}], "mounted": True},
    ]
    assert out["kept"] == {"bavariandata-card:car": "a"}


def test_a_reload_comes_back_to_the_car_this_browser_kept():
    out = _card({"device": "a", "car_switch": True}, stored={"bavariandata-card:car": "b"})
    assert _picked_car(out["pages"][0]) == "b"
    assert out["children"][0]["configs"] == [{"device": "b"}]


def test_a_kept_car_no_longer_in_the_account_falls_back_to_the_cards_own():
    out = _card({"device": "b", "car_switch": True}, stored={"bavariandata-card:car": "gone"})
    assert _picked_car(out["pages"][0]) == "b"


def test_view_all_puts_the_car_beside_its_view_switcher():
    out = _card(
        {"view": "all", "views": ["overview", "trips"], "car_switch": True},
        picks=[["data-all-pick", "trips"], ["data-car-pick", "b"]],
    )
    first, _, last = out["pages"]
    assert _cars(first) == [("a", "i5"), ("b", "iX1")]
    assert "data-all-pick" in first
    assert first.index("data-car-pick") < first.index("data-all-pick")
    assert _picked_car(last) == "b"
    # The viewer stays on the view they were reading, now for the other car.
    assert out["children"] == [
        {"configs": [{"device": "a"}, {"device": "a", "view": "trips"}], "mounted": False},
        {"configs": [{"view": "trips", "device": "b"}], "mounted": True},
    ]
    assert out["kept"] == {
        "bavariandata-card:all:a:overview,trips": "trips",
        "bavariandata-card:car": "b",
    }


def test_one_car_has_nothing_to_switch_to():
    out = _card({"view": "all", "car_switch": True}, cars=[["a", "i5"]])
    assert out["switchCars"] == []
    assert "data-car-pick" not in out["pages"][0]


@pytest.mark.parametrize("view", ["glance", "row", "garage"])
def test_the_small_sizes_never_switch(view):
    card = _card({"view": view, "device": "a", "car_switch": True})
    assert card["switchCars"] == []
    assert "data-car-pick" not in card["pages"][0]
    out = _editor(TWO, {"cluster": view, "car_switch": True})
    assert "car_switch" not in out["configs"][0]
    assert "car_switch" not in out["schemas"][0]


def test_without_the_setting_there_is_no_switch():
    out = _card({"view": "all", "views": ["overview"]})
    assert out["switchCars"] == []
    assert "data-car-pick" not in out["pages"][0]


def _editor(cars, *values: dict) -> dict:
    return _run({"states": {}, "cars": cars, "config": {}, "editor": list(values)})


def test_the_editor_offers_the_switch_only_with_a_second_car():
    assert "car_switch" in _editor(TWO, {"cluster": "charging"})["schemas"][0]
    assert "car_switch" not in _editor([["a", "i5"]], {"cluster": "charging"})["schemas"][0]


def test_the_editor_stores_the_switch_only_when_on():
    out = _editor(
        TWO, {"cluster": "trips", "car_switch": True}, {"cluster": "trips", "car_switch": False}
    )
    assert out["configs"] == [
        {"type": "custom:bavariandata-card", "view": "trips", "car_switch": True},
        {"type": "custom:bavariandata-card", "view": "trips"},
    ]


def test_another_car_goes_without_the_cards_own_entities():
    config = {
        "device": "a",
        "car_switch": True,
        "soc": "sensor.i5_soc",
        "title": "sensor.i5_name",
        "tiles": ["odometer", "sensor.i5_wallbox", {"entity": "sensor.x"}, "tank"],
    }
    out = _card(config, picks=[["data-car-pick", "b"], ["data-car-pick", "a"]])
    own, other, back = (child["configs"][0] for child in out["children"])
    assert own == {k: v for k, v in config.items() if k != "car_switch"}
    # The other car's own entities are found as usual; ready-made tiles stay.
    assert other == {"device": "b", "tiles": ["odometer", "tank"]}
    assert back == own
