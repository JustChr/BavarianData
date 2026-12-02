"""A DC charge with no position reads *location unknown* in the card (D#180).

Runs the shipped card under Node with the bare-instance harness of
``test_card_number_format.py``.
"""

from __future__ import annotations

import pytest

from .test_card_number_format import NODE, _run

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

UNKNOWN = {
    "location": {"zone": None, "unknown": True},
    "location_assumed": False,
    "energy_kwh": 17.9,
}
ASSUMED = {"location": None, "location_assumed": True, "energy_kwh": 4.0}


def test_the_badge_says_the_place_is_unknown():
    out = _run({"en": ["_locationBadge", UNKNOWN]}, language="en")
    assert ">Location unknown<" in out["en"]
    assert "Ort unbekannt" in _run({"de": ["_locationBadge", UNKNOWN]}, language="de")["de"]


def test_an_assumed_home_keeps_its_badge():
    assert ">Home · assumed<" in _run({"b": ["_locationBadge", ASSUMED]}, language="en")["b"]


def test_an_unknown_place_counts_as_away_in_the_month():
    out = _run({"away": ["_isAway", UNKNOWN], "home": ["_isAway", ASSUMED]}, language="en")
    assert (out["away"], out["home"]) == (True, False)
