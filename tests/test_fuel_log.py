"""The fuel log of a petrol or diesel car, and BMW's lifetime figures.

A combustion car has no charging ledger, so its Fuel view is built from the
tank reading alone (``history/fuel.py``): a refuel is a jump of several litres
while the car stands still, and what the tank lost between two refuels, over
the odometer's kilometres, is the consumption. Where BMW sends its OBFCM
counters (``history/obfcm.py``) the view adds the car's lifetime figure; on a
plug-in hybrid those counters are the one honest consumption there is.

The shapes come from #130 (an X5 40d and a 118i: whole litres every few
minutes while driving, ±1 L jitter, a stale lower odometer mid-trip) and the
F87 M2 of #8 (litres in ``l``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from .conftest import load_module
from .harness import CoordinatorHarness

fuel = load_module("history.fuel")
obfcm = load_module("history.obfcm")

START = datetime(2026, 9, 1, 8, 0, tzinfo=UTC)


def _drive(log, minutes, litres, km, percent=None):
    return fuel.note_reading(
        log, START + timedelta(minutes=minutes), litres=litres, percent=percent, km=km
    )


def test_a_refuel_is_a_jump_while_parked():
    log = {}
    _drive(log, 0, 50, 10_000)
    _drive(log, 60, 15, 10_500)  # 35 L over 500 km
    assert (
        fuel.note_reading(log, START + timedelta(minutes=120), litres=62, km=10_500)
        == fuel.CHANGED_REFUEL
    )
    (refuel,) = log["refuels"]
    assert (refuel["before_l"], refuel["after_l"], refuel["km"]) == (15, 62, 10_500)


def test_jitter_is_not_a_refuel():
    log = {}
    _drive(log, 0, 40, 10_000)
    _drive(log, 5, 41, 10_003)  # the float wandering by a litre
    _drive(log, 10, 40, 10_006)
    _drive(log, 15, 44, 10_006)  # parked on a slope: 4 L is still the float
    assert log.get("refuels") == []


def test_a_rise_reported_far_from_the_pump_is_still_a_refuel():
    """Fuel never comes back by itself: 6 L more after 300 km means a fill.

    Until D#530 a rise more than 25 km from the reading before was taken for
    a drive and dropped, and the window across it then counted two tanks as
    one. The kilometres between stay out of both windows."""

    log = {}
    _drive(log, 0, 10, 10_000)
    _drive(log, 10, 60, 10_000)
    _drive(log, 400, 40, 10_306)
    _drive(log, 900, 46, 10_606)  # first heard from 300 km after the pump
    refuel = log["refuels"][-1]
    assert (refuel["km_before"], refuel["km"], refuel["before_l"]) == (10_306, 10_606, 40)
    # 20 L over 306 km closes the first window; the gap counts in neither.
    assert [w["km"] for w in fuel.windows(log)] == [306.0]


def test_the_level_settles_after_the_pump():
    log = {}
    _drive(log, 0, 12, 10_000)
    _drive(log, 30, 40, 10_000)  # mid-fill, or the float still rising
    _drive(log, 40, 58, 10_001)
    _drive(log, 45, 57, 10_002)  # jitter on the way out
    (refuel,) = log["refuels"]
    assert refuel["after_l"] == 58


def test_a_fill_reported_in_steps_is_one_refuel_from_the_lowest_level():
    # 40 %, then 46 % (below the threshold on its own), then 100 %.
    log = {}
    _drive(log, 0, None, 16_215, percent=40)
    _drive(log, 2, None, 16_215, percent=46)
    _drive(log, 4, None, 16_215, percent=100)
    (refuel,) = log["refuels"]
    assert (refuel["before_pct"], refuel["after_pct"]) == (40, 100)
    # A stop's lowest level is forgotten once the car drives on.
    log = {}
    _drive(log, 0, None, 16_000, percent=40)
    _drive(log, 2, None, 16_000, percent=46)
    _drive(log, 20, None, 16_030, percent=44)
    _drive(log, 22, None, 16_030, percent=51)
    assert log["refuels"] == []


def test_either_signal_is_a_refuel_but_keeps_only_what_saw_it():
    # The level saw the fill, the litres stood still: no "+0 L" refuel.
    log = {}
    _drive(log, 0, 42, 16_215, percent=40)
    _drive(log, 5, 42, 16_215, percent=100)
    (refuel,) = log["refuels"]
    assert (refuel["before_l"], refuel["after_l"]) == (None, None)
    assert (refuel["before_pct"], refuel["after_pct"]) == (40, 100)
    # Settling doesn't bring the litres back in.
    _drive(log, 10, 44, 16_215, percent=100)
    assert log["refuels"][0]["after_l"] is None
    # The litres saw it, the level stood still: the litres decide.
    log = {}
    _drive(log, 0, 20, 10_000, percent=30)
    _drive(log, 5, 60, 10_000, percent=30)
    (refuel,) = log["refuels"]
    assert (refuel["before_l"], refuel["after_l"], refuel["before_pct"]) == (20, 60, None)


def test_a_window_needs_litres_that_saw_both_its_refuels():
    log = {}
    _drive(log, 0, 10, 10_000, percent=15)
    _drive(log, 5, 60, 10_000, percent=100)  # both signals saw it
    _drive(log, 600, 42, 10_500, percent=40)
    _drive(log, 605, 42, 10_500, percent=100)  # only the level did
    assert fuel.windows(log) == []
    report = fuel.report(log, START + timedelta(days=1))
    assert [r["added_l"] for r in report["refuels"]] == [None, 50.0]
    assert report["refuels"][0]["added_percent"] == 60.0


def test_litres_from_the_tank_size_and_from_the_car_are_never_compared():
    """#240's litres disagree with the level by several litres. A switch
    between them, parked, is no refuel, and no window spans it."""

    log = {}
    t = fuel.SOURCE_TANK
    c = fuel.SOURCE_CAR
    fuel.note_reading(log, START, litres=26.9, percent=39, km=15_980, source=t)
    fuel.note_reading(
        log, START + timedelta(minutes=60), litres=38.0, percent=39, km=15_980, source=c
    )
    assert log["refuels"] == []
    # A fill seen in the tank-size litres, then the car's own figure later on.
    fuel.note_reading(log, START + timedelta(days=1), litres=10, percent=15, km=16_000, source=t)
    fuel.note_reading(
        log, START + timedelta(days=1, minutes=5), litres=66, percent=100, km=16_000, source=t
    )
    fuel.note_reading(log, START + timedelta(days=3), litres=30, percent=45, km=16_500, source=c)
    since = fuel.report(log, START + timedelta(days=3))["since_refuel"]
    assert (since["km"], since["litres"], since["l_per_100km"]) == (500.0, None, None)


def test_a_zero_or_impossible_tank_is_no_reading():
    # An empty tank doesn't drive to the pump: zero is BMW's "no reading", and
    # the next real level must not look like a fill.
    log = {}
    _drive(log, 0, None, 10_000, percent=55)
    assert _drive(log, 5, None, 10_000, percent=0) is None
    assert _drive(log, 6, 0, 10_000) is None
    assert _drive(log, 7, None, 10_000, percent=255) is None
    _drive(log, 10, None, 10_000, percent=55)
    assert log["refuels"] == []


def test_a_replay_and_a_stale_odometer_change_nothing():
    log = {}
    _drive(log, 60, 30, 10_000)
    # A REST catch-up hands back an older reading.
    assert _drive(log, 30, 55, 9_990) is None
    # #130: a 118i repeated a lower odometer mid-trip.
    _drive(log, 70, 29, 9_000)
    assert log["last"]["km"] == 10_000


def test_consumption_between_refuels():
    log = {}
    _drive(log, 0, 10, 10_000)
    _drive(log, 10, 60, 10_000)  # refuel 1: brim
    _drive(log, 600, 25, 10_500)
    _drive(log, 610, 61, 10_500)  # refuel 2: 35 L over 500 km
    _drive(log, 1200, 31, 10_900)
    _drive(log, 1210, 60, 10_900)  # refuel 3: 30 L over 400 km
    windows = fuel.windows(log)
    assert [w["l_per_100km"] for w in windows] == [7.0, 7.5]
    report = fuel.report(log, START + timedelta(days=2))
    # Weighted by distance: 65 L over 900 km.
    assert report["average"] == {"l_per_100km": 7.2, "km": 900.0, "litres": 65.0, "windows": 2}
    newest = report["refuels"][0]
    assert (newest["added_l"], newest["l_per_100km"], newest["window_km"]) == (29.0, 7.5, 400.0)
    # The first refuel closed no window it could measure.
    assert report["refuels"][-1]["l_per_100km"] is None


def test_a_driven_off_gap_is_left_out_of_both_windows():
    log = {}
    _drive(log, 0, 60, 10_000)
    _drive(log, 10, 61, 10_000)
    _drive(log, 500, 25, 10_500)
    # Not reported again until 12 km after the pump: the old window ends at
    # the reading before (10 500 km), the next begins at this one.
    _drive(log, 560, 60, 10_512)
    refuel = log["refuels"][-1]
    assert (refuel["km_before"], refuel["km"]) == (10_500, 10_512)


def test_short_or_implausible_windows_are_dropped():
    log = {}
    _drive(log, 0, 20, 10_000)
    _drive(log, 10, 60, 10_000)
    _drive(log, 100, 52, 10_100)
    _drive(log, 110, 61, 10_100)  # only 100 km
    _drive(log, 500, 10, 10_400)
    _drive(log, 510, 60, 10_400)  # 51 L over 300 km: 17 l/100 km, kept
    _drive(log, 900, 59, 10_700)
    _drive(log, 905, 66, 10_700)  # 1 L over 300 km: a missed refuel
    assert [w["l_per_100km"] for w in fuel.windows(log)] == [17.0]


def test_a_hybrid_has_no_floor():
    """#240: a 530e driven mostly on electricity burns under 2 l/100 km.

    On a petrol car that figure is a missed refuel; on a plug-in hybrid it is
    the car, so the window stands (the ceiling still holds)."""

    log = {}
    _drive(log, 0, 10, 10_000)
    _drive(log, 10, 60, 10_000)
    _drive(log, 900, 41, 11_000)
    _drive(log, 910, 60, 11_000)  # 19 L over 1 000 km
    assert fuel.windows(log) == []
    assert [w["l_per_100km"] for w in fuel.windows(log, hybrid=True)] == [1.9]
    report = fuel.report(log, START + timedelta(days=2), hybrid=True)
    assert report["average"]["l_per_100km"] == 1.9
    _drive(log, 1500, 53, 11_400)  # 7 L over 400 km
    assert fuel.report(log, START + timedelta(days=2))["since_refuel"]["l_per_100km"] is None
    assert (
        fuel.report(log, START + timedelta(days=2), hybrid=True)["since_refuel"]["l_per_100km"]
        == 1.8
    )


def test_since_the_last_refuel():
    log = {}
    _drive(log, 0, 10, 10_000)
    _drive(log, 10, 60, 10_000)
    _drive(log, 100, 50, 10_120)
    since = fuel.report(log, START + timedelta(days=1))["since_refuel"]
    # 120 km is too short for a figure, but the distance and litres stand.
    assert since == {"km": 120.0, "litres": 10.0, "l_per_100km": None}
    _drive(log, 200, 44, 10_220)
    assert fuel.report(log, START + timedelta(days=1))["since_refuel"]["l_per_100km"] == 7.3


def test_a_percent_only_car_logs_refuels_without_litres():
    # The M240i streams a tank percentage and no litres.
    log = {}
    _drive(log, 0, None, 10_000, percent=18)
    _drive(log, 20, None, 10_000, percent=95)
    report = fuel.report(log, START + timedelta(days=1))
    (refuel,) = report["refuels"]
    assert (refuel["added_percent"], refuel["added_l"]) == (77.0, None)
    assert report["average"] is None


# --- BMW's lifetime counters -------------------------------------------------


def _reader(values):
    return lambda descriptor: values.get(descriptor)


def test_lifetime_fuel_figure():
    figures = obfcm.lifetime(
        _reader({obfcm.FUEL_OVERALL: 1_450.0, obfcm.DISTANCE_OVERALL: 20_000.0})
    )
    assert figures == {"fuel_l_per_100km": 7.2, "distance_km": 20_000.0}


def test_a_hybrid_gets_its_electric_figures():
    figures = obfcm.lifetime(
        _reader(
            {
                obfcm.FUEL_OVERALL: 300.0,
                obfcm.DISTANCE_OVERALL: 20_000.0,
                obfcm.GRID_ENGINE_OFF: 1_800.0,
                obfcm.GRID_DISTANCE_ENGINE_OFF: 9_000.0,
                obfcm.GRID_OVERALL: 2_000.0,
                obfcm.GRID_DISTANCE_OVERALL: 20_000.0,
            }
        ),
        hybrid=True,
    )
    assert figures == {
        "fuel_l_per_100km": 1.5,
        "distance_km": 20_000.0,
        "electric_kwh_per_100km": 20.0,
        "electric_km": 9_000.0,
        "grid_kwh_per_100km": 10.0,
        "electric_share_percent": 45.0,
    }


def test_no_counters_or_too_little_distance_says_nothing():
    assert obfcm.lifetime(_reader({})) is None
    assert (
        obfcm.lifetime(_reader({obfcm.FUEL_OVERALL: 20.0, obfcm.DISTANCE_OVERALL: 300.0})) is None
    )
    # A counter not filled in yet: no litres over thousands of km.
    assert (
        obfcm.lifetime(_reader({obfcm.FUEL_OVERALL: 0.0, obfcm.DISTANCE_OVERALL: 9_000.0})) is None
    )
    # The grid counters are never read on a car that is not a hybrid.
    values = {obfcm.GRID_ENGINE_OFF: 1_800.0, obfcm.GRID_DISTANCE_ENGINE_OFF: 9_000.0}
    assert obfcm.lifetime(_reader(values)) is None


# --- through the coordinator ---------------------------------------------------

FUEL = "vehicle.drivetrain.fuelSystem.remainingFuel"
ENGINE = "vehicle.drivetrain.internalCombustionEngine.engine.ect"


def test_a_diesel_logs_its_refuel_through_the_stream():
    h = CoordinatorHarness(capacity_kwh=None)
    try:
        # A coolant temperature marks the engine; no battery ever reports.
        h.send(0, odometer=10_000, extra={FUEL: 14, ENGINE: 20})
        h.send(30, odometer=10_000, extra={FUEL: 61})
        h.send(600, odometer=10_480, extra={FUEL: 27})
        h.send(620, odometer=10_480, extra={FUEL: 63})
        report = h.coordinator.fuel_report(h.vin)
        assert [r["added_l"] for r in report["refuels"]] == [36.0, 47.0]
        assert report["refuels"][0]["l_per_100km"] == 7.1
        assert report["tank"]["litres"] == 63
        assert report["bmw_lifetime"] is None
    finally:
        h.close()


def test_a_battery_car_streaming_a_tank_logs_nothing():
    # An iX3 streams fuel litres too; a "refuel" there would be noise. Its basic
    # data says BEV (without it, battery plus tank reads as a hybrid, #53).
    h = CoordinatorHarness()
    try:
        h.coordinator.apply_basic_data(h.vin, {"driveTrain": "BEV"})
        h.send(0, soc=50, odometer=10_000, extra={FUEL: 10})
        h.send(30, soc=50, odometer=10_000, extra={FUEL: 40})
        assert h.coordinator.fuel_report(h.vin)["refuels"] == []
    finally:
        h.close()


LEVEL = "vehicle.drivetrain.fuelSystem.level"


def test_litres_that_stopped_following_the_level_are_left_out():
    """#240: a 530e's litres stood at 12 L for weeks while its level moved.

    Read as the tank, they hid every refuel (no litres ever rose) and showed a
    tank that never changed. The level takes over until the litres move again.
    """

    h = CoordinatorHarness(capacity_kwh=None)
    try:
        h.send(0, odometer=10_000, extra={FUEL: 12, LEVEL: 30, ENGINE: 20})
        h.advance_to(3 * 24 * 60)
        h.send(odometer=10_400, extra={LEVEL: 15})
        h.send(h.minute + 30, odometer=10_400, extra={LEVEL: 87})
        report = h.coordinator.fuel_report(h.vin)
        (refuel,) = report["refuels"]
        assert (refuel["added_percent"], refuel["added_l"]) == (72.0, None)
        assert report["tank"] == {"litres": None, "percent": 87, "range_km": None}

        # Fresh litres are the tank again.
        h.send(h.minute + 5, extra={FUEL: 52})
        assert h.coordinator.fuel_report(h.vin)["tank"]["litres"] == 52
    finally:
        h.close()


def test_a_tank_size_turns_the_level_into_litres_while_bmws_are_stale():
    """#240 again: with the tank size entered under Car details, the level
    stands in for BMW's stale litres, so a refuel has litres and the window
    between refuels a consumption."""

    h = CoordinatorHarness(capacity_kwh=None)
    try:
        h.coordinator.car_details = {h.vin: {"fuel_tank_l": 60.0}}
        h.send(0, odometer=10_000, extra={FUEL: 12, LEVEL: 30, ENGINE: 20})
        h.advance_to(3 * 24 * 60)
        h.send(odometer=10_000, extra={LEVEL: 20})
        h.send(h.minute + 30, odometer=10_000, extra={LEVEL: 90})
        h.send(h.minute + 600, odometer=10_500, extra={LEVEL: 40})
        h.send(h.minute + 30, odometer=10_500, extra={LEVEL: 95})
        report = h.coordinator.fuel_report(h.vin)
        # Newest first.
        assert [r["added_l"] for r in report["refuels"]] == [33.0, 42.0]
        # 54 L down to 24 L over 500 km.
        assert report["refuels"][0]["l_per_100km"] == 6.0
        assert report["tank"]["litres"] == 57.0

        # Litres that follow the tank again are BMW's own.
        h.send(h.minute + 5, extra={FUEL: 52})
        assert h.coordinator.fuel_report(h.vin)["tank"]["litres"] == 52
    finally:
        h.close()


def test_the_cars_own_litres_arriving_parked_are_no_refuel():
    """#240: with a tank size entered, the level stands in for stale litres.
    When the car's own figure comes back higher (30 L where 20 % of 60 L is
    12 L), that is the other source, not a fill."""

    h = CoordinatorHarness(capacity_kwh=None)
    try:
        h.coordinator.car_details = {h.vin: {"fuel_tank_l": 60.0}}
        h.send(0, odometer=10_000, extra={FUEL: 12, LEVEL: 30, ENGINE: 20})
        h.advance_to(3 * 24 * 60)
        h.send(odometer=10_000, extra={LEVEL: 20})
        h.send(h.minute + 30, odometer=10_000, extra={FUEL: 30})
        report = h.coordinator.fuel_report(h.vin)
        assert report["refuels"] == []
        assert report["tank"]["litres"] == 30
    finally:
        h.close()


def test_a_plug_in_hybrid_shows_its_low_consumption():
    """#240: Rob's 530e, level only with a 60 L tank, 1.9 l/100 km between refuels."""

    h = CoordinatorHarness()
    try:
        h.coordinator.apply_basic_data(h.vin, {"driveTrain": "PHEV"})
        h.coordinator.car_details = {h.vin: {"fuel_tank_l": 60.0}}
        h.send(0, soc=50, odometer=10_000, extra={LEVEL: 30, ENGINE: 20})
        h.send(30, soc=50, odometer=10_000, extra={LEVEL: 95})
        h.send(3 * 24 * 60, soc=50, odometer=11_000, extra={LEVEL: 63})
        h.send(h.minute + 30, soc=50, odometer=11_000, extra={LEVEL: 95})
        report = h.coordinator.fuel_report(h.vin)
        # 57 L down to 37.8 L over 1 000 km.
        assert report["refuels"][0]["l_per_100km"] == 1.9
        assert report["average"]["l_per_100km"] == 1.9
    finally:
        h.close()


