"""The card with Configure -> Vehicle image set to BMW's configurator.

The image entity then carries ``configurator_spin`` (the turntable as one tar of
frames behind HA's login) and ``paint_color``. The card signs the tar's path
once, reads its frames and shows them as a drag-to-turn hero, and colours the
top-down car in the tyre and closures views with the paint. Without those
attributes nothing changes: the golden renders in test_card_snapshots.py pin
that.

Runs the shipped card under Node; skipped where Node is not installed. Node has
fetch and Blob but no createImageBitmap or canvas: the harness here serves the
tar and stands in for both, and tells what the card's spin holds.
"""

from __future__ import annotations

import base64
import io
import json
import subprocess
import tarfile
import tempfile
from pathlib import Path

import pytest

from .test_card_drivetrain import I5
from .test_card_shape import CAR as MINI_WITH_TYRES
from .test_card_snapshots import _CARD, _HARNESS, NODE, _render

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


# Node runs each harness from a file: inlined, the card's parts make it longer
# than a Windows command line may be (32,767 characters). The loader takes the
# file off ``argv``, so the harness still finds the card at ``argv[1]``.
_LOADER = "const f = process.argv.splice(1, 1)[0]; eval(require('fs').readFileSync(f, 'utf8'));"


def _node(script: str, stdin: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "harness.js"
        path.write_text(script, encoding="utf-8")
        result = subprocess.run(
            [NODE, "-e", _LOADER, str(path), str(_CARD)],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            timeout=60,
        )
    return result.stdout


SPIN = {
    "path": "/api/bavariandata/spin/0123456789abcdef01234567/20261014",
    "frames": 36,
    "frame_width": 1280,
    "frame_height": 720,
}
PAINT = "#909799"


def _tar(names: list[str], cut: str = "") -> bytes:
    """A ustar tar as build_spin writes it, each member holding its own name;
    with ``cut``, ending a few bytes into that member's data."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name in names:
            data = f"frame {name}".encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    data = out.getvalue()
    return data[: data.index(f"frame {cut}".encode()) + 5] if cut else data


TAR = _tar([f"{i:02d}.avif" for i in range(36)])


def _image(**attributes) -> dict:
    return {
        "state": "2026-10-14T12:00:00+00:00",
        "attributes": {"entity_picture": "/api/image_proxy/image.car?token=t", **attributes},
    }


def _browser(tar: bytes = TAR) -> str:
    """What Node lacks to draw the spin: fetch serves ``tar`` (or a 401 where
    ``__refuse(url)`` says so), createImageBitmap hands back a 1280x720 stand-in
    that remembers its frame's bytes and whether it was closed."""
    return (
        f"const __TAR = Buffer.from({json.dumps(base64.b64encode(tar).decode())}, 'base64');\n"
        r"""
globalThis.__fetched = [];
globalThis.__bitmaps = [];
globalThis.fetch = (url) => {
  __fetched.push(String(url));
  if (globalThis.__refuse && __refuse(String(url))) return Promise.resolve({ ok: false, status: 401 });
  const copy = new Uint8Array(__TAR);
  return Promise.resolve({ ok: true, status: 200, arrayBuffer: () => Promise.resolve(copy.buffer) });
};
globalThis.createImageBitmap = (blob) => blob.text().then((text) => {
  const bitmap = { width: 1280, height: 720, text, closed: false, close() { this.closed = true; } };
  __bitmaps.push(bitmap);
  return bitmap;
});
// What the card's spin holds, after the html.
globalThis.__spinNote = () => {
  const s = card._spinState;
  const note = s
    ? { variant: s.variant, ready: s.ready, failed: s.failed, shown: s.shown,
        bitmap: s.bitmap && s.bitmap.text }
    : null;
  return `<!--spin:${JSON.stringify({ spin: note, fetched: __fetched,
    open: __bitmaps.filter((b) => !b.closed).length })}-->`;
};
"""
    )


# The same harness in a browser that can draw the spin, with a callWS that
# signs paths the way HA does, and the output written only once the card has
# had the chance to load the spin and repaint (every step is a microtask here,
# but Blob.text() is not: a few turns of the timer queue cover it).
_WAIT = "setTimeout(() => setTimeout(() => setTimeout(() => process.stdout.write("
_DONE = "JSON.stringify({ html: card.shadowRoot.innerHTML + __spinNote(), error })), 5), 5), 5);"
_SIGNING = _browser() + _HARNESS.replace(
    "  callService: () => new Promise(() => {}),",
    "  callService: () => new Promise(() => {}),\n"
    "  callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),",
).replace(
    "try { card._render(); } catch (e) { error = String((e && e.message) || e); }\n"
    "process.stdout.write(JSON.stringify({ html: card.shadowRoot.innerHTML, error }));",
    "try { card._render(); } catch (e) { error = String((e && e.message) || e); }\n"
    + _WAIT
    + _DONE,
)
assert _SIGNING.count(_WAIT) == 1
_SIGN_OK = "callWS: (msg) => Promise.resolve({ path: msg.path + '?authSig=signed' }),"
# Signing that never answers: the card as it is while the spin is on its way.
_PENDING = _SIGNING.replace(_SIGN_OK, "callWS: () => new Promise(() => {}),")
assert _PENDING != _SIGNING
# Signing that fails, as it does while HA restarts.
_REFUSED = _SIGNING.replace(_SIGN_OK, "callWS: () => Promise.reject(new Error('Connection lost')),")
assert _REFUSED != _SIGNING


def _run(states: dict, config: dict, harness: str) -> str:
    states = {entity_id: {**st, "entity_id": entity_id} for entity_id, st in states.items()}
    stdout = _node(harness, json.dumps({"states": states, "config": config}))
    payload = json.loads(stdout)
    assert payload["error"] is None, payload["error"]
    return payload["html"]


def _render_signed(states: dict, config: dict, harness: str = _SIGNING) -> str:
    return _run(states, config, harness)


def _spin(html: str) -> dict:
    """What the card's spin held: its state, the URLs fetched, open bitmaps."""
    return json.loads(html.split("<!--spin:")[1].split("-->")[0])


def _hero(states: dict, harness: str = _SIGNING) -> str:
    html = _render_signed(states, {}, harness)
    return html.split('<div class="band">')[0]


def test_the_hero_turns_the_configurator_spin_once_its_first_frame_is_drawn():
    html = _render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {})
    hero = html.split('<div class="band">')[0]
    assert 'class="hero__spin"' in hero and '<canvas class="hero__canvas">' in hero
    assert 'class="hero__img"' not in hero
    got = _spin(html)
    # The tar fetched once, under its signed URL; frame 4, BMW's front
    # three-quarter view, the only one decoded.
    assert got["fetched"] == [f"{SPIN['path']}?authSig=signed"]
    assert got["spin"] == {
        "variant": "day",
        "ready": True,
        "failed": False,
        "shown": 4,
        "bitmap": "frame 04.avif",
    }
    assert got["open"] == 1


