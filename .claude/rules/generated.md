---
paths:
  - "tools/**"
  - "custom_components/bavariandata/translations/**"
  - "custom_components/bavariandata/catalogue.json"
  - "custom_components/bavariandata/descriptor_metadata.py"
  - "custom_components/bavariandata/sensor*.py"
  - "custom_components/bavariandata/binary_sensor*.py"
  - "custom_components/bavariandata/keys.py"
  - "docs/reference/**"
---

# The generated files in detail

CLAUDE.md lists what is generated; `guard_generated.py` refuses hand-edits. This is the detail.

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
