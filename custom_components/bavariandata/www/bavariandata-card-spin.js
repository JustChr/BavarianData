/*
 * BavarianData Card: the hero's 360° spin, drawn on one canvas.
 *
 * One part of the card class. bavariandata-card.js loads it from beside itself
 * (see CARD_PARTS there) and mixes it into BavarianDataCard.
 *
 * The tar part hands over the spin's frames once the tar is in. Each is kept
 * compressed as a Blob (the whole spin is about 2 MB), and only the frame
 * shown is decoded, into one ImageBitmap: a decoded 1280x720 frame is 3.7 MB,
 * all 36 would be 133 MB. Turning the car decodes the frame it turns to (some
 * 20 ms) and draws it on a canvas of the frame's own size, which CSS scales as
 * it does the still.
 */

// Pixels of drag per frame.
const SPIN_STEP_PX = 14;

/** Whether this browser can read and draw the spin; Node (the tests'
 * snapshots) and old browsers show the still instead. */
const _spinSupported = () =>
  typeof fetch === "function" && typeof createImageBitmap === "function" && typeof Blob === "function";

// How long the spin takes to fade in from the empty room.
const SPIN_FADE_MS = 400;

/** Fade `el` in, the fade having started at `since`. A repaint makes a new
 * canvas, so each picks the fade up where it is, through a negative delay,
 * and none starts over. */
const _spinFadeIn = (el, since) => {
  const gone = Date.now() - since;
  el.style.animation = gone < SPIN_FADE_MS ? `hero-fade ${SPIN_FADE_MS}ms ease-out ${-gone}ms both` : "";
};