@pytest.mark.parametrize(
    "spin",
    [
        # An older build's sprite, which only a CSS background could show.
        {**SPIN, "columns": 6, "rows": 6},
        {**SPIN, "frames": 1},
        {**SPIN, "frames": "x"},
        {**SPIN, "path": None},
    ],
)
def test_a_spin_the_card_cannot_read_shows_the_still(spin):
    html = _render_signed({**I5, "image.car": _image(configurator_spin=spin)}, {})
    assert 'class="hero__img"' in html and "hero__spin" not in html
    assert _spin(html)["fetched"] == []


def test_a_browser_without_createimagebitmap_shows_the_still():
    harness = _SIGNING.replace("globalThis.createImageBitmap =", "globalThis.__unused =")
    html = _render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {}, harness)
    assert 'class="hero__img"' in html and "hero__spin" not in html


def test_a_browser_that_cannot_decode_the_frames_shows_the_still():
    # Safari 15 reads the tar but has no AVIF: the still, not an empty room.
    harness = _SIGNING.replace(
        "globalThis.createImageBitmap = (blob) =>",
        "globalThis.createImageBitmap = (blob) => Promise.reject(new Error('no avif')) || ",
    )
    assert harness != _SIGNING
    html = _render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {}, harness)
    assert 'class="hero__img"' in html and "hero__spin" not in html
    assert _spin(html)["spin"]["failed"]


def test_until_the_spin_is_in_the_hero_stays_empty():
    # Not the still, which may show another angle than the viewer left the car
    # at: the spin fades in from the empty room instead, by day as after dark.
    states = {
        **I5,
        "image.car": _image(configurator_spin=SPIN),
        "sun.sun": {"state": "above_horizon", "attributes": {}},
    }
    hero = _hero(states, _PENDING)
    assert 'class="hero__img"' not in hero and "hero__spin" not in hero
    assert "hero--night" not in hero and "hero--empty" not in hero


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


# --- The tar ------------------------------------------------------------------

