"""Whole days of charging, recorded line by line (``day_record.py``).

The counterpart of ``test_recorded_trip_days.py``: each day strings together
the ways a charge can begin, pause, be cut off and end, for one kind of car and
house. The asserts name the point of each day; the snapshot holds the rest --
the debug log, the events' data, the open charge as it is saved for a restart,
and every stored charge field by field.
"""

from __future__ import annotations

import pytest

from .day_record import DayRecord
from .harness import CoordinatorHarness

pytestmark = pytest.mark.solo  # the log and the timers are the account's

HOME = (48.1, 11.5)
AWAY = (48.3, 11.9)
WALLBOX = "sensor.wallbox_energy"
HOUSE = {
    "mode": "entity",
    "price_entity": "sensor.price",
    "pv_power_entity": "sensor.pv",
    "grid_power_entity": "sensor.grid",
    "battery_power_entity": "sensor.battery",
    "solar_mode": "fixed",
    "solar_price": 0.08,
}
METHOD = "vehicle.drivetrain.electricEngine.charging.method"
END_REASON = "vehicle.drivetrain.electricEngine.charging.reasonChargingEnd"
PRECON = "vehicle.vehicle.preConditioning.activity"


def _house(h: CoordinatorHarness, *, price: float, pv: float, grid: float, battery: float = 0):
    h.hass.set_state("sensor.price", price)
    h.hass.set_state("sensor.pv", pv, unit_of_measurement="W")
    h.hass.set_state("sensor.grid", grid, unit_of_measurement="W")
    h.hass.set_state("sensor.battery", battery, unit_of_measurement="W")


def _at_home(*, meter: bool = True, capacity_kwh: float = 75.0) -> CoordinatorHarness:
    h = CoordinatorHarness(
        home=HOME,
        capacity_kwh=capacity_kwh,
        wallbox_meter=WALLBOX if meter else None,
        pricing=HOUSE,
    )
    h.hass.add_zone("Home", *HOME, radius_m=100)
    _house(h, price=0.30, pv=4000, grid=2000)
    return h


def test_a_metered_charge_at_home_with_a_restart_in_it(snapshot):
    """Sun, then the evening price; Home Assistant away for ten minutes; unplugged when done."""

    with _at_home() as h:
        day = DayRecord(h)
        h.meter(1, 1000.0)
        h.send(1, odometer=12345, soc=40, target=80, plug="DISCONNECTED")
        h.fix(2, *HOME)
        h.send(5, plug="CONNECTED")
        h.send(10, soc=40, status="CHARGINGACTIVE", power=11000)
        h.meter(30, 1003.7)
        h.send(31, soc=44)
        _house(h, price=0.40, pv=0, grid=9000, battery=2000)
        h.meter(60, 1009.4)
        h.send(61, soc=51)
        h.restart(downtime_s=600, meter_after=1011.6)
        m = h.minute
        h.send(m + 1, soc=54, status="CHARGINGACTIVE", power=11000)
        h.meter(m + 30, 1017.4)
        h.send(m + 31, soc=61)
        h.meter(m + 60, 1023.2)
        h.send(m + 61, status="CHARGINGENDED", power=0, extra={END_REASON: "STOPPED"})
        h.send(m + 63, stamped=m + 61, soc=69)
        h.send(m + 90, plug="DISCONNECTED")
        h.advance_to(m + 100)

        (charge,) = h.sessions()
        assert (charge.soc_start, charge.soc_end) == (40, 69)
        assert charge.grid_kwh == pytest.approx(23.2)
        assert day.text() == snapshot


def test_a_night_of_pauses_and_a_warm_up(snapshot):
    """A flap, a wait for the start time, a warm-up nobody announced, all one plug-in."""

    with _at_home() as h:
        day = DayRecord(h)
        h.meter(1, 500.0)
        h.send(1, odometer=12345, soc=60, target=80, plug="CONNECTED")
        h.send(10, soc=60, status="CHARGINGACTIVE", power=7000)
        h.meter(30, 502.3)
        h.send(31, status="NOCHARGING", power=0)
        h.send(32, status="CHARGINGACTIVE", power=7000)
        h.meter(40, 503.4)
        h.send(41, soc=64, status="CHARGINGPAUSED", power=0)
        h.advance_to(200)
        h.send(200, status="CHARGINGACTIVE", power=7000, extra={PRECON: "HEATING"})
        h.send(210, extra={PRECON: "INACTIVE"})
        h.meter(260, 510.6)
        h.send(261, soc=74, status="NOCHARGING", power=0)
        h.advance_to(270)  # short of the target, cable in: interrupted
        h.meter(400, 510.9)
        h.meter(410, 511.3)
        h.advance_to(480)
        h.send(500, plug="DISCONNECTED")
        h.advance_to(510)

        (night,) = h.sessions()
        assert len(night.runs) >= 2
        assert day.text() == snapshot


