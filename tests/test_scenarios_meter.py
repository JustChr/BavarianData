"""The wallbox meter driving the SoC estimate, run through the real coordinator.

With a wallbox energy meter bound and enough home charges in the ledger, the
estimate moves by what the meter counted -- ``points per kWh`` read off those
charges (``history/meter_rate.py``) -- instead of extrapolating BMW's sparse
charging power. These scenarios pin when the meter may drive, and that every
way of losing it hands the estimate back to the stream without a jump.

Times are minutes after 08:00 UTC. The car is a 75 kWh pack; BMW reports
3.48 kW (4.64 %/h) while the wallbox really delivers 7.4 kW, which is the
gap the meter exists to close. The seeded charges gain 30 points for 24 kWh:
1.25 points per kWh, a 94 % efficient charge.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from .conftest import load_module
from .harness import START, CoordinatorHarness, store_mod

PricingConfig = load_module("history.pricing").PricingConfig

METER = "sensor.wallbox_energy"
STREAM_RATE = 3.48 / 75 * 100  # %/h, what BMW's power implies
PER_KWH = 30 / 24  # points per wallbox kWh in the seeded ledger
ORDERS = ["descriptors-first", "derived-first"]


def _seed(h: CoordinatorHarness, count: int = 3, *, location=None) -> None:
    """Home charges from the days before, each 30 -> 60 % for 24 kWh."""

    for day in range(1, count + 1):
        start = START - timedelta(days=day)
        h.coordinator.history.add_session(
            store_mod.ChargingSession(
                vin=h.vin,
                start=start,
                end=start + timedelta(hours=4),
                soc_start=30.0,
                soc_end=60.0,
                energy_kwh=22.0,
                grid_kwh=24.0,
                grid_source="meter",
                location=location,
            )
        )


def _charge(h: CoordinatorHarness, minute: float = 10, soc: float = 38) -> None:
    h.send(minute, target=100, step="target 100")
    h.meter(minute, 1000.0)
    h.send(minute, soc=soc, status="CHARGINGACTIVE", power=3480)


@pytest.fixture
def h():
    harness = CoordinatorHarness(wallbox_meter=METER)
    _seed(harness)
    yield harness
    harness.close()


def _source(h: CoordinatorHarness) -> str:
    return h.coordinator.soc_estimate_attributes(h.vin).get("estimate_source")


# --- the meter drives -------------------------------------------------------


def test_the_meter_drives_a_silent_charge(h, snapshot):
    """BMW says 3.48 kW and then nothing; the wallbox counted 14.8 kWh."""

    _charge(h)
    h.meter(70, 1007.4)
    h.meter(130, 1014.8)
    h.advance_to(140)

    assert _source(h) == "meter"
    assert h.estimate() == pytest.approx(38 + 14.8 * PER_KWH, abs=0.01)
    # The stream alone would have said 47.3.
    assert h.estimate() > 38 + STREAM_RATE * 130 / 60 + 8
    assert h.render() == snapshot


def test_the_charging_rate_follows_the_meter(h):
    """BMW says 4.64 %/h; the wallbox delivers 7.4 kW, which is 9.25 %/h."""

    _charge(h)
    assert h.rate() == pytest.approx(STREAM_RATE, abs=0.01)
    for minute in range(11, 40):
        h.meter(minute, 1000.0 + 7.4 * (minute - 10) / 60)
    h.advance_to(40)

    assert h.rate() == pytest.approx(7.4 * PER_KWH, abs=0.1)


def test_the_rate_follows_a_power_step_within_a_minute(h):
    """The i5, 10 Dec 2026: one phase at 3.4 kW, then three at 8.4 kW.

    The meter's rate is pooled over five minutes, so for five more minutes the
    time to the target was the one-phase answer: about 300 minutes, when 130
    was right. A step in the car's power starts a fresh pool, and one minute
    at the new power is enough to publish it.
    """

    _charge(h)  # minute 10, SoC 38, meter 1000, BMW 3.48 kW
    meter = 1000.0
    for minute in range(11, 21):
        meter += 3.48 / 60
        h.meter(minute, meter)
    h.advance_to(20.5)
    assert h.rate() == pytest.approx(3.48 * PER_KWH, abs=0.1)

    h.send(21, power=8400, status="CHARGINGACTIVE", step="three phases")
    for minute in range(22, 24):
        meter += 8.4 / 60
        h.meter(minute, meter)
    h.advance_to(23.5)

    assert h.rate() == pytest.approx(8.4 * PER_KWH, abs=0.1)
    left = 100 - h.estimate()
    assert h.coordinator.get_charge_eta(h.vin) == pytest.approx(left / (8.4 * PER_KWH) * 60, abs=1)


def test_a_small_power_change_keeps_pooling(h):
    """The wallbox trimming 8.4 kW to 7.7 kW is no step: the five-minute pool stays.

    Taken for one, the next minute at 7.7 kW would be published at once.
    """

    _charge(h, soc=38)
    h.send(10.5, power=8400, status="CHARGINGACTIVE", step="three phases")
    meter = 1000.0
    for minute in range(11, 14):
        meter += 8.4 / 60
        h.meter(minute, meter)
    h.advance_to(13.2)
    settled = h.rate()
    assert settled == pytest.approx(8.4 * PER_KWH, abs=0.1)

    h.send(13.5, power=7700, status="CHARGINGACTIVE", step="trimmed to 12 A")
    for minute in range(14, 16):
        meter += 7.7 / 60
        h.meter(minute, meter)
    h.advance_to(15.5)

    assert h.rate() == settled


def test_a_meter_reporting_once_an_hour_gives_its_hourly_rate(h):
    """Not one hour's energy packed into the few minutes after it arrived."""

    _charge(h)
    h.meter(70, 1007.4)
    h.advance_to(71)

    assert h.rate() == pytest.approx(7.4 * PER_KWH, abs=0.1)


def test_a_paused_charge_shows_no_rate(h):
    _charge(h)
    h.meter(20, 1001.0)
    h.advance_to(40)  # the wallbox paused: nothing flowed for twenty minutes

    assert h.rate() is None


def test_letting_go_of_the_meter_gives_the_stream_rate_back(h):
    _charge(h)
    for minute in range(11, 30):
        h.meter(minute, 1000.0 + 7.4 * (minute - 10) / 60)
    h.meter(30, None)
    h.advance_to(31)

    assert h.rate() == pytest.approx(STREAM_RATE, abs=0.01)


def test_too_few_learned_charges_leave_the_stream_driving():
    with CoordinatorHarness(wallbox_meter=METER) as h:
        _seed(h, count=2)
        _charge(h)
        h.meter(130, 1014.8)

        assert _source(h) == "stream"
        assert h.estimate() == pytest.approx(38 + STREAM_RATE * 120 / 60, abs=0.05)


def test_without_a_meter_bound_nothing_changes():
    with CoordinatorHarness() as h:
        _seed(h)
        h.send(10, soc=38, status="CHARGINGACTIVE", power=3480)
        h.advance_to(130)

        assert h.coordinator.soc_estimate_attributes(h.vin) == {}
        assert h.estimate() == pytest.approx(38 + STREAM_RATE * 120 / 60, abs=0.05)


def test_the_attributes_say_what_was_learned(h):
    _charge(h)
    h.meter(40, 1002.0)
    h.advance_to(41)

    attrs = h.coordinator.soc_estimate_attributes(h.vin)
    assert attrs["meter_sessions"] == 3
    assert attrs["meter_percent_per_kwh"] == pytest.approx(PER_KWH)
    # All three seeded charges ran at one power: no overhead can be told apart.
    assert attrs["meter_overhead_kw"] == 0.0
    assert attrs["meter_reading_kwh"] == 1002.0


def test_the_meter_stops_at_the_charge_target(h):
    h.send(10, target=50, step="target 50")
    h.meter(10, 1000.0)
    h.send(10, soc=45, status="CHARGINGACTIVE", power=3480)
    h.meter(100, 1010.0)  # 12.5 points' worth, past the target
    h.advance_to(101)

    assert h.estimate() == 50


# --- corrections ------------------------------------------------------------