# The card's tar part on its own: the frames it hands over for a tar.
_TAR_ONLY = (
    _browser()
    + r"""
const fs = require("fs");
globalThis.HTMLElement = class {};
globalThis.customElements = { define() {}, get() {}, whenDefined() {} };
globalThis.window = globalThis;
console.info = () => {};
const Card = new Function(fs.readFileSync(process.argv[1], "utf8") + "\nreturn BavarianDataCard;")();
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const tar = Buffer.from(input.tar, "base64");
globalThis.fetch = () => Promise.resolve({ ok: true, arrayBuffer: () => Promise.resolve(new Uint8Array(tar).buffer) });
Object.create(Card.prototype)._tarFrames("/t", input.frames).then(async (blobs) => {
  const out = [];
  for (const b of blobs) out.push(b ? { type: b.type, bytes: Buffer.from(await b.arrayBuffer()).toString("base64") } : null);
  process.stdout.write(JSON.stringify(out));
});
"""
)


def _tar_frames(tar: bytes, frames: int) -> list:
    stdout = _node(_TAR_ONLY, json.dumps({"tar": base64.b64encode(tar).decode(), "frames": frames}))
    return [
        f and {"type": f["type"], "bytes": base64.b64decode(f["bytes"])} for f in json.loads(stdout)
    ]


def test_the_card_reads_the_frames_of_the_tar_the_integration_writes():
    from .test_configurator import CONF, _frame

    render = CONF.build_spin([_frame(200 + 4 * i) for i in range(12)])
    frames = CONF.spin_frames(render.spin)
    got = _tar_frames(render.spin, 12)
    assert [f["bytes"] for f in got] == [frames[i] for i in range(12)]
    assert {f["type"] for f in got} == {render.frame_type}


def test_the_tar_reader_skips_what_is_not_a_frame():
    names = ["00.avif", "notes.txt", "01.webp", "02.png", "x/03.avif", "99.avif", "04.gif"]
    got = _tar_frames(_tar(names), 5)
    assert got[0] == {"type": "image/avif", "bytes": b"frame 00.avif"}
    assert got[1] == {"type": "image/webp", "bytes": b"frame 01.webp"}
    assert got[2] == {"type": "image/png", "bytes": b"frame 02.png"}
    # In a folder, beyond the spin's frames, or not a picture: left out.
    assert got[3] is None and got[4] is None


def test_a_tar_cut_off_keeps_the_frames_that_came_whole():
    # The last member's data runs past the end: it and nothing after it.
    got = _tar_frames(_tar([f"{i:02d}.avif" for i in range(4)], cut="03.avif"), 4)
    assert [f and f["bytes"] for f in got] == [
        b"frame 00.avif",
        b"frame 01.avif",
        b"frame 02.avif",
        None,
    ]


def test_a_tar_without_any_frame_shows_the_still():
    harness = _browser(_tar(["readme.txt"])) + _SIGNING[len(_browser()) :]
    html = _render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {}, harness)
    assert 'class="hero__img"' in html and "hero__spin" not in html
    assert _spin(html)["spin"]["failed"]


def test_a_spin_missing_the_frame_shown_starts_on_the_nearest():
    names = [f"{i:02d}.avif" for i in range(36) if i not in (3, 4, 5)]
    harness = _browser(_tar(names)) + _SIGNING[len(_browser()) :]
    got = _spin(_render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {}, harness))
    assert got["spin"]["shown"] in (2, 6) and got["spin"]["ready"]


# --- Lights, night, badges, interior, top view, equipment --------------------

LIGHTS = {"state": "on", "attributes": {"descriptor": "vehicle.body.lights.isRunningOn"}}
SPIN_ALL = {**SPIN, "lights_path": SPIN["path"] + "-lights", "night_path": SPIN["path"] + "-night"}
PANO = {
    "path": "/api/bavariandata/spin/0123456789abcdef01234567_interior/1",
    "columns": 3,
    "rows": 2,
    "faces": ["down", "front", "back", "up", "left", "right"],
}


