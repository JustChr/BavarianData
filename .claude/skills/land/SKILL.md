---
name: land
description: Land a finished change on main — check, branch, commit, push, open a PR, wait for CI, rebase-merge, pull. Use when asked to commit, merge, "land it", push a change to main, or open a PR for work in this repo. Not a release — pushing to main ships nothing to HACS users; use the release skill for that.
---

# Land a change on `main`

The maintainer's rule: **merge to `main` once CI is green, without asking.
Release only when asked** (that is `release`, not this).

## 1. Is the change complete?

- `git status --short` — every `??` must be something you meant to add.
- A user-visible change has its line under `## [Unreleased]` in `CHANGELOG.md`,
  written for users, crediting reporters by handle.
- Docs moved with it: wiki page **and** its `docs/wiki/de/DE-…` counterpart, the
  matrix row in `docs/documentation-plan.md`. The `docs-lockstep` agent reports
  what went stale if unsure.
- Changed English text? Run the `translate` skill first — `python tools/i18n_gaps.py`
  must list nothing.

## 2. Every gate, locally

```bash
bash scripts/check.sh
```

It runs CI's exact commands and paths and ends `GREEN` or `RED — …`. Do not
continue on red. **Run it as its own command and read its exit status** — never
`check.sh | tail … && git commit`: the pipe hands `&&` the exit status of `tail`,
so a red run commits anyway (it happened on PR #31).

`check.sh` covers CI's *Unit tests* job only. Two more jobs can turn a PR red;
run them locally when the change can trip them, since a CI round trip is slower:

- **Home Assistant tests** (real HA, `mypy --strict`, and every module at
  ≥95 % coverage across both suites). Run them whenever the change adds code or
  touches a module that imports HA: `bash scripts/coverage.sh --missing` (WSL)
  prints CI's per-module table and the lines a new branch left uncovered;
  `bash scripts/mypy.sh` for typing. New code without a test is the usual
  cause of red here.
- **Refactoring gate**: a change meant to alter no behaviour gets
  `python scripts/golden.py gate` locally and the `refactor` label on its PR
  (`gh pr edit <N> --add-label refactor`), which is what starts the job in CI.

A coordinator bug fix ships with a scenario or replay that fails without it:
`python scripts/prove_fix.py <tests>` must say `PROVEN` before you commit.

**A test that fails once and passes on a rerun is a finding, not a flake.**
Reproduce it under load — run it in a loop while a few busy processes hold the
CPU — before calling it noise. This repo's one "known flake" was a real race
that opened a second MQTT stream.

## 3. Branch, commit, push

On `main`, branch first: `git checkout -b <feat|fix|docs|chore>/<slug>`.

Stage **by path**, never `git add .` — the repo is public, and a stray capture or
diagnostics file is a leak. Commit message: an imperative subject in the repo's
style (`git log --oneline -10`), a body saying *why*, ending with the attribution
line from the system reminder. Write multi-line messages through a quoted
heredoc (`git commit -F - <<'EOF'`).

```bash
git push -u origin <branch>
```

## 4. Pull request

```bash
gh pr create --base main --title "<subject>" --body-file - <<'EOF'
<what changed and why, for a reviewer; anything unverified said plainly>

🤖 Generated with [Claude Code](https://claude.com/claude-code)
EOF
```

## 5. Wait for CI

```bash
gh pr checks <N> --watch --interval 20
```

Hassfest and the HACS action run **only** here — a local green does not cover
them (translation files and the manifest are what they reject). The *Home
Assistant tests* job is the slowest; wait for it, not just *Unit tests*. On red:
`gh run view <run-id> --log-failed`, fix, push to the same branch, watch again.

## 6. Merge and tidy

```bash
gh pr merge <N> --rebase          # rebase-merge; no --delete-branch
git checkout main && git pull
git branch -d <branch>
```

If the merge is refused by a permission check, **stop and hand the PR link to
the user** — never work around the refusal (no direct push to `main`, no other
merge path).

## 7. Afterwards

- If `current-status.md` in memory tracks this work, mark it merged (and
  unreleased).
- Say in one line that it is on `main` but **not released**, and whether the
  wiki needs publishing with the next release (`docs/wiki/` changed).