def test_a_real_reading_restarts_the_count_from_the_meter(h):
    _charge(h)
    h.meter(130, 1014.8)
    h.advance_to(130.5)
    h.send(131, soc=55, status="CHARGINGACTIVE", step="app wakes the car")
    # The meter had it at 56.5: BMW's 55 (55.0-55.99) wins, landing a quarter
    # inside it on the side the estimate came from.
    assert h.estimate() == 55.75

    h.meter(160, 1016.8)
    h.advance_to(161)
    assert h.estimate() == pytest.approx(55.75 + 2.0 * PER_KWH, abs=0.01)


PRECON = "vehicle.vehicle.preConditioning.activity"


def test_a_stale_value_sent_again_does_not_pull_the_estimate_back(h):
    """BMW can repeat the value of an hour ago with a fresh stamp.

    On 4 Dec 2026 the i5's reading said 68 from 18:29 to 19:47 while it charged
    to 77. A repeat of the value already taken says nothing new, even when the
    estimate has moved out of its percent: taken, it set the estimate back to
    68 for as long as BMW kept repeating it.
    """

    _charge(h)  # minute 10, SoC 38, meter 1000
    meter = 1000.0
    for minute in range(11, 41):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(40.5)
    before = h.estimate()
    assert before > 42  # well past the 38 BMW last said

    h.send(41, soc=38, power=3480, status="CHARGINGACTIVE", step="38 % again, fresh stamp")
    assert h.estimate() == pytest.approx(before, abs=0.01)


def test_preconditioning_on_the_cable_adds_nothing(h):
    """The i5, 1 Dec 2026 06:23-06:31: heating the cabin on the cable at 5.4 kW.

    The meter counted 0.7 kWh and BMW's reading fell from 81 to 80; counted
    as charge, the estimate climbed almost a point past it. While the car says
    it is heating or cooling, the meter's energy goes into that, not the pack.
    """

    _charge(h)  # minute 10, SoC 38, meter 1000
    meter = 1000.0
    for minute in range(11, 16):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(15.5)
    h.send(16, extra={PRECON: "HEATING"}, step="heating on the cable")
    held = h.estimate()
    for minute in range(17, 25):
        meter += 5.4 / 60
        h.meter(minute, meter)
    h.advance_to(25.5)
    assert h.estimate() == pytest.approx(held, abs=0.01)

    h.send(26, extra={PRECON: "INACTIVE"}, step="heating done")
    gained_from = meter
    for minute in range(27, 31):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(31.5)
    assert h.estimate() == pytest.approx(held + (meter - gained_from) * PER_KWH, abs=0.05)


def test_heating_on_the_cable_shows_no_rate_and_no_time_to_target(h):
    """The i5, 11 Dec 2026 16:54-17:06: heating while it charged at 8-10 kW.

    The estimate held, as it should, but the rate and the time to the target
    held with it: 97 minutes for twelve minutes of charging, moving only when
    BMW's next reading came in. While the car heats, neither is known; the card
    falls back to BMW's own figure. After it, the meter measures its rate
    afresh rather than show the one from before.
    """

    _charge(h)  # minute 10, SoC 38, meter 1000
    meter = 1000.0
    for minute in range(11, 21):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(20.5)
    assert h.rate() == pytest.approx(7.4 * PER_KWH, abs=0.1)
    assert h.coordinator.get_charge_eta(h.vin) is not None

    h.send(21, extra={PRECON: "HEATING"}, step="heating while charging")
    for minute in range(22, 30):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(30.5)
    assert h.rate() is None
    assert h.coordinator.get_charge_eta(h.vin) is None

    h.send(31, extra={PRECON: "INACTIVE"}, step="heating done")
    meter += 7.4 / 60
    h.meter(32, meter)
    h.advance_to(32.5)
    # Not the meter's rate from before the heating: BMW's power, as at the
    # start of any charge, and no time to target until the meter has a rate.
    assert h.rate() == pytest.approx(STREAM_RATE, abs=0.01)
    assert h.coordinator.get_charge_eta(h.vin) is None
    for minute in range(33, 39):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(39.5)
    assert h.rate() == pytest.approx(7.4 * PER_KWH, abs=0.1)
    assert h.coordinator.get_charge_eta(h.vin) is not None


def test_heating_on_the_cable_without_a_meter_shows_no_rate():
    """The stream's rate is BMW's power, and while the car heats that isn't charging."""

    with CoordinatorHarness() as plain:
        plain.send(10, target=100, soc=38, status="CHARGINGACTIVE", power=7400)
        plain.advance_to(11)
        assert plain.rate() is not None
        plain.send(12, extra={PRECON: "HEATING"}, step="heating while charging")
        plain.advance_to(13)
        assert plain.rate() is None
        plain.send(14, extra={PRECON: "INACTIVE"}, step="heating done")
        plain.advance_to(15)
        assert plain.rate() is not None


def test_a_heating_the_car_never_took_back_stops_holding(h):
    """A HEATING older than BMW's longest run (30 min) no longer holds the estimate."""

    _charge(h)
    h.send(11, extra={PRECON: "HEATING"}, step="heating, never taken back")
    meter = 1000.0
    for minute in range(12, 70):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(70.5)
    # Held for the first 45 minutes, counting after: the last ~14 minutes.
    assert h.estimate() > 38 + 10 * 7.4 / 60 * PER_KWH


def test_the_same_whole_percent_again_keeps_the_count(h):
    """The i5, 10 Dec 2026: BMW resent 64 % with almost every batch.

    Each resend set the estimate back to 64.0 and dropped what the meter had
    counted since, so it sawtoothed and was half a point behind when BMW
    finally said 65. A reading the estimate already agrees with (64.0-64.99
    for a 64) changes nothing; one it disagrees with still wins.
    """

    _charge(h)  # minute 10, SoC 38, meter 1000
    meter = 1000.0
    for minute in range(11, 16):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(15.5)
    counted = 38 + (meter - 1000.0) * PER_KWH
    assert 38 < h.estimate() < 39

    h.send(16, soc=38, power=3480, status="CHARGINGACTIVE", step="38 % again")
    assert h.estimate() == pytest.approx(counted, abs=0.01)

    for minute in range(17, 21):
        meter += 7.4 / 60
        h.meter(minute, meter)
    h.advance_to(20.5)
    assert h.estimate() == pytest.approx(38 + (meter - 1000.0) * PER_KWH, abs=0.01)

    h.send(21, soc=40, step="BMW is ahead")
    assert h.estimate() == 40.25  # a quarter inside the 40, from below


def test_a_late_reading_does_not_take_back_what_the_meter_counted(h):
    """Review G6: a reading taken an hour ago, arriving now, rewound the estimate.

    Anchored on it, the estimate fell back by everything the meter had counted
    since it was taken: nine points on the probe.
    """

    _charge(h)  # minute 10, SoC 38, meter 1000
    for minute in range(11, 131):
        h.meter(minute, 1000.0 + 7.4 * (minute - 10) / 60)
    h.advance_to(130)
    before = h.estimate()

    h.send(130, stamped=70, soc=45, step="a reading from minute 70")

    assert h.estimate() >= before


def test_a_reading_a_second_behind_its_companion_message_is_taken(h):
    """The i5, 9 Dec 2026: BMW split one instant into two messages.

    The first (power) arrived a moment before the SoC and let the meter count
    up to its arrival; the SoC, stamped a second earlier in whole seconds, then
    counted as older than the meter and was dropped. Every reading of the
    charge went that way, and the estimate ran 1.5 points ahead to the target.
    """

    _charge(h)  # minute 10, SoC 38, meter 1000
    for minute in range(11, 61):
        h.meter(minute, 1000.0 + 7.4 * (minute - 10) / 60)
    h.advance_to(60.2)
    h.meter(60.2, 1000.0 + 7.4 * 50.2 / 60)  # moved since the last tick
    h.send(60.2 + 1 / 60, stamped=60.2, power=3480, step="power, this instant")
    # 44, not 45: the meter has the estimate at 45.7, which a 45 agrees with
    # and so leaves alone; a 44 says the estimate ran ahead, and must be taken.
    h.send(60.2 + 2 / 60, stamped=60.2, soc=44, step="SoC, same instant, a second later")

    assert h.estimate() == 44.75  # taken: a quarter inside the 44, from above