def test_litres_that_stood_still_do_not_hide_a_jump_in_the_level():
    """D#530: kerzebrozzer's X5 xDrive50e on 11 Dec.

    Its litres arrived once that morning (63 L, then 42 L at 09:15) and then
    stood at 42 L all day, while the level fell from 78 % to 40 % on the drive
    and jumped to 100 % at the pump at 11:45. The litres were hours old, so
    still "current", and the log compared them alone: 42 L to 42 L, no rise,
    and the refuel was never listed.
    """

    h = CoordinatorHarness()
    try:
        h.coordinator.apply_basic_data(h.vin, {"driveTrain": "PHEV"})
        h.send(0, soc=50, odometer=15_980, extra={FUEL: 63, LEVEL: 78, ENGINE: 20})
        h.send(75, soc=50, odometer=16_020, extra={FUEL: 42, LEVEL: 70})
        h.send(150, soc=50, odometer=16_150, extra={LEVEL: 52})
        h.send(220, soc=50, odometer=16_215, extra={LEVEL: 40})
        h.send(225, soc=50, odometer=16_215, extra={LEVEL: 100})
        report = h.coordinator.fuel_report(h.vin)
        (refuel,) = report["refuels"]
        # The litres never saw the fill, so the refuel doesn't claim "+0 L".
        assert (refuel["added_percent"], refuel["added_l"]) == (60.0, None)
        assert refuel["km"] == 16_215
    finally:
        h.close()