def test_charges_a_restart_did_not_keep(snapshot):
    """Finished while away, stopped just after, never confirmed, too old, and still waiting."""

    with _at_home(meter=False) as h:
        day = DayRecord(h)

        def begin(minute: float, soc: float) -> None:
            h.send(minute, soc=soc, target=80, status="CHARGINGACTIVE", power=11000)
            h.send(minute + 20, soc=soc + 5)

        begin(10, 40)
        h.restart(downtime_s=120)
        h.send(h.minute + 1, soc=46, status="CHARGINGENDED", power=0)
        m = h.minute + 30
        begin(m, 46)
        h.restart(downtime_s=120)
        h.send(h.minute + 1, status="NOCHARGING", power=0)
        h.advance_to(h.minute + 10)
        m = h.minute + 30
        begin(m, 52)
        h.restart(downtime_s=120)
        h.advance_to(h.minute + 20)
        m = h.minute + 30
        begin(m, 58)
        h.restart(downtime_s=5 * 3600)
        m = h.minute + 30
        h.send(m, plug="CONNECTED")
        begin(m + 1, 64)
        h.send(m + 22, status="CHARGINGPAUSED", power=0)
        h.advance_to(m + 30)
        h.restart(downtime_s=120)
        h.advance_to(h.minute + 40)
        h.send(h.minute + 1, status="CHARGINGACTIVE", power=11000)
        h.send(h.minute + 30, soc=80)
        h.send(h.minute + 1, status="CHARGINGENDED", power=0)
        h.settle()

        assert len(h.sessions()) == 5
        assert day.text() == snapshot


def test_a_car_that_says_volts_and_amperes(snapshot):
    """No power reading, only the three parts of one; and a battery level that comes last."""

    with _at_home(meter=False, capacity_kwh=11.0) as h:
        day = DayRecord(h)
        h.send(1, soc=20, target=100, plug="CONNECTED")
        h.send(10, soc=20, status="CHARGINGACTIVE")
        h.send(10.1, ac_volt=230, ac_amp=16)
        h.send(10.2, stamped=10.1, phases=1)
        h.send(60, stamped=60, phases=3)  # stamped alone: held back until it settles
        h.advance_to(63)
        h.send(63, phases=1)
        h.send(120, status="CHARGINGENDED", ac_volt=0, ac_amp=0)
        h.send(120.1, stamped=119.5, soc=95)
        h.advance_to(122)
        h.send(123, stamped=120, soc=96)  # later still: the filed record takes it
        h.send(130, plug="DISCONNECTED")
        h.advance_to(140)

        (charge,) = h.sessions()
        assert (charge.soc_end, charge.energy_floored) == (96, True)
        assert day.text() == snapshot


def test_a_fast_charge_on_the_road(snapshot):
    """Away from home neither the house's meters nor its price touch the charge."""

    with _at_home() as h:
        day = DayRecord(h)
        h.meter(1, 1000.0)
        h.send(1, odometer=20000, soc=15, target=80)
        h.fix(2, *AWAY)
        h.send(10, soc=15, status="CHARGINGACTIVE", power=150000, extra={METHOD: "DC"})
        h.meter(20, 1004.0)  # the house's other car
        h.send(20, soc=45, power=120000)
        h.send(30, soc=70, power=60000)
        h.send(38, soc=80, power=40000)
        h.send(38.5, status="CHARGINGENDED", power=0)
        h.settle()
        h.advance_to(60)

        (charge,) = h.sessions()
        assert charge.charge_method == "dc"
        assert (charge.cost, charge.grid_kwh, charge.energy_mix) == (None, None, None)
        assert day.text() == snapshot
