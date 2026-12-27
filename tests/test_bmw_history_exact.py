"""BMW's charging history, read and merged, at every limit.

``test_history.py`` and ``test_plug_in_merge.py`` tell why the rules exist. Here
whole records are compared and each limit is tried on both sides, because
mutation testing showed renamed keys and limits off by one going unseen.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

cardata = load_module("history.cardata_history")
models = load_module("history.models")
pricing = load_module("history.pricing")

START = datetime(2026, 9, 7, 20, 0, tzinfo=UTC)
T0 = int(START.timestamp())
PAD = timedelta(minutes=5)


def _at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


def _charge(start, end, **more):
    return models.ChargingSession(vin="V", start=_at(start), end=_at(end), **more)


def _block(start, end, kw):
    return {"startTime": T0 + start, "endTime": T0 + end, "averagePowerGridKw": kw}


def _run(start, end, grid_kwh=None):
    return models.ChargeRun(start=_at(start), end=_at(end), grid_kwh=grid_kwh)


# --- one record of BMW's ------------------------------------------------------

RAW = {
    "startTime": T0,
    "endTime": T0 + 7200,
    "displayedStartSoc": 40,
    "displayedSoc": 62,
    "energyConsumedFromPowerGridKwh": 15.0,
    "mileage": 1000,
    "mileageUnits": "mi",
    "isPreconditioningActivated": True,
    "chargingLocation": {
        "mapMatchedLatitude": 48.1234567,
        "mapMatchedLongitude": 11.7654321,
        "streetAddress": " A 1 ",
    },
    "publicChargingPoint": {"potentialChargingPointMatches": [{"providerName": " Ionity "}]},
    "chargingBlocks": [
        "junk",
        {"startTime": "soon", "endTime": T0, "averagePowerGridKw": 99},
        _block(0, 1800, 10.12345),
        _block(1800, 3600, 9.0),
        _block(5400, 7200, 11.0),
    ],
}


def test_a_record_of_bmws_in_full():
    found = cardata.session_from_cardata("V", RAW, keep_coordinates=True)
    first = 10.12345 / 2 + 4.5
    assert found == models.ChargingSession(
        vin="V",
        start=START,
        end=_at(120),
        soc_start=40.0,
        soc_end=62.0,
        grid_kwh=15.0,
        grid_source="bmw",
        peak_power_kw=99.0,
        power_curve=[[0.0, 10.123], [1800.0, 9.0], [3600.0, 0.0], [5400.0, 11.0]],
        location={
            "zone": None,
            "address": "A 1",
            "lat": 48.12346,
            "lon": 11.76543,
            "provider": "Ionity",
        },
        location_assumed=False,
        mileage_km=1609.3,
        enriched=True,
        preconditioned=True,
        runs=[
            _run(0, 60, round(15 * first / (first + 5.5), 3)),
            _run(90, 120, round(15 * 5.5 / (first + 5.5), 3)),
        ],
        paused_s=1800,
    )
    assert found.location_assumed is False


def test_a_bare_record_of_bmws():
    raw = {"startTime": T0, "endTime": T0, "isPreconditioningActivated": "yes"}
    assert cardata.session_from_cardata("V", raw) == models.ChargingSession(
        vin="V", start=START, end=START, enriched=True
    )
    assert cardata.session_from_cardata("V", {"startTime": T0}) is None
    assert cardata.session_from_cardata("V", {"endTime": T0}) is None
    assert cardata.session_from_cardata("V", {"startTime": T0, "endTime": T0 - 1}) is None


def test_positions_stay_out_unless_asked_for():
    found = cardata.session_from_cardata("V", RAW)
    assert found.location == {"zone": None, "address": "A 1", "provider": "Ionity"}
    half = {**RAW, "chargingLocation": {"mapMatchedLatitude": 48.1}}
    assert cardata.session_from_cardata("V", half, keep_coordinates=True).location is None


@pytest.mark.parametrize(
    ("value", "units", "km"),
    [
        (1234.56, "KM", 1234.6),
        (1234.56, None, 1234.6),
        (100, "MILES", 160.9),
        (100, " mi ", 160.9),
        (None, "KM", None),
    ],
)
def test_the_odometer_of_a_record(value, units, km):
    assert cardata._mileage_km(value, units) == km


@pytest.mark.parametrize(
    ("matches", "name"),
    [
        ([{"providerName": "A"}, {"providerName": " A "}], "A"),
        ([{"providerName": "A"}, {"providerName": "B"}], None),
        (["A", {"providerName": 5}, {"providerName": " "}, {}, {"providerName": "A"}], "A"),
    ],
)
def test_the_provider_when_there_is_only_one(matches, name):
    assert cardata._provider({"potentialChargingPointMatches": matches}) == name


# --- blocks, stretches and runs -----------------------------------------------


def test_blocks_are_read_past_the_broken_ones():
    blocks = ["x", {"startTime": T0}, _block(60, 60, 1), _block(60, 120, 7), _block(0, 60, None)]
    assert cardata._blocks(blocks) == [(T0, T0 + 60, None), (T0 + 60, T0 + 120, 7.0)]


def test_blocks_join_across_ten_minutes():
    joined = [_block(0, 1800, 4), _block(2400, 4200, 8)]
    assert cardata._stretches(joined) == [(T0, T0 + 4200, 6.0)]
    apart = [_block(0, 1800, 4), _block(2401, 4201, 8)]
    assert cardata._stretches(apart) == [(T0, T0 + 1800, 2.0), (T0 + 2401, T0 + 4201, 4.0)]
    for unknown in (
        [_block(0, 60, None), _block(60, 120, 7)],
        [_block(0, 60, 7), _block(60, 120, None)],
    ):
        assert cardata._stretches(unknown) == [(T0, T0 + 120, None)]


@pytest.mark.parametrize(
    ("blocks", "end", "grid", "runs", "paused"),
    [
        ([_block(0, 1800, 4)], 2400, 5, [], 0),  # ten minutes of nothing is no pause
        ([_block(0, 1800, 4)], 2401, 5, [_run(0, 30, 5.0)], 601),
        # outside the record, or only touching it
        ([_block(-1200, 0, 4), _block(900, 1800, 4), _block(3600, 4000, 4)], 3600, 5,
         [_run(15, 30, 5.0)], 2700),
        # one stretch without a figure: none has one
        ([_block(0, 600, None), _block(1800, 2400, 6)], 2400, 5, [_run(0, 10), _run(30, 40)], 1200),
        ([_block(0, 600, 0), _block(1800, 2400, 0)], 2400, 5, [_run(0, 10), _run(30, 40)], 1200),
        ([_block(0, 600, 6), _block(1800, 2400, 6)], 2400, None, [_run(0, 10), _run(30, 40)], 1200),
        ([_block(0, 600, 6), _block(1800, 2400, 6)], 2400, 0, [_run(0, 10, 0.0), _run(30, 40, 0.0)],
         1200),
        ([_block(0, 600, 0), _block(1800, 2400, 3)], 2400, 5,
         [_run(0, 10, 0.0), _run(30, 40, 5.0)], 1200),
        ([_block(0, 600, 1), _block(1800, 2400, 2)], 2400, 1,
         [_run(0, 10, 0.333), _run(30, 40, 0.667)], 1200),
    ],
)  # fmt: skip
def test_the_runs_inside_a_record(blocks, end, grid, runs, paused):
    assert cardata._runs(blocks, T0, T0 + end, grid) == (runs, paused)


def test_the_curve_of_a_record():
    blocks = [
        "junk", {"averagePowerGridKw": 3.45678}, _block(-60, -30, 2), _block(900, 1200, 1.23456),
        _block(0, 60, 3), _block(60, 120, None),
    ]  # fmt: skip
    points, peak = cardata._power_curve(blocks, T0)
    assert points == [[0.0, 3.0], [120.0, 0.0], [900.0, 1.235]]
    assert peak == 3.457
    assert cardata._power_curve([_block(0, 60, None)], T0) == ([], None)
    assert cardata._power_curve(None, T0) == ([], None)


def test_a_stretch_that_ended_as_the_record_began_is_a_zero():
    points, _ = cardata._power_curve([_block(-60, 0, 2), _block(900, 1200, 4)], T0)
    assert points == [[0.0, 0.0], [900.0, 4.0]]


@pytest.mark.parametrize(("blocks", "kept"), [(120, 120), (121, 61), (240, 120), (241, 81)])
def test_a_long_curve_is_thinned_evenly(blocks, kept):
    rows = [_block(60 * i, 60 * i + 60, 7) for i in range(blocks)]
    points, _ = cardata._power_curve(rows, T0)
    assert len(points) == kept
    stride = -(-blocks // 120)
    assert points[:2] == [[0.0, 7.0], [60.0 * stride, 7.0]]


def test_thinning_never_drops_a_pause():
    rows = [_block(60 * i, 60 * i + 60, 7) for i in range(120)]
    rows += [_block(9000 + 60 * i, 9060 + 60 * i, 7) for i in range(9)]
    points, _ = cardata._power_curve(rows, T0)
    assert [7200.0, 0.0] in points


# --- which charges are the same -----------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "near"),
    [(90, 120, True), (90.1, 120, False), (-60, -30, True), (-60, -30.1, False), (20, 30, True)],
)
def test_charges_half_an_hour_apart_may_be_the_same(start, end, near):
    other = _charge(start, end)
    found = cardata._find_overlaps([other], _charge(0, 60), timedelta(minutes=30))
    assert found == ([other] if near else [])


@pytest.mark.parametrize(
    ("start", "end", "inside"), [(-5, 65, True), (-5.1, 60, False), (0, 65.1, False)]
)
def test_a_charge_inside_another_by_five_minutes(start, end, inside):
    assert cardata._contained(_charge(start, end), _charge(0, 60), PAD) is inside


@pytest.mark.parametrize(
    ("start", "end", "same"),
    [(30, 90, True), (31, 91, False), (0, 1, True), (60, 90, False), (60, 60, False)],
)
def test_half_of_the_shorter_charge_is_the_same_charge(start, end, same):
    assert cardata._same_span(_charge(0, 60), _charge(start, end)) is same


def test_a_charge_between_two_records_belongs_to_the_nearer():
    ours = _charge(60, 70, energy_kwh=1.0)
    far, near = _charge(0, 40), _charge(75, 120)
    found = cardata._mates([ours], [far, near], timedelta(minutes=30))
    assert found == [[], [ours]]


@pytest.mark.parametrize(
    ("ours", "theirs", "more", "frozen"),
    [
        ((50, 50), (40, 42), {}, True),
        ((50, 50), (40, 41.9), {}, False),
        ((50, 51), (40, 60), {}, False),
        ((None, None), (40, 60), {}, False),
        ((50, 50), (None, 60), {}, False),
        ((50, 50), (40, None), {}, False),
        ((50, 50), (40, 60), {"late_start": True}, False),
        ((50, 50), (40, 60), {"interrupted": True}, False),
    ],
)
def test_a_charge_level_that_stood_still_while_bmws_rose(ours, theirs, more, frozen):
    target = _charge(0, 60, soc_start=ours[0], soc_end=ours[1], **more)
    incoming = _charge(0, 60, soc_start=theirs[0], soc_end=theirs[1])
    assert cardata._soc_arc_was_frozen(target, incoming, PAD) is frozen


# --- what BMW's record adds ---------------------------------------------------


def _bmw(**more):
    more = {"grid_source": "bmw", "enriched": True, "grid_kwh": 9.0, **more}
    return _charge(0, 60, **more)


def test_an_empty_charge_takes_everything_bmw_knows():
    ours = _charge(0, 60)
    ours.end = None
    theirs = _bmw(
        soc_start=40.0, soc_end=50.0, mileage_km=1234.5, preconditioned=False,
        peak_power_kw=11.0, power_curve=[[0, 11.0]], location={"zone": None, "address": "A 1"},
        cost={"source": "bmw", "amount": 3},
    )  # fmt: skip
    cardata._enrich_in_place(ours, theirs)
    assert ours == theirs


def test_what_we_measured_ourselves_stays():
    before = {
        "soc_start": 41.0, "soc_end": 49.0, "mileage_km": 1.0, "preconditioned": True,
        "peak_power_kw": 10.0, "power_curve": [[0, 10.0]], "energy_kwh": 7.0, "grid_kwh": 8.0,
        "grid_source": "meter", "energy_mix": {"grid": 8.0},
        "location": {"zone": "zone.home", "lat": 1.0},
        "cost": {"source": "tariff", "amount": 2.0},
    }  # fmt: skip
    ours = _charge(0, 60, **before)
    theirs = _bmw(
        soc_start=40.0, soc_end=50.0, mileage_km=2.0, preconditioned=False, peak_power_kw=11.0,
        power_curve=[[0, 11.0]], cost={"source": "tariff", "amount": 3},
        location={"zone": None, "address": "A", "lat": 9.0, "lon": 2.0, "provider": "P"},
    )  # fmt: skip
    cardata._enrich_in_place(ours, theirs)
    before["location"] = {"zone": "zone.home", "lat": 1.0, "lon": 2.0, "provider": "P"}
    assert ours == _charge(0, 60, enriched=True, **before)


def test_no_place_on_either_side_stays_no_place():
    ours = _charge(0, 60, location={"zone": "zone.home"})
    cardata._enrich_in_place(ours, _bmw())
    assert ours.location == {"zone": "zone.home"}
    bare = _charge(0, 60)
    cardata._enrich_in_place(bare, _bmw())
    assert bare.location is None


@pytest.mark.parametrize(
    ("metered", "ours", "theirs", "kept"),
    [
        (True, "tariff", "bmw", "bmw"),
        (True, "tariff", "tariff", "ours"),
        (False, "tariff", "tariff", "theirs"),
        (False, "bmw", "tariff", "ours"),
        (False, None, "tariff", "theirs"),
    ],
)
def test_whose_cost_counts(metered, ours, theirs, kept):
    mine = None if ours is None else {"source": ours, "amount": 1}
    his = {"source": theirs, "amount": 2}
    target = _charge(0, 60, cost=mine)
    if metered:
        target.grid_kwh, target.grid_source = 8.0, "meter"
    cardata._enrich_in_place(target, _bmw(cost=his))
    assert target.cost == {"bmw": his, "theirs": his, "ours": mine}[kept]


@pytest.mark.parametrize(
    ("source", "metered", "cost", "mix"),
    [
        ("tariff", False, {"source": "tariff", "amount": 1, "partial": True}, None),
        ("bmw", False, {"source": "bmw", "amount": 1}, None),
        ("tariff", True, {"source": "tariff", "amount": 1}, {"grid": 1.0}),
        (None, False, None, None),
    ],
)
def test_a_level_that_stood_still_is_replaced_and_its_energy_dropped(source, metered, cost, mix):
    ours = _charge(
        0, 60, soc_start=50.0, soc_end=50.0, energy_kwh=1.0, energy_mix={"grid": 1.0},
        cost=None if source is None else {"source": source, "amount": 1},
    )  # fmt: skip
    if metered:
        ours.grid_kwh, ours.grid_source = 8.0, "meter"
    cardata._enrich_in_place(ours, _bmw(soc_start=40.0, soc_end=60.0))
    assert (ours.soc_start, ours.soc_end, ours.energy_kwh) == (40.0, 60.0, None)
    assert (ours.cost, ours.energy_mix) == (cost, mix)


@pytest.mark.parametrize(("named", "source"), [(None, "bmw"), ("meter", "meter")])
def test_bmws_energy_says_whose_it_is(named, source):
    ours = _charge(0, 60)
    cardata._enrich_in_place(ours, _bmw(grid_source=named))
    assert (ours.grid_kwh, ours.grid_source) == (9.0, source)


@pytest.mark.parametrize("grid_kwh", [9.0, None])
@pytest.mark.parametrize("paid", ["tariff", "bmw", None])
def test_a_charge_thought_at_home_that_was_not(grid_kwh, paid):
    """The house meter, mix and tariff go; what BMW says takes their place."""
    cost = None if paid is None else {"source": paid, "amount": 1}
    ours = _charge(
        0, 60, location_assumed=True, grid_kwh=8.0, grid_source="meter",
        energy_mix={"grid": 8.0}, cost=cost,
    )  # fmt: skip
    away = {"zone": "zone.work"}
    new = {"source": "tariff", "amount": 5}
    cardata._enrich_in_place(
        ours, _bmw(location=away, grid_kwh=grid_kwh, cost=new), PAD, "zone.home"
    )
    assert (ours.location, ours.location_assumed) == (away, False)
    assert (ours.grid_kwh, ours.grid_source) == (grid_kwh, None if grid_kwh is None else "bmw")
    assert ours.energy_mix is None
    assert ours.cost == (cost if paid == "bmw" else new)


def test_a_cost_typed_in_by_hand_stays_on_top():
    typed = pricing.entered_cost(12.5, "SEK", {"source": "tariff", "amount": 1})
    ours = _charge(0, 60, cost=typed)
    theirs = {"source": "bmw", "amount": 3}
    cardata._enrich_in_place(ours, _bmw(cost=theirs))
    assert ours.cost == {"amount": 12.5, "currency": "SEK", "source": "user", "replaced": theirs}


# --- the runs BMW saw ---------------------------------------------------------


def _with_runs(**more):
    return _bmw(runs=[_run(0, 20), _run(40, 60)], power_curve=[[0, 11.0]], **more)


@pytest.mark.parametrize(
    ("start", "end", "taken", "paused"),
    [
        (0, 60, True, 1200),
        (5, 60, True, 900),
        (5.1, 60, False, 0),
        (0, 55, True, 900),
        (0, 54.9, False, 0),
        (20, 60, False, 0),
        (-10, 60, True, 1800),
    ],
)
def test_a_charge_takes_bmws_runs_when_it_covers_them(start, end, taken, paused):
    ours = _charge(start, end, power_curve=[[0, 7.0]])
    cardata._adopt_runs(ours, _with_runs())
    assert (len(ours.runs), ours.paused_s) == (2 if taken else 0, paused)
    assert ours.power_curve == ([[0, 11.0]] if start == 0 and taken else [[0, 7.0]])


def test_runs_longer_than_the_charge_leave_no_pause():
    ours = _charge(0, 60)
    whole = _bmw(runs=[_run(0, 60)])
    cardata._adopt_runs(ours, whole)
    assert ours.paused_s == 0


def test_an_open_charge_takes_no_runs():
    ours = _charge(0, 60)
    ours.end = None
    cardata._adopt_runs(ours, _with_runs())
    assert ours.runs == []
    kept = _charge(0, 60, power_curve=[[0, 7.0]])
    cardata._adopt_runs(kept, _bmw(runs=[_run(0, 60)]))
    assert kept.power_curve == [[0, 7.0]]


# --- records and charges in groups --------------------------------------------


def test_two_records_of_one_charge_are_added_up():
    first = _bmw(grid_kwh=1.23456, location={"address": "A"}, energy_mix={"grid": 1.0})
    second = _charge(
        90, 120, grid_kwh=2.0, grid_source="bmw", enriched=True, location={"zone": "zone.work"}
    )
    whole = cardata._combined([second, first])
    assert (whole.start, whole.end) == (_at(0), _at(120))
    assert (whole.grid_kwh, whole.grid_source) == (3.235, "bmw")
    assert (whole.energy_mix, whole.location) == (None, {"zone": "zone.work"})
    assert first.end == _at(60)  # the record itself is left alone

    second.grid_kwh = None
    part = cardata._combined([first, second])
    assert (part.grid_kwh, part.grid_source) == (None, None)


@pytest.mark.parametrize(
    ("ours", "theirs", "start", "dropped"),
    [
        (10.0, 9.9, 5.1, True),
        (10.0, 10.0, 6, False),
        (10.0, 9.0, 5, False),
        (10.0, 9.0, -6, False),
        (10.0, 11.0, 6, False),
    ],
)
def test_a_later_part_does_not_replace_the_whole(ours, theirs, start, dropped):
    target = _charge(0, 120, grid_kwh=ours, grid_source="bmw")
    cost = {"source": "bmw", "amount": 1}
    part = _charge(start, 120, grid_kwh=theirs, grid_source="bmw", cost=cost)
    found = cardata._without_partial_figure(target, part, PAD)
    expected = (None, None, None) if dropped else (theirs, "bmw", cost)
    assert (found.grid_kwh, found.grid_source, found.cost) == expected


def _absorb(keep, others, inc):
    result = [keep, *others]
    count = cardata._absorb_fragments(result, [keep, *others], inc, keep, PAD)
    return count, result


def test_a_fragment_inside_bmws_record_is_absorbed():
    keep = _charge(
        10, 30, soc_start=42.0, soc_end=47.0, grid_source="meter", resumed=True,
        power_curve=[[0, 7.0]],
    )  # fmt: skip
    fragment = _charge(
        40, 58, soc_start=41.0, soc_end=52.0, peak_power_kw=12.0,
        power_curve=[[0, 7.0], [60, 7.5], [90, 8.0]],
    )  # fmt: skip
    inc = _bmw(
        soc_start=43.0, soc_end=50.0, runs=[_run(5, 30), _run(40, 60)],
        power_curve=[[0, 11.0], [60, 11.0]],
    )  # fmt: skip
    assert _absorb(keep, [fragment], inc) == (1, [keep])
    assert (keep.start, keep.end) == (_at(10), _at(60))
    assert (keep.soc_start, keep.soc_end, keep.peak_power_kw) == (41.0, 52.0, 12.0)
    assert keep.power_curve == fragment.power_curve
    assert (keep.grid_kwh, keep.grid_source) == (9.0, "bmw")
    assert keep.resumed is False
    assert keep.runs == []  # ten minutes late: outside the five allowed


def test_absorbing_adopts_the_runs_within_the_tolerance_given():
    keep, fragment = _charge(4, 30), _charge(40, 58)
    result = [keep, fragment]
    inc = _with_runs()
    cardata._absorb_fragments(result, [fragment], inc, keep, timedelta(minutes=3))
    assert keep.runs == []
    keep, fragment = _charge(4, 30), _charge(40, 58)
    assert cardata._absorb_fragments([keep, fragment], [fragment], inc, keep, PAD) == 1
    assert len(keep.runs) == 2


@pytest.mark.parametrize(
    ("more", "span"),
    [
        ({"enriched": True}, (40, 58)),
        ({"grid_kwh": 1.0, "grid_source": "bmw"}, (40, 58)),
        ({"cost": {"source": "user", "amount": 1}}, (40, 58)),
        ({}, (40, 66)),
    ],
)
def test_a_charge_of_its_own_is_not_absorbed(more, span):
    keep, other = _charge(0, 30), _charge(*span, **more)
    assert _absorb(keep, [other], _bmw()) == (0, [keep, other])


@pytest.mark.parametrize(
    ("ours", "named", "source"), [("meter", None, "bmw"), ("meter", "x", "x"), (None, "bmw", None)]
)
def test_an_absorbed_meter_gives_way_to_bmws_figure(ours, named, source):
    keep = _charge(0, 30, grid_source=ours)
    _absorb(keep, [_charge(40, 58)], _bmw(grid_source=named))
    assert keep.grid_source == source
    assert keep.grid_kwh == (9.0 if ours else None)


def test_an_equally_long_curve_does_not_replace_ours():
    keep = _charge(0, 30, power_curve=[[0, 7.0]])
    _absorb(keep, [_charge(40, 58)], _bmw(power_curve=[[0, 11.0]]))
    assert keep.power_curve == [[0, 7.0]]


def test_merging_counts_what_was_added_and_what_changed():
    ours = [_charge(0, 60), _charge(600, 660), _charge(1200, 1260, enriched=True, grid_kwh=9.0)]
    theirs = [
        _charge(1, 61, enriched=True, grid_kwh=9.0),
        _charge(300, 360, enriched=True, grid_kwh=4.0),
        _charge(1200, 1260, enriched=True, grid_kwh=9.0, grid_source="bmw"),
    ]
    ours[2].grid_source = "bmw"
    merged, added, updated = cardata.merge_cardata_sessions(ours, theirs)
    assert (added, updated) == (1, 1)
    assert [session.start for session in merged] == [_at(1200), _at(600), _at(300), _at(0)]


def test_without_tolerance_only_what_touches_is_the_same():
    ours = [_charge(0, 60)]
    late = _charge(60.01, 90, enriched=True)
    _merged, added, _updated = cardata.merge_cardata_sessions(ours, [late], tolerance_s=0)
    assert added == 1


def test_bmws_record_goes_to_the_charge_already_enriched():
    enriched = _charge(30, 60, enriched=True, energy_kwh=5.0)
    other = _charge(0, 28, energy_kwh=5.0)
    inc = _charge(0, 60, enriched=True, grid_kwh=12.0, grid_source="bmw")
    merged, _added, _updated = cardata.merge_cardata_sessions([other, enriched], [inc])
    assert merged == [enriched]
    assert (enriched.grid_kwh, enriched.start) == (12.0, _at(0))