def test_litres_the_level_left_behind_are_not_the_tank():
    """D#530 again: the 42 L stood while the level fell 30 points on the drive.

    Trips, vehicle reports and the tank read those litres, so a whole morning's
    drive used no fuel. Litres the level has moved away from are not the tank:
    with no tank size there is no figure, with one the level stands in.
    """

    h = CoordinatorHarness()
    try:
        h.coordinator.apply_basic_data(h.vin, {"driveTrain": "PHEV"})
        h.send(0, soc=50, odometer=15_980, extra={FUEL: 63, LEVEL: 78, ENGINE: 20})
        h.send(75, soc=50, odometer=16_020, extra={FUEL: 42, LEVEL: 70})
        h.send(100, soc=50, odometer=16_060, extra={LEVEL: 67})
        assert h.coordinator.fuel_report(h.vin)["tank"]["litres"] == 42, "3 points: still 42 L"
        h.send(150, soc=50, odometer=16_150, extra={LEVEL: 52})
        assert h.coordinator.fuel_report(h.vin)["tank"]["litres"] is None
        h.coordinator.car_details = {h.vin: {"fuel_tank_l": 60.0}}
        assert h.coordinator.fuel_report(h.vin)["tank"]["litres"] == 31.2
    finally:
        h.close()


def test_litres_and_level_in_neighbouring_batches_are_one_reading():
    # A fill whose litres arrive a batch before its level: still the same tank.
    t = START
    anchor = fuel.fuel_anchor(None, t, t - timedelta(hours=3), 40.0)
    assert anchor == (t, 40.0)
    anchor = fuel.fuel_anchor(anchor, t, t + timedelta(minutes=2), 100.0)
    assert anchor == (t, 100.0)
    # A level hours later is the drift the anchor is there to see.
    assert fuel.fuel_anchor(anchor, t, t + timedelta(hours=2), 70.0) == (t, 100.0)
    assert fuel.litres_follow_level(100.0, 96.0)
    assert not fuel.litres_follow_level(100.0, 95.0)
    assert fuel.litres_follow_level(None, 50.0)