def test_a_meter_reset_is_a_new_baseline_not_a_negative_charge(h):
    _charge(h)
    h.meter(70, 1007.4)
    h.advance_to(71)
    before = h.estimate()
    h.meter(80, 3.0)  # replaced or reset
    h.advance_to(81)
    assert h.estimate() == before

    h.meter(90, 4.0)
    h.advance_to(91)
    assert h.estimate() == pytest.approx(before + 1.0 * PER_KWH, abs=0.01)


def test_a_jump_no_wallbox_can_make_is_not_added(h):
    _charge(h)
    h.meter(20, 1500.0)  # 500 kWh in ten minutes
    h.advance_to(21)

    assert h.estimate() == 38


def test_an_unavailable_meter_hands_back_to_the_stream_without_a_jump(h, snapshot):
    _charge(h)
    h.meter(70, 1007.4)
    h.advance_to(70.5)
    at_handover = h.estimate()
    h.meter(70, None)
    h.advance_to(130)

    assert _source(h) == "stream"
    assert h.estimate() == pytest.approx(at_handover + STREAM_RATE * 59.5 / 60, abs=0.05)
    assert h.render() == snapshot


# --- when the meter may not drive -------------------------------------------


def test_a_charge_away_from_home_never_reads_the_meter():
    home = (48.1, 11.5)
    with CoordinatorHarness(wallbox_meter=METER, home=home) as h:
        h.hass.add_zone("Home", *home, radius_m=100)
        _seed(h)
        h.fix(5, 48.3, 11.9)  # somewhere else, inside no zone
        _charge(h)
        h.meter(130, 1014.8)  # someone else charging on the wallbox at home

        assert _source(h) == "stream"
        assert h.estimate() == pytest.approx(38 + STREAM_RATE * 120 / 60, abs=0.05)


def test_two_cars_charging_leave_the_meter_to_neither(h):
    _charge(h)
    other = {
        "vehicle.drivetrain.electricEngine.charging.status": {"value": "CHARGINGACTIVE"},
        "vehicle.drivetrain.batteryManagement.header": {"value": 50},
    }
    h._run(h.coordinator.async_handle_message({"vin": "WBATEST0000000002", "data": other}))
    h.meter(130, 1014.8)

    assert _source(h) == "stream"


def test_a_second_car_on_its_own_meter_leaves_this_one_on_its_meter(h):
    """Two wallboxes, a meter each: the other car's charge counts on its meter.

    Only a meter two charging cars share is a meter neither may claim.
    """

    h.coordinator.vehicle_pricing["WBATEST0000000002"] = PricingConfig(
        grid_energy_entity="sensor.wallbox_drive_energy"
    )
    _charge(h)
    other = {
        "vehicle.drivetrain.electricEngine.charging.status": {"value": "CHARGINGACTIVE"},
        "vehicle.drivetrain.batteryManagement.header": {"value": 50},
    }
    h._run(h.coordinator.async_handle_message({"vin": "WBATEST0000000002", "data": other}))
    h.meter(70, 1007.4)
    h.meter(130, 1014.8)
    h.advance_to(140)

    assert _source(h) == "meter"
    assert h.estimate() == pytest.approx(38 + 14.8 * PER_KWH, abs=0.01)


def test_a_car_with_its_own_meter_reads_that_one():
    """Not the account-wide meter, which belongs to the other wallbox."""

    harness = CoordinatorHarness(wallbox_meter="sensor.wallbox_drive_energy")
    try:
        harness.coordinator.pricing = PricingConfig(grid_energy_entity=METER)
        harness.coordinator.vehicle_pricing = {
            harness.vin: PricingConfig(grid_energy_entity="sensor.wallbox_drive_energy")
        }
        harness.hass.set_state(METER, "500.0", unit_of_measurement="kWh")
        _seed(harness)
        _charge(harness)
        harness.meter(70, 1007.4)
        harness.meter(130, 1014.8)
        harness.advance_to(140)

        assert _source(harness) == "meter"
        assert harness.estimate() == pytest.approx(38 + 14.8 * PER_KWH, abs=0.01)
    finally:
        harness.close()


def test_an_unplugged_car_never_follows_the_meter(h):
    """BMW forgot to end the charge; the cable is out, so the wallbox's kWh
    belong to whatever is plugged in now -- another car."""

    _charge(h)
    h.send(20, plug="DISCONNECTED", step="unplugged, status left on")
    h.meter(80, 1008.0)
    h.advance_to(81)

    assert _source(h) == "stream"


def test_a_plugged_car_follows_the_meter(h):
    _charge(h)
    h.send(11, plug="CONNECTED")
    h.meter(70, 1007.4)
    h.advance_to(71)

    assert _source(h) == "meter"


def test_a_charge_that_ends_lets_go_of_the_meter(h):
    _charge(h)
    h.meter(70, 1007.4)
    h.send(71, status="NOCHARGING", power=0, step="unplugged")
    frozen = h.estimate()
    h.meter(130, 1020.0)  # another car on the wallbox

    assert _source(h) == "stream"
    assert h.estimate() == frozen


# --- restarts ---------------------------------------------------------------


@pytest.mark.parametrize("order", ORDERS)
def test_a_restart_adds_what_the_meter_counted_while_ha_was_down(order, snapshot):
    with CoordinatorHarness(wallbox_meter=METER) as h:
        _seed(h)
        _charge(h)
        h.meter(70, 1007.4)
        h.advance_to(70.5)
        # Half an hour down; the wallbox kept counting.
        h.hass.set_state(METER, 1011.1, unit_of_measurement="kWh")
        h.restart(downtime_s=1800, order=order)
        h.advance_to(101)

        assert _source(h) == "meter"
        assert h.estimate() == pytest.approx(38 + 11.1 * PER_KWH, abs=0.01)
        assert h.render() == snapshot


@pytest.mark.parametrize("order", ORDERS)
def test_an_old_reading_sent_again_after_a_restart_keeps_the_meters_count(order):
    """The i5, 19 Nov: after a restart BMW sent the last SoC again, still
    stamped an hour back. The estimate took it as the SoC *now* and dropped
    from 43.5 to 41 %, losing everything the wallbox had counted since."""

    with CoordinatorHarness(wallbox_meter=METER) as h:
        _seed(h)
        _charge(h)
        h.meter(70, 1007.4)
        h.advance_to(70.5)
        h.restart(downtime_s=60, order=order)
        h.advance_to(73)
        before = h.estimate()
        assert before == pytest.approx(38 + 7.4 * PER_KWH, abs=0.01)

        h.send(74, stamped=10, soc=38, status="CHARGINGACTIVE", power=3480, step="sent again")
        h.advance_to(75)
        assert h.estimate() == pytest.approx(before, abs=0.01)


def test_an_old_reading_sent_again_mid_charge_keeps_the_meters_count(h):
    """The same resend with no restart: a reading the estimate has already
    moved past says nothing new about the SoC."""

    _charge(h)
    h.meter(70, 1007.4)
    h.advance_to(71)
    before = h.estimate()

    h.send(72, stamped=10, soc=38, status="CHARGINGACTIVE", power=3480, step="sent again")
    h.advance_to(73)
    assert h.estimate() == pytest.approx(before, abs=0.01)

    # A newer reading still wins, as it always has.
    h.send(80, soc=48, status="CHARGINGACTIVE")
    assert h.estimate() == 48.25  # a quarter inside the 48, from below


def test_a_restored_charge_the_meter_keeps_counting_is_not_filed(h):
    """#197, the i3s on 25 Oct: a sparse car said nothing for the restored
    charge's whole grace, so it was filed as ``restart`` at its last sample
    while the wallbox counted on for another hour -- and no session ever
    opened for that hour, since BMW only sends the status when it changes."""

    _charge(h)
    _wallbox_counts(h)
    h.advance_to(140.5)
    h.restart(downtime_s=180)
    # The car stays silent; the wallbox keeps counting well past the grace.
    for minute in range(145, 205, 5):
        h.meter(minute, 1000.0 + 3.7 * (minute - 10) / 60)
    _stop(h, 205)

    today = [record for record in h.sessions() if record.start >= START]
    assert len(today) == 1
    session = today[0]
    assert session.end_reason != "restart"
    # Every kWh the wallbox counted, minute 10 to its last reading at 200.
    assert session.grid_kwh == pytest.approx(3.7 * 190 / 60, abs=0.01)


