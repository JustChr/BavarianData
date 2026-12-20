# CLAUDE.md

BavarianData — a Home Assistant (HA) custom integration (Marketplace, HACS before HA 2026.11) that connects HA
directly to **BMW CarData**: a live MQTT stream plus a REST API, using the
user's personal BMW client ID. Domain: `bavariandata`. Repo:
`JustChr/BavarianData`. License: MIT. Read-only — CarData cannot command the car.

Area detail lives in path-scoped rules that load when matching files are touched:
`.claude/rules/integration.md` (every module and its rules), `card.md` (the
Lovelace card), `tests.md` (harness, refactoring gate, real-HA suite),
`generated.md` (the generator pipeline), `docs.md` (wiki, website),
`release.md` (packaging and workflows).

## Layout

- `custom_components/bavariandata/` — the integration (everything shipped to users).
  Logic lives in HA-free modules behind small host Protocols, so it runs under
  `tests/`; the HA-importing files only build and wire. `docs/architecture.md`
  has diagrams and a one-line map of **every** module;
  `tests/test_architecture_doc.py` fails until a new module has its row (and a
  removed one loses it). The module-by-module rules are in
  `.claude/rules/integration.md` — read it before changing a module you haven't
  touched this session. Rules that hold everywhere:
  - Every REST caller goes through `runtime.rest` (`rest.py`: token → quota claim → request).
  - Every error a user reads is a `refusal.py` key; never raise a
    `HomeAssistantError` with a plain message (`tests/test_refusal.py` fails on it).
  - Coordinator state: write through `coordinator._car(vin)`, read through `_peek(vin)`.
  - An entity subscribes through `coordinator.router`, never to `signal_update` itself.
  - Event data is declared in `event_payloads.py`; a new or renamed event field changes it,
    the harness check and Feature-Automations (EN + DE) in one go.
  - Charging rules are written down in `docs/reference/charging-model.md` — change a rule there first.

  `www/` holds the bundled Lovelace card: vanilla JS, no build step (`.claude/rules/card.md`).
- `tools/` — catalogue generation pipeline (see below).
- `tests/` — pytest, **no Home Assistant required**; `tests_ha/` — the same against a real HA, Linux only.
- `docs/reference/` — BMW API notes + generated field reference.
- `blueprints/automation/bavariandata/` — the automation blueprints, as imported by URL. The integration ships the same files in `custom_components/bavariandata/blueprints/`, and `blueprint_files.py` copies them into the user's `blueprints/automation/bavariandata/` on setup (replacing only what it wrote itself). Edit one copy, copy it over the other (`tests/test_blueprint_files.py` fails until both match); `tests_ha/test_blueprint_*.py` run them in a real HA.
- `site/` — the website (Astro, GitHub Pages); renders `docs/wiki`. Own `package.json`; nothing from it ships to users (`.claude/rules/docs.md`).

## Generated files — never hand-edit

Outputs of the `tools/` pipeline; `.claude/hooks/guard_generated.py` refuses a
hand-edit and names the input to change. Detail in `.claude/rules/generated.md`.

- `custom_components/bavariandata/catalogue.json`
- `custom_components/bavariandata/descriptor_metadata.py`
- `custom_components/bavariandata/translations/<lang>.json` — **only the `entity` block**; every other section is hand-maintained
- `custom_components/bavariandata/translations/en-GB.json` — fully generated, a delta over `en.json`; re-run `tools/generate_en_gb.py` after **any** `en.json` edit
- `docs/reference/telematics-fields.md`

Entities without a BMW descriptor are named from `tools/derived_entities.json` —
never a hardcoded `_attr_name`. To rename an entity, edit
`tools/curated_titles.json` and run the `regen` skill.

## Tests

```
python -m pytest tests/
```

Deps are light on purpose (`requirements_test.txt`); nothing pulls in Home
Assistant, and `tests/conftest.py` loads modules in isolation — keep new test
targets HA-import-free. **The coordinator runs under test** against
`tests/fake_ha.py`, driven by `tests/harness.py`, which fails on any error the
integration logged and swallowed. Home Assistant can't be imported on Windows:
`tests_ha/` runs against a real HA in WSL (`bash scripts/test_ha.sh`). CI gates
coverage at >95 % per module across both suites.

