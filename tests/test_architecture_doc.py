"""``docs/architecture.md`` names every module the integration ships, and only those.

The architecture page is the contributors' map: its diagrams say what talks to
what, and its module map says which file owns which question. A map that
quietly misses the newest module is how a newcomer ends up writing a second
one, so this holds the map to the tree in both directions -- a module added
without a row fails, and a row left behind after a module is removed or renamed
fails too.

Only the module map is checked. The diagrams are judgment (which boxes are
worth drawing) and cannot be compared to anything mechanically.
"""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "custom_components" / "bavariandata"
DOC = ROOT / "docs" / "architecture.md"

# A module-map row starts with its path in backticks: | `history/store.py` | ...
_ROW = re.compile(r"^\| `([\w/]+\.py)` \|", re.MULTILINE)


def _shipped() -> set[str]:
    modules = set()
    for path in PACKAGE.rglob("*.py"):
        rel = path.relative_to(PACKAGE).as_posix()
        if "__pycache__" in rel or rel == "history/__init__.py":
            continue
        modules.add(rel)
    return modules


def _mapped() -> list[str]:
    section = DOC.read_text(encoding="utf-8").split("## Module map", 1)[1]
    return _ROW.findall(section)


def test_every_module_has_a_row() -> None:
    missing = sorted(_shipped() - set(_mapped()))
    assert not missing, (
        f"docs/architecture.md's module map has no row for {missing}: "
        "add one under the section whose job it does"
    )


def test_every_row_is_a_module() -> None:
    stale = sorted(set(_mapped()) - _shipped())
    assert not stale, f"docs/architecture.md maps modules that no longer exist: {stale}"


def test_each_module_is_mapped_once() -> None:
    rows = _mapped()
    twice = sorted({row for row in rows if rows.count(row) > 1})
    assert not twice, f"docs/architecture.md maps these more than once: {twice}"
