/*
 * BavarianData Card: signed URLs for the integration's pictures.
 *
 * One part of the card class. bavariandata-card.js loads it from beside itself
 * (see CARD_PARTS there) and mixes it into BavarianDataCard; what it takes from
 * the card's own scope arrives in SHARED.
 *
 * The configurator's pictures (the spin sprites, the interior, the top view,
 * the option sheet) are served behind HA's login, which an <img> or a CSS
 * background can't send, so the card asks HA to sign each path. HA signs with
 * a fresh token every time, and the browser caches by the whole URL: a card
 * that signed again on every dashboard switch or reload downloaded the picture
 * again. So one signature per path is shared by every card on the page and
 * kept in the browser until shortly before it expires. The paths carry the
 * render's timestamp, so a kept URL never shows an outdated picture; only its
 * signature runs out, and HA makes up a new signing key each time it starts,
 * so a restart (or a logout) turns every kept URL into a 401.
 *
 * A picture that fails to sign (HA restarting, no reception) stays failed for
 * a minute, and the card shows what it shows without it; the next repaint
 * after that tries again, so a dashboard left open (a wall tablet) gets its
 * pictures back once HA is up. One that signed but would not load is tried
 * again after a minute too (HA still starting answers 404), but after three
 * such failures in a row only hourly: a browser that can't show AVIF (Safari
 * before 16) would otherwise download the whole spin every minute. Nothing
 * hangs meanwhile: HA's websocket rejects a call when the connection
 * drops, and the browser ends a stalled picture with an error.
 */

/* By path: { url, until, ready, failed, retryAt, promise }. */
const SIGNED = new Map();
const SIGN_SECONDS = 24 * 3600;
// A signature is used until this long before it expires, never right up to it.
const SIGN_MARGIN_MS = 10 * 60 * 1000;
// A path that failed to sign, and one that signed but would not load, are
// asked for again no sooner than this.
const SIGN_RETRY_MS = 60 * 1000;
const LOAD_RETRY_MS = 3600 * 1000;
const LOAD_FAILS_BEFORE_BACKOFF = 3;
/* By path: the loads that failed in a row after signing, reset by one that works. */
const LOAD_FAILS = new Map();
const SIGNED_KEY = "bavariandata-signed";

/** The signed URLs this browser kept for `user`, path -> { url, until }. */
function _storedSigned(user) {
  try {
    const saved = JSON.parse(window.localStorage.getItem(SIGNED_KEY) || "null");
    const urls = saved && saved.user === user && saved.urls;
    return urls && typeof urls === "object" && !Array.isArray(urls) ? urls : {};
  } catch (e) {
    return {};
  }
}

function _keepSigned(user, path, url, until) {
  const now = Date.now();
  const urls = {};
  for (const [p, v] of Object.entries(_storedSigned(user))) {
    if (v && typeof v.url === "string" && v.until >= now) urls[p] = v;
  }
  urls[path] = { url, until };
  try {
    window.localStorage.setItem(SIGNED_KEY, JSON.stringify({ user, urls }));
  } catch (e) {
    /* blocked storage: the URL lasts until the page reloads */
  }
}

/** Load `url` ahead of showing it, so the card swaps to a finished picture
 * instead of a blank one; false when it would not load (401, gone). */
function _preload(url) {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(true);
    img.onerror = () => resolve(false);
    img.src = url;
  });
}

export default (Base) => class SignedPart extends Base {
  /** A signed URL for one of the integration's picture paths, or null until
   * the picture behind it has loaded; the card repaints then. */
  _signedUrl(path) {
    const entry = this._signedEntry(path);
    if (!entry) return null;
    if (entry.ready) return entry.url;
    if (!entry.failed) this._awaitSigned(path, entry.promise);
    return null;
  }

  /** True once signing or loading `path` has failed, until it is retried. */
  _signFailed(path) {
    const entry = path ? SIGNED.get(path) : null;
    return !!entry && entry.failed;
  }

  /** The shared entry for `path`, started on first ask; null when there is
   * nothing to sign with and nothing kept. */
  _signedEntry(path) {
    if (!path) return null;
    const now = Date.now();
    let entry = SIGNED.get(path);
    if (entry && entry.ready && entry.until < now) entry = null; // signature ran out
    if (entry && entry.failed && now >= entry.retryAt) entry = null; // try again
    if (entry) return entry;
    const hass = this._hass;
    const user = (hass && hass.user && hass.user.id) || "";
    const stored = _storedSigned(user)[path];
    const kept = stored && typeof stored.url === "string" && stored.until >= now ? stored : null;
    const canSign = !!hass && typeof hass.callWS === "function";
    if (!kept && !canSign) return null;
    entry = { url: null, until: 0, ready: false, failed: false, retryAt: 0 };
    let retryMs = SIGN_RETRY_MS;
    entry.promise = (async () => {
      // A URL kept from earlier is tried first. While the browser still caches
      // the picture, it loads from there even after an HA restart or a logout
      // voided the signature; once HA is asked again, that fails here (one
      // quick 401) and we sign anew.
      if (kept && (await _preload(kept.url))) {
        Object.assign(entry, { url: kept.url, until: kept.until, ready: true });
        return;
      }
      if (!canSign) throw new Error("cannot sign");
      const res = await hass.callWS({ type: "auth/sign_path", path, expires: SIGN_SECONDS });
      const url = hass.hassUrl ? hass.hassUrl(res.path) : res.path;
      const until = Date.now() + SIGN_SECONDS * 1000 - SIGN_MARGIN_MS;
      if (!(await _preload(url))) {
        const fails = (LOAD_FAILS.get(path) || 0) + 1;
        LOAD_FAILS.set(path, fails);
        if (fails >= LOAD_FAILS_BEFORE_BACKOFF) retryMs = LOAD_RETRY_MS;
        throw new Error("not loaded");
      }
      LOAD_FAILS.delete(path);
      Object.assign(entry, { url, until, ready: true });
      _keepSigned(user, path, url, until);
    })().catch(() => {
      // Until the retry: the entity's still in the hero, the drawn car, no
      // option pictures.
      Object.assign(entry, { failed: true, retryAt: Date.now() + retryMs });
    });
    SIGNED.set(path, entry);
    return entry;
  }

  /** Repaint this card once `path` is ready (or has failed), once per wait. */
  _awaitSigned(path, promise) {
    this._signWaits = this._signWaits || new Set();
    if (this._signWaits.has(path)) return;
    this._signWaits.add(path);
    promise.then(() => {
      this._signWaits.delete(path);
      this._sig = null;
      this._render();
    });
  }
};
