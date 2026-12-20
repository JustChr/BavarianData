"""Ask before publishing the wiki while pages wait for a stable release.

``scripts/publish-wiki.sh`` syncs the whole ``docs/wiki`` tree. While the newest
release is a beta, every page that changed since the last stable describes
behaviour stable users don't have yet -- and *any* publish, even a one-line
docs fix, ships all of them. The rule is written down (CLAUDE.md, the release
skill, memory) and was still broken four times, so it is checked here, at the
moment of the call.
"""

from __future__ import annotations

import re
import subprocess
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

from _common import ROOT, allow, ask, payload, shell_command  # noqa: E402

_PUBLISH = re.compile(r"publish-wiki\.sh")


def _git(*args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def held_pages(latest: str, stable: str, changed: list[str]) -> list[str]:
    """Wiki pages a publish would ship early: changed since a stable, newest tag a beta."""

    if not latest or not stable or latest == stable or "-" not in latest:
        return []
    return [p for p in changed if p.endswith(".md")]


def main() -> None:
    if not _PUBLISH.search(shell_command(payload())):
        allow()

    latest = _git("describe", "--tags", "--abbrev=0")
    stable = next(
        (t for t in _git("tag", "--list", "v*", "--sort=-v:refname").splitlines() if "-" not in t),
        "",
    )
    changed = _git("diff", "--name-only", f"{stable}..HEAD", "--", "docs/wiki").splitlines()
    pages = held_pages(latest, stable, changed)
    if not pages:
        allow()

    shown = "\n- ".join(pages[:12]) + ("\n- …" if len(pages) > 12 else "")
    ask(
        f"The newest release is {latest} (a beta). publish-wiki.sh syncs all of docs/wiki, so "
        f"this would also publish {len(pages)} page(s) changed since {stable} that stable users "
        f"don't have yet:\n- {shown}\nWait for the stable, or publish only with Chris's go."
    )


if __name__ == "__main__":
    main()
