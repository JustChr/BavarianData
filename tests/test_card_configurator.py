"""The card with Configure -> Vehicle image set to BMW's configurator.

The image entity then carries ``configurator_spin`` (the turntable in one or a
few sheets of frames behind HA's login) and ``paint_color``. The card signs each
sheet's path once and shows them as a drag-to-turn hero, and colours the top-down car in
the tyre and closures views with the paint. Without those attributes nothing
changes: the golden renders in test_card_snapshots.py pin that.

Runs the shipped card under Node; skipped where Node is not installed.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from .test_card_drivetrain import I5
from .test_card_shape import CAR as MINI_WITH_TYRES
from .test_card_snapshots import _CARD, _HARNESS, NODE, _render

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

SPIN = {
    "path": "/api/bavariandata/spin/0123456789abcdef01234567/20261014",
    "columns": 6,
    "rows": 6,
    "frames": 36,
    "frame_width": 640,
    "frame_height": 360,
}
PAINT = "#909799"


def _image(**attributes) -> dict:
    return {
        "state": "2026-10-14T12:00:00+00:00",
        "attributes": {"entity_picture": "/api/image_proxy/image.car?token=t", **attributes},
    }


# The same harness, with a callWS that signs paths the way HA does, and the
# output written only once the card has had the chance to repaint.
_SIGNING = _HARNESS.replace(
    "  callService: () => new Promise(() => {}),",
    "  callService: () => new Promise(() => {}),\n"
    "  callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),",
).replace(
    "try { card._render(); } catch (e) { error = String((e && e.message) || e); }\n"
    "process.stdout.write(JSON.stringify({ html: card.shadowRoot.innerHTML, error }));",
    "try { card._render(); } catch (e) { error = String((e && e.message) || e); }\n"
    "setTimeout(() => process.stdout.write("
    "JSON.stringify({ html: card.shadowRoot.innerHTML, error })), 0);",
)
assert _SIGNING != _HARNESS
# Signing that never answers: the card as it is while the sprite is on its way.
_PENDING = _SIGNING.replace(
    "callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),",
    "callWS: () => new Promise(() => {}),",
)
assert _PENDING != _SIGNING
# Signing that fails, as it does while HA restarts.
_REFUSED = _SIGNING.replace(
    "callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),",
    "callWS: () => Promise.reject(new Error('Connection lost')),",
)
assert _REFUSED != _SIGNING


def _render_signed(states: dict, config: dict, harness: str = _SIGNING) -> str:
    states = {entity_id: {**st, "entity_id": entity_id} for entity_id, st in states.items()}
    result = subprocess.run(
        [NODE, "-e", harness, str(_CARD)],
        input=json.dumps({"states": states, "config": config}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    payload = json.loads(result.stdout)
    assert payload["error"] is None, payload["error"]
    return payload["html"]


def test_the_hero_turns_the_configurator_spin_once_signed():
    html = _render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {})
    assert 'class="hero__spin"' in html
    assert f"url('{SPIN['path']}?authSig=signed')" in html
    assert "background-size:600% 600%" in html
    # Frame 4, BMW's front three-quarter view: column 4 of 6, first row.
    assert "background-position:80% 0%" in html
    assert 'class="hero__img"' not in html


_SHEETS = [
    f"/api/bavariandata/spin/0123456789abcdef01234567{s}/20261014"
    for s in ("", "_s1", "_s2", "_s3")
]
SPIN_SHEETS = {
    **SPIN,
    "path": _SHEETS[0],
    "paths": _SHEETS,
    "sheet_frames": 9,
    "columns": 3,
    "rows": 3,
    "frame_width": 1280,
    "frame_height": 720,
}


def test_a_spin_in_sheets_shows_each_frame_from_its_own_sheet():
    states = {**I5, "image.car": _image(configurator_spin=SPIN_SHEETS)}
    hero = _hero_with_storage(states, json.dumps({"frame": 4}))
    # Frame 4: the first sheet's middle frame.
    assert f"url('{_SHEETS[0]}?authSig=signed')" in hero
    assert "background-size:300% 300%" in hero
    assert "background-position:50% 50%" in hero
    # Frame 31: the fourth sheet's fifth frame, again in the middle.
    hero = _hero_with_storage(states, json.dumps({"frame": 31}))
    assert f"url('{_SHEETS[3]}?authSig=signed')" in hero
    assert "background-position:50% 50%" in hero


def test_a_spin_in_sheets_waits_for_every_sheet():
    # One sheet that can't be signed: the hero keeps the entity's picture
    # rather than turn into a gap.
    sheets = [*_SHEETS[:3], "/api/bavariandata/spin/never/1"]
    harness = _SIGNING.replace(
        "callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),",
        "callWS: (msg) => msg.path.includes('never') ? new Promise(() => {}) "
        ": Promise.resolve({ path: msg.path + '?authSig=signed' }),",
    )
    spin = {**SPIN_SHEETS, "paths": sheets}
    html = _render_signed({**I5, "image.car": _image(configurator_spin=spin)}, {}, harness)
    assert "hero__spin" not in html
    assert 'class="hero__img"' in html


def test_until_signed_the_hero_shows_the_entity_picture():
    html = _render({**I5, "image.car": _image(configurator_spin=SPIN)}, {})
    assert 'class="hero__img"' in html
    assert "hero__spin" not in html


def test_without_a_spin_the_hero_is_the_plain_picture():
    html = _render_signed({**I5, "image.car": _image()}, {})
    assert 'class="hero__img"' in html
    assert "hero__spin" not in html


@pytest.mark.parametrize("view", [{"cluster": "tire"}, {"cluster": "closures"}])
def test_the_top_down_car_wears_the_paint(view):
    painted = _render({**MINI_WITH_TYRES, "image.car": _image(paint_color=PAINT)}, view)
    plain = _render({**MINI_WITH_TYRES, "image.car": _image()}, view)
    # #909799 shaded: 12 % towards black at the edges, 18 % towards white mid.
    assert 'stop-color="#7f8587"' in painted
    assert 'stop-color="#a4aaab"' in painted
    assert 'stop-color="#bcc2ca"' not in painted
    assert 'stop-color="#bcc2ca"' in plain


@pytest.mark.parametrize("junk", ["red", "#12345", "#1234567", "url(x)", 7, None])
def test_a_malformed_paint_is_ignored(junk):
    html = _render({**MINI_WITH_TYRES, "image.car": _image(paint_color=junk)}, {"cluster": "tire"})
    assert 'stop-color="#bcc2ca"' in html


# --- Lights, night, badges, interior, top view, equipment --------------------

LIGHTS = {"state": "on", "attributes": {"descriptor": "vehicle.body.lights.isRunningOn"}}
SPIN_ALL = {**SPIN, "lights_path": SPIN["path"] + "-lights", "night_path": SPIN["path"] + "-night"}
PANO = {
    "path": "/api/bavariandata/spin/0123456789abcdef01234567_interior/1",
    "columns": 3,
    "rows": 2,
    "faces": ["down", "front", "back", "up", "left", "right"],
}


def _hero(states: dict) -> str:
    html = _render_signed(states, {})
    return html.split('<div class="band">')[0]


def test_the_spin_follows_the_lights_and_the_night():
    day = _hero(
        {
            **I5,
            "image.car": _image(configurator_spin=SPIN_ALL),
            "sun.sun": {"state": "above_horizon", "attributes": {}},
        }
    )
    assert f"url('{SPIN['path']}?authSig=signed')" in day
    lights = _hero(
        {**I5, "image.car": _image(configurator_spin=SPIN_ALL), "binary_sensor.lights": LIGHTS}
    )
    assert f"url('{SPIN['path']}-lights?authSig=signed')" in lights
    night = _hero(
        {
            **I5,
            "image.car": _image(configurator_spin=SPIN_ALL),
            "binary_sensor.lights": LIGHTS,
            "sun.sun": {"state": "below_horizon", "attributes": {}},
        }
    )
    assert f"url('{SPIN['path']}-night?authSig=signed')" in night  # night wins over lights
    # The night spin is a cut-out: the card draws the dark room behind it.
    assert "hero--night" in night
    assert "hero--night" not in day and "hero--night" not in lights


def test_after_dark_the_hero_waits_for_the_night_scene_instead_of_the_day_still():
    # Still being signed: the day still would flash before the night car.
    states = {
        **I5,
        "image.car": _image(configurator_spin=SPIN_ALL),
        "sun.sun": {"state": "below_horizon", "attributes": {}},
    }
    hero = _render_signed(states, {}, _PENDING).split('<div class="band">')[0]
    assert "hero--night" in hero
    assert 'class="hero__img"' not in hero
    # By day the still stands in, as before.
    states["sun.sun"] = {"state": "above_horizon", "attributes": {}}
    assert 'class="hero__img"' in _render_signed(states, {}, _PENDING)


# Signing that fails once (HA restarting) and works from then on; the card is
# rendered again `later` milliseconds afterwards, as a dashboard left open is.
def _recovering(later: int) -> str:
    harness = (
        _SIGNING.replace(
            "static now() { return FIXED; }",
            "static now() { return FIXED + (globalThis.__later || 0); }",
        )
        .replace(
            "callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),",
            "callWS: (msg) => globalThis.__later ? Promise.resolve({ path: msg.path + "
            "'?authSig=signed' }) : Promise.reject(new Error('Connection lost')),",
        )
        .replace(
            "setTimeout(() => process.stdout.write(",
            f"setTimeout(() => {{ globalThis.__later = {later}; card._sig = null; card._render(); }}, 0);\n"
            "setTimeout(() => setTimeout(() => process.stdout.write(",
        )
        .replace(
            "JSON.stringify({ html: card.shadowRoot.innerHTML, error })), 0);",
            "JSON.stringify({ html: card.shadowRoot.innerHTML, error })), 0), 0);",
        )
    )
    assert harness.count("__later") == 3, harness
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    return _render_signed(states, {}, harness).split('<div class="band">')[0]


def test_a_picture_that_failed_to_sign_is_signed_again_a_minute_later():
    # A wall tablet through an HA restart: the spin comes back by itself.
    assert f"url('{SPIN['path']}?authSig=signed')" in _recovering(61_000)


def _never_loading(steps: int) -> int:
    """The card rendered `steps` more times, two minutes apart, with a picture
    that signs but never loads (Safari before 16 and AVIF); how often it signed."""

    never = (
        "globalThis.Image = class { set src(url) { "
        "Promise.resolve().then(() => this.onerror()); } };\n"
    )
    later = "".join(
        f"setTimeout(() => {{ globalThis.__later = {120000 * (n + 1)}; "
        f"card._sig = null; card._render(); }}, {n + 1});\n"
        for n in range(steps)
    )
    harness = (
        _SIGNING.replace(
            "static now() { return FIXED; }",
            "static now() { return FIXED + (globalThis.__later || 0); }",
        )
        .replace(
            "callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),",
            "callWS: (msg) => { globalThis.__signs = (globalThis.__signs || 0) + 1; "
            "return Promise.resolve({ path: msg.path + '?authSig=signed' }); },",
        )
        .replace(
            "setTimeout(() => process.stdout.write(",
            later + "setTimeout(() => setTimeout(() => process.stdout.write(",
        )
        .replace(
            "JSON.stringify({ html: card.shadowRoot.innerHTML, error })), 0);",
            "JSON.stringify({ html: '<!--signs:' + globalThis.__signs + '-->', error })), 0), "
            f"{steps + 5});",
        )
    )
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    html = _render_signed(states, {}, never + harness)
    return int(html.split("<!--signs:")[1].split("-->")[0])


def test_a_picture_that_would_not_load_is_tried_again_then_hourly():
    # HA still starting answers 404: tried again a minute later. A browser
    # that can't show AVIF: after three tries, no longer every minute.
    assert _never_loading(1) == 2
    assert _never_loading(5) == 3


def test_a_picture_that_just_failed_is_not_asked_for_again_at_once():
    hero = _recovering(10_000)
    assert "hero__spin" not in hero and 'class="hero__img"' in hero


def test_a_night_scene_that_fails_gives_way_to_the_still():
    # The empty dark room is only for while the sprite is on its way.
    states = {
        **I5,
        "image.car": _image(configurator_spin=SPIN_ALL),
        "sun.sun": {"state": "below_horizon", "attributes": {}},
    }
    hero = _render_signed(states, {}, _REFUSED).split('<div class="band">')[0]
    assert 'class="hero__img"' in hero
    assert "hero--night" not in hero


def _kept(user: str, url: str) -> dict:
    return {
        "bavariandata-signed": json.dumps(
            {"user": user, "urls": {SPIN["path"]: {"url": url, "until": 4102444800000}}}
        )
    }


def test_a_kept_signed_url_is_reused_so_the_browser_cache_answers():
    # Every signature is a new URL; reusing the one kept from an earlier page
    # is what lets the browser serve the 2 MB sprite from its cache.
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    kept = _hero_with_local_storage(states, _kept("", f"{SPIN['path']}?authSig=kept"))
    assert f"url('{SPIN['path']}?authSig=kept')" in kept


def test_a_kept_url_that_no_longer_loads_is_signed_again():
    # A revoked login turns the kept URL into a 401: the card signs afresh.
    failing = (
        "globalThis.Image = class { set src(url) { Promise.resolve().then(() => "
        "(url.includes('authSig=kept') ? this.onerror : this.onload)()); } };\n"
    )
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    hero = _hero_with_local_storage(
        states, _kept("", f"{SPIN['path']}?authSig=kept"), prefix=failing
    )
    assert f"url('{SPIN['path']}?authSig=signed')" in hero


def test_another_users_kept_url_is_not_used():
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    hero = _hero_with_local_storage(states, _kept("someone-else", f"{SPIN['path']}?authSig=kept"))
    assert f"url('{SPIN['path']}?authSig=signed')" in hero


def test_an_open_door_and_an_unlocked_car_are_said_and_drawn():
    from .test_card_drivetrain import _sensor

    states = {
        **I5,
        "image.car": _image(configurator_spin=SPIN),
        "sensor.door": _sensor("vehicle.cabin.door.row1.driver.isOpen", "on"),
        "sensor.lock": _sensor("vehicle.cabin.door.status", "UNLOCKED"),
    }
    hero = _hero(states)
    # Said in words on the line under the photo...
    assert (
        "verdict__t--alert" in hero and "Something&#39;s open" in hero or "Something's open" in hero
    )
    assert "Door" in hero and "Unlocked" in hero
    # ...and drawn over the photo, so it's clear where.
    assert 'class="hero__inset"' in hero and "hero--inset" in hero
    closed = _hero(
        {
            **I5,
            "image.car": _image(configurator_spin=SPIN),
            "sensor.door": _sensor("vehicle.cabin.door.row1.driver.isOpen", "off"),
        }
    )
    assert "hero__inset" not in closed and "verdict__t--alert" not in closed


def test_the_drawing_needs_the_configurator_photo_but_the_words_do_not():
    from .test_card_drivetrain import _sensor

    html = _render_signed(
        {
            **I5,
            "image.car": _image(),
            "sensor.door": _sensor("vehicle.cabin.door.row1.driver.isOpen", "on"),
        },
        {},
    )
    assert "hero__inset" not in html
    assert "verdict__t--alert" in html


def test_the_interior_switch_appears_with_a_panorama():
    hero = _hero({**I5, "image.car": _image(configurator_spin=SPIN, configurator_interior=PANO)})
    assert "data-hero-mode" in hero and "mdi:car-seat" in hero
    assert "data-hero-mode" not in _hero({**I5, "image.car": _image(configurator_spin=SPIN)})


def _hero_with_storage(states: dict, stored: object) -> str:
    """The hero, rendered in a browser whose storage holds ``stored`` for the
    image entity (raw text, so junk can be tested too)."""
    return _hero_with_local_storage(states, {"bavariandata-hero:image.car": stored})


def _hero_with_local_storage(states: dict, storage: dict, prefix: str = "") -> str:
    """The hero, rendered in a browser whose storage holds ``storage``."""
    stub = prefix + (
        "const __stored = "
        + json.dumps(storage)
        + ";\nObject.defineProperty(globalThis, 'localStorage', { configurable: true, "
        "value: { getItem: (k) => (k in __stored ? __stored[k] : null), setItem() {} } });\n"
    )
    states = {entity_id: {**st, "entity_id": entity_id} for entity_id, st in states.items()}
    result = subprocess.run(
        [NODE, "-e", stub + _SIGNING, str(_CARD)],
        input=json.dumps({"states": states, "config": {}}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    payload = json.loads(result.stdout)
    assert payload["error"] is None, payload["error"]
    return payload["html"].split('<div class="band">')[0]


def test_the_hero_comes_back_as_the_viewer_left_it():
    states = {**I5, "image.car": _image(configurator_spin=SPIN, configurator_interior=PANO)}
    # Frame 9: column 3 of 6, second row.
    turned = _hero_with_storage(states, json.dumps({"frame": 9, "mode": "exterior"}))
    assert "background-position:60% 20%" in turned
    inside = _hero_with_storage(
        states, json.dumps({"frame": 9, "mode": "interior", "yaw": 30, "pitch": -200})
    )
    assert 'class="pano"' in inside and "hero__spin" not in inside
    # A look past straight down is clamped, as dragging would.
    assert "rotateX(-80deg) rotateY(30deg)" in inside


@pytest.mark.parametrize("junk", ["not json", "[1, 2]", json.dumps({"frame": "x", "mode": "up"})])
def test_junk_in_storage_shows_the_default_view(junk):
    hero = _hero_with_storage({**I5, "image.car": _image(configurator_spin=SPIN)}, junk)
    assert "background-position:80% 0%" in hero


def test_the_tire_view_uses_bmws_top_view_where_there_is_one():
    top = {"path": "/api/bavariandata/spin/0123456789abcdef01234567_top/1"}
    html = _render_signed(
        {**MINI_WITH_TYRES, "image.car": _image(configurator_top=top)}, {"cluster": "tire"}
    )
    assert f'src="{top["path"]}?authSig=signed"' in html and "carsvg" not in html
    assert "carsvg" in _render({**MINI_WITH_TYRES, "image.car": _image()}, {"cluster": "tire"})


EQUIPMENT = [
    {"code": "P0C4P", "name": "M Brooklyn Grey metallic", "kind": "paint", "shown": True},
    {"code": "S0337", "name": "M Sport package", "kind": "package", "shown": True},
    {"code": "S06F4", "name": "Bowers & Wilkins <Surround>", "kind": "other", "shown": True},
    {"code": "S08R9", "name": "Refrigerant", "kind": "other", "shown": False},
]


def test_the_equipment_view_groups_and_folds_the_technical_codes():
    html = _render({**I5, "image.car": _image(equipment=EQUIPMENT)}, {"view": "equipment"})
    looks, packages, features = (
        html.index(t) for t in ("Paint, wheels & trim", "Packages", "Features")
    )
    assert (
        looks
        < html.index("M Brooklyn Grey metallic")
        < packages
        < html.index("M Sport package")
        < features
    )
    assert "Bowers &amp; Wilkins &lt;Surround&gt;" in html  # escaped
    assert "Technical codes (1)" in html and html.index("Refrigerant") > html.index("<details")
    assert "3 items" in html


def test_the_upholstery_sits_with_the_looks():
    # BMW calls it "fabric"; the user picked it under Vehicle image -> Upholstery.
    fabric = {"code": "FMAMU", "name": "Vernasca leather Mocha", "kind": "fabric", "shown": True}
    html = _render(
        {**I5, "image.car": _image(equipment=[*EQUIPMENT, fabric])}, {"view": "equipment"}
    )
    assert html.index("Paint, wheels & trim") < html.index("Vernasca") < html.index("Packages")


def test_the_equipment_view_says_how_to_turn_it_on():
    html = _render({**I5, "image.car": _image()}, {"view": "equipment"})
    assert "Vehicle image" in html and "eq__row" not in html


# Paint and the package have pictures (tiles 0 and 9 of an 8 x 2 sheet); the
# rest have none.
OPTION_SHEET = {
    "path": "/api/bavariandata/spin/0123456789abcdef01234567_options/1",
    "columns": 8,
    "rows": 2,
    "index": {"P0C4P": 0, "S0337": 9},
}


def _rows(html: str) -> dict:
    """Each equipment row's code -> its HTML."""
    return {
        row.split('class="eq__code">')[1].split("<")[0]: row
        for row in html.split('<div class="eq__row">')[1:]
    }


