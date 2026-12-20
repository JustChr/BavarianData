---
paths:
  - "scripts/release.sh"
  - ".github/workflows/**"
  - "hacs.json"
  - "custom_components/bavariandata/manifest.json"
  - "CHANGELOG.md"
---

# Release packaging

What CLAUDE.md's *Releases* section leaves to here.

Version lives in `custom_components/bavariandata/manifest.json`. `hacs.json`
sets `zip_release: true` / `bavariandata.zip` (the release workflow expects the
zip asset). The manifest's `categories` (`vehicles_transport.cars_evs`,
`energy.ev_charging`) place it in the Marketplace's browse list.

The release workflow signs the zip's build provenance (`gh attestation verify`).
Every workflow pins its actions to a commit hash with the version as a comment
(Dependabot bumps both) and starts read-only; `tests/test_workflows.py` holds
both, with hassfest and the HACS action the two deliberate floating exceptions.
CodeQL and the OpenSSF Scorecard run weekly and on `main`.
