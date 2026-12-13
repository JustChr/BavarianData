# CLAUDE.md

BavarianData — a Home Assistant (HA) custom integration (Marketplace, HACS before HA 2026.11) that connects HA
directly to **BMW CarData**: a live MQTT stream plus a REST API, using the
user's personal BMW client ID. Domain: `bavariandata`. Repo:
`JustChr/BavarianData`. License: MIT. Read-only — CarData cannot command the car.

## Layout

- `custom_components/bavariandata/` — the integration (everything shipped to users).
  - `api.py` — REST client (auth headers, BMW's `CU-` error codes).
  - `rest.py` — the one way into REST: `TokenKeeper` (renews only near expiry, one renewal at a time; every renewal reconnects the stream) and `RestGateway` (token → quota claim → request). No HA imports. Every REST caller goes through `runtime.rest`.
  - `account_rest.py` — what an account asks BMW over REST, and when: containers, the bootstrap, each car's telematics/basic data/tyres, the catch-up, the daily refresh. HA-free behind an `AccountHost` Protocol that `__init__._EntryHost` implements; a strict fetch raises `FetchFailed`, which the service wrapper turns into `HomeAssistantError`.
  - `reauth.py` — the token-refresh loop and `ReauthGate` (on `runtime.reauth`): when a refused stream login is retried and when it opens a reauth flow (only when BMW rejected the login, never on a network error). HA-free behind `__init__._ReauthHost`; the config flow tells the gate through `authorized()` / `abandoned()` / `started_by_user()`. `ReauthGate.refused` (BMW rejected the login) makes the cars' entities unavailable.
  - `refusal.py` — every error a user reads, by translation key (`MESSAGES`, the English the log keeps). HA-free modules raise a `Refusal`; `as_ha_error` turns it into HA's error. Never raise a `HomeAssistantError` with a plain message (`tests/test_refusal.py` fails on it), and keep placeholders out of quotes (hassfest).
  - `entry_setup.py` — what `async_setup_entry` decides (options → coordinator, the history's one-time repairs, stored cars back as devices, registry fixes); `__init__.py` only builds the parts in order and wires them (setup, unload, removal).
  - Beside it, what a loaded account is and does: `runtime.py` (`CardataRuntimeData` on `entry.runtime_data`), `account.py` (tokens and reauth, the REST bootstrap, catch-up and poll loop, new cars and their metadata, `account_vins`), `vehicle_removal.py` (forgetting a car), `coverage_issues.py` (the coverage self-test's repairs), `frontend.py` (the card's Lovelace resource). Other modules import from these, never a private name from `__init__.py`.
  - `quota.py` — the 50-a-day count, reset at 00:00 UTC (`QuotaManager`), kept in a store across restarts; HA-free, `__init__._async_quota_manager` passes HA's `Store` and the exhaustion repair in.
  - `container.py` — the REST container every car reads, `FULL` (non-streamable + battery seed). BMW refuses a whole container over one field it won't serve (`conditionBasedServices`, 16–23 Oct 2026, #142); `retired_names`/`RETIRED_ENTRY_KEYS` clear the containers older releases made.
  - `services.py` — registers every service once from `async_setup`, each handler bound to a `ServiceContext` (`service_context.py`). The handlers live by kind: `service_fetch.py` (asks BMW, spends quota; the portal activation), `service_read.py` (the `get_*` answers), `service_history.py` (trip class/start, export, statistics). A handler finds its account only through `ctx.resolve_target`, and its car through `ctx.target_car` (a `device_id` picker, `vin` or `entry_id`). The rules are HA-free in `service_target.py`: with two cars, a one-car service refuses a call that names none. What the handlers work out (month/date/limit arguments, export files, the evcc block, the portal activation's attributes and errors) is HA-free in `service_answers.py`; `tests_ha/test_services.py` calls every service.
  - `assist.py` / `assist_api.py` — the BavarianData LLM API: six read-only tools a conversation agent (or HA's MCP server) can call. `assist.py` is HA-free and decides what an answer may hold (no VIN, ids, coordinates, curves; the open/unlocked rule shared with the `car_left_open` blueprint); the adapter is registered once from `async_setup` and reads through the read services.
  - `device_flow.py` — OAuth 2.0 device-authorization flow (no HA imports; unit-testable).
  - `stream.py` — MQTT streaming client (paho-mqtt).
  - `coordinator.py` — central state: token refresh, stream lifecycle, quota, charging-session tracking + `bavariandata_charging_*` events, derived charged-energy sensors. Its read side (fuel, mileage, battery size, SoC, range, the bridge snapshot, efficiency) is the `CarReports` mixin in `car_reports.py`, so the public API stays on the coordinator.
  - The coordinator's engines, each reaching it only through a small host Protocol (the charging, trip and report engines import the same few HA helpers it does, so they run under `tests/fake_ha.py` too): `vehicle_charging.py` (sessions, meter, derived energy; its rules are written down in `docs/reference/charging-model.md` — change a rule there first; mixed in from `charging_restart.py` (a charge across a restart), `charging_plug_in.py` (the plug-in, fold, silent draw) and `charging_house.py` (price, meter, supply mix)), `vehicle_trips.py` (trip detection; mixed in from `trip_gps.py` (the fix), `trip_readings.py` (what a trip records at its ends), `trip_recorder.py` (storing it, late readings, the commute chain) and `trip_restart.py` (the stop flush, cut and resume)), `trip_capture.py`, `stream_health.py`, `vehicle_events.py`/`vehicle_triggers.py`, `vehicle_reports.py`; `car_signals.py` holds the signal and event names they share, `plug.py` the one answer to "is a cable in", `geo.py` the one distance formula. `places.py` (a car's position, the zone a record is filed under, Home and work) and `stream_repairs.py` (the stream's two repairs, latched) are the coordinator's `places` and `repairs`; engines ask `host.places`, never the coordinator's zone helpers. `descriptor_router.py` (`coordinator.router`) hands each stored reading to the entities that show it, by car and descriptor: an entity subscribes there (`router.subscribe(vin, descriptors, …)` inside `async_on_remove`), never to `signal_update` itself, which HA would run on a worker thread for every reading of every car. `event_payloads.py` declares every event's data as a `TypedDict` (`EVENT_PAYLOADS`); the engines build events with those types, the harness checks every fired event against them after each step, and `tests/test_event_payloads.py` holds the Events table of Feature-Automations (EN and DE) to the same fields. A new or renamed event field changes all three in one go. The module deliberately lacks `from __future__ import annotations`: with it, a `TypedDict` counts `NotRequired` fields as required at runtime.
  - `car_state.py` — everything the coordinator remembers about one car, in one `Vehicle` (parts: `charge`, `session`, `trip`, `gps`, `report`). Write through `coordinator._car(vin)`, read through `_peek(vin)`: a read never creates a car, and the empty `NO_CAR` it gets refuses writes. No HA imports.
  - `vehicle_options.py` — settings a car holds for itself (`options["vehicles"][VIN]`): trips, wallbox meter + losses, evcc publish, mileage allowance, ABRP, Spritmonitor, the configurator's upholstery. A car holds a screen's group whole or uses the account-wide keys; single-car accounts write the account-wide keys, except the mileage allowance, ABRP, Spritmonitor and the upholstery, which are always the car's own (a car added later must not inherit a lease, a token, a Spritmonitor vehicle or seats). No HA imports.
  - `abrp.py` — the ABRP live push: the point (unknown sends nothing; position only with its own switch), the settings, the HTTP send to Iternio's `tlm/send`. HA-free; `abrp_push.py` sends on change (2 s debounce) and on a 30 s heartbeat. `abrp_key.py` is empty in git; `release.yml` writes the project key in from the `ABRP_API_KEY` secret.
  - `spritmonitor.py` — the opt-in Spritmonitor.de charging log: one entry per finished plug-in, sent once the cable is out (never live, no back-fill), the entry mapping and the API calls. HA-free; `spritmonitor_push.py` sends on `signal_history` (10 s debounce) and retries hourly, keeping a sent log (and the salt of each entry's `clientid`) in its own store, which a removed car is dropped from. The application id (`APP_ID`) is Spritmonitor's id for this integration and sits in git: it names the client and grants nothing without the user's token, so every install uses the same one and there is no field for it. `tests/test_spritmonitor_contract.py` freezes what goes on the wire (every request, the entry for each kind of charge, the clientid hashes, the stored sent log): a change there is approved with `--snapshot-update` and said in the changelog.
  - `route_weather.py` — the opt-in weather along each trip (`trip_weather`): the in-memory waypoints (5 min / 5 km, ~1 km rounding), the one Open-Meteo request after the trip (15-minute values, height-corrected), the record stored on `Trip.weather` (samples, no coordinates), and once a day each parked car's low/high (`outside_temperature`, on Real Range for the card's chart). HA-free; `trip_weather.py` is its engine (when to ask, one retry, the backfill of older trips), and `history/weather_consumption.py` turns it into 5 °C bands and the cold penalty in `coordinator.efficiency()`.
  - `mileage.py` — the mileage overview and allowance (lease or yearly limit), read off the daily odometer log in `history/odometer.py`; `service_calendar.py` — the car's service items (and a lease's end) as calendar events, with its own per-language texts. Both HA-free.
  - `config_flow.py` — setup wizard and reauth: client ID → device auth → cluster picker → in-browser bookmarklet activator. The activator (helper page, webhook, wait/paste/done screens) is `flow_activator.py`'s `StreamActivatorFlow`, shared by guided, manual and Configure; BMW has **no API** for Data Selection, it's portal-only.
  - `options_flow.py` — the Configure menu: account-wide screens, "Share live data" (MQTT bridge, ABRP), "Fetch now", "Connection"; the screens with a car's own settings (picker, charging costs, evcc, ABRP, trips, mileage, the configurator's upholstery) are the `PerCarScreens` mixin in `options_cars.py`. What the flows work out (auth error details, car labels, evcc block, mileage arithmetic and checks) is HA-free in `flow_answers.py`; `tests_ha/test_flow_snapshots.py` pins every screen.
  - `configurator.py` — opt-in pictures and equipment names from BMW's online configurator (not CarData, unofficial, no quota): 360° spins (plain/lights/night), interior cube (in the upholstery picked under Configure → Vehicle image → Upholstery; basic data has none), MINI top view, option names. Keys are read from the configurator's settings file at fetch time. The Pillow work (spin, interior sheet, top view, option sheet) and the `Render` result are in `configurator_images.py`. No HA imports; `image.py` stores the files under `.storage/bavariandata_renders` and serves them behind HA's login.
  - `sensor.py` / `binary_sensor.py` / `image.py` / `device_tracker.py` / `calendar.py` / `entity.py` — entity platforms. One device per VIN. `sensor.py` holds the descriptor sensor and the setup; the other sensor classes are in `sensor_restore.py` (the restoring base), `sensor_account.py`, `sensor_charging.py`, `sensor_history.py` and `sensor_tyres.py` (source checks read them together through `tests/conftest.py`'s `sensor_source()`).
  - `sensor_plan.py` — which sensors each car gets (battery sensors only with a battery, cost sensors only with a tariff, registry entries restored as themselves, tyres following BMW's diagnosis). HA-free; `sensor.py` builds the entity each `Want` names. `sensor_values.py` — what the derived sensors show (states, attribute sets the card reads), HA-free too. `binary_sensor_plan.py` — the same for the binary sensors (which a car gets, device class and lock polarity, the trip flag's attributes and write throttle).
  - `descriptors.py`, `keys.py`, `units.py` — descriptor → entity mapping; `keys.py` derives the HA `translation_key` and is shared by runtime **and** generators so they can't drift.
  - `quality_scale.yaml` — our self-declared Quality Scale status (HA grades only core): Bronze–Gold done, Platinum's `strict-typing` too (`bash scripts/mypy.sh`); `async-dependency` exempt (paho, as core's MQTT). A change that breaks a rule's claim updates its line; `tests_ha/test_flow_edges.py` keeps the flows at 100 %.
  - `www/bavariandata-card.js` — bundled Lovelace card (vanilla JS, registered automatically by `__init__.py`; no build step). Groups entities via their `cluster`/`category` attributes, not names. The file is the core (shared helpers, entity picking, render dispatch, the editor); the views are `www/bavariandata-card-<part>.js` (`CARD_PARTS`: overview, clusters, charging, trips, map, stats, car, signed, styles), each `export default (Base, { …SHARED names }) => class extends Base`, mixed into the card's class. A method lives in exactly one file (`tests/test_card_parts.py`); a part reaches a core helper only through `SHARED`, never a static import (that would drop the `?v=`). Its strings are `www/bavariandata-card-strings-<lang>.js`, one file per language (`STRING_LANGUAGES`); the card loads English and the user's language only. The card imports parts and strings with its own `?v=`; all are served side by side (`LOVELACE_CARD_FILES`, which must list every `www/*.js`). The tests evaluate them as one script through `tests/card_source.py`; a test reading the card's text uses `card_text()` (every file) and `where()`.
- `tools/` — catalogue generation pipeline (see below).
- `tests/` — pytest, **no Home Assistant required** (see below); `tests_ha/` — the same against a real HA, Linux only.
- `docs/architecture.md` — diagrams (system, one account, a reading's path, the
  engines) and a one-line map of **every** module, including the ones this list
  leaves out. `tests/test_architecture_doc.py` fails until a new module has its
  row (and a removed one loses it); a moved part changes its box in the same commit.
- `docs/reference/` — BMW API notes + generated field reference.
- `blueprints/automation/bavariandata/` — the automation blueprints, as imported by URL. The integration ships the same files in `custom_components/bavariandata/blueprints/`, and `blueprint_files.py` copies them into the user's `blueprints/automation/bavariandata/` on setup (replacing only what it wrote itself). Edit one copy, copy it over the other (`tests/test_blueprint_files.py` fails until both match); `tests_ha/test_blueprint_*.py` run them in a real HA.
- `site/` — the website (Astro, GitHub Pages via `.github/workflows/pages.yml`).
  Renders `docs/wiki` (never write site-only manual pages), the descriptor
  catalogue (only descriptors with verified notes in
  `site/src/data/descriptor-notes.json` are indexable; the rest are noindex), the changelog (`/changelog/`: the stable releases of `CHANGELOG.md`,
  English only, generated by `scripts/prepare.mjs`; `npm run check` fails if it
  misses the newest stable), and the **shipped card, unmodified**, on a scrubbed capture of a
  real car (`site/src/demo/i5.json`, made by `site/scripts/capture_demo.py`
  from the live instance — read its output before committing; this repo is
  public). Own `package.json`; nothing from it ships to users.

## Generated files — never hand-edit

These are outputs of the `tools/` pipeline (inputs: BMW's catalogue exports +
the project-authored `tools/curated_titles.json` and
`tools/derived_entities.json`):

- `custom_components/bavariandata/catalogue.json`
- `custom_components/bavariandata/descriptor_metadata.py`
- `custom_components/bavariandata/translations/<lang>.json` (en, de, fr, it,
  es, nl, pl, pt, cs, sv, hu) — **only the `entity` block**; every other section
  (`config`/`options`/`services`/`issues`…) is hand-maintained and preserved by
  the generator. Outside English, entity names are BMW's own, from its
  per-language catalogue exports in `tools/catalogue_i18n/` (Hungarian has
  none, so its descriptor names fall back to English), except where
  `titles_i18n` in `tools/curated_titles.json` overrides one (BMW names some
  driver/passenger fields by side, wrong on right-hand drive)
- `custom_components/bavariandata/translations/en-GB.json` — fully generated,
  a *delta* over `en.json` (HA overlays a language on top of `en` key by key, so
  only the ~75 differing strings exist). `en.json` is **US English**; the US/UK
  word list is `tools/spelling_en_gb.json`. Re-run `tools/generate_en_gb.py`
  after **any** `en.json` edit, hand-written flow strings included
- `docs/reference/telematics-fields.md`

Entities without a BMW descriptor (derived/diagnostic sensors, device tracker,
vehicle image) are named from `tools/derived_entities.json` — never a hardcoded
`_attr_name`, or non-English installs silently fall back to English. Their
states are labeled in its `states` section; BMW's enum values in `_STATE_ROWS`
(`generate_translations.py`), one row per raw token in all eleven languages. A
state Home Assistant should translate is a lowercase slug, and
`tests/test_catalogue.py` fails on any state label missing in any language (#300).

To change an entity name, edit `title_en` in `tools/curated_titles.json`, then
re-run steps 1–5 from `tools/README.md` (`build_catalogue.py`,
`generate_metadata.py`, `generate_translations.py`, `generate_reference_doc.py`,
`generate_en_gb.py`) and run `python -m pytest tests/test_catalogue.py`
(checks consistency and generator idempotence).

## Tests

```
python -m pytest tests/
```

Deps: `requirements_test.txt` — light on purpose (aiohttp, pytest, PyYAML,
paho-mqtt so `stream.py` imports, plus a pinned `ruff`); nothing there pulls in
Home Assistant. paho is the one shipped dependency nothing else watches (HA pins
it): `tests/test_paho_contract.py` pins every paho call the stream makes with real
clients, and `.github/workflows/paho-canary.yml` runs the stream tests weekly on the
newest paho, pre-releases included. Test fakes of paho must keep its real
signatures. `tests/conftest.py`
loads integration modules in isolation via a synthetic package so nothing
imports Home Assistant — keep new test targets HA-import-free, or they won't be
testable here. Home Assistant itself cannot be imported on Windows, so there is
no real-HA harness; config-flow/entity behavior is verified against a live HA
instance manually.

**The coordinator does run under test**, against `tests/fake_ha.py` — eight
small stand-ins for the HA names it imports, plus a virtual clock. Drive it with
`tests/harness.py`: `send()` batches in BMW's wire shape, `advance_to()` fires
timers and the 30 s watchdog, `restart()` replays HA's stop flush and the entity
restore (lowercase enum slugs, either order), `fix()` sends GPS halves the way
BMW does. After **every** step it checks invariants and fails on any error the
integration logged and swallowed, or on a history section a restart would not
load back as held (saved to the wrong one of its two files, or not saved). On top of it:

- `test_scenarios_charging.py` / `test_scenarios_trips.py` — named scenarios
  that assert their point and snapshot their timeline;
- `test_coordinator_robustness.py` — malformed input and two seeded fuzzers,
  loose charging timelines and whole random days (drives, home/away/AC
  charges, the meter, a price, the real cars' descriptors from `tests/cars`,
  tyres, restarts); a failure prints its seed (`_fuzz(seed)`, `_fuzz_day(seed)`);
- `test_replays.py` — every `tests/replays/*.ndjson` (a trip capture, run
  through `tools/anonymize_capture.py` first — this repo is public) replayed
  and snapshotted.

**The refactoring gate** (`scripts/golden.py`, `tests/trace.py`): with
`BAVARIANDATA_TRACE_DIR` set, every harness step writes down everything the
coordinator lets the outside world see — events with payloads, signals,
repairs, store writes, timers and every public getter, per car. `python
scripts/golden.py gate` proves a change behaves identically: traces twice
(determinism), against the base's code with this tree's tests laid over it
(behaviour), and with `BAVARIANDATA_TWIN=<min>` — a second car repeating the
first one's input later — where car A's lines must not change (isolation). A
refactor PR carries the `refactor` label, which runs the gate in CI. Keep the
harness on the coordinator's public methods only (so the base can run it),
and give a new public method a probe in `trace.py` (`test_trace.py` fails
otherwise). A test that asserts something account-wide is `@pytest.mark.solo`.
What Home Assistant shows is the gate's other half, in `tests_ha/` as
snapshots: `test_surface.py` (every device, entity entry, state and service of
a three-car account) and `test_flow_snapshots.py` (every setup and Configure
step). Approve an intended change with `--snapshot-update` and read the diff.

**Every coordinator bug fix adds a scenario or a replay** that fails without
the fix — prove it by reverting the fix once. A known bug not yet fixed is
pinned with `xfail(strict=True)`, so the fix has to remove the marker. `python scripts/prove_fix.py <tests>` does
the revert-and-rerun.

**`tests_ha/` runs against a real Home Assistant** (`pytest-homeassistant-custom-component`,
Linux only): `bash scripts/test_ha.sh` re-runs itself in WSL. It covers what must import HA --
the config flow, setup/unload, platforms, services -- with BMW answered at `api.py`'s request
functions (see `tests_ha/README.md`). CI's *Home Assistant tests* job combines both suites'
coverage and gates it per module (`scripts/coverage_modules.py --gate`): Silver's `test-coverage`
rule wants >95 % of every module, and the README's coverage badge says so. The README claims
Platinum *self-assessed* (HA grades only core); its quality badges link to the wiki Reference's
"Code quality" section, which must stay true to `quality_scale.yaml`.

Some tests run the shipped card under Node and skip themselves when it is
absent; CI pins Node 24 so that coverage cannot silently disappear.

`tests/test_card_snapshots.py` pins a golden render of **every card view for
every drivetrain**, so a layout change shows up as a readable diff instead of
having to be spotted by eye in Home Assistant. When a change to the card is
intended, approve it with `python -m pytest tests/test_card_snapshots.py
--snapshot-update` and **read the resulting diff** — that review is the point.
The harness freezes the clock and forces English; without that the snapshots
would rot daily. `tests/test_card_a11y.py` runs axe-core (jsdom, `npm ci`) over
every one of those renders, so a new view is audited as soon as it has a
snapshot: a chart with `role="img"` needs an `aria-label` saying what it shows.

## User documentation

User-facing docs live in three tiers — keep them **in lockstep with the code**:

- `README.md` — Tier-1 shop window only (overview, screenshots, requirements,
  the 4-step quick start, links into the Wiki). Keep it lean; detail belongs in
  the Wiki, not here.
- `docs/wiki/*.md` — the full manual and the **source of truth** for the GitHub
  Wiki (a separate git repo). Publish with `bash scripts/publish-wiki.sh` after
  changing any page. Pages reference screenshots via
  `raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/…`, so
  screenshot files must be committed to `main` for the images to load.
- `docs/reference/*` — generated deep reference; never hand-edit generated files.
- **The website** (`site/`) publishes the same `docs/wiki` pages where search
  engines and AI assistants can see them — GitHub serves the wiki `noindex`.
  A new wiki page needs one entry in `site/src/data/pages.json` (URL slug,
  search title and meta description, EN + DE; `tests/test_site_pages.py`
  enforces it). Build and check with `cd site && npm ci && npm run build &&
  npm run check` (every link, anchor and head tag); it deploys on push to `main`.
  After each deploy the workflow announces every sitemap URL to IndexNow (Bing,
  Yandex, …; key file `site/public/<32 hex>.txt` — don't delete it). Google needs
  Search Console: its token goes in the repo variable `GOOGLE_SITE_VERIFICATION`.

**A feature isn't done until its docs are updated in the same change.** Any new
config-flow step, Configure/options screen, card view, service (`services.yaml`),
option key, event, or derived entity needs its Wiki page/row — and, where it's a
visible screen, a screenshot (capture against the live HA instance; force English
first). Update the coverage matrix in [`docs/documentation-plan.md`](docs/documentation-plan.md)
too — that matrix is the definition of "documented everything," and reviewing it
is how you catch a gap. English is the source language; every page has a German
counterpart in `docs/wiki/de/DE-<page>.md` that changes **in the same commit**
(`tests/test_wiki_links.py` checks links, anchors and the EN↔DE pairing;
`tests/test_docs_lockstep.py` checks that every service in `services.yaml`
and every card view is described in both languages **and** present in the
coverage matrix).

## Claude Code tooling (`.claude/`)

Machinery for the rituals above, so they survive a fresh session instead of
living only in prose.

- **Hooks** (`.claude/hooks/`, wired in `.claude/settings.json`):
  `guard_generated.py` refuses writes to the pipeline's output and names the
  input to edit instead; `lint_touched.py` runs ruff on a `.py` and
  `node --check` on the card right after it is written; `commit_guard.py` asks
  before a commit that changes an English wiki page without its German
  counterpart, or that ships code while `## [Unreleased]` is empty.
- **Skills** (`.claude/skills/`): `regen` (the generators, in order),
  `release` (cut a beta or stable; named so because Claude Code has a built-in
  `/ship`, which would shadow it), `land` (check → PR → green CI → rebase-merge; not a
  release), `translate` (carry English text into all eleven languages, with the
  glossary and what stays English), `flow-ux` (mock up and check any setup or
  Configure screen against plain-language rules before building it; its
  `mock_flow.js` shoots a screen in the real HA dialog, or stages one the
  live instance can't reach, such as a second car), `review-pr` (reproduce a contributor's PR
  in a worktree, prove its test, judge it, report before acting), `support` (a user's issue or Discussion end to end: whole thread, facts
  before code, a drafted reply that links the wiki, never posted without a go), `triage` (read a user's diagnostics), `live`
  (zero-quota reads against the live instance), `shoot` (Playwright screenshots),
  `close` (end every session with it: park or land the work, gates if code
  changed, docs and wiki in line, memory pruned, close marker set).
- **Scripts:** `bash scripts/mypy.sh` runs `mypy --strict` against a real HA in WSL (CI's
  *Home Assistant tests* job runs the same; HA 2026.10 types its schemas as probatio's, so
  voluptuous is read as untyped there); `bash scripts/coverage.sh [--missing]` runs both suites in WSL and prints
  CI's per-module coverage table (and each below-95 % module's missed lines);
  `bash scripts/check.sh` runs CI's gates with CI's exact paths and
  ends GREEN/RED (`--no-tests` for lint only); `python tools/i18n_gaps.py` lists
  every missing, broken or stale translation across `translations/`, the card,
  the month report and the service calendar, grouped by language; `python scripts/prove_fix.py
  <tests>` reverts the non-test changes, requires the tests to fail, then
  restores; `python scripts/golden.py gate` is the refactoring gate (above);
  `bash scripts/mutation.sh run <group>` (WSL) runs mutmut on one group of the rules
  (`scripts/mutation.py`'s `GROUPS`; CI runs every group weekly in
  `mutation.yml`): each module's share of planted bugs the tests catch may not
  drop below `scripts/mutation_baseline.json`, and `--update` locks a rise in;
  `python tools/fetch_catalogues.py` fetches BMW's nine catalogue
  exports and reports changes by descriptor; `python tools/stable_changelog.py`
  drafts a stable's consolidated `[Unreleased]` from its betas;
  `python scripts/live_checks.py` (with `HA_URL`/`HA_TOKEN` set) checks the live instance
  against the invariants every build must hold, at zero quota, and is how a beta is proven;
  `python scripts/close_check.py` is the read-only report the `close` skill
  starts from (git leftovers, changes since the last close, changelog, wiki
  drift, memory budgets and stale paths).
- **Agent** (`.claude/agents/docs-lockstep.md`): reads a diff and reports which
  wiki pages, German counterparts, matrix rows and screenshots went stale.

Host names, addresses and credentials stay in local memory, never in these
files — this repo is public.

## Releases

Pushing to `main` is **not** a release — Marketplace (and HACS) users get
updates only from GitHub releases, and the Marketplace installs only a release
whose tag matches `manifest.json`'s `version`. Use `scripts/release.sh` (bash): bumps `manifest.json` version,
commits (`git add .` — so check for stray files first), tags `vX.Y.Z`, pushes,
and creates the release with `--notes-file`. Default is a beta pre-release
(`-beta.N`); pass `--stable` for a full release. Only release when the user
asks.

**The release notes are the `## [Unreleased]` section of `CHANGELOG.md`** — the
script refuses to run if it is empty, then rolls it over to the new version and
leaves a fresh empty one behind. So write the changelog *before* releasing; it
is the release, not a summary of it. Publish the wiki afterwards
(`bash scripts/publish-wiki.sh`) with a **stable** release when any `docs/wiki/`
page changed; a beta leaves it alone, since the wiki is what stable users read.

Version lives in `custom_components/bavariandata/manifest.json`. `hacs.json`
sets `zip_release: true` / `bavariandata.zip` (the release workflow expects the
zip asset). The manifest's `categories` (`vehicles_transport.cars_evs`,
`energy.ev_charging`) place it in the Marketplace's browse list.

The release workflow signs the zip's build provenance (`gh attestation verify`).
Every workflow pins its actions to a commit hash with the version as a comment
(Dependabot bumps both) and starts read-only; `tests/test_workflows.py` holds
both, with hassfest and the HACS action the two deliberate floating exceptions.
CodeQL and the OpenSSF Scorecard run weekly and on `main`.

## Constraints & hard-won quirks

- **REST quota: 50 requests / 24 h per account.** Enforced in `api.py`/
  `coordinator.py`; every manual service call spends one. Never add polling
  that burns quota — prefer the stream, cache what's fetched (the vehicle
  image entity is cached across restarts for exactly this reason).
- **BMW's MQTT broker is TLS 1.3-only** — the stream client must not offer
  lower versions.
- **One concurrent stream per account (GCID)** — reconnect logic must not race
  a second connection.
- **BMW device auth is flaky**: it can return `access_denied` even after a
  successful login. This is BMW-side; README's Troubleshooting documents the
  workaround ritual. Don't "fix" it in code beyond clear error messages.
- **hassfest forbids URLs inside translation strings** (`translations/*.json`).
- Descriptor selection ("Data Selection") is portal-only; per-descriptor
  streaming scopes are rejected by BMW — see
  `docs/reference/stream-scope-investigation.md` before revisiting.
- Minimum supported HA is **2026.10** (`hacs.json`; needed for the LLM tools'
  `ToolResult` and `integration`, and the device registry's `config_entry_id`) —
  don't use newer-only HA
  APIs without bumping it deliberately. That floor sets the **Python floor too**:
  HA 2026.10 requires **Python 3.14.2** (2026.2 was the last release to accept
  3.13), so every install runs 3.14+. CI tests 3.14 only and `pyproject.toml`
  targets `py314`; raising the HA floor means revisiting both.
- The source is **syntactically 3.14-only**. `ruff format` at `target-version =
  "py314"` drops the parentheses from multi-exception `except` clauses (PEP 758),
  so `except TypeError, ValueError:` appears throughout — valid on 3.14, a
  *syntax error* on 3.13, which therefore cannot even import this package. That
  is deliberate and matches the floor. Run the suite with 3.14; if the floor
  ever drops below 2026.3, lower `target-version` and re-run `ruff format`.
- Entities must keep exposing `cluster`/`category` attributes even when
  restored or `unknown` — the Lovelace card's cluster views depend on them.
  A car's entities are unavailable only while BMW refuses the login
  (`ReauthGate.refused`), and HA drops every attribute then; the card reads
  `login_refused` off the account's connection sensor and says so instead.
- README image links use absolute `raw.githubusercontent.com` URLs on purpose
  (the Marketplace's and HACS's info screens can't resolve relative paths).

## Conventions

- Python: `from __future__ import annotations`, type hints, module docstrings —
  match the existing style. A function may be at most as branchy as
  `[tool.ruff.lint.mccabe] max-complexity` in `pyproject.toml` allows: a ratchet
  that only goes down. Over it, split the function; never raise the number. Logging via module loggers; debug logging is
  opt-in (`debug_log` option) because it can contain VIN/GPS.
- User-facing strings live in `translations/`: the `entity` block is generated
  by the pipeline; the flow sections are hand-edited directly in **every** full
  language file. `tests/test_translations_parity.py` fails until a new or
  reworded English string exists in all of them with the same `{placeholders}`;
  the card's tables and the `STRINGS` of `history/export.py` and
  `service_calendar.py` are held to the same.
- Eleven full languages ship (en, de, fr, it, es, nl, pl, pt, cs, sv — the eight
  largest European languages BMW localizes its catalogue into, after en/de —
  and hu, which BMW doesn't localize: `NO_BMW_CATALOGUE` in
  `generate_translations.py`, BMW's field names stay English there).
  English and German stay first-class for the **wiki**; the others cover the
  product only. English itself is **US English**
  (`tire`, `color`, `authorize`) — `en-GB.json` and the card's `en-GB` table are
  generated deltas over it, and `tests/test_translations_dialect.py` fails on a
  British spelling in `en.json` or in the card's `en` table.
- Keep the card dependency-free vanilla JS; there is no bundler. The root
  `package.json` is **dev-only** — ESLint (`npx eslint
  custom_components/bavariandata/www`, config in `eslint.config.mjs`) — and
  nothing from `node_modules/` reaches a user. `no-unsanitized/property` is off
  there on purpose; `tests/test_card_escaping.py` guards escaping far more
  precisely, and the reasoning is written out in the config. The card is also
  type-checked (`npm run typecheck`, `scripts/typecheck_card.mjs`): no error at
  `tsconfig.json`'s level, with what Home Assistant provides declared in
  `types/card-env.d.ts`, and strict mode as a per-file ratchet in
  `types/strict-baseline.json` that may only go down. Type new code with JSDoc;
  after removing strict errors, `npm run typecheck -- --update` locks the lower
  count in. Never raise the baseline.
