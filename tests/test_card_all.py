"""`view: all`: every view in one card, a switcher at its top picking which (#523).

The switcher lists the card's `views:`, or its drivetrain's usual views; the
picked view is a card of its own under it, configured as that view's `view:`
card would be. The pick is kept per browser, so a reload comes back to it.

The harness gives the card a stand-in document, child card and local storage,
and feeds the switcher's `change` the way a browser hands it to the listener on
the shadow root. The switcher's markup for each drivetrain is pinned in
test_card_snapshots.py.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from .card_source import evaluable_card
from .test_card_drivetrain import I5, M2, MINI, PHEV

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
const configs = [];
let created = 0;
const child = {
  parentNode: null,
  dataset: {},
  hassSet: 0,
  setConfig(c) { configs.push(c); },
  set hass(_h) { this.hassSet++; },
};
globalThis.document = { createElement: (tag) => { created++; child.tag = tag; return child; } };
const src = fs.readFileSync(process.argv[1], "utf8");
const [Card, Editor] = new Function(src + "\nreturn [BavarianDataCard, BavarianDataCardEditor];")();
const hass = {
  states: input.states,
  language: "en",
  locale: { language: "en" },
  devices: { device: { id: "device", name: "Car", identifiers: [["bavariandata", "WBS1"]] } },
  callService: () => new Promise(() => {}),
};

(() => {
if (input.editor) {
  Card._vehicleDevices = () => [];
  const ed = Object.create(Editor.prototype);
  ed._hass = hass;
  ed._config = { type: "custom:bavariandata-card" };
  ed._form = {};
  const out = [];
  ed.dispatchEvent = (ev) => out.push(ev.detail.config);
  for (const value of input.editor) {
    ed._valueChanged({ stopPropagation() {}, detail: { value } });
  }
  process.stdout.write(JSON.stringify({ configs: out, schema: ed._schema().map((s) => s.name) }));
  return;
}

const card = Object.create(Card.prototype);
const listeners = {};
const host = { appendChild(c) { c.parentNode = host; } };
const root = {
  innerHTML: "",
  querySelectorAll: () => [],
  querySelector: (sel) => (sel === ".allview" ? host : null),
  addEventListener: (type, fn) => { listeners[type] = fn; },
};
card.shadowRoot = root;
card.attachShadow = () => root;
card._styles = () => "";
card._resolveDeviceId = () => "device";
card._deviceEntities = () => Object.keys(input.states);
card.setConfig(input.config);
card.hass = hass;
const pages = [root.innerHTML];
for (const value of input.picks || []) {
  const select = { value, hasAttribute: (a) => a === "data-all-pick" };
  listeners.change({ composedPath: () => [select, root, card], stopPropagation() {} });
  pages.push(root.innerHTML);
}
card.hass = hass; // a later tick
process.stdout.write(JSON.stringify({ pages, configs, created, kept, hassSet: child.hassSet, tag: child.tag, size: card.getCardSize() }));
})();
"""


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


def _card(states: dict, config: dict, **extra) -> dict:
    states = {eid: {**st, "entity_id": eid} for eid, st in states.items()}
    return _run({"states": states, "config": {"view": "all", **config}, **extra})


def _listed(html: str) -> list[str]:
    return re.findall(r'<option value="([\w-]+)"', html)


def _picked(html: str) -> str:
    return re.search(r'<option value="([\w-]+)" selected>', html).group(1)


@pytest.mark.parametrize(
    ("car", "views"),
    [
        (I5, ["overview", "charging", "trips", "map", "efficiency", "health", "mileage", "car"]),
        (
            PHEV,
            [
                "overview",
                "charging",
                "fuel",
                "trips",
                "map",
                "efficiency",
                "health",
                "mileage",
                "car",
            ],
        ),
        (M2, ["overview", "fuel", "trips", "map", "mileage", "car"]),
        # A car that proved no drivetrain is never shown a battery (#23).
        (MINI, ["overview", "trips", "map", "mileage", "car"]),
    ],
    ids=["battery", "plug-in hybrid", "petrol", "no drivetrain"],
)
def test_without_a_list_the_switcher_offers_the_drivetrains_views(car, views):
    assert _listed(_card(car, {})["pages"][0]) == views


def test_the_cards_own_list_in_its_order_without_small_sizes_or_repeats():
    page = _card(
        I5, {"views": ["trips", "glance", "garage", "tire", "trips", "nonsense", "overview"]}
    )["pages"][0]
    assert _listed(page) == ["trips", "tire", "overview"]
    assert _picked(page) == "trips"


def test_the_first_view_shows_in_a_card_of_its_own():
    out = _card(
        I5, {"device": "device", "title": "My car", "page_size": 20, "views": ["charging", "trips"]}
    )
    assert out["tag"] == "bavariandata-card"
    assert out["created"] == 1
    # As its own `view:` card: the switcher's keys and title stay behind.
    assert out["configs"] == [{"device": "device", "page_size": 20, "view": "charging"}]
    assert out["hassSet"] == 2  # handed every hass tick


def test_picking_a_view_swaps_the_card_under_the_switcher_and_keeps_the_pick():
    out = _card(
        I5, {"device": "device", "views": ["overview", "tire", "health"]}, picks=["tire", "health"]
    )
    assert [_picked(page) for page in out["pages"]] == ["overview", "tire", "health"]
    # One child card, reconfigured: a cluster goes in as `cluster:`, the
    # overview as neither key.
    assert out["created"] == 1
    assert out["configs"] == [
        {"device": "device"},
        {"device": "device", "cluster": "tire"},
        {"device": "device", "view": "health"},
    ]
    assert out["kept"] == {"bavariandata-card:all:device:overview,tire,health": "health"}


def test_a_reload_comes_back_to_the_view_this_browser_kept():
    stored = {"bavariandata-card:all::overview,charging,trips": "trips"}
    out = _card(I5, {"views": ["overview", "charging", "trips"]}, stored=stored)
    assert _picked(out["pages"][0]) == "trips"
    assert out["configs"] == [{"view": "trips"}]


def test_a_kept_view_no_longer_listed_falls_back_to_the_first():
    stored = {"bavariandata-card:all::overview,charging": "map"}
    out = _card(I5, {"views": ["overview", "charging"]}, stored=stored)
    assert _picked(out["pages"][0]) == "overview"


def test_the_card_takes_a_large_slot():
    assert _card(I5, {})["size"] == 11


def _editor(*values: dict) -> dict:
    return _run({"states": {}, "config": {}, "editor": list(values)})


def test_the_editor_offers_the_list_only_for_view_all():
    out = _editor(
        {"cluster": "all", "views": ["trips", "map"], "page_size": 10},
        {"cluster": "all", "views": []},
        {"cluster": "charging", "views": ["trips"]},
    )
    assert out["configs"] == [
        {
            "type": "custom:bavariandata-card",
            "view": "all",
            "views": ["trips", "map"],
            "page_size": 10,
        },
        {"type": "custom:bavariandata-card", "view": "all"},
        {"type": "custom:bavariandata-card", "view": "charging"},
    ]