**Every coordinator bug fix adds a scenario or a replay** that fails without
the fix — prove it with `python scripts/prove_fix.py <tests>`. A known bug not
yet fixed is pinned with `xfail(strict=True)`. A refactor PR carries the
`refactor` label and passes `python scripts/golden.py gate`. Snapshot changes
(`--snapshot-update`) are approved by **reading the diff**. Detail:
`.claude/rules/tests.md`.

## User documentation

**A feature isn't done until its docs are updated in the same change.** Any new
config-flow step, Configure/options screen, card view, service (`services.yaml`),
option key, event, or derived entity needs its Wiki page/row in `docs/wiki/`
**and** its German counterpart `docs/wiki/de/DE-<page>.md` in the same commit,
the row in [`docs/documentation-plan.md`](docs/documentation-plan.md), and — for
a visible screen — a screenshot (live HA, English forced). `README.md` stays a
lean shop window. Tiers, website and publishing: `.claude/rules/docs.md`.

## Claude Code tooling (`.claude/`)

- **Hooks** (`.claude/hooks/`, wired in `.claude/settings.json`, tested by
  `tests/test_claude_hooks.py`): `guard_generated.py` refuses writes to the
  pipeline's output; `lint_touched.py` runs `ruff check` (and, under CI's format
  paths, `ruff format --check`) on a `.py` and `node --check` on the card right
  after it is written; `commit_guard.py` asks before a commit that changes an
  English wiki page without its German counterpart, or ships code while
  `## [Unreleased]` is empty; `pr_body_guard` refuses a PR text with
  `Fixes/Closes/Resolves #N` (write `Refs #N`: issues stay open until a stable);
  `wiki_publish_guard` asks before `publish-wiki.sh` while pages wait for a
  stable; `live_guard` asks before restarting a Home Assistant and refuses
  deleting a config entry; `outward_guard` asks before a GitHub GraphQL
  mutation. Outward `gh` commands (comment, close, review) are `ask` rules.
- **Skills** (`.claude/skills/`): `regen`, `release` (named so because Claude
  Code has a built-in `/ship`), `land`, `translate`, `flow-ux`, `review-pr`,
  `support`, `triage`, `live`, `shoot`, `close` (end every session with it).
- **Scripts:**
  - `bash scripts/check.sh` — CI's gates with CI's exact paths, ends GREEN/RED (`--no-tests` for lint only).
  - `bash scripts/mypy.sh` — `mypy --strict` against a real HA in WSL.
  - `bash scripts/coverage.sh [--missing]` — CI's per-module coverage table.
  - `python tools/i18n_gaps.py` — every missing, broken or stale translation.
  - `python scripts/prove_fix.py <tests>` — reverts the non-test changes, requires the tests to fail, restores.
  - `python scripts/golden.py gate` — the refactoring gate.
  - `bash scripts/mutation.sh run <group>` (WSL) — mutmut on one group (`.claude/rules/tests.md`).
  - `python tools/fetch_catalogues.py` — fetches BMW's catalogue exports, reports changes by descriptor.
  - `python tools/stable_changelog.py` — drafts a stable's consolidated `[Unreleased]` from its betas.
  - `python scripts/live_checks.py` (with `HA_URL`/`HA_TOKEN`) — the live instance against every build's invariants, zero quota; how a beta is proven.
  - `python scripts/close_check.py` — the read-only report the `close` skill starts from.
- **Agent** (`.claude/agents/docs-lockstep.md`): reads a diff and reports which
  wiki pages, German counterparts, matrix rows and screenshots went stale.

Host names, addresses and credentials stay in local memory, never in these
files — this repo is public.

## Releases

Pushing to `main` is **not** a release — Marketplace (and HACS) users get
updates only from GitHub releases, and the Marketplace installs only a release
whose tag matches `manifest.json`'s `version`. Use the `release` skill
(`scripts/release.sh`: bumps the version, commits with `git add .` — so check for
stray files first — tags, pushes, creates the release). Default is a beta;
`--stable` for a full release. **Only release when the user asks.**

**The release notes are the `## [Unreleased]` section of `CHANGELOG.md`** — the
script refuses to run if it is empty. So write the changelog *before*
releasing; it is the release, not a summary of it. Publish the wiki
(`bash scripts/publish-wiki.sh`) with a **stable** release; a beta leaves it
alone, since the wiki is what stable users read.

Every workflow pins its actions to a commit hash with the version as a comment
(Dependabot bumps both) and starts read-only; `tests/test_workflows.py` holds
both, with hassfest and the HACS action the two deliberate floating exceptions.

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
