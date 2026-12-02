"""The month's charging tile names its warm-ups (charging model, 2026-12-02).

Preconditioning on the cable stays in the month's charged energy and cost, since
the house paid for it; the tile says how much of it was. Runs the shipped card
under Node with the bare-instance harness of ``test_card_number_format.py``.
"""

from __future__ import annotations

import pytest

from .test_card_number_format import NODE, _run

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

NIGHT = {
    "start": "2026-12-01T22:00:00+01:00",
    "grid_kwh": 21.18,
    "energy_kwh": 21.18,
    "location": {"zone": "Home"},
    "runs": [
        {"start": "2026-12-01T22:00:00+01:00", "grid_kwh": 19.44, "energy_kwh": 19.44},
        {
            "start": "2026-12-02T07:09:00+01:00",
            "grid_kwh": 1.74,
            "energy_kwh": 1.74,
            "preconditioning_only": True,
        },
    ],
}
LONE_WARM_UP = {
    "start": "2026-12-03T07:00:00+01:00",
    "energy_kwh": 0.79,
    "preconditioning_only": True,
    "location": {"zone": "Home"},
}
PLAIN = {"start": "2026-12-04T22:00:00+01:00", "energy_kwh": 10.0, "location": {"zone": "Home"}}


def _tile(sessions, language="en"):
    figures = _run({"f": ["_monthFigures", sessions]}, language=language)["f"]
    return figures, _run({"html": ["_monthFiguresHtml", figures, "2026-12"]}, language=language)[
        "html"
    ]


def test_the_tile_says_how_much_of_the_month_warmed_the_car():
    figures, html = _tile([NIGHT, LONE_WARM_UP, PLAIN])
    assert figures["precon"] == pytest.approx(1.74 + 0.79)
    assert figures["kwh"] == pytest.approx(21.18 + 0.79 + 10.0)  # still in the total
    assert "Charged, of which 2.5 kWh preconditioning" in html


def test_a_month_without_warm_ups_keeps_the_plain_label():
    _figures, html = _tile([PLAIN])
    assert ">Charged<" in html
    assert "preconditioning" not in html


def test_the_label_follows_the_language():
    _figures, html = _tile([NIGHT], language="de")
    assert "Geladen, davon 1,7 kWh Vorklimatisierung" in html