def test_the_spin_follows_the_lights_and_the_night():
    def shown(extra: dict) -> tuple[str, dict]:
        html = _render_signed({**I5, "image.car": _image(configurator_spin=SPIN_ALL), **extra}, {})
        return html.split('<div class="band">')[0], _spin(html)

    day, got = shown({"sun.sun": {"state": "above_horizon", "attributes": {}}})
    assert got["fetched"] == [f"{SPIN['path']}?authSig=signed"] and got["spin"]["variant"] == "day"
    lights, got = shown({"binary_sensor.lights": LIGHTS})
    assert got["fetched"] == [f"{SPIN['path']}-lights?authSig=signed"]
    night, got = shown(
        {"binary_sensor.lights": LIGHTS, "sun.sun": {"state": "below_horizon", "attributes": {}}}
    )
    assert got["fetched"] == [f"{SPIN['path']}-night?authSig=signed"]  # night wins over lights
    # The night spin is a cut-out: the card draws the dark room behind it.
    assert "hero--night" in night
    assert "hero--night" not in day and "hero--night" not in lights


def test_after_dark_the_hero_waits_in_the_night_room():
    # Still being signed: the day still would flash before the night car.
    states = {
        **I5,
        "image.car": _image(configurator_spin=SPIN_ALL),
        "sun.sun": {"state": "below_horizon", "attributes": {}},
    }
    hero = _hero(states, _PENDING)
    assert "hero--night" in hero
    assert 'class="hero__img"' not in hero


# A harness that renders the card again after the first output would have
# been written, with ``between`` run first.
def _then(harness: str, between: str) -> str:
    out = harness.replace(
        _WAIT, f"setTimeout(() => {{ {between} }}, 20);\nsetTimeout(() => " + _WAIT, 1
    )
    assert out.count("), 5), 5), 5);") == 1
    out = out.replace("), 5), 5), 5);", "), 5), 5), 5), 40);")
    return out


def test_switching_to_the_night_keeps_the_angle_and_frees_the_day():
    states = {
        **I5,
        "image.car": _image(configurator_spin=SPIN_ALL),
        "sun.sun": {"state": "above_horizon", "attributes": {}},
    }
    harness = _then(
        _SIGNING,
        "card._spinFrame = 9; card._spinState.shown = null; "
        "card._hass = { ...card._hass, states: { ...card._hass.states, "
        "'sun.sun': { entity_id: 'sun.sun', state: 'below_horizon', attributes: {} } } }; "
        "card._sig = null; card._render();",
    )
    got = _spin(_render_signed(states, {}, harness))
    assert got["fetched"] == [
        f"{SPIN['path']}?authSig=signed",
        f"{SPIN['path']}-night?authSig=signed",
    ]
    assert got["spin"]["variant"] == "night" and got["spin"]["shown"] == 9
    # The day's frame closed: one bitmap held, the night's.
    assert got["open"] == 1


def test_a_card_taken_off_the_page_lets_go_of_its_spin():
    harness = _then(_SIGNING, "card.disconnectedCallback();")
    got = _spin(_render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {}, harness))
    assert got["spin"] is None and got["open"] == 0
    # Back on the page: read again, from the browser's cache.
    harness = _then(_SIGNING, "card.disconnectedCallback(); card._spinResume();")
    got = _spin(_render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {}, harness))
    assert got["spin"]["ready"] and len(got["fetched"]) == 2 and got["open"] == 1


# --- On a canvas: the fade and turning ----------------------------------------

# A hero with a canvas to draw on, and the drag listeners kept to be called.
_CANVAS = r"""
globalThis.__drawn = [];
globalThis.__on = {};
const __canvas = { width: 0, height: 0, style: {} };
__canvas.getContext = () => ({
  canvas: __canvas,
  clearRect() {},
  drawImage(b) { __drawn.push([b.text, __canvas.width, __canvas.height]); },
});
const __spinEl = { querySelector: () => __canvas, addEventListener: (t, f) => { __on[t] = f; } };
"""
_CANVAS_SIGNING = (
    _browser()
    + _CANVAS
    + _SIGNING[len(_browser()) :]
    .replace(
        "querySelector: () => null };",
        'querySelector: (q) => (q === ".hero__spin" ? __spinEl : null) };',
    )
    .replace(
        "html: card.shadowRoot.innerHTML + __spinNote()",
        "html: card.shadowRoot.innerHTML + __spinNote() + "
        "`<!--canvas:${JSON.stringify({ drawn: __drawn, animation: __canvas.style.animation })}-->`",
    )
)
assert _CANVAS_SIGNING.count("__spinEl") == 2 and "<!--canvas:" in _CANVAS_SIGNING


def _canvas(html: str) -> dict:
    return json.loads(html.split("<!--canvas:")[1].split("-->")[0])


def _on_canvas(between: str = "") -> str:
    harness = _CANVAS_SIGNING.replace(
        "static now() { return FIXED; }",
        "static now() { return FIXED + (globalThis.__later || 0); }",
    )
    if between:
        harness = _then(harness, between)
    return _render_signed({**I5, "image.car": _image(configurator_spin=SPIN)}, {}, harness)