def test_litres_that_lag_the_level_by_hours_still_count():
    # The stream sends only what changed: whole litres can trail a level.
    stamp = START
    assert fuel.litres_current(stamp, stamp + timedelta(hours=20))
    assert not fuel.litres_current(stamp, stamp + timedelta(days=2))
    assert fuel.litres_current(None, stamp)


# --- what a refuel cost (D#579) ----------------------------------------------


def _two_refuels() -> dict:
    log: dict = {}
    _drive(log, 0, 15, 10_000)
    _drive(log, 10, 60, 10_000)
    _drive(log, 600, 20, 10_500)
    _drive(log, 640, 57, 10_500)
    return log


def test_a_refuel_takes_what_it_cost_and_gives_it_back():
    log = _two_refuels()
    newest = log["refuels"][-1]["t"]
    paid = {"amount": 62.9, "currency": "EUR", "source": "user"}

    assert fuel.set_cost(log, newest, paid)
    first, older = fuel.report(log, START + timedelta(days=1))["refuels"]
    assert (first["cost"], first["cost_per_l"]) == (paid, 1.7)  # 37 L
    assert (older["cost"], older["cost_per_l"]) == (None, None)

    # The float settling after the pump moves the liters, not the refuel.
    _drive(log, 650, 58, 10_500)
    assert fuel.report(log, START + timedelta(days=1))["refuels"][0]["cost"] == paid

    assert fuel.set_cost(log, newest, None)
    assert fuel.report(log, START + timedelta(days=1))["refuels"][0]["cost"] is None
    assert not fuel.set_cost(log, "2020-01-01T00:00:00+00:00", paid)
    assert not fuel.set_cost({}, newest, paid)


def test_a_refuel_seen_only_in_percent_has_a_cost_but_no_price():
    log: dict = {}
    _drive(log, 0, None, 10_000, percent=18)
    _drive(log, 20, None, 10_000, percent=95)
    fuel.set_cost(log, log["refuels"][0]["t"], {"amount": 70.0, "currency": "EUR"})
    (refuel,) = fuel.report(log, START + timedelta(days=1))["refuels"]
    assert refuel["cost"]["amount"] == 70.0
    assert refuel["cost_per_l"] is None