# --- learning, end to end ---------------------------------------------------


def test_three_metered_home_charges_teach_the_fourth():
    """No seeded ledger: the rate comes from charges this harness ran."""

    with CoordinatorHarness(wallbox_meter=METER) as h:
        meter = 1000.0
        minute = 10.0
        for _ in range(3):
            h.meter(minute, meter)
            h.send(minute, soc=30, status="CHARGINGACTIVE", power=7400)
            meter += 24.0
            h.meter(minute + 180, meter)
            h.send(minute + 181, soc=60, status="CHARGINGACTIVE", power=7400)
            h.send(minute + 182, status="NOCHARGING", power=0, step="done")
            minute += 400
        h.advance_to(minute)
        assert h.coordinator.learned_meter_rate(h.vin).samples == 3

        h.meter(minute, meter)
        h.send(minute, soc=40, status="CHARGINGACTIVE", power=3480)
        h.meter(minute + 60, meter + 8.0)
        h.advance_to(minute + 61)

        assert _source(h) == "meter"
        assert h.estimate() == pytest.approx(40 + 8.0 * PER_KWH, abs=0.5)


@pytest.mark.parametrize("power", [None, 3500])
def test_a_small_pack_learns_from_its_meter_too(power):
    """#592, a 225xe: 7 kWh usable, silent from the start of a charge to its end.

    Its charges bring 11 points a kWh. A limit of 8, a 12.5 kWh pack's, left out
    every one, so the estimate stood still for hours. The figures are the
    reporter's: SoC from, SoC to, and what the meter counted.
    """

    with CoordinatorHarness(wallbox_meter=METER, capacity_kwh=7.0) as h:
        meter, minute = 1000.0, 10.0
        for start, end, kwh in ((7, 90, 7.2), (25, 100, 6.78), (34, 100, 6.09)):
            h.meter(minute, meter)
            h.send(minute, soc=start, plug="CONNECTED")
            h.send(minute + 1, status="CHARGINGACTIVE", **({"power": power} if power else {}))
            for step in range(1, 13):
                h.meter(minute + 1 + 10 * step, round(meter + kwh * step / 12, 3))
            meter = round(meter + kwh, 3)
            h.send(minute + 122, soc=end, status="CHARGINGENDED", power=0, step="done")
            h.send(minute + 140, plug="DISCONNECTED")
            minute += 400
        h.advance_to(minute)
        assert [round(s.grid_kwh, 2) for s in sorted(h.sessions(), key=lambda s: s.start)] == [
            7.2,
            6.78,
            6.09,
        ]
        assert h.coordinator.learned_meter_rate(h.vin).samples == 3

        h.meter(minute, meter)
        h.send(minute, soc=20, plug="CONNECTED")
        h.send(minute + 1, status="CHARGINGACTIVE")
        for step in range(1, 7):
            h.meter(minute + 1 + 10 * step, round(meter + 0.6 * step, 3))
        h.advance_to(minute + 62)
        assert _source(h) == "meter"
        assert h.estimate() == pytest.approx(20 + 3.6 * 11.06, abs=1.5)


# --- two cars on one meter: billing ------------------------------------------


OTHER = "WBATEST0000000002"


def _other_charging(h: CoordinatorHarness, vin: str = OTHER) -> None:
    other = {
        "vehicle.drivetrain.electricEngine.charging.status": {"value": "CHARGINGACTIVE"},
        "vehicle.drivetrain.batteryManagement.header": {"value": 50},
    }
    h._run(h.coordinator.async_handle_message({"vin": vin, "data": other}))


def _wallbox_counts(h: CoordinatorHarness) -> None:
    """Two hours at BMW's 3.48 kW, the wallbox counting 3.7 kW (94 %)."""

    for minute in range(20, 140, 10):
        h.meter(minute, 1000.0 + 3.7 * (minute - 10) / 60)
        h.send(minute, power=3480, soc=round(38 + STREAM_RATE * (minute - 10) / 60, 1))


