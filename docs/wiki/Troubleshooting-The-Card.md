# Troubleshooting: the dashboard card

> 🇩🇪 [Deutsch](DE-Troubleshooting-The-Card)

Part of [Troubleshooting & FAQ](Troubleshooting-and-FAQ). The card is missing, shows an error, or shows key names instead of text.

- [No dashboard appears after setup](#no-dashboard-appears)
- [The card doesn't show up after an update](#the-card-doesnt-show-up-after-an-update)
- ["Custom element doesn't exist: bavariandata-card" in the mobile app](#custom-element-doesnt-exist-app)
- [Every card shows "Configuration error" after a reload](#config-error-after-reload)
- [The card shows names like `no_vehicle_title` instead of text](#card-shows-key-names)

## No dashboard appears after setup

<a id="no-dashboard-appears"></a>

Expected: nothing new turns up in the sidebar. BavarianData creates **entities
and devices**, not a dashboard. The bundled card registers itself as a dashboard
*resource*, which makes it available — you still place it yourself: open any
dashboard, **✏️ Edit → ➕ Add card**, pick **BavarianData Card**. See
[The dashboard card](The-Dashboard-Card).

If **BavarianData Card** isn't in the card picker at all, that *is* a fault —
carry on to the next two sections.

## The card doesn't show up after an update

<a id="the-card-doesnt-show-up-after-an-update"></a>
**Hard-refresh the browser** — the bundled card is cached aggressively.

## "Custom element doesn't exist: bavariandata-card" in the mobile app

<a id="custom-element-doesnt-exist-app"></a>

Symptom: the card renders fine in a desktop browser, but the Home Assistant
**companion app** (iOS or Android) shows a red *Configuration error* box reading
`Custom element doesn't exist: bavariandata-card`.

The card is registered once, for the whole instance — so if a browser sees it,
the integration side is fine and something on the phone is failing to load the
card file. Don't start clearing caches; two quick tests narrow it down first.

**Test 1 — open the same dashboard in the phone's own browser** (Safari on iOS,
Chrome on Android), not the app. Same rendering engine, different cache and
different connection settings, so this splits the problem in half:

- **Works in the browser, broken in the app** → it's the app's own frontend
  cache. Restarting Home Assistant or the phone does *not* clear it; you have to
  do it in the app:
  - iOS: **Settings → Companion App → Debugging → Reset frontend cache**, then
    force-quit the app (swipe it away) and reopen it.
  - Android: **Settings → Companion app → Troubleshooting → Clear cache**, then
    force-stop and reopen the app.
- **Broken in the browser too** → carry on to test 2.

**Test 2 — can the phone fetch the card file at all?** In the phone's browser,
open your Home Assistant address with this path appended:

```
/bavariandata/bavariandata-card.js
```

- **A wall of JavaScript** → the file is reachable, so the card is failing while
  it loads. The card loads more files from beside itself, one per group of
  views. If the browser console says *BavarianData card: could not load its
  parts*, one of them didn't arrive: try
  `/bavariandata/bavariandata-card-overview.js` the same way. A 404 there is
  the reverse proxy problem below. Otherwise, please open an issue with your
  iOS/Android version and, if you can get at them, the browser console errors.
- **404 / "not found"** → your connection can't reach the path. That's a
  **reverse proxy** (Nginx, Traefik, Caddy, Cloudflare Tunnel …) forwarding only
  the well-known paths — `/api/`, `/static/`, `/frontend_latest/` and friends.
  Custom cards live outside those: BavarianData's at `/bavariandata/`, Marketplace
  cards at `/local/community/` (`/hacsfiles/` before 2026.11). It has to forward everything. Home Assistant Cloud
  (Nabu Casa) does, and is unaffected.

Worth knowing for both tests: the companion app only uses your **internal** URL
when you've told it which Wi-Fi network is home (**Settings → Companion App →
Connection → Internal URL**, with an SSID set). Without that it uses the
external URL *even on your home Wi-Fi* — which is how a proxy problem hides
until you look at it on the phone. Test whichever URL the app is actually using,
and ideally both.

Cross-check if you have any other card from the Marketplace or HACS installed: if *it* is broken on the phone
too, the cause is the connection or the app, not this integration.

## Every card shows "Configuration error" after a reload

<a id="config-error-after-reload"></a>

Symptom: the cards render correctly when you first open Home Assistant, then
every one of them turns into a *Configuration error* box after pressing F5. A
hard refresh doesn't help; only a fresh browser session does.

Update the integration and restart Home Assistant. If it persists:

1. Go to **Settings → Dashboards → ⋮ → Resources** and check that
   `/bavariandata/bavariandata-card.js?v=…` is listed, with the `?v=` matching
   your installed version. It is created and kept up to date automatically.
2. If the list is missing or greyed out, your dashboard resources are
   YAML-managed. Add the resource yourself in `configuration.yaml`:

   ```yaml
   lovelace:
     mode: yaml
     resources:
       - url: /bavariandata/bavariandata-card.js
         type: module
   ```

   Since Home Assistant 2026.2 you can instead set `resource_mode: storage` on a
   YAML dashboard to let BavarianData manage the resource for you.

The cause was that the card used to be injected as a frontend module, which
Home Assistant renders into the page as a fire-and-forget `import()`. The
frontend's service worker can serve that page from its cache without it, so the
`bavariandata-card` element was never defined and every placed card fell back to
the error box — see [home-assistant/frontend#18728][fe18728]. Dashboard
resources are delivered with the Lovelace config instead and are loaded before
any dashboard renders.

[fe18728]: https://github.com/home-assistant/frontend/issues/18728

## The card shows names like `no_vehicle_title` instead of text

<a id="card-shows-key-names"></a>

Symptom: the card draws, but every label is a technical name with underscores
(`no_vehicle_title`, `tires` …) instead of words.

The card keeps its texts in files of their own, one per language
(`bavariandata-card-strings-en.js`, `bavariandata-card-strings-de.js` …), which
it loads from beside itself. Here the English one didn't arrive. The browser
console says so with the line *BavarianData card: could not load its en
strings*. If only your own language's file is missing, the card shows English
instead of names.

1. **Hard-refresh the browser**, or reset the app's frontend cache (see
   [the mobile-app section](#custom-element-doesnt-exist-app)).
2. Open your Home Assistant address with
   `/bavariandata/bavariandata-card-strings-en.js` appended. A 404 there is
   the same **reverse proxy** problem as in test 2 above: it has to forward
   everything under `/bavariandata/`.