def test_options_with_a_picture_show_it_cut_from_the_signed_sheet():
    html = _render_signed(
        {**I5, "image.car": _image(equipment=EQUIPMENT, configurator_options=OPTION_SHEET)},
        {"view": "equipment"},
    )
    rows = _rows(html)
    sheet = f"url('{OPTION_SHEET['path']}?authSig=signed')"
    assert sheet in rows["P0C4P"] and sheet in rows["S0337"]
    assert "background-size:800% 200%" in rows["P0C4P"]
    assert "background-position:0% 0%" in rows["P0C4P"]
    # Tile 9: column 1 of 8 (1/7 of the way), second row.
    assert "background-position:14.285714285714285% 100%" in rows["S0337"]
    # The rest, technical codes included, get the empty tile so names line up.
    for code in ("S06F4", "S08R9"):
        assert (
            'class="eq__pic eq__pic--none"' in rows[code] and "background-image" not in rows[code]
        )


def test_until_signed_the_equipment_has_no_pictures():
    html = _render(
        {**I5, "image.car": _image(equipment=EQUIPMENT, configurator_options=OPTION_SHEET)},
        {"view": "equipment"},
    )
    assert "eq__row" in html and "eq__pic" not in html


def test_pictures_false_keeps_the_plain_list():
    html = _render_signed(
        {**I5, "image.car": _image(equipment=EQUIPMENT, configurator_options=OPTION_SHEET)},
        {"view": "equipment", "pictures": False},
    )
    assert "M Brooklyn Grey metallic" in html and "eq__pic" not in html