export default (Base) => class SpinPart extends Base {
  /** The configurator turntable the hero wants, or null without one (or in a
   * browser that can't draw it). `ready` once its first frame is decoded;
   * `loading` until then, while it can still come.
   *
   * Configure -> Vehicle image set to BMW's configurator gives the image entity
   * a `configurator_spin` attribute: the path of a tar of frames, served by the
   * integration behind HA's login, plus the same spin with the lights on and as
   * the night scene. The hero shows the night scene after sunset at home, the
   * lights-on spin while the car reports its lights on, and the plain one
   * otherwise; all three share their frames, so the angle survives the swap.
   * Until a spin's first frame is in, the hero holds the empty room
   * (`_spinHold`), and the spin fades in from it. An attribute with
   * `columns` is the sprite of an older build, which this card doesn't read:
   * the still shows until the integration has drawn the car again. */
  _spinInfo(entityId, entities = []) {
    const st = this._st(entityId);
    const spin = st && st.attributes && st.attributes.configurator_spin;
    if (!spin || !spin.path || spin.columns != null || !_spinSupported()) return null;
    const frames = Number(spin.frames);
    if (!Number.isInteger(frames) || frames < 2 || frames > 100) return null;
    const sun = this._st("sun.sun");
    const lights = this._byDescriptor(entities, "vehicle.body.lights.isRunningOn");
    const lightsOn = !!lights && /^(on|true)$/i.test(String(lights.state));
    let variant = "day";
    if (spin.night_path && sun && sun.state === "below_horizon") variant = "night";
    else if (spin.lights_path && lightsOn) variant = "lights";
    const path = { day: spin.path, lights: spin.lights_path, night: spin.night_path }[variant];
    // A spin already read stays as it is when its signature is renewed.
    let have = this._spinState && this._spinState.path === path ? this._spinState : null;
    if (have && have.failed) {
      // A spin that would not load is fetched again once its retry is due
      // (asking for the entry starts it then).
      this._signedEntry(path, { fetched: true });
      if (!this._signFailed(path)) {
        this._spinRelease();
        have = null;
      }
    }
    const url = have ? null : this._signedUrl(path, { fetched: true });
    const state = have || (url ? this._spinLoad({ path, url, variant, frames }) : null);
    const ready = !!state && state.ready;
    const coming = state ? !state.failed : !!this._signedEntry(path, { fetched: true }) && !this._signFailed(path);
    return { path, variant, frames, ready, loading: !ready && coming };
  }

  /** Whether the hero stays empty while `want` is on its way, instead of
   * showing the entity's still: always, by day as after dark. The spin then
   * fades in from the empty room, rather than replacing a still that may show
   * another angle or, at night, the day. A spin that fails gives way to the
   * still. */
  _spinHold(want) {
    return !!want && want.loading;
  }

  /** The spin's state on the card for `want.path`, loading it on first ask.
   * It lives on the card, not in the DOM: a repaint draws the same bitmap on
   * a new canvas, and a `hass` update never fetches again. Another path (a
   * variant switch, another car) releases the one before. */
  _spinLoad(want) {
    const old = this._spinState;
    if (old && old.path === want.path) return old;
    this._spinRelease();
    const s = {
      path: want.path,
      variant: want.variant,
      frames: want.frames,
      blobs: new Array(want.frames).fill(null),
      bitmap: null,
      decoding: false,
      ready: false,
      failed: false,
      closed: false,
      ctx: null,
      shown: null,
    };
    this._spinState = s;
    this._tarFrames(want.url, want.frames).then(
      (blobs) => {
        if (s.closed) return;
        if (!blobs.some(Boolean)) throw new Error("no frames");
        this._signedFetched(s.path);
        s.blobs = blobs;
        this._spinDecode(s);
      }
    ).catch(() => {
      if (!s.closed) this._spinFail(s);
    });
    return s;
  }

  /** Nothing to draw came of `s`: the still shows. A kept signature HA no
   * longer takes is signed anew on the next paint; anything else is tried
   * again as a picture that would not load is. */
  _spinFail(s) {
    s.failed = true;
    this._signedRefused(s.path);
    if (!this._signFailed(s.path)) this._spinRelease();
    this._sig = null;
    this._render();
  }

  /** Decode the frame for the angle shown (or the nearest the tar has) and
   * draw it, closing the one before: one frame is decoded at a time, and only
   * one kept. Turning while a decode runs asks again when it ends, for the
   * angle then, so a fast drag never leaves a queue. */
  _spinDecode(s) {
    if (s.closed || s.decoding) return;
    const n = s.frames;
    const at = this._spinFrameNow(s);
    let next = -1;
    for (let d = 0; d <= n / 2 && next < 0; d++) {
      for (const i of [(at + d) % n, (at - d + n) % n]) if (next < 0 && s.blobs[i]) next = i;
    }
    if (next < 0) {
      // Not one frame this browser can decode (AVIF before Safari 16).
      if (!s.ready && !s.failed) this._spinFail(s);
      return;
    }
    if (next === s.shown) return;
    s.decoding = true;
    createImageBitmap(s.blobs[next])
      .then(
        (bitmap) => {
          if (s.closed) return bitmap.close();
          if (s.bitmap) s.bitmap.close();
          s.bitmap = bitmap;
          s.shown = next;
          if (s.ready) this._spinDraw();
          else this._spinFirst(s);
        },
        () => {
          // A frame this browser can't decode is left out; its neighbours stand in.
          s.blobs[next] = null;
        }
      )
      .then(() => {
        s.decoding = false;
        this._spinDecode(s);
      });
  }

  /** The first frame is in: the canvas takes over from the still. */
  _spinFirst(s) {
    s.ready = true;
    this._sig = null;
    this._render();
  }

  /** Draw the decoded frame. */
  _spinDraw() {
    const s = this._spinState;
    if (!s || !s.ctx || !s.bitmap) return;
    const canvas = s.ctx.canvas;
    if (canvas.width !== s.bitmap.width || canvas.height !== s.bitmap.height) {
      canvas.width = s.bitmap.width;
      canvas.height = s.bitmap.height;
    }
    s.ctx.clearRect(0, 0, canvas.width, canvas.height);
    s.ctx.drawImage(s.bitmap, 0, 0);
  }

  /** Close the bitmap and drop every frame. */
  _spinRelease() {
    const s = this._spinState;
    if (!s) return;
    // A download still running finishes unread.
    s.closed = true;
    if (s.bitmap) s.bitmap.close();
    s.bitmap = null;
    s.blobs = [];
    s.ctx = null;
    this._spinState = null;
  }

  /** Home Assistant detaches a card when the dashboard changes: the spin's
   * memory goes with it, and comes back when the card is shown again. */
  disconnectedCallback() {
    if (!this._spinState) return;
    this._spinRelease();
    this._sig = null;
  }

  /** Back on the page after `disconnectedCallback` released the spin: paint
   * again, which loads it again (from the browser's cache). */
  _spinResume() {
    if (this._sig === null && this._hass && this._config) this._render();
  }

  // Frame 4 is BMW's front three-quarter view, the still the entity shows.
  _spinFrameNow(spin) {
    const f = Number.isInteger(this._spinFrame) ? this._spinFrame : 4;
    return ((f % spin.frames) + spin.frames) % spin.frames;
  }

  _spinHtml(spin, name) {
    return `<div class="hero__spin" role="img" aria-label="${this._esc(name)}" title="${this._esc(
      this._t("spin_hint")
    )}"><canvas class="hero__canvas"></canvas></div>
          <ha-icon class="hero__spin-icon" icon="mdi:rotate-3d-variant"></ha-icon>`;
  }

  /** Drag (mouse or finger) across the hero to turn the car. The frame lives
   * on the card, not in the DOM, so a repaint keeps the angle. */
  _wireSpin() {
    const s = this._spinState;
    const el = this.shadowRoot.querySelector(".hero__spin");
    const canvas = el && el.querySelector("canvas");
    if (!s || !canvas || !canvas.getContext) return;
    s.ctx = canvas.getContext("2d");
    this._spinDraw();
    s.fadeFrom = s.fadeFrom || Date.now();
    _spinFadeIn(canvas, s.fadeFrom);
    let startX = null;
    let startFrame = 0;
    el.addEventListener("pointerdown", (ev) => {
      startX = ev.clientX;
      startFrame = this._spinFrameNow(s);
      if (el.setPointerCapture) el.setPointerCapture(ev.pointerId);
    });
    el.addEventListener("pointermove", (ev) => {
      if (startX === null) return;
      // Dragging right turns the car to the right, as on BMW's configurator.
      const n = s.frames;
      const frame = (((startFrame - Math.round((ev.clientX - startX) / SPIN_STEP_PX)) % n) + n) % n;
      if (frame === this._spinFrameNow(s)) return;
      this._spinFrame = frame;
      this._spinDecode(s);
    });
    const end = () => {
      if (startX !== null) this._heroSave();
      startX = null;
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
  }
};
