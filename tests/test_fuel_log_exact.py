"""The fuel log to the last digit: thresholds from both sides, whole results.

``test_fuel_log.py`` tells the cars' stories; this pins what those, with their
whole litres and round distances, let slip (mutation testing). Expected figures
are worked out by hand.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from .conftest import load_module
from .test_fuel_log import START

fuel = load_module("history.fuel")


def _at(minutes: float):
    return START + timedelta(minutes=minutes)


def _iso(minutes: float) -> str:
    return _at(minutes).isoformat()


def _note(log, minutes, litres=None, percent=None, km=None, source=None):
    return fuel.note_reading(
        log, _at(minutes), litres=litres, percent=percent, km=km, source=source
    )


def _refuel(minutes: float, **fields) -> dict:
    return {"t": _iso(minutes), **fields}


# --- the report -----------------------------------------------------------------


def test_the_report_to_the_last_digit():
    log = {
        "refuels": [
            _refuel(0, km=10_000.04, before_l=9.96, after_l=55.51, before_pct=16.04, after_pct=92.5, src="car"),
            _refuel(600, km=10_612.0, km_before=10_605.5, before_l=12.25, after_l=58.0, src="car",
                    cost={"amount": 80.0, "currency": "EUR"}),
            _refuel(1200, km=11_000.0, before_l=20.0, after_l=60.06, src="car"),
        ],
        "last": {"t": _iso(1500), "km": 11_200.28, "litres": 45.01, "percent": 75.0, "src": "car", "low": {}},
    }  # fmt: skip

    assert fuel.report(log, _at(1600)) == {
        "refuels": [
            {
                "t": _iso(1200), "km": 11_000.0, "added_l": 40.1, "added_percent": None,
                "after_l": 60.06, "after_percent": None,
                "l_per_100km": 9.8, "window_km": 388.0, "window_from": _iso(600),
                "cost": None, "cost_per_l": None,
            },
            {
                "t": _iso(600), "km": 10_612.0, "added_l": 45.8, "added_percent": None,
                "after_l": 58.0, "after_percent": None,
                "l_per_100km": 7.1, "window_km": 605.5, "window_from": _iso(0),
                "cost": {"amount": 80.0, "currency": "EUR"}, "cost_per_l": 1.749,
            },
            {
                "t": _iso(0), "km": 10_000.04, "added_l": 45.5, "added_percent": 76.5,
                "after_l": 55.51, "after_percent": 92.5,
                "l_per_100km": None, "window_km": None, "window_from": None,
                "cost": None, "cost_per_l": None,
            },
        ],
        "average": {"l_per_100km": 8.2, "km": 993.5, "litres": 81.3, "windows": 2},
        "since_refuel": {"km": 200.3, "litres": 15.1, "l_per_100km": 7.5},
        "last": {"t": _iso(1500), "km": 11_200.28, "litres": 45.01, "percent": 75.0},
    }  # fmt: skip


def test_an_empty_or_garbled_log_reports_nothing():
    for log in ({}, {"refuels": None, "last": "yesterday"}, {"refuels": ["x"], "last": 5}):
        assert fuel.report(log, START) == {
            "refuels": [],
            "average": None,
            "since_refuel": None,
            "last": None,
        }


def test_since_the_refuel_shows_what_it_knows():
    """No odometer at one end is no distance; no litres, no litres used."""

    def since(refuel, last):
        log = {"refuels": [_refuel(0, **refuel)], "last": {"t": _iso(60), **last}}
        return fuel.report(log, _at(90))["since_refuel"]

    full = {"km": 1000.0, "after_l": 50.0}
    assert since(full, {"km": 1020.0, "litres": 48.0})["km"] == 20.0
    assert since(full, {"km": None, "litres": 48.0})["km"] is None
    assert since({"km": None, "after_l": 50.0}, {"km": 1020.0, "litres": 48.0})["km"] is None
    assert since(full, {"km": 1020.0, "litres": None})["litres"] is None
    assert since(full, {"km": 1020.0, "litres": 48.0})["litres"] == 2.0


def test_the_average_covers_exactly_the_last_year():
    log = {
        "refuels": [
            _refuel(0, km=1000, before_l=5, after_l=50),
            _refuel(10, km=1500, before_l=10, after_l=50),
        ]
    }
    year = timedelta(days=fuel.AVERAGE_DAYS)

    assert fuel.report(log, _at(10) + year)["average"]["windows"] == 1
    assert fuel.report(log, _at(10) + year + timedelta(seconds=1))["average"] is None


@pytest.mark.parametrize(
    ("before", "after", "per_l"), [(10, 50.03, 1.249), (10, 10.8, 62.5), (10, 10, None)]
)
def test_the_price_per_litre(before, after, per_l):
    log = {"refuels": [_refuel(0, before_l=before, after_l=after, cost={"amount": 50})]}

    assert fuel.report(log, START)["refuels"][0]["cost_per_l"] == per_l


def test_taking_back_a_cost_that_was_never_entered_is_fine():
    log = {"refuels": [_refuel(0)]}

    assert fuel.set_cost(log, _iso(0), None) is True
    assert log == {"refuels": [_refuel(0)]}


# --- the windows ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("km", "used", "hybrid", "rate"),
    [
        (150, 15, False, 10.0),  # the shortest window
        (149.9, 15, False, None),
        (200, 60, False, 30.0),  # the thirstiest, and one drop more
        (200, 60.1, False, None),
        (200, 4, False, 2.0),  # the thriftiest without a plug
        (200, 3.9, False, None),
        (200, 0.8, True, 0.4),
        (200, 0, True, None),
    ],
)
def test_a_window_at_its_limits(km, used, hybrid, rate):
    log = {
        "refuels": [
            _refuel(0, km=1000, after_l=70),
            _refuel(60, km=1000 + km, before_l=70 - used),
        ]
    }

    found = fuel.windows(log, hybrid=hybrid)
    assert [window["l_per_100km"] for window in found] == ([] if rate is None else [rate])


def test_a_window_to_the_last_digit():
    log = {
        "refuels": [
            _refuel(0, km=1000.04, after_l=60.55),
            _refuel(60, km=1500.5, km_before=None, before_l=20.2),
        ]
    }

    assert fuel.windows(log) == [
        {"from": _iso(0), "to": _iso(60), "km": 500.5, "litres": 40.3, "l_per_100km": 8.1}
    ]


@pytest.mark.parametrize("missing", ["km", "after_l"])
def test_a_window_needs_both_ends(missing):
    start = _refuel(0, km=1000, after_l=60)
    end = _refuel(60, km=1500, before_l=20)
    assert fuel.windows({"refuels": [start, end]})
    assert fuel.windows({"refuels": [{**start, missing: None}, end]}) == []
    assert fuel.windows({"refuels": [start, {**end, "km": None}]}) == []


def test_litres_from_two_sources_make_no_window():
    start = _refuel(0, km=1000, after_l=60, src="car")
    end = _refuel(60, km=1500, before_l=20, src="tank")

    assert fuel.windows({"refuels": [start, end]}) == []
    # An unknown source is any source, whichever end it is missing at.
    assert fuel.windows({"refuels": [start, {**end, "src": None}]})
    assert fuel.windows({"refuels": [{**start, "src": None}, end]})


# --- taking a reading -------------------------------------------------------------


def test_a_reading_is_kept_whole():
    log = {}
    assert _note(log, 0, 50.5, 80.0, 1000.0, "car") == fuel.CHANGED_READING
    first = {"t": _iso(0), "litres": 50.5, "percent": 80.0, "km": 1000.0, "src": "car"}
    assert log == {"refuels": [], "last": first}

    # The same instant again, or an earlier one, is a replay.
    assert _note(log, 0, 40, 70, 1001) is None
    assert log["last"] == first
    # No litres, so no source for them; a lower odometer is a stale one.
    _note(log, 40, None, 78.0, 990.0, "car")
    assert log["last"] == {
        "t": _iso(40), "litres": None, "percent": 78.0, "km": 1000.0, "src": None,
    }  # fmt: skip
    _note(log, 80, None, 77.0)
    assert log["last"]["km"] == 1000.0


@pytest.mark.parametrize(
    ("litres", "percent", "kept"),
    [
        (0.8, None, (0.8, None)),
        (0, None, None),
        (None, 100.0, (None, 100.0)),
        (None, 100.5, None),
        (40, 101, (40.0, None)),
        (True, None, None),
    ],
)
def test_a_reading_no_tank_can_hold_is_none(litres, percent, kept):
    log = {}
    _note(log, 0, litres, percent)
    last = log.get("last")
    assert (None if last is None else (last["litres"], last["percent"])) == kept


def test_a_garbled_log_starts_over():
    log = {"refuels": "none", "last": "yesterday"}
    assert _note(log, 0, 50) == fuel.CHANGED_READING
    assert log["refuels"] == []


@pytest.mark.parametrize(
    ("litres", "percent", "refuel"),
    [(15.0, None, True), (14.9, None, False), (None, 28.0, True), (None, 27.9, False)],
)
def test_the_smallest_rise_that_is_a_refuel(litres, percent, refuel):
    log = {}
    _note(log, 0, None if litres is None else 10, None if percent is None else 20, 1000)
    changed = _note(log, 300, litres, percent, 1050)

    assert changed == (fuel.CHANGED_REFUEL if refuel else fuel.CHANGED_READING)
    assert len(log["refuels"]) == int(refuel)


@pytest.mark.parametrize(
    ("litres", "percent", "kept"),
    [
        (12.5, 60, (10, 12.5, "car", 20, 60)),  # half a threshold saw the fill
        (12.4, 60, (None, None, None, 20, 60)),
        (40, 24, (10, 40, "car", 20, 24)),
        (40, 23.9, (10, 40, "car", None, None)),
    ],
)
def test_a_refuel_keeps_only_the_signals_that_saw_it(litres, percent, kept):
    log = {}
    _note(log, 0, 10, 20, 1000, "car")
    _note(log, 300, litres, percent, 1050, "car")

    (entry,) = log["refuels"]
    assert entry == {
        "t": _iso(300), "km": 1050.0, "km_before": 1000.0,
        "before_l": kept[0], "after_l": kept[1], "src": kept[2],
        "before_pct": kept[3], "after_pct": kept[4],
    }  # fmt: skip


def test_the_log_keeps_its_newest_refuels():
    log = {"refuels": [{"n": n} for n in range(fuel.MAX_REFUELS - 1)], "last": None}
    _note(log, 0, 10)
    _note(log, 100, 40)
    assert len(log["refuels"]) == fuel.MAX_REFUELS
    assert log["refuels"][0] == {"n": 0}
    _note(log, 200, 10)
    _note(log, 300, 40)
    assert len(log["refuels"]) == fuel.MAX_REFUELS
    assert log["refuels"][0] == {"n": 1}
    assert log["refuels"][-1]["t"] == _iso(300)


# --- settling at the pump -----------------------------------------------------------


def _filled(minutes=0.0, **fields):
    entry = {"km": 1000.0, "after_l": 40.0, "after_pct": 60.0, "src": "car", **fields}
    return {
        "refuels": [_refuel(minutes, **entry)],
        "last": {"t": _iso(minutes), "km": 1000.0, "litres": 40.0, "percent": 60.0, "src": "car"},
    }


@pytest.mark.parametrize(
    ("minutes", "km", "settles"),
    [(30, 1002.0, True), (30.1, 1002.0, False), (30, 1002.1, False), (5, None, True)],
)
def test_settling_ends_after_half_an_hour_or_two_kilometres(minutes, km, settles):
    log = _filled()
    _note(log, minutes, 43, 64, km, "car")

    after = (log["refuels"][0]["after_l"], log["refuels"][0]["after_pct"])
    assert after == ((43, 64) if settles else (40, 60))
    assert len(log["refuels"]) == 1


def test_settling_only_raises_and_only_what_the_refuel_kept():
    log = _filled()
    assert _note(log, 5, 39, 61, 1000, "car") == fuel.CHANGED_REFUEL
    assert (log["refuels"][0]["after_l"], log["refuels"][0]["after_pct"]) == (40, 61)

    log = _filled(after_l=None)
    _note(log, 5, 44, 61, 1000, "car")
    assert (log["refuels"][0]["after_l"], log["refuels"][0]["after_pct"]) == (None, 61)


def test_settling_skips_litres_from_the_other_source_but_not_the_level():
    log = _filled()
    _note(log, 5, 44, 62, 1000, "tank")
    assert (log["refuels"][0]["after_l"], log["refuels"][0]["after_pct"]) == (40, 62)
    # Unknown on either side is any source.
    log = _filled(src=None)
    _note(log, 5, 44, 62, 1000, "tank")
    assert log["refuels"][0]["after_l"] == 44


# --- a fill that arrives in steps ----------------------------------------------------


def test_a_stop_keeps_its_lowest_reading_for_the_fill():
    log = {}
    _note(log, 0, 12, 20, 1000, "car")
    _note(log, 5, 11, 21, 1000, "car")
    assert log["last"]["low"] == {
        "t": _iso(0), "km": 1000.0, "litres": 12.0, "percent": 20.0, "src": "car",
    }  # fmt: skip
    _note(log, 10, 14, 24, 1001, "car")
    assert log["last"]["low"]["litres"] == 11.0  # the lowest of the stop so far
    assert log["last"]["low"]["percent"] == 20.0
    _note(log, 15, 40, 70, 1001, "car")

    (entry,) = log["refuels"]
    assert (entry["before_l"], entry["before_pct"], entry["km_before"]) == (11, 20, 1000)


def test_a_stops_lowest_reading_takes_a_signal_that_came_later():
    log = {}
    _note(log, 0, None, 20, 1000)
    _note(log, 5, 11, None, 1000, "car")
    _note(log, 10, 12, 21, 1000, "car")

    low = log["last"]["low"]
    assert (low["litres"], low["percent"]) == (11, 20)


def test_a_stops_lowest_litres_stay_with_their_source():
    log = {}
    _note(log, 0, 12, 20, 1000, "car")
    _note(log, 5, 8, 19, 1000, "tank")
    _note(log, 10, 8, 19, 1000, "tank")

    low = log["last"]["low"]
    assert (low["litres"], low["percent"], low["src"]) == (12, 19, "car")


@pytest.mark.parametrize(
    ("minutes", "km", "same_stop"),
    [(30, 1002, True), (30.5, 1002, False), (30, 1002.1, False), (30, None, True)],
)
def test_a_stop_lasts_half_an_hour_and_two_kilometres(minutes, km, same_stop):
    log = {}
    _note(log, 0, 12, None, 1000)
    _note(log, minutes, 11, None, km)

    assert ("low" in log["last"]) is same_stop


def test_a_low_from_before_the_drive_is_not_the_base():
    """The stop's lowest level counts at that stop only, not after driving on."""

    log = {}
    _note(log, 0, 12, None, 1000)
    _note(log, 5, 14, None, 1000)
    _note(log, 10, 18, None, 1005)  # six above the low, four above the last
    assert log["refuels"] == []


# --- litres that stand still ------------------------------------------------------------


def test_litres_are_current_for_a_day():
    day = timedelta(days=1)
    assert fuel.litres_current(START, START + day)
    assert not fuel.litres_current(START, START + day + timedelta(seconds=1))


def test_the_anchor_moves_only_with_the_litres():
    old = (START, 40.0)
    near, far = _at(10), _at(10.1)
    assert fuel.fuel_anchor(old, START, near, 45.0) == (START, 45.0)
    assert fuel.fuel_anchor(old, START, far, 45.0) == old
    assert fuel.fuel_anchor(old, far, far, 45.0) == (far, 45.0)
    for missing in ((None, near, 45.0), (START, None, 45.0), (START, near, None)):
        assert fuel.fuel_anchor(old, *missing) == old
        assert fuel.fuel_anchor(None, *missing) is None