def _stop(h: CoordinatorHarness, minute: float) -> None:
    h.send(minute, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(minute + 5)


def test_one_car_on_the_meter_is_billed_from_it(h):
    """The baseline the two-car case below is measured against."""

    _charge(h)
    _wallbox_counts(h)
    _stop(h, 140)

    session = max(h.sessions(), key=lambda record: record.start)
    assert session.grid_source == "meter"
    assert session.grid_kwh == pytest.approx(3.7 * 2, abs=0.01)


def test_two_cars_charging_on_one_meter_bill_neither_from_it(h):
    """Both cars used to bill the whole advance: 7.4 kWh counted twice.

    Nothing the meter reports says which car it charged, so while both
    charge, each falls back to its battery-side figure, and the session keeps
    no meter verdict (a baseline taken after the other car stopped would cover
    only part of it).
    """

    _charge(h)
    _other_charging(h)
    _wallbox_counts(h)
    _stop(h, 140)

    session = max(h.sessions(), key=lambda record: record.start)
    assert session.grid_source != "meter"
    assert session.grid_kwh is None


def test_a_car_of_another_account_on_the_same_meter_counts_too(h):
    """A BMW and a MINI on two accounts, one wallbox: each coordinator has to
    see the other's charge, not only its own cars."""

    import types

    with CoordinatorHarness(vin=OTHER, wallbox_meter=METER) as mini:
        mini.send(10, soc=50, status="CHARGINGACTIVE", power=3480)
        entries = [
            types.SimpleNamespace(
                entry_id=f"entry_{n}", title=n, runtime_data=types.SimpleNamespace(coordinator=c)
            )
            for n, c in (("bmw", h.coordinator), ("mini", mini.coordinator))
        ]
        h.hass.config_entries = types.SimpleNamespace(
            async_entries=lambda _domain: entries, async_get_entry=lambda _id: None
        )
        _charge(h)
        _wallbox_counts(h)

        assert _source(h) == "stream"
        _stop(h, 140)
        session = max(h.sessions(), key=lambda record: record.start)
        assert session.grid_kwh is None


def test_a_restored_charge_no_one_confirms_stops_holding_the_meter(h):
    """A car charging at the restart counts as on the meter only while its
    restored charge is still open; once that is filed unconfirmed it no longer
    keeps another account's car off the meter for hours."""

    import types

    _charge(h)
    h.advance_to(27.7)
    h.restart(downtime_s=80)
    h.advance_to(60)  # past the restored session's grace: filed as "restart"
    assert max(h.sessions(), key=lambda record: record.start).end_reason == "restart"

    with CoordinatorHarness(vin=OTHER, wallbox_meter=METER) as mini:
        mini.hass.config_entries = types.SimpleNamespace(
            async_entries=lambda _domain: [
                types.SimpleNamespace(runtime_data=types.SimpleNamespace(coordinator=c))
                for c in (h.coordinator, mini.coordinator)
            ],
            async_get_entry=lambda _id: None,
        )
        _charge(mini, minute=60, soc=50)
        for minute in range(70, 190, 10):
            mini.meter(minute, 1000.0 + 3.7 * (minute - 60) / 60)
            mini.send(minute, power=3480, soc=round(50 + STREAM_RATE * (minute - 60) / 60, 1))
        _stop(mini, 190)

        session = max(mini.sessions(), key=lambda record: record.start)
        assert session.grid_source == "meter"


# --- the meter bounds the session's energy -----------------------------------


def _metered_charge(h: CoordinatorHarness, *, until: float, kw: float = 7.4) -> None:
    """BMW reports the wallbox's real power once; the meter follows to ``until``."""

    h.send(10, target=100, step="target 100")
    h.meter(10, 1000.0)
    h.send(10, soc=38, status="CHARGINGACTIVE", power=kw * 1000)
    for minute in range(11, int(until) + 1):
        h.meter(minute, 1000.0 + kw * (minute - 10) / 60)


def _today(h: CoordinatorHarness):
    """The charge under test, not the seeded ones before it."""

    (session,) = [s for s in h.sessions() if s.start >= START]
    return session


def test_the_meter_lifts_a_charge_the_soc_never_followed(h):
    """No SoC until the end: the SoC ceiling held this at 1.5 kWh; the meter counted 14.8."""

    _metered_charge(h, until=130)
    h.send(131, status="NOCHARGING", power=0, step="ended, no SoC")
    h.advance_to(135)

    session = _today(h)
    assert session.grid_kwh == pytest.approx(14.8, abs=0.01)
    assert session.energy_kwh == pytest.approx(14.8, abs=0.15)


def test_the_meter_trims_power_held_through_an_outage(h):
    """The live i5 on 21 Oct: the wallbox lost power at minute 40, the car said so at 70.

    Integrated at the last reported 7.4 kW, the hour claims 7.4 kWh; the SoC
    ceiling allowed 4.5 of it. The meter counted 3.7, and that is the charge.
    """

    _metered_charge(h, until=40)
    h.advance_to(70)
    h.send(70, soc=42, status="CHARGINGERROR", power=0, step="power back, car reports")
    h.advance_to(75)

    session = _today(h)
    assert session.grid_kwh == pytest.approx(3.7, abs=0.01)
    assert session.energy_kwh == pytest.approx(3.7, abs=0.01)


def test_a_meter_that_never_moves_leaves_the_soc_ceiling_in_charge(h):
    """A meter bound by mistake, or one that stopped counting, can't zero a charge."""

    h.send(10, target=100, step="target 100")
    h.meter(10, 1000.0)
    h.send(10, soc=38, status="CHARGINGACTIVE", power=3480)
    h.send(190, soc=52, status="FINISHEDFULLYCHARGED", power=0, step="woke, finished")
    h.advance_to(195)

    session = _today(h)
    assert session.energy_kwh == pytest.approx(3.48 * 3, abs=0.05)


def test_a_meter_counting_less_than_the_soc_proves_is_not_believed(h):
    """0.5 kWh against a 14-point rise: that meter measures something else."""

    h.send(10, target=100, step="target 100")
    h.meter(10, 1000.0)
    h.send(10, soc=38, status="CHARGINGACTIVE", power=3480)
    h.meter(100, 1000.5)
    h.send(190, soc=52, status="FINISHEDFULLYCHARGED", power=0, step="woke, finished")
    h.advance_to(195)

    session = _today(h)
    assert session.energy_kwh == pytest.approx(3.48 * 3, abs=0.05)


# --- the meter bills the session's mix and cost -------------------------------


def _priced_home_harness(*, home_radius_m: float = 100) -> CoordinatorHarness:
    """A meter, a fixed tariff and the house's PV/grid power, at home."""

    home = (48.1, 11.5)
    harness = CoordinatorHarness(wallbox_meter=METER, home=home)
    harness.hass.add_zone("Home", *home, radius_m=home_radius_m)
    harness.coordinator.pricing = PricingConfig(
        mode="fixed",
        fixed_price=0.30,
        pv_power_entity="sensor.pv",
        grid_power_entity="sensor.grid",
        grid_energy_entity=METER,
    )
    harness.hass.set_state("sensor.pv", 0, unit_of_measurement="W")
    harness.hass.set_state("sensor.grid", 7400, unit_of_measurement="W")
    harness.fix(5, *home)
    return harness


def _mix_total(session) -> float:
    return sum(v for k, v in session.energy_mix.items() if k != "solar_percent")


def test_a_car_reading_high_still_bills_every_metered_kwh():
    """The i5 on 21 Oct: 10.69 kW reported, 10.28 kW metered, 0.68 kWh missing from the mix."""

    with _priced_home_harness() as h:
        _metered_charge(h, until=70, kw=7.4)
        # BMW's figure, ~4 % above the wallbox's.
        h.send(11, status="CHARGINGACTIVE", power=7700, step="car reads high")
        h.send(70, soc=46, status="NOCHARGING", power=0, step="unplugged")
        h.advance_to(72)

        session = _today(h)
        assert session.energy_kwh == pytest.approx(7.4, abs=0.01)
        assert _mix_total(session) == pytest.approx(session.grid_kwh, abs=0.01)
        assert session.cost["amount"] == pytest.approx(0.30 * 7.4, abs=0.01)


def test_a_meter_updating_every_ten_minutes_is_billed_once():
    """Steps between its updates are a measured zero, not the car's power billed again."""

    with _priced_home_harness() as h:
        h.send(10, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=38, status="CHARGINGACTIVE", power=7400)
        for minute in range(20, 71, 10):
            h.meter(minute, 1000.0 + 7.4 * (minute - 10) / 60)
        h.send(70, soc=46, status="NOCHARGING", power=0, step="unplugged")
        h.advance_to(72)

        session = _today(h)
        assert session.grid_kwh == pytest.approx(7.4, abs=0.01)
        assert _mix_total(session) == pytest.approx(7.4, abs=0.01)
        assert session.cost["amount"] == pytest.approx(0.30 * 7.4, abs=0.01)


def test_a_meter_that_dips_for_a_moment_bills_and_measures_the_charge_once():
    """#197: a go-e meter fell back to the previous charge's end for one sample.

    Read as a reset, the climb back was billed a second time and the session
    lost its measured figure; the mix came out at the sum of every rise.
    """

    with _priced_home_harness() as h:
        h.send(10, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=38, status="CHARGINGACTIVE", power=7400)
        for minute in range(20, 71, 10):
            h.meter(minute, 1000.0 + 7.4 * (minute - 10) / 60)
            if minute in (30, 50):
                h.meter(minute + 0.5, 986.0)  # the previous charge's end
        h.send(70, soc=46, status="NOCHARGING", power=0, step="unplugged")
        h.advance_to(72)

        session = _today(h)
        assert session.grid_source == "meter"
        assert session.grid_kwh == pytest.approx(7.4, abs=0.01)
        assert _mix_total(session) == pytest.approx(7.4, abs=0.01)
        assert session.cost["amount"] == pytest.approx(0.30 * 7.4, abs=0.01)


def test_a_meter_reset_mid_charge_bills_from_its_new_count():
    with _priced_home_harness() as h:
        h.send(10, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=38, status="CHARGINGACTIVE", power=7400)
        h.meter(40, 1003.7)
        h.meter(41, 0.0)  # replaced or power-cycled
        h.meter(70, 3.6)
        h.send(70, soc=46, status="NOCHARGING", power=0, step="unplugged")
        h.advance_to(72)

        session = _today(h)
        # 3.7 kWh before the reset, 3.6 counted from its new zero.
        assert session.cost["amount"] == pytest.approx(0.30 * 7.3, abs=0.01)


def test_power_held_through_an_outage_is_not_billed():
    """The wallbox lost power at 40; the car's 7.4 kW was held until it spoke at 70."""

    with _priced_home_harness() as h:
        _metered_charge(h, until=40)
        h.advance_to(70)
        h.send(70, soc=42, status="CHARGINGERROR", power=0, step="power back, car reports")
        h.advance_to(75)

        session = _today(h)
        assert session.energy_kwh == pytest.approx(3.7, abs=0.01)
        assert _mix_total(session) == pytest.approx(3.7, abs=0.01)
        assert session.cost["amount"] == pytest.approx(0.30 * 3.7, abs=0.01)


@pytest.mark.parametrize(("unit", "scale"), [("Wh", 1000.0), ("MWh", 0.001)])
def test_a_meter_counting_in_wh_or_mwh_drives_the_same_estimate(h, unit, scale):
    h.send(10, target=100, step="target 100")
    h.meter(10, 1000.0 * scale, unit=unit)
    h.send(10, soc=38, status="CHARGINGACTIVE", power=3480)
    h.meter(70, 1007.4 * scale, unit=unit)
    h.meter(130, 1014.8 * scale, unit=unit)
    h.advance_to(140)

    assert _source(h) == "meter"
    assert h.estimate() == pytest.approx(38 + 14.8 * PER_KWH, abs=0.01)


def test_a_garbled_meter_reading_counts_as_the_meter_dropping_out():
    """Not a number is no reading: the same as the meter going unavailable."""

    estimates = []
    for interruption in ("garbage", None):
        with CoordinatorHarness(wallbox_meter=METER) as h:
            _seed(h)
            _charge(h)
            h.meter(70, 1007.4)
            if interruption is None:
                h.meter(None, None)
            else:
                h.hass.set_state(METER, interruption, unit_of_measurement="kWh")
            h.meter(130, 1014.8)
            h.advance_to(140)
            assert _source(h) == "meter"
            estimates.append(h.estimate())

    assert estimates[0] == estimates[1]


# --- a zone inside Home -------------------------------------------------------


def _charge_at(h: CoordinatorHarness, latitude: float, longitude: float):
    h.fix(6, latitude, longitude)
    _metered_charge(h, until=70)
    h.send(70, soc=46, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(72)
    return _today(h)


def test_a_carport_zone_is_still_the_house():
    """Home Assistant names the smallest zone a point is in: a carport zone, not Home.

    Filed under it, the charge counted as away: no meter, no mix, no tariff.
    """

    with _priced_home_harness() as h:
        h.hass.add_zone("Carport", 48.1001, 11.5, radius_m=15)
        session = _charge_at(h, 48.1001, 11.5)

        assert session.location["zone"] == "Home"
        assert session.grid_kwh == pytest.approx(7.4, abs=0.01)
        assert session.energy_mix is not None
        assert session.cost is not None


def test_a_charger_inside_a_widened_home_is_not_the_house():
    """Home widened to a kilometre for presence: the supermarket's charger in it is public."""

    with _priced_home_harness(home_radius_m=1000) as h:
        h.hass.add_zone("Supermarket", 48.1072, 11.5, radius_m=100)
        session = _charge_at(h, 48.1072, 11.5)

        assert session.location["zone"] == "Supermarket"
        assert session.grid_kwh is None
        assert session.energy_mix is None


# --- the meter without the car's power (review G1-G3, 2026-12-05) ------------
#
# The meter exists for the cars that stream no charging power (#197's i3s,
# D#180's MINI), and it was read only inside the power integration. These pin
# that a run is metered, priced, shared and snapshotted whether or not the car
# says how fast it charges, and that a run the charge did not survive is not
# billed for what the wallbox counted while nobody watched.

TARIFF = {"mode": "fixed", "fixed_price": 0.30}
OTHER = "WBY00000000000B02"


def _metered_hour(h: CoordinatorHarness, power: float | None, *, kw: float = 7.0) -> None:
    """A run from minute 10 to 70: the wallbox counts ``kw`` throughout."""

    h.send(9, target=80, step="target 80")
    h.meter(10, 1000.0)
    h.send(10, soc=40, status="CHARGINGACTIVE", **({} if power is None else {"power": power}))
    for minute in range(11, 70):
        h.meter(minute, 1000.0 + kw * (minute - 10) / 60)
    h.send(70, soc=49)


@pytest.mark.parametrize("power", [None, 0, 5000, 7000])
def test_the_meter_bills_the_whole_run_with_or_without_the_car_s_power(power):
    """G2/G3: a power-less run got no cost or mix; a slow-reading car lost the last step."""

    h = CoordinatorHarness(
        wallbox_meter=METER,
        pricing={**TARIFF, "grid_power_entity": "sensor.grid", "pv_power_entity": "sensor.pv"},
    )
    try:
        h.hass.set_state("sensor.grid", 7000, unit_of_measurement="W")
        h.hass.set_state("sensor.pv", 0, unit_of_measurement="W")
        _metered_hour(h, power)
        h.meter(75, 1007.6)  # the last advance, after the car's last power
        h.send(75, soc=50, status="CHARGINGENDED", **({} if power is None else {"power": 0}))
        h.settle()

        (session,) = h.sessions()
        assert session.grid_kwh == pytest.approx(7.6)
        assert session.energy_mix["grid"] == pytest.approx(7.6, abs=0.001)
        assert session.cost["amount"] == pytest.approx(7.6 * 0.30, abs=0.01)
    finally:
        h.close()


@pytest.mark.parametrize("order", ORDERS)
def test_a_power_less_charge_that_ended_during_a_restart_is_not_resumed(order):
    """G2: the snapshot never had the meter, so the run's own count read as a resume.

    The resumed run then swallowed the next charge: one record from 08:10 to
    19:40, and the second charge never opened.
    """

    h = CoordinatorHarness(wallbox_meter=METER)
    try:
        _seed(h)
        h.send(10, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=38, status="CHARGINGACTIVE")
        for minute in range(11, 60):
            h.meter(minute, 1000.0 + 7.4 * (minute - 10) / 60)
        h.advance_to(60)
        h.restart(downtime_s=60, order=order)
        h.advance_to(120)
        h.send(600, soc=70, status="CHARGINGACTIVE")
        h.send(700, soc=90, status="CHARGINGENDED")
        h.settle()

        today = sorted((s for s in h.sessions() if s.start >= h.at(0)), key=lambda s: s.start)
        assert [s.start for s in today] == [h.at(10), h.at(600)]
        # Ends where the meter last counted it (on the 30 s heartbeat), not
        # where it opened.
        assert h.at(59) <= today[0].end <= h.at(60)
        assert today[0].interrupted
        assert today[1].end == h.at(700)
    finally:
        h.close()


@pytest.mark.parametrize("power", [None, 3000])
def test_a_power_less_car_shares_the_meter_with_the_other_car(power):
    """G2: car B charging on the same wallbox went unnoticed without A's power."""

    h = CoordinatorHarness(wallbox_meter=METER)

    def send_other(minute: float, **values) -> None:
        mine, h.vin = h.vin, OTHER
        try:
            h.send(minute, **values)
        finally:
            h.vin = mine

    try:
        send_other(1, capacity=60)
        h.meter(10, 1000.0)
        h.send(
            10,
            soc=40,
            status="CHARGINGACTIVE",
            target=80,
            **({} if power is None else {"power": power}),
        )
        send_other(40, soc=30, status="CHARGINGACTIVE", power=7000, target=80)
        for minute in range(11, 131):
            other = 3.0 * (min(max(minute, 40), 70) - 40) / 60
            h.meter(minute, 1000.0 + 3.0 * (minute - 10) / 60 + other)
        send_other(71, soc=35, status="CHARGINGENDED", power=0)
        h.send(130, soc=48, status="CHARGINGENDED", **({} if power is None else {"power": 0}))
        h.settle()

        (session,) = h.sessions()
        assert session.grid_kwh is None  # two cars on one meter can't be told apart
    finally:
        h.close()


def test_a_stale_charge_closed_at_boot_is_not_billed_for_the_outage():
    """G1: HA down 30 h, the wallbox counted 40 kWh more (another charge)."""

    h = CoordinatorHarness(wallbox_meter=METER, pricing=TARIFF)
    try:
        h.send(5, plug="CONNECTED", target=80)
        h.meter(10, 1000.0)
        h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
        for minute in range(11, 70):
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
        h.send(70, soc=49)
        h.restart(downtime_s=30 * 3600, meter_after=1000.0 + 7.0 * 59 / 60 + 40.0)
        h.advance_to(h.minute + 20)

        (session,) = h.sessions()
        assert session.interrupted
        assert session.grid_kwh == pytest.approx(7.0 * 59 / 60, abs=0.01)
        assert session.cost["amount"] == pytest.approx(7.0 * 59 / 60 * 0.30, abs=0.01)
    finally:
        h.close()


def test_what_the_meter_counted_across_a_restart_is_not_priced_at_the_new_tariff():
    """G7: the restored cursor billed the whole gap at the price after the restart.

    7 kWh at 0.10 before, the wallbox counts 7 kWh more while HA is down, and
    the price is 0.50 when it comes back: the gap was billed 3.50. Nobody knows
    what it cost, so it is counted unpriced, and the cost says it is partial.
    """

    h = CoordinatorHarness(
        wallbox_meter=METER, pricing={"mode": "entity", "price_entity": "sensor.price"}
    )
    try:
        h.hass.set_state("sensor.price", 0.10)
        h.send(9, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
        for minute in range(11, 61):
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
        h.advance_to(60)
        h.restart(downtime_s=3600, meter_after=1000.0 + 7.0 * 110 / 60)
        h.hass.set_state("sensor.price", 0.50)
        h.send(121, soc=55, status="CHARGINGACTIVE", power=7000, step="still charging")
        h.send(122, soc=55, status="CHARGINGENDED", power=0)
        h.settle()

        (session,) = h.sessions()
        assert session.grid_kwh == pytest.approx(7.0 * 110 / 60, abs=0.01)
        assert session.cost["partial"] is True
        assert session.cost["unpriced_kwh"] == pytest.approx(7.0, abs=0.01)
        # 5.83 kWh at 0.10 (4.13 before G7); the first tick after the restart
        # is the gap's, not billed again at 0.50 (G14).
        assert session.cost["amount"] == pytest.approx(7.0 * 50 / 60 * 0.10, abs=0.005)
    finally:
        h.close()


@pytest.mark.parametrize("order", ORDERS)
def test_a_charge_that_stopped_as_ha_stopped_ends_where_it_was_last_seen(order):
    """The meter's step past the last tick, and the restored power, are no resume.

    The wallbox reports once a minute; its last step landed after the last tick
    and before the stop. Not read at the stop, it read as the meter running on
    after the restart, and the run was resumed and never closed. Nor may the
    restored power reading be integrated while the stream is silent: it moved
    the run's end into the grace.
    """

    h = CoordinatorHarness(wallbox_meter=METER)
    try:
        h.send(9, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
        for minute in range(11, 61):
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
        h.advance_to(60)
        h.restart(downtime_s=60, order=order)
        h.advance_to(100)

        (session,) = h.sessions()
        assert session.interrupted
        assert session.end <= h.at(60)
        assert session.grid_kwh == pytest.approx(7.0 * 50 / 60, abs=0.01)
    finally:
        h.close()


def test_what_the_meter_counted_across_a_restart_is_in_the_mix_as_unknown():
    """G11 (found live 2026-12-07): the gap reached grid_kwh and the cost as
    unpriced, but never the mix, which came up 0.171 kWh short with no
    ``unknown`` share. The model counts every gap as ``unknown``."""

    home = (48.1, 11.5)
    h = CoordinatorHarness(
        wallbox_meter=METER,
        home=home,
        pricing={**TARIFF, "grid_power_entity": "sensor.grid", "pv_power_entity": "sensor.pv"},
    )
    try:
        h.hass.add_zone("Home", *home, radius_m=100)
        h.hass.set_state("sensor.grid", 7000, unit_of_measurement="W")
        h.hass.set_state("sensor.pv", 0, unit_of_measurement="W")
        h.fix(5, *home)
        h.send(9, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
        for minute in range(11, 61):
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
        h.advance_to(60)
        h.restart(downtime_s=3600, meter_after=1000.0 + 7.0 * 110 / 60)
        h.send(121, soc=55, status="CHARGINGACTIVE", power=7000, step="still charging")
        for minute in range(121, 126):  # the wallbox counts on, as it does
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
        h.send(126, soc=56, status="CHARGINGENDED", power=0)
        h.settle()

        (session,) = h.sessions()
        mix = {k: v for k, v in session.energy_mix.items() if k != "solar_percent"}
        assert mix["unknown"] == pytest.approx(session.cost["unpriced_kwh"], abs=0.01)
        # The downtime, to the first reading after it (minute 121).
        assert mix["unknown"] == pytest.approx(7.0 * 61 / 60, abs=0.01)
        # The first tick after the restart is the gap's, not billed again (G14).
        assert sum(mix.values()) == pytest.approx(session.grid_kwh, abs=0.01)
    finally:
        h.close()


def test_the_first_tick_after_a_restart_is_not_counted_twice():
    """The meter's gap runs to the first reading after the restart, so the first
    tick is the gap's: billed from the car's power too, it was ~0.06 kWh twice
    at 7 kW (review G14)."""

    home = (48.1, 11.5)
    h = CoordinatorHarness(
        wallbox_meter=METER,
        home=home,
        pricing={**TARIFF, "grid_power_entity": "sensor.grid", "pv_power_entity": "sensor.pv"},
    )
    try:
        h.hass.add_zone("Home", *home, radius_m=100)
        h.hass.set_state("sensor.grid", 7000, unit_of_measurement="W")
        h.hass.set_state("sensor.pv", 0, unit_of_measurement="W")
        h.fix(5, *home)
        h.send(9, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
        for minute in range(11, 61):
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
        h.advance_to(60)
        h.restart(downtime_s=3600, meter_after=1000.0 + 7.0 * 110 / 60)
        h.send(121, soc=55, status="CHARGINGACTIVE", power=7000, step="still charging")
        for minute in range(121, 126):
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
        h.send(126, soc=56, status="CHARGINGENDED", power=0)
        h.settle()

        (session,) = h.sessions()
        mix = {k: v for k, v in session.energy_mix.items() if k != "solar_percent"}
        assert sum(mix.values()) == pytest.approx(session.grid_kwh, abs=0.01)
    finally:
        h.close()


# -- an interrupted charge and battery health (#574) ----------------------------------


def _health_after(h: CoordinatorHarness):
    (session,) = h.sessions()
    return session, load_module("history.health")._capacity_sample(session)


def _reload_charge(h: CoordinatorHarness, until: int) -> None:
    """20 % up at 7 kW into a 60 kWh pack, the meter counting every minute."""

    h.send(9, soc=20, target=100, step="before")
    h.meter(10, 1000.0)
    h.send(10, soc=20, status="CHARGINGACTIVE", power=7000)
    _reload_ticks(h, 11, until)


def _reload_ticks(h: CoordinatorHarness, since: int, until: int) -> None:
    for minute in range(since, until + 1):
        counted = 7.0 * (minute - 10) / 60
        h.meter(minute, 1000.0 + counted)
        if minute % 10 == 0:
            h.send(minute, soc=int(20 + counted / 60 * 100))


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("reloads", [1, 4])
def test_a_charge_reloaded_midway_still_measures_the_pack(order, reloads):
    """#574: enabling entities reloaded the integration four times in three minutes.

    The charge ran on and the wallbox meter counted through, so it says as much
    about the pack as one nobody interrupted.
    """

    def charge(reloaded: bool) -> float:
        h = CoordinatorHarness(wallbox_meter=METER, capacity_kwh=60.0)
        try:
            _reload_charge(h, 100)
            if reloaded:
                for _ in range(reloads):
                    h.restart(downtime_s=40, order=order)
                h.send(104, soc=38, status="CHARGINGACTIVE", power=7000)
            _reload_ticks(h, 105, 310)
            h.send(310.5, soc=78, status="CHARGINGENDED", power=0)
            h.settle()
            session, sample = _health_after(h)
            assert session.interrupted is reloaded
            assert sample is not None
            assert session.resumed is reloaded
            return sample
        finally:
            h.close()

    assert charge(True) == pytest.approx(charge(False), rel=0.02)


def _charge_across_a_gap(*, stale_soc: bool, meter_late: bool = False) -> tuple[float, float]:
    """A 7 kW charge with ten minutes of restart in it: its kWh, and the meter's."""

    h = CoordinatorHarness(wallbox_meter=METER, capacity_kwh=60.0)
    try:
        _reload_charge(h, 100)
        counted = 1000.0 + 7.0 * 101 / 60
        h.restart(downtime_s=600, meter_after=counted)
        if meter_late:
            h.hass.set_state(METER, "unavailable")
        soc = 30 if stale_soc else 39
        h.send(111, soc=soc, status="CHARGINGACTIVE", power=7000, step="catch-up")
        if meter_late:
            for minute in range(112, 116):
                h.advance_to(minute)
        _reload_ticks(h, 116 if meter_late else 112, 310)
        h.send(310.5, soc=78, status="CHARGINGENDED", power=0)
        h.settle()
        (session,) = h.sessions()
        assert session.interrupted and session.resumed
        return session.energy_kwh, session.grid_kwh
    finally:
        h.close()


@pytest.mark.parametrize("meter_late", [False, True])
@pytest.mark.parametrize("stale_soc", [True, False])
def test_the_meter_measures_what_a_restart_missed(stale_soc, meter_late):
    """The i5, 26 Dec 2026: BMW repeated its old SoC after a restart.

    The gap was credited from that SoC, so as nothing, and never again: the
    charge stayed short of the meter by what ran while nobody watched.
    """

    energy, grid = _charge_across_a_gap(stale_soc=stale_soc, meter_late=meter_late)
    assert grid == pytest.approx(35.0, abs=0.1)
    assert energy == pytest.approx(grid, rel=0.005)


def test_only_the_gap_is_taken_from_the_meter():
    """The car says 5 kW, the wallbox 7: what we watched stays the car's figure."""

    def ticks(since: int, until: int) -> None:
        for minute in range(since, until + 1):
            h.meter(minute, 1000.0 + 7.0 * (minute - 10) / 60)
            if minute % 10 == 0:
                h.send(minute, soc=int(20 + 5.0 * (minute - 10) / 60 / 60 * 100))

    h = CoordinatorHarness(wallbox_meter=METER, capacity_kwh=60.0)
    try:
        h.send(9, soc=20, target=100, step="before")
        h.meter(10, 1000.0)
        h.send(10, soc=20, status="CHARGINGACTIVE", power=5000)
        ticks(11, 100)
        h.restart(downtime_s=600, meter_after=1000.0 + 7.0 * 101 / 60)
        h.send(111, soc=27, status="CHARGINGACTIVE", power=5000, step="catch-up")
        ticks(112, 310)
        h.send(310.5, soc=45, status="CHARGINGENDED", power=0)
        h.settle()

        (session,) = h.sessions()
        assert not session.energy_floored
        # Eleven minutes at the meter's 7 kW, the rest at the car's 5.
        expected = 5.0 * 289.5 / 60 + 7.0 * 11 / 60
        assert session.energy_kwh == pytest.approx(expected, abs=0.1)
        assert session.energy_kwh < 0.98 * session.grid_kwh
        assert not session.energy_measured
    finally:
        h.close()


def test_the_gap_credit_says_what_it_took_and_is_taken_once(caplog):
    """What the meter counted in the gap, less what was integrated since the resume."""

    import logging

    debug = load_module("debug")
    caplog.set_level(logging.DEBUG, logger="custom_components.bavariandata")
    with CoordinatorHarness(wallbox_meter=METER, capacity_kwh=60.0) as h:
        _reload_charge(h, 100)
        engine = h.coordinator.charging
        car = h.coordinator._car(h.vin)
        car.charge.energy_session_raw_wh = 10_300.0
        car.session.gap_raw_wh = 10_000.0
        car.session.gap_credit_soc = 30.0
        car.session.grid_meter_gap_from = 1009.0

        h.hass.set_state(METER, "unavailable")
        assert engine._credit_gap_from_meter(h.vin) is False
        assert car.session.gap_raw_wh == 10_000.0, "a silent meter keeps the claim open"

        h.hass.set_state(METER, 1009.0, unit_of_measurement="kWh")
        assert engine._credit_gap_from_meter(h.vin) is False
        assert car.session.gap_raw_wh is None
        assert car.session.gap_credit_soc == 30.0, "nothing counted: the SoC may still answer"

        car.session.gap_raw_wh = 10_000.0
        h.hass.set_state(METER, 1010.5, unit_of_measurement="kWh")
        debug.set_debug_enabled(True, entry_id="gap")
        try:
            assert engine._credit_gap_from_meter(h.vin) is True
        finally:
            debug.forget_entry("gap")
        assert car.charge.energy_session_raw_wh == pytest.approx(11_500.0)
        assert car.session.gap_raw_wh is None
        assert car.session.gap_credit_soc is None
        line = next(r.getMessage() for r in caplog.records if "GAP credit" in r.getMessage())
        assert line == (
            f"[charge] {h.vin} GAP credit 1.2 kWh "
            "(wallbox meter 1009.0 -> 1010.5 across the restart)"
        )
        assert engine._credit_gap_from_meter(h.vin) is False

        # Already integrated more than the meter counted: never lowered.
        car.session.gap_raw_wh = 10_000.0
        car.charge.energy_session_raw_wh = 12_000.0
        assert engine._credit_gap_from_meter(h.vin) is True
        assert car.charge.energy_session_raw_wh == 12_000.0


@pytest.mark.parametrize("status", ["CHARGINGENDED", "NOCHARGING"])
def test_a_charge_that_ended_during_the_restart_measures_nothing(status):
    """Its SoC is newer than its last meter reading, though the two kWh agree.

    Taken as a sample it read the pack 10 % small, inside the outlier band.
    """

    h = CoordinatorHarness(wallbox_meter=METER, capacity_kwh=60.0)
    try:
        _reload_charge(h, 190)
        h.restart(downtime_s=20 * 60, meter_after=1000.0 + 7.0 * 200 / 60)
        h.send(211, soc=59, status=status, power=0)
        h.advance_to(220)

        session, sample = _health_after(h)
        assert session.interrupted and not session.resumed
        assert session.energy_kwh == pytest.approx(session.grid_kwh, rel=0.02)
        assert sample is None
    finally:
        h.close()


def test_a_second_restart_has_to_be_outlived_again():
    """Resumed after the first restart, gone during the second: no sample."""

    h = CoordinatorHarness(wallbox_meter=METER, capacity_kwh=60.0)
    try:
        _reload_charge(h, 100)
        h.restart(downtime_s=60)
        h.send(104, soc=38, status="CHARGINGACTIVE", power=7000)
        _reload_ticks(h, 105, 190)
        h.restart(downtime_s=20 * 60, meter_after=1000.0 + 7.0 * 200 / 60)
        h.send(211, soc=59, status="CHARGINGENDED", power=0)
        h.advance_to(220)

        session, sample = _health_after(h)
        assert not session.resumed
        assert sample is None
    finally:
        h.close()


# -- a charge whose power the car reports late (#574) ---------------------------------


def _late_power_charge(h: CoordinatorHarness, *, metered: bool, first_power: float = 22) -> None:
    """The 320e's 7 -> 100 %: status at once, the first power reading 22 min in.

    The wallbox delivers 3.5 kW; the car says 3.632 and repeats it rarely.
    """

    def count(minute: float) -> None:
        if metered:
            h.meter(minute, 1000.0 + 3.5 * minute / 60)

    count(0)
    h.send(0, soc=7, target=100, status="CHARGINGACTIVE", step="charging, no power yet")
    for minute in range(1, 167):
        count(minute)
        h.advance_to(minute)
        if minute == first_power:
            h.send(minute, soc=19, power=3632, step="first power reading")
        if minute == 108:
            h.send(minute, soc=69, power=3632)
    h.send(166.5, soc=100, status="CHARGINGENDED", power=0, step="full")
    h.settle()


def test_what_the_meter_counted_before_the_first_power_reading_is_the_charges():
    """#574: 1.28 of 9.73 kWh were missing while the SoC rise counted from the start."""

    with CoordinatorHarness(wallbox_meter=METER, capacity_kwh=9.8) as h:
        _late_power_charge(h, metered=True)
        session, sample = _health_after(h)
        assert session.power_curve[0][0] >= 20 * 60, "the car was silent at first"
        assert session.grid_kwh == pytest.approx(3.5 * 166 / 60, abs=0.02)
        # Not the sum of both: the car's own reading runs above the meter.
        assert session.energy_kwh == pytest.approx(session.grid_kwh, rel=0.005)
        assert not session.energy_floored
        assert sample == pytest.approx(9.68, abs=0.1)
        assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(
            session.energy_kwh, abs=0.01
        )


@pytest.mark.parametrize(("first_power", "counts"), [(22, False), (5, True)])
def test_without_a_meter_a_late_first_power_reading_measures_nothing(first_power, counts):
    """Nobody measured the start, so the energy can't be divided by the whole SoC rise."""

    # A pack small enough that the SoC floor leaves the figure alone.
    with CoordinatorHarness(capacity_kwh=8.5) as h:
        _late_power_charge(h, metered=False, first_power=first_power)
        session, sample = _health_after(h)
        assert session.energy_kwh is not None and not session.energy_floored
        assert (sample is not None) is counts
