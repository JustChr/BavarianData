"""The CI workflows pin what they run and start from read-only permissions.

A tag such as ``actions/checkout@v7`` is a pointer its owner can move: whoever
controls the action's repository decides what runs next with our token, and
the release job holds the secret that goes into every user's zip. A commit hash
cannot move. Each pin carries its version as a comment (``# v7.0.1``), which is
what Dependabot reads and rewrites when it bumps one.

Two actions stay floating on purpose: Home Assistant's hassfest and the HACS
action stopped tagging releases, so a branch is the only thing to name.

Every workflow also declares top-level permissions that only read; a job that
needs to write (deploy the site, attach the zip, upload a scan) says so for
itself, so a new job starts with nothing it did not ask for.
"""

from __future__ import annotations

import pathlib
import re

import yaml

WORKFLOWS = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows"

# Upstream publishes these as branches only (see the module docstring).
FLOATING = {"home-assistant/actions/hassfest@master", "hacs/action@main"}

_PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+(\.\d+)*$")
_USES = re.compile(r"^\s*(?:- )?uses:\s*(.+?)\s*$", re.MULTILINE)


def _workflows() -> list[pathlib.Path]:
    found = sorted(WORKFLOWS.glob("*.yml"))
    assert found, "no workflows found"
    return found


def test_every_action_is_pinned_to_a_commit() -> None:
    loose = []
    for path in _workflows():
        for ref in _USES.findall(path.read_text(encoding="utf-8")):
            if ref.startswith("./") or ref in FLOATING:
                continue
            if not _PINNED.match(ref):
                loose.append(f"{path.name}: {ref}")
    assert not loose, (
        "pin these to a full commit hash with the version as a comment "
        f"(owner/action@<40 hex> # vX.Y.Z): {loose}"
    )


def test_every_workflow_starts_read_only() -> None:
    wrong = []
    for path in _workflows():
        permissions = yaml.safe_load(path.read_text(encoding="utf-8")).get("permissions")
        if not isinstance(permissions, dict) or any(
            v not in ("read", "none") for v in permissions.values()
        ):
            wrong.append(f"{path.name}: {permissions!r}")
    assert not wrong, (
        "give each workflow top-level `permissions:` that only read "
        f"(a job that writes asks for itself): {wrong}"
    )
