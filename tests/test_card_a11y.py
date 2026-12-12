"""The card's golden renders pass an axe-core accessibility audit.

``scripts/a11y_card.mjs`` reads every render ``test_card_snapshots.py`` pins
and runs axe-core on it in jsdom: a chart a screen reader announces only as
"image", a button with no name, an ARIA attribute on the wrong element. A new
view is audited as soon as its snapshot exists.

Skipped without Node, like the other card tests (CI pins Node 24, so it
cannot silently disappear there). Without the dev packages it fails rather
than skips: ``npm ci`` installs them, and a check that quietly stops running is
worse than one that asks to be set up.
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def test_the_card_renders_pass_axe() -> None:
    assert (ROOT / "node_modules" / "axe-core").is_dir(), "run `npm ci` once for axe-core and jsdom"
    run = subprocess.run(
        [NODE, str(ROOT / "scripts" / "a11y_card.mjs")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=600,
        check=False,
    )
    assert run.returncode == 0, run.stderr or run.stdout
