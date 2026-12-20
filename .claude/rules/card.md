---
paths:
  - "custom_components/bavariandata/www/**"
  - "tests/test_card*.py"
  - "tests/card_source.py"
  - "types/**"
  - "site/src/demo/**"
---

# The Lovelace card

Moved out of CLAUDE.md so it loads only when the card or its tests are touched.

- `www/bavariandata-card.js` — bundled Lovelace card (vanilla JS, registered automatically by `__init__.py`; no build step). Groups entities via their `cluster`/`category` attributes, not names. The file is the core (shared helpers, entity picking, render dispatch, the editor); the views are `www/bavariandata-card-<part>.js` (`CARD_PARTS`: overview, clusters, charging, trips, map, stats, car, signed, styles), each `export default (Base, { …SHARED names }) => class extends Base`, mixed into the card's class. A method lives in exactly one file (`tests/test_card_parts.py`); a part reaches a core helper only through `SHARED`, never a static import (that would drop the `?v=`). Its strings are `www/bavariandata-card-strings-<lang>.js`, one file per language (`STRING_LANGUAGES`); the card loads English and the user's language only. The card imports parts and strings with its own `?v=`; all are served side by side (`LOVELACE_CARD_FILES`, which must list every `www/*.js`). The tests evaluate them as one script through `tests/card_source.py`; a test reading the card's text uses `card_text()` (every file) and `where()`.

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