def test_the_frame_is_drawn_at_its_own_size_and_fades_in():
    got = _canvas(_on_canvas())
    assert got["drawn"][-1] == ["frame 04.avif", 1280, 720]
    assert got["animation"] == "hero-fade 400ms ease-out 0ms both"


def test_a_repaint_mid_fade_picks_the_fade_up_where_it_is():
    # A new canvas, which must not start the fade over.
    got = _canvas(_on_canvas("globalThis.__later = 150; card._sig = null; card._render();"))
    assert got["animation"] == "hero-fade 400ms ease-out -150ms both"
    # Once it has run, a repaint shows the spin as it is.
    got = _canvas(_on_canvas("globalThis.__later = 400; card._sig = null; card._render();"))
    assert got["animation"] == ""


def test_turning_decodes_only_the_frame_turned_to():
    # Two frames to the right: the frame decoded, drawn, and the one before closed.
    html = _on_canvas(
        "__on.pointerdown({ clientX: 100, pointerId: 1 }); __on.pointermove({ clientX: 72 });"
    )
    got = _spin(html)
    assert got["spin"]["shown"] == 6 and got["spin"]["bitmap"] == "frame 06.avif"
    assert got["open"] == 1
    assert _canvas(html)["drawn"][-1] == ["frame 06.avif", 1280, 720]


def test_a_fast_drag_never_queues_decodes():
    # Five moves while the first decode runs: one more decode, for the angle
    # at its end, not one per move.
    moves = "".join(f"__on.pointermove({{ clientX: {100 - 14 * n} }});" for n in range(1, 6))
    html = _on_canvas("__on.pointerdown({ clientX: 100, pointerId: 1 });" + moves)
    assert _spin(html)["spin"]["shown"] == 9
    drawn = [d[0] for d in _canvas(html)["drawn"]]
    assert drawn[0] == "frame 04.avif" and drawn[-1] == "frame 09.avif" and len(drawn) <= 3


# --- Signing: retries and kept URLs -------------------------------------------


# Signing that fails once (HA restarting) and works from then on; the card is
# rendered again `later` milliseconds afterwards, as a dashboard left open is.
def _recovering(later: int) -> str:
    harness = _SIGNING.replace(
        "static now() { return FIXED; }",
        "static now() { return FIXED + (globalThis.__later || 0); }",
    ).replace(
        _SIGN_OK,
        "callWS: (msg) => globalThis.__later ? Promise.resolve({ path: msg.path + "
        "'?authSig=signed' }) : Promise.reject(new Error('Connection lost')),",
    )
    harness = _then(harness, f"globalThis.__later = {later}; card._sig = null; card._render();")
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    return _render_signed(states, {}, harness)


def test_a_spin_that_failed_to_sign_is_signed_again_a_minute_later():
    # A wall tablet through an HA restart: the spin comes back by itself.
    html = _recovering(61_000)
    assert 'class="hero__spin"' in html and _spin(html)["spin"]["ready"]


def test_a_spin_that_just_failed_is_not_asked_for_again_at_once():
    hero = _recovering(10_000).split('<div class="band">')[0]
    assert "hero__spin" not in hero and 'class="hero__img"' in hero


def _never_loading(steps: int) -> int:
    """The card rendered `steps` more times, two minutes apart, with a spin
    that signs but never loads (HA still starting); how often it signed."""

    later = "".join(
        f"setTimeout(() => {{ globalThis.__later = {120000 * (n + 1)}; "
        f"card._sig = null; card._render(); }}, {5 * (n + 1)});\n"
        for n in range(steps)
    )
    harness = "globalThis.__refuse = () => true;\n" + _SIGNING.replace(
        "static now() { return FIXED; }",
        "static now() { return FIXED + (globalThis.__later || 0); }",
    ).replace(
        _SIGN_OK,
        "callWS: (msg) => { globalThis.__signs = (globalThis.__signs || 0) + 1; "
        "return Promise.resolve({ path: msg.path + '?authSig=signed' }); },",
    ).replace(_WAIT, later + "setTimeout(() => " + _WAIT).replace(
        _DONE,
        "JSON.stringify({ html: '<!--signs:' + globalThis.__signs + '-->', error })), 5), 5), 5), "
        f"{5 * steps + 20});",
    )
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    html = _render_signed(states, {}, harness)
    return int(html.split("<!--signs:")[1].split("-->")[0])


