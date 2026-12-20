"""Refuse a pull request that would close its issue on merge.

Our issues stay open until a *stable* release ships the fix; a merge to
``main`` only reaches beta testers, if that. GitHub closes an issue the moment
a PR whose body says ``Fixes #N`` / ``Closes #N`` / ``Resolves #N`` merges, so
PR bodies say ``Refs #N``. That slipped twice (PR #321, PR #343) while it was
prose only.

The body is read from the command itself (a heredoc or ``--body``) and from a
``--body-file`` / ``-F`` on disk. Stdin bodies (``--body-file -``) arrive in the
command text as a heredoc, so they are covered too.
"""

from __future__ import annotations

import pathlib
import re
import shlex
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from _common import ROOT, allow, deny, payload, shell_command  # noqa: E402

_PR_WRITE = re.compile(r"\bgh\s+pr\s+(create|edit)\b")
# GitHub's closing keywords, with an optional repo prefix (owner/repo#N).
CLOSING = re.compile(
    r"\b(close[sd]?|fix(e[sd])?|resolve[sd]?)\b:?\s+([\w.-]+/[\w.-]+)?#\d+", re.IGNORECASE
)


def _body_files(command: str) -> list[str]:
    try:
        words = shlex.split(command, posix=True)
    except ValueError:
        return []
    files = []
    for i, word in enumerate(words[:-1]):
        if word in ("--body-file", "-F") and words[i + 1] != "-":
            files.append(words[i + 1])
    return files


def closing_refs(text: str) -> list[str]:
    return [m.group(0) for m in CLOSING.finditer(text)]


def main() -> None:
    command = shell_command(payload())
    if not _PR_WRITE.search(command):
        allow()

    text = command
    for name in _body_files(command):
        path = pathlib.Path(name)
        path = path if path.is_absolute() else ROOT / path
        try:
            text += "\n" + path.read_text(encoding="utf-8")
        except OSError:
            continue

    found = closing_refs(text)
    if found:
        deny(
            f"The PR text says {', '.join(sorted(set(found)))}: GitHub would close that issue on "
            "merge, but our issues stay open until a stable release ships the fix. "
            "Write `Refs #N` instead."
        )
    allow()


if __name__ == "__main__":
    main()