# The card editor, driven directly: which fields it offers, and what it stores.
_EDITOR = r"""
const fs = require("fs");
globalThis.HTMLElement = class {};
globalThis.customElements = { define() {}, get() {}, whenDefined() {} };
globalThis.window = globalThis;
console.info = () => {};
const src = fs.readFileSync(process.argv[1], "utf8");
const Editor = new Function(src + "\nreturn BavarianDataCardEditor;")();
const { config, change } = JSON.parse(fs.readFileSync(0, "utf8"));
const editor = Object.create(Editor.prototype);
editor._hass = { devices: {}, states: {}, language: "en", locale: { language: "en" } };
editor._config = config;
editor._form = {};
let stored = null;
editor.dispatchEvent = (ev) => { stored = ev.detail.config; };
const fields = editor._schema().map((f) => f.name);
if (change) editor._valueChanged({ stopPropagation() {}, detail: { value: change } });
process.stdout.write(JSON.stringify({ fields, stored }));
"""


def _editor(config: dict, change: dict | None = None) -> dict:
    result = subprocess.run(
        [NODE, "-e", _EDITOR, str(_CARD)],
        input=json.dumps({"config": config, "change": change}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout)


def test_the_editor_offers_the_pictures_switch_on_the_equipment_view_only():
    assert "pictures" in _editor({"view": "equipment"})["fields"]
    assert "pictures" not in _editor({})["fields"]
    assert "pictures" not in _editor({"cluster": "tire"})["fields"]


@pytest.mark.parametrize(
    ("change", "stored"),
    [
        ({"cluster": "equipment", "pictures": False}, {"view": "equipment", "pictures": False}),
        ({"cluster": "equipment", "pictures": True}, {"view": "equipment"}),  # the default
        ({"cluster": "tire", "pictures": False}, {"cluster": "tire"}),  # not its view
    ],
)
def test_the_editor_stores_only_pictures_off(change, stored):
    result = _editor({"type": "custom:bavariandata-card", "view": "equipment"}, change)
    assert result["stored"] == {"type": "custom:bavariandata-card", **stored}


@pytest.mark.parametrize(
    "sheet",
    [
        {**OPTION_SHEET, "index": {"P0C4P": -1, "S0337": 16}},  # outside the sheet
        {**OPTION_SHEET, "index": {"P0C4P": "0'); x", "S0337": 1.5}},
        {**OPTION_SHEET, "index": None},
        {**OPTION_SHEET, "columns": 0},
        {**OPTION_SHEET, "path": ""},
        "junk",
    ],
)
def test_a_malformed_option_sheet_shows_no_pictures(sheet):
    html = _render_signed(
        {**I5, "image.car": _image(equipment=EQUIPMENT, configurator_options=sheet)},
        {"view": "equipment"},
    )
    # Bad tiles fall back to the placeholder; a bad sheet means a plain list.
    assert "M Brooklyn Grey metallic" in html and 'class="eq__pic"' not in html
    assert "background-image" not in html.split('<div class="eq">')[1]