def test_a_spin_that_would_not_load_is_tried_again_then_hourly():
    # HA still starting answers 404: tried again a minute later. After three
    # tries, no longer every minute.
    assert _never_loading(1) == 2
    assert _never_loading(5) == 3


def test_a_night_scene_that_fails_gives_way_to_the_still():
    # The empty dark room is only for while the spin is on its way.
    states = {
        **I5,
        "image.car": _image(configurator_spin=SPIN_ALL),
        "sun.sun": {"state": "below_horizon", "attributes": {}},
    }
    hero = _hero(states, _REFUSED)
    assert 'class="hero__img"' in hero
    assert "hero--night" not in hero


def _kept(user: str, url: str) -> dict:
    return {
        "bavariandata-signed": json.dumps(
            {"user": user, "urls": {SPIN["path"]: {"url": url, "until": 4102444800000}}}
        )
    }


def _with_local_storage(states: dict, storage: dict, prefix: str = "") -> str:
    """The card, rendered in a browser whose storage holds ``storage``."""
    stub = prefix + (
        "const __stored = "
        + json.dumps(storage)
        + ";\nObject.defineProperty(globalThis, 'localStorage', { configurable: true, "
        "value: { getItem: (k) => (k in __stored ? __stored[k] : null), "
        "setItem: (k, v) => { __stored[k] = v; } } });\n"
    )
    return _render_signed(states, {}, stub + _SIGNING)


def _hero_with_local_storage(states: dict, storage: dict, prefix: str = "") -> str:
    return _with_local_storage(states, storage, prefix).split('<div class="band">')[0]


def _hero_with_storage(states: dict, stored: object) -> str:
    """The card, rendered in a browser whose storage holds ``stored`` for the
    image entity (raw text, so junk can be tested too)."""
    return _with_local_storage(states, {"bavariandata-hero:image.car": stored})


def test_a_kept_signed_url_is_reused_so_the_browser_cache_answers():
    # Every signature is a new URL; reusing the one kept from an earlier page
    # is what lets the browser serve the 2 MB spin from its cache.
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    html = _with_local_storage(states, _kept("", f"{SPIN['path']}?authSig=kept"))
    assert _spin(html)["fetched"] == [f"{SPIN['path']}?authSig=kept"]
    assert _spin(html)["spin"]["ready"]


def test_a_kept_url_that_no_longer_loads_is_signed_again():
    # A revoked login turns the kept URL into a 401: the card signs afresh.
    refuse = "globalThis.__refuse = (url) => url.includes('authSig=kept');\n"
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    html = _with_local_storage(states, _kept("", f"{SPIN['path']}?authSig=kept"), prefix=refuse)
    assert _spin(html)["fetched"] == [
        f"{SPIN['path']}?authSig=kept",
        f"{SPIN['path']}?authSig=signed",
    ]
    assert _spin(html)["spin"]["ready"]


def test_another_users_kept_url_is_not_used():
    states = {**I5, "image.car": _image(configurator_spin=SPIN)}
    html = _with_local_storage(states, _kept("someone-else", f"{SPIN['path']}?authSig=kept"))
    assert _spin(html)["fetched"] == [f"{SPIN['path']}?authSig=signed"]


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


def test_the_hero_comes_back_as_the_viewer_left_it():
    states = {**I5, "image.car": _image(configurator_spin=SPIN, configurator_interior=PANO)}
    turned = _hero_with_storage(states, json.dumps({"frame": 9, "mode": "exterior"}))
    assert _spin(turned)["spin"]["shown"] == 9 and 'class="hero__spin"' in turned
    inside = _hero_with_storage(
        states, json.dumps({"frame": 9, "mode": "interior", "yaw": 30, "pitch": -200})
    )
    hero = inside.split('<div class="band">')[0]
    assert 'class="pano"' in hero and "hero__spin" not in hero
    # A look past straight down is clamped, as dragging would.
    assert "rotateX(-80deg) rotateY(30deg)" in inside


@pytest.mark.parametrize("junk", ["not json", "[1, 2]", json.dumps({"frame": "x", "mode": "up"})])
def test_junk_in_storage_shows_the_default_view(junk):
    html = _hero_with_storage({**I5, "image.car": _image(configurator_spin=SPIN)}, junk)
    assert _spin(html)["spin"]["shown"] == 4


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
    stdout = _node(_EDITOR, json.dumps({"config": config, "change": change}))
    return json.loads(stdout)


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
