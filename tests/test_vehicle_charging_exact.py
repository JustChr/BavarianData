"""The charging engine's own steps, each asked directly with every limit tried.

Power, energy, the wallbox meter's bill, the stop and the record it files. The
scenarios drive whole charges through them; what a single step does at its
limits, and what it tells the entities, stayed unseen there, as mutation
testing showed.
"""

from __future__ import annotations

from datetime import timedelta
import logging
import types

import pytest

from .conftest import load_module
from .harness import DESCRIPTORS, CoordinatorHarness

SocTracking = load_module("soc_tracking").SocTracking
car_state = load_module("car_state")
debug = load_module("debug")
energy_mix = load_module("history.energy_mix")
held_energy = load_module("history.held_energy")
models = load_module("history.models")
pricing = load_module("history.pricing")
sessions = load_module("history.sessions")

METER = "sensor.wallbox_energy"
HOME = {"zone": "Home"}
AWAY = {"zone": None, "address": "A 1"}
PRECONDITIONING = load_module("vehicle_triggers").PRECONDITIONING_DESCRIPTOR
POWER = DESCRIPTORS["power"][0]
PACK_KWH = 80.0


@pytest.fixture
def h():
    with CoordinatorHarness(wallbox_meter=METER) as harness:
        harness.hass.add_zone("Home", 48.1, 11.5, radius_m=150)
        harness.advance_to(60)
        harness.coordinator.battery_capacity_kwh = lambda vin: PACK_KWH
        harness.hass.signals.clear()
        yield harness


@pytest.fixture
def fired(h):
    events = []
    h.coordinator._fire = lambda name, payload: events.append(
        (name.removeprefix("bavariandata_charging_"), dict(payload))
    )
    return events


def _engine(h):
    return h.coordinator.charging


def _session(h):
    return h.coordinator._car(h.vin).session


def _charge(h):
    return h.coordinator._car(h.vin).charge


def _signals(h):
    """Which signals went out since the last look, by the coordinator's name."""
    names = {
        getattr(h.coordinator, f"signal_{name}"): name
        for name in ("energy", "history", "soc_estimate", "update")
    }
    sent = [(names[signal], *args) for signal, args in h.hass.signals if signal in names]
    h.hass.signals.clear()
    return sent


def _hold(h, **values):
    """Values as the car sent them since startup, without a step."""
    for short, value in values.items():
        path, unit = DESCRIPTORS[short]
        _hold_path(h, path, value, unit)


def _hold_path(h, path, value, unit=None, at=None):
    h.coordinator._car(h.vin).live_descriptors.add(path)
    h.coordinator.data.setdefault(h.vin, {})[path] = car_state.DescriptorState(
        value, unit, (at or h.clock.now).isoformat()
    )


def _set_meter(h, kwh):
    h.hass.entity_states[METER] = types.SimpleNamespace(
        state=str(kwh), attributes={"unit_of_measurement": "kWh"}
    )


def _open(h, *, start=10.0, soc=40.0, **fields):
    """A charge running since ``start``, its starting SoC read as it began."""
    session, charge = _session(h), _charge(h)
    session.builder = sessions.SessionBuilder(h.vin, h.at(start), soc_start=soc, target_soc=80)
    session.builder.location = HOME
    for name, value in fields.items():
        setattr(session.builder, name, value)
    session.cost = pricing.CostAccumulator("EUR")
    session.mix = energy_mix.MixAccumulator()
    session.held = held_energy.HeldEnergy("EUR")
    session.saved_at = h.clock.now
    charge.energy_session_start = charge.energy_session_soc_at = h.at(start)
    charge.energy_session_soc = soc
    charge.energy_last_time = h.clock.now
    charge.tracking = SocTracking(
        charging_active=True,
        last_soc_percent=soc,
        last_update=h.at(start),
        target_soc_percent=80.0,
    )
    return session, charge


# --- the power ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("setter", "field"),
    [("direct_power", "direct_power_w"), ("ac_voltage", "ac_voltage_v"),
     ("ac_current", "ac_current_a")],
)  # fmt: skip
@pytest.mark.parametrize(("sent", "kept"), [(230.0, 230.0), (0.5, 0.5), (-3.0, 0.0), (None, None)])
def test_a_power_reading_is_never_below_zero(h, setter, field, sent, kept):
    getattr(_engine(h), f"set_{setter}")(h.vin, sent, h.at(59))
    assert getattr(_charge(h), field) == kept


@pytest.mark.parametrize(
    ("sent", "phases"),
    [(3, 3), (1, 1), (1.9, 1), (0, None), (-1, None), (0.4, None), (float("nan"), "error"),
     ("3 phases", 3), ("1-phase", 1), ("0", None), ("three", None), (None, None), ([], None)],
)  # fmt: skip
def test_how_many_phases_a_value_says(h, sent, phases):
    _charge(h).ac_phase_count = 9
    _engine(h).set_ac_phase(h.vin, sent, h.at(59))
    assert _charge(h).ac_phase_count == (None if phases == "error" else phases)
    assert _charge(h).ac_phase_at == h.at(59)


@pytest.mark.parametrize("last", ["ac_voltage", "ac_current", "ac_phase"])
def test_the_last_of_the_three_ac_values_brings_the_power(h, last):
    values = {"ac_voltage": 230.0, "ac_current": 16.0, "ac_phase": 3}
    engine = _engine(h)
    for name in sorted(values, key=lambda name: name == last):
        assert _charge(h).charging_power_w is None
        getattr(engine, f"set_{name}")(h.vin, values[name], h.at(59))
    assert _charge(h).charging_power_w == 11040.0
    tracking = _charge(h).tracking
    assert (tracking.last_power_w, tracking.last_power_time) == (11040.0, h.at(59))


@pytest.mark.parametrize("missing", ["ac_voltage_v", "ac_current_a", "ac_phase_count"])
def test_no_ac_power_without_all_three(h, missing):
    charge = _charge(h)
    charge.ac_voltage_v, charge.ac_current_a, charge.ac_phase_count = 230.0, 0.001, 3
    assert _engine(h)._derive_ac_power(h.vin) == pytest.approx(0.69)
    setattr(charge, missing, None)
    assert _engine(h)._derive_ac_power(h.vin) is None


@pytest.mark.parametrize(
    ("change", "waits"),
    [
        ({}, True),
        ({"direct_power_w": 1.0}, False),
        ({"power": None}, False),
        ({"power": 3000.0}, False),
        ({"power": 3000.5}, True),
        ({"charging_power_w": None, "power": 0.5}, True),
        ({"charging_power_w": None, "power": 0.0}, False),
        ({"ac_voltage_at": None}, False),
        ({"ac_voltage_at": "same"}, False),
        ({"held_s": 9}, True),
        ({"held_s": 10}, False),
    ],
)
def test_when_a_rise_in_ac_power_waits_for_its_snapshot(h, change, waits):
    charge = _charge(h)
    charge.charging_power_w = 3000.0
    charge.ac_voltage_at, charge.ac_current_at, charge.ac_phase_at = h.at(58), h.at(59), h.at(59)
    change = dict(change)
    power = change.pop("power", 4000.0)
    if held := change.pop("held_s", None):
        charge.ac_held_since = h.clock.now - timedelta(seconds=held)
    for name, value in change.items():
        setattr(charge, name, h.at(59) if value == "same" else value)
    assert _engine(h)._ac_unsettled(charge, power) is waits
    if waits and not held:
        assert charge.ac_held_since == h.clock.now


# --- the energy ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "seconds", "wh"),
    [
        ({}, 60, 60.0),
        ({}, 1, 1.0),
        ({}, 0, None),
        ({}, -1, None),
        ({"charging_power_w": 0.5}, 60, 0.5 / 60),
        ({"charging_power_w": 0.0}, 60, None),
        ({"charging_power_w": None}, 60, None),
        ({"energy_last_time": None}, 60, None),
        ({"tracking": None}, 60, None),
        ({"idle": True}, 60, None),
        ({"restored": True}, 60, None),
        ({"full": True}, 60, None),
    ],
)
def test_one_step_of_energy(h, change, seconds, wh):
    session, charge = _open(h)
    charge.charging_power_w = 3600.0
    charge.energy_lifetime_wh = 500.0
    change = dict(change)
    if change.pop("idle", False):
        charge.tracking.charging_active = False
    if change.pop("restored", False):
        session.restored_at = h.at(50)
    if change.pop("full", False):
        # as much as the pack can have taken is released already
        charge.energy_session_raw_wh = charge.energy_session_wh = 1600.0
    for name, value in change.items():
        setattr(charge, name, value)
    before = charge.energy_session_wh or 0.0
    now = h.clock.now + timedelta(seconds=seconds)
    assert _engine(h).integrate_energy(h.vin, now) is (wh is not None)
    assert (charge.energy_session_wh or 0.0) - before == pytest.approx(wh or 0.0)
    assert charge.energy_lifetime_wh == pytest.approx(500.0 + (wh or 0.0))
    assert charge.energy_last_time == now


def test_the_first_energy_ever(h):
    _, charge = _open(h)
    charge.charging_power_w = 3600.0
    _engine(h).integrate_energy(h.vin, h.clock.now + timedelta(seconds=60))
    assert (charge.energy_session_raw_wh, charge.energy_lifetime_wh) == (60.0, 60.0)


def test_a_step_the_meters_gap_covers_adds_nothing_twice(h):
    session, charge = _open(h)
    charge.charging_power_w = 3600.0
    charge.energy_session_raw_wh = charge.energy_session_wh = 1000.0
    _engine(h)._credit_gap_from_meter = lambda vin: True
    assert _engine(h).integrate_energy(h.vin, h.clock.now + timedelta(seconds=60)) is False
    assert charge.energy_session_raw_wh == 1000.0


def test_a_held_ac_reading_is_taken_with_the_time_it_settled(h):
    _, charge = _open(h)
    charge.ac_voltage_v, charge.ac_current_a, charge.ac_phase_count = 230.0, 16.0, 1
    charge.ac_voltage_at, charge.ac_current_at, charge.ac_phase_at = h.at(1), h.at(2), h.at(3)
    charge.ac_held_since = h.at(59)
    now = h.clock.now
    _engine(h).integrate_energy(h.vin, now)
    assert (charge.charging_power_w, charge.ac_held_since) == (3680.0, None)
    assert charge.tracking.last_power_time == now


@pytest.mark.parametrize(
    ("change", "wh"),
    [({}, 1500.0), ({"interrupted": True}, 0.0), ({"grid_meter_last": None}, 0.0), (None, 0.0)],
)
def test_what_the_meter_counted_before_the_car_spoke(h, change, wh):
    session, _ = _open(h)
    session.builder.note_grid_meter(100.0)
    session.builder.note_grid_meter(101.5)
    if change is None:
        session.builder = None
    elif "interrupted" in change:
        session.builder.interrupted = True
    elif change:
        session.builder = sessions.SessionBuilder(h.vin, h.at(10), soc_start=40.0)
    assert _engine(h)._unheard_start_wh(h.vin) == wh


@pytest.mark.parametrize(
    ("counted", "now", "running"),
    [(100.0, 100.5, True), (100.0, 100.0, False), (None, 100.0, True), (100.0, None, False)],
)
def test_a_tick_without_power_still_reads_the_meter(h, counted, now, running):
    session, charge = _open(h)
    charge.tracking.last_update = h.at(59)
    charge.tracking.last_soc_percent = 43.0
    session.saved_at = h.at(50)
    if counted is not None:
        session.builder.note_grid_meter(counted)
        session.grid_meter_billed = counted
    if now is not None:
        _set_meter(h, now)
    _hold_path(h, "vehicle.drivetrain.electricEngine.charging.method", "AC_TYPE2PLUG")
    booked = []
    whole = _engine(h)._book_increment
    _engine(h)._book_increment = lambda vin, kwh: booked.append(kwh) or whole(vin, kwh)
    _engine(h)._meter_tick(h.vin)
    assert booked == [0.0]
    assert session.builder.last_sample_at == (h.clock.now if running else None)
    assert session.builder.soc_end == 43.0
    assert session.saved_at == h.clock.now  # kept for a restart


# --- what bounds it -----------------------------------------------------------


def test_the_pack_bounds_a_charge_without_a_soc_of_its_own(h):
    _, charge = _open(h)
    charge.tracking.last_update = h.at(-100)
    engine = _engine(h)
    margin = engine._bounded_session_wh(h.vin, 1e9) - 48000.0
    assert 0 < margin < 3000  # from 40 to 100 % of 80 kWh, and a small margin
    charge.energy_session_soc = None
    assert engine._bounded_session_wh(h.vin, 1e9) == pytest.approx(80000.0 + margin)
    h.coordinator.battery_capacity_kwh = lambda vin: None
    assert engine._bounded_session_wh(h.vin, 1e9) == 1e9


def test_the_meter_bounds_a_charge_in_kilowatt_hours(h):
    session, _ = _open(h)
    session.builder.note_grid_meter(100.0)
    session.builder.note_grid_meter(110.0)
    assert _engine(h)._session_energy_ceiling_wh(h.vin) == 10000.0


@pytest.mark.parametrize(
    ("change", "wh", "extra"),
    [
        ({}, 7200.0, 2.2),  # 50 - 40 - 1 percent of 80 kWh
        ({"session_wh": 7200.0}, 7200.0, None),
        ({"session_wh": 7199.0}, 7200.0, 0.001),
        ({"read_at": -50}, 7200.0, 2.2),  # an hour before the charge began
        ({"read_at": -51}, 5000.0, None),
        ({"read_at": None}, 5000.0, None),
        ({"since": -50, "read_at": -110}, 7200.0, 2.2),
        ({"since": -50, "read_at": -111}, 5000.0, None),
        ({"start": None}, 5000.0, None),
        ({"location": AWAY}, 7200.0, None),
        ({"metered": True}, 7200.0, None),
        ({"no cost": True}, 7200.0, None),
        ({"no builder": True}, 7200.0, None),
    ],
)
def test_the_least_a_rising_charge_level_proves(h, change, wh, extra):
    session, charge = _open(h)
    charge.tracking.last_soc_percent, charge.tracking.last_update = 50.0, h.at(59)
    builder, cost = session.builder, session.cost
    if "read_at" in change:
        read = change["read_at"]
        charge.energy_session_soc_at = None if read is None else h.at(read)
    if "since" in change:
        charge.energy_session_soc_since = h.at(change["since"])
    if "start" in change:
        charge.energy_session_start = None
        charge.energy_session_soc_since = None
    if "location" in change:
        builder.location = change["location"]
    if "metered" in change:
        builder.note_grid_meter(1.0)
        builder.note_grid_meter(2.0)
    if "no cost" in change:
        session.cost = None
    if "no builder" in change:
        session.builder = None
    assert _engine(h)._floor_session_wh(h.vin, change.get("session_wh", 5000.0)) == pytest.approx(
        wh
    )
    assert cost.unpriced_kwh == pytest.approx(extra or 0.0)
    assert builder.energy_floored is (wh == 7200.0 and extra != 0 and "no builder" not in change
                                      and change.get("session_wh") != 7200.0)  # fmt: skip


@pytest.mark.parametrize(
    ("raw", "before", "soc", "after"),
    [
        (5000.0, 4000.0, 50.0, 7200.0),
        (8000.0, 7500.0, 50.0, 8000.0),
        (8000.0, None, 50.0, 8000.0),
        (8000.0, 7999.5, 50.0, 8000.0),
        (8000.0, 8000.0, 50.0, None),
        (8000.0, 8500.0, 50.0, None),
        (None, 100.0, 50.0, None),
        (8000.0, 7500.0, None, None),
    ],
)
@pytest.mark.parametrize("lifetime", [None, 100.0])
def test_what_the_close_still_releases(h, raw, before, soc, after, lifetime):
    session, charge = _open(h)
    charge.energy_session_raw_wh, charge.energy_session_wh = raw, before
    charge.energy_lifetime_wh = lifetime
    charge.tracking.last_soc_percent, charge.tracking.last_update = soc, h.at(59)
    session.held.battery_kwh = 5.0
    _engine(h)._settle_session_energy(h.vin)
    if after is None:
        assert (charge.energy_session_wh, charge.energy_lifetime_wh) == (before, lifetime)
        assert session.held.battery_kwh == 5.0
        assert _signals(h) == []
        return
    gained = after - (before or 0.0)
    assert charge.energy_session_wh == pytest.approx(after)
    assert charge.energy_lifetime_wh == pytest.approx((lifetime or 0.0) + gained)
    assert session.held.battery_kwh == pytest.approx(max(0.0, 5.0 - gained / 1000.0))
    assert _signals(h) == [("energy", h.vin)]


@pytest.mark.parametrize(
    ("raw", "before", "soc", "change", "after"),
    [
        (8000.0, 7500.0, 50.0, None, 8000.0),
        (8000.0, None, 50.0, None, 8000.0),
        (8000.0, 7999.5, 50.0, None, 8000.0),
        (99000.0, 1600.0, 50.0, None, 9600.0),  # the ceiling: 10 % and its margin of 80 kWh
        (5000.0, 4000.0, 50.0, None, 5000.0),  # never the floor, 7200
        (8000.0, 8000.0, 50.0, None, None),
        (8000.0, 8500.0, 50.0, None, None),
        (None, 100.0, 50.0, None, None),
        (8000.0, 7500.0, None, None, None),
        (8000.0, 7500.0, 50.0, "unconfirmed", None),
        (8000.0, 7500.0, 50.0, "metered", None),
    ],
)
@pytest.mark.parametrize("lifetime", [None, 100.0])
def test_what_a_stop_releases_before_the_snapshot(h, raw, before, soc, change, after, lifetime):
    session, charge = _open(h)
    charge.energy_session_raw_wh, charge.energy_session_wh = raw, before
    charge.energy_lifetime_wh = lifetime
    charge.tracking.last_soc_percent, charge.tracking.last_update = soc, h.at(59)
    session.held.battery_kwh = 10.0
    if change == "unconfirmed":
        session.restored_at = h.at(50)
    if change == "metered":
        session.builder.note_grid_meter(100.0)
        session.builder.note_grid_meter(109.5)
    _engine(h)._release_before_stop(h.vin)
    gained = 0.0 if after is None else after - (before or 0.0)
    assert charge.energy_session_wh == (before if after is None else pytest.approx(after))
    assert charge.energy_lifetime_wh == (
        lifetime if after is None else pytest.approx((lifetime or 0.0) + gained)
    )
    assert session.held.battery_kwh == pytest.approx(10.0 - gained / 1000.0)
    assert _signals(h) == ([] if after is None else [("energy", h.vin)])


# --- the wallbox meter's bill -------------------------------------------------


@pytest.mark.parametrize(
    ("location", "loss", "billed"), [(HOME, 10.0, 1.1), (HOME, 0.0, 1.0), (AWAY, 10.0, None)]
)
def test_an_increment_without_a_meter_is_billed_with_the_losses(h, location, loss, billed):
    session, _ = _open(h, location=location)
    h.coordinator.pricing = pricing.PricingConfig(
        mode="fixed", fixed_price=0.3, loss_percent=loss, grid_energy_entity=METER
    )
    _engine(h)._book_increment(h.vin, 1.0)
    held = session.held
    assert held.battery_kwh == 1.0
    grid = pricing.billable_energy(battery_kwh=1.0, grid_kwh=None, loss_percent=loss)[0]
    assert held.cost.priced_kwh == pytest.approx(grid if billed else 0.0)
    assert held.cost.amount == pytest.approx(grid * 0.3 if billed else 0.0)
    session.held = None
    _engine(h)._book_increment(h.vin, 1.0)


@pytest.mark.parametrize(
    ("billed", "dip", "gap_from", "now", "step", "after"),
    [
        (100.0, None, None, None, None, (100.0, None, None)),
        (100.0, None, None, 101.0, 1.0, (101.0, None, None)),
        (100.0, None, None, 100.0, 0.0, (100.0, None, None)),
        (100.0, None, None, 5.0, 0.0, (100.0, 5.0, None)),
        (100.0, 5.0, None, 6.0, 1.0, (6.0, None, None)),
        (100.0, 5.0, None, 101.0, 1.0, (101.0, None, None)),
        (None, None, None, 100.0, None, (100.0, None, None)),
        (None, None, 98.0, 100.0, 0.0, (100.0, None, None)),
        (None, None, 100.0, 5.0, None, (5.0, None, None)),
    ],
)
def test_one_step_of_the_meter(h, billed, dip, gap_from, now, step, after):
    session, _ = _open(h)
    session.grid_meter_billed, session.grid_meter_dip = billed, dip
    session.grid_meter_gap_from = gap_from
    assert _engine(h)._grid_meter_step(h.vin, now) == step
    assert (
        session.grid_meter_billed, session.grid_meter_dip, session.grid_meter_gap_from,
    ) == after  # fmt: skip
    assert session.cost.unpriced_kwh == (2.0 if gap_from == 98.0 else 0.0)


@pytest.mark.parametrize(
    ("kwh", "change", "counted"),
    [(0.5, None, 0.5), (0.0, None, 0.0), (-1.0, None, 0.0), (2.0, "away", 0.0),
     (2.0, "no builder", 0.0)],
)  # fmt: skip
def test_what_the_meter_counted_across_a_restart_has_no_price(h, kwh, change, counted):
    session, _ = _open(h)
    if change == "away":
        session.builder.location = AWAY
    elif change:
        session.builder = None
    _engine(h)._count_unpriced_gap(h.vin, kwh)
    assert session.cost.unpriced_kwh == counted
    assert session.mix.totals.get("unknown", 0.0) == counted
    if kwh == 0.0:
        assert session.mix.totals == energy_mix.MixAccumulator().totals
    session.cost = session.mix = None
    _engine(h)._count_unpriced_gap(h.vin, 1.0)


@pytest.mark.parametrize("location", [None, HOME])
def test_a_fast_charge_the_car_placed_nowhere_is_not_at_the_house(h, location):
    session, _ = _open(h, location=location, location_assumed=location is None)
    builder = session.builder
    _engine(h)._note_charge_method(h.vin, builder)
    assert (builder.charge_method, builder.location) == (None, location)
    builder.charge_method = None
    for path in load_module("history.stations").CHARGE_METHOD_DESCRIPTORS:
        _hold_path(h, path, "DC_CHARGING")
    engine = _engine(h)
    module = load_module("vehicle_charging")
    original = module.streamed_charge_method
    module.streamed_charge_method = lambda values: module.KIND_DC if values else None
    try:
        engine._note_charge_method(h.vin, builder)
    finally:
        module.streamed_charge_method = original
    assert builder.charge_method == module.KIND_DC
    assert builder.location == (location or sessions.LOCATION_UNKNOWN)
    assert builder.location is not sessions.LOCATION_UNKNOWN  # a copy of its own
    assert builder.location_assumed is False


# --- stopping -----------------------------------------------------------------


def test_calling_off_a_close(h):
    session, cancelled = _session(h), []
    session.finishing, session.finished_stamp = True, h.at(1)
    assert _engine(h)._cancel_charge_close_timer(h.vin) is False
    assert (session.finishing, session.finished_stamp) == (True, h.at(1))
    session.close_timer = lambda: cancelled.append(True)
    assert _engine(h)._cancel_charge_close_timer(h.vin) is True
    assert cancelled == [True]
    assert (session.close_timer, session.finishing, session.finished_stamp) == (None, False, None)


def _stopping(h, soc=62.0):
    session, charge = _open(h)
    charge.tracking.charging_active = False
    charge.tracking.last_soc_percent, charge.tracking.last_update = soc, h.at(59)
    return session, charge


@pytest.mark.parametrize("before", [None, "stopped"])
def test_a_stop_begins_its_wait(h, before):
    session, _ = _stopping(h)
    cancelled, asked = [], []
    session.close_timer = lambda: cancelled.append(True)
    if before:
        session.stopped, session.stopped_soc = (h.at(50), "NOCHARGING"), 61.0
    _engine(h)._schedule_charge_close = lambda vin, delay: asked.append((vin, delay))
    _engine(h)._arm_charge_close_timer(h.vin, "CHARGINGPAUSED")
    assert cancelled == [True]
    assert session.stopped == (h.clock.now, "CHARGINGPAUSED")
    assert session.stopped_soc == (61.0 if before else 62.0)
    assert asked == [(h.vin, 120)]


@pytest.mark.parametrize("before", [None, "stopped"])
def test_a_finished_charge_waits_for_its_snapshot(h, before):
    session, _ = _stopping(h)
    cancelled, filed = [], []
    if before:
        session.close_timer = lambda: cancelled.append(True)
        session.stopped, session.stopped_soc = (h.at(50), "NOCHARGING"), 61.0
    engine = _engine(h)
    engine._finalize_charge_close = filed.append
    engine._arm_finished_close(h.vin, "CHARGINGENDED", h.at(58))
    assert cancelled == ([True] if before else [])
    expected = (h.at(50) if before else h.clock.now, "CHARGINGENDED")
    assert (session.stopped, session.stopped_soc) == (expected, 61.0 if before else 62.0)
    assert (session.finishing, session.finished_stamp) == (True, h.at(58))
    waiting = session.close_timer
    engine._arm_finished_close(h.vin, "AGAIN", h.at(59))
    assert (session.close_timer, session.stopped, session.finished_stamp) == (
        waiting, expected, h.at(58),
    )  # fmt: skip
    h.advance_to(60 + 9 / 60)
    assert filed == []
    h.advance_to(60 + 11 / 60)
    assert filed == [h.vin]
    assert session.close_timer is None


@pytest.mark.parametrize(
    ("estimated", "last", "reached"),
    [(80.0, 60.0, True), (78.9, 90.0, False), (None, 80.0, True), (None, 78.9, False),
     (None, None, False)],
)  # fmt: skip
def test_whether_a_stopped_charge_reached_its_target(h, estimated, last, reached):
    _charge(h).tracking = SocTracking(
        estimated_percent=estimated, last_soc_percent=last, target_soc_percent=80.0
    )
    assert _engine(h)._reached_target(h.vin) is reached
    _charge(h).tracking = None
    assert _engine(h)._reached_target(h.vin) is False


SOC_WORDS = pytest.mark.parametrize(
    ("estimated", "last", "soc"),
    [(61.26, 60.0, 61.3), (None, 60.04, 60.0), (None, None, None)],
)


@SOC_WORDS
def test_a_pause_is_announced_once(h, fired, estimated, last, soc):
    _charge(h).tracking = SocTracking(
        estimated_percent=estimated, last_soc_percent=last, target_soc_percent=80.0
    )
    for _ in range(2):
        _engine(h)._announce_pause(h.vin, "CHARGINGPAUSED")
    payload = {"vin": h.vin, "entry_id": "entry", "status": "CHARGINGPAUSED", "soc": soc,
               "target_soc": 80.0}  # fmt: skip
    assert fired == [("paused", payload)]
    assert _session(h).paused is True


@SOC_WORDS
def test_a_charge_that_begins(h, fired, estimated, last, soc):
    tracking = _charge(h).tracking = SocTracking(
        charging_active=True, estimated_percent=estimated, last_soc_percent=last,
        last_update=h.at(55), target_soc_percent=80.0,
    )  # fmt: skip
    opened = []
    _engine(h)._open_session_record = lambda *args: opened.append(args)
    _engine(h).fire_charging_event(h.vin, False, tracking, "CHARGINGACTIVE", status_at=h.at(20))
    assert fired == [
        ("started", {"vin": h.vin, "entry_id": "entry", "status": "CHARGINGACTIVE", "soc": soc,
                     "target_soc": 80.0})
    ]  # fmt: skip
    assert opened == [(h.vin, tracking, h.clock.now)]
    charge = _charge(h)
    assert (charge.energy_session_wh, charge.energy_session_raw_wh) == (0.0, 0.0)
    assert (charge.energy_session_start, charge.energy_session_soc_since) == (
        h.clock.now, h.at(20),
    )  # fmt: skip
    assert (charge.energy_session_soc, charge.energy_session_soc_at) == (last, h.at(55))


@pytest.mark.parametrize("paused", [True, False])
@pytest.mark.parametrize("recorded", [True, False])
def test_a_charge_that_carries_on_after_a_stop(h, fired, paused, recorded):
    session, charge = _stopping(h)
    if not recorded:
        session.builder = None
    charge.tracking.charging_active = True
    session.close_timer = lambda: None
    session.stopped, session.stopped_soc, session.paused = (h.at(50), "NOCHARGING"), 61.0, paused
    pauses = []
    if recorded:
        session.builder.note_pause = pauses.append
    _engine(h).fire_charging_event(h.vin, False, charge.tracking, "CHARGINGACTIVE")
    assert (session.stopped, session.stopped_soc, session.paused) == (None, None, False)
    assert [name for name, _ in fired] == (["resumed"] if paused else [])
    assert pauses == ([600.0] if paused and recorded else [])


@pytest.mark.parametrize(
    ("was", "pending", "recorded", "status", "asked"),
    [
        (True, False, True, "CHARGINGENDED", "finished"),
        (True, False, True, "NOCHARGING", "stop"),
        (False, True, True, "CHARGINGENDED", "finished"),
        (False, True, False, "CHARGINGENDED", None),
        (False, False, True, "CHARGINGENDED", None),
        (False, False, False, "NOCHARGING", "clear"),
        (False, False, True, "NOCHARGING", None),
        (False, True, False, "NOCHARGING", None),
        (False, False, False, "INITIALIZATION", None),
    ],
)
def test_what_a_status_without_a_charge_asks_for(h, fired, was, pending, recorded, status, asked):
    session, charge = _stopping(h)
    if not recorded:
        session.builder = None
    session.close_timer = (lambda: None) if pending else None
    calls, engine = [], _engine(h)
    engine._arm_finished_close = lambda *args: calls.append(("finished", *args))
    engine._arm_charge_close_timer = lambda *args: calls.append(("stop", *args))
    engine._clear_charge_progress = lambda *args: calls.append(("clear", *args))
    engine.fire_charging_event(h.vin, was, charge.tracking, status, status_at=h.at(58))
    more = {"finished": (status, h.at(58)), "stop": (status,), "clear": ()}
    assert calls == ([] if asked is None else [(asked, h.vin, *more[asked])])
    session.close_timer = None


# --- the end ------------------------------------------------------------------


def _filed(h, **fields):
    record = sessions.SessionBuilder(h.vin, h.at(10), soc_start=40.0).close(
        h.at(50), soc_end=62.0, energy_kwh=17.0, cost={"amount": 5}
    )
    for name, value in fields.items():
        setattr(record, name, value)
    return record


@pytest.mark.parametrize(
    ("estimated", "last", "stopped_soc", "soc", "end"),
    [
        (62.26, 60.0, None, 62.3, "interrupted"),
        (None, 62.04, None, 62.0, "interrupted"),
        (62.0, 60.0, 63.0, 63.0, "interrupted"),
        (64.0, 60.0, 63.0, 64.0, "interrupted"),
        (None, None, 63.0, 63.0, "interrupted"),
        (None, None, None, None, None),
        (80.0, 60.0, None, 80.0, "complete"),
    ],
)
@pytest.mark.parametrize("filed", [True, False])
def test_the_events_of_a_charge_that_ended(h, fired, estimated, last, stopped_soc, soc, end, filed):
    session, charge = _open(h)
    charge.tracking.estimated_percent, charge.tracking.last_soc_percent = estimated, last
    session.stopped, session.stopped_soc = (h.at(55), "NOCHARGING"), stopped_soc
    session.finished_stamp, session.finishing, session.paused = h.at(54), True, True
    _hold(h, plug="CONNECTED")
    record = _filed(h) if filed else None
    asked, engine = [], _engine(h)
    engine._close_session_record = lambda *args, **more: asked.append((args, more)) or record
    cleared = []
    engine._clear_charge_progress = cleared.append
    engine._charge_end_reason = lambda vin: "WHY"
    engine._finalize_charge_close(h.vin)
    assert asked == [((h.vin, "NOCHARGING"), {"at": h.at(55), "soc_floor": stopped_soc})]
    assert cleared == [h.vin]
    payload = {"vin": h.vin, "entry_id": "entry", "status": "NOCHARGING", "soc": soc,
               "target_soc": 80.0, "complete": end == "complete"}  # fmt: skip
    if filed:
        payload |= {"energy_kwh": 17.0, "cost": {"amount": 5}, "session_id": record.id,
                    "preconditioning_only": False}  # fmt: skip
    expected = [("stopped", payload)]
    if end == "complete":
        expected.append(("complete", payload))
    elif end:
        expected.append(("interrupted", {**payload, "reason": "WHY"}))
    assert fired == expected
    assert (session.stopped, session.stopped_soc, session.finished_stamp) == (None, None, None)
    assert (session.finishing, session.paused) == (False, False)
    assert session.finished == ((record.id, h.at(54), h.clock.now) if filed else None)


def test_an_end_with_no_tracker_says_nothing(h, fired):
    _charge(h).tracking = None
    _engine(h)._finalize_charge_close(h.vin, "unload")
    assert fired == []


@pytest.mark.parametrize(
    ("value", "reason"),
    [("STOPPED_BY_USER", "STOPPED_BY_USER"), ("", None), ("  ", None), ("invalid", None),
     (" INVALID", None), ("unknown", None), (7, None)],
)  # fmt: skip
def test_the_cars_word_for_the_end(h, value, reason):
    [path, *_] = load_module("vehicle_charging").CHARGE_END_REASON_DESCRIPTORS
    _hold_path(h, path, value)
    assert _engine(h)._charge_end_reason(h.vin) == reason


# --- a charge level that comes late -------------------------------------------


@pytest.mark.parametrize(
    ("change", "stays", "amended"),
    [
        ({}, True, True),
        ({"nothing finished": True}, False, False),
        ({"no tracker": True}, True, False),
        ({"new charge": True}, False, False),
        ({"filed_s_ago": 600}, True, True),
        ({"filed_s_ago": 601}, False, False),
        ({"read_at": 59}, True, True),
        ({"read_at": 59.5}, False, False),
        ({"soc": 62.0}, True, False),
        ({"soc": 62.5}, True, True),
        ({"soc_end": None}, True, True),
        ({"unknown record": True}, True, False),
        ({"no history": True}, True, False),
        ({"store fails": True}, True, False),
    ],
)
def test_a_charge_level_sent_late_raises_the_record(h, change, stays, amended):
    session, charge = _open(h)
    session.builder = None
    record = _filed(h, soc_end=change.get("soc_end", 62.0))
    history, healthy = h.coordinator.history, []
    if "unknown record" not in change:
        history.add_session(record)
    charge.tracking.last_soc_percent = change.get("soc", 63.0)
    charge.tracking.last_update = h.at(change.get("read_at", 58))
    filed_at = h.clock.now - timedelta(seconds=change.get("filed_s_ago", 5))
    session.finished = None if "nothing finished" in change else (record.id, h.at(59), filed_at)
    if "no tracker" in change:
        charge.tracking = None
    if "new charge" in change:
        session.builder = sessions.SessionBuilder(h.vin, h.at(59), soc_start=62.0)
    if "no history" in change:
        h.coordinator.history = None
    h.coordinator._log_battery_health = healthy.append
    add = history.add_session
    if "store fails" in change:
        history.add_session = lambda session: 1 / 0
    h.hass.signals.clear()
    _engine(h).note_finished_soc(h.vin)
    history.add_session, h.coordinator.history = add, history
    assert (session.finished is not None) is stays
    assert healthy == ([h.vin] if amended else [])
    assert _signals(h) == ([("history", h.vin)] if amended else [])
    if amended:
        assert history.find_session(h.vin, record.id).soc_end == change.get("soc", 63.0)
    session.builder = None


@pytest.mark.parametrize(
    ("record", "raw", "before", "soc", "energy", "floored"),
    [
        ({}, 20000.0, 17000.0, 63.0, 20.0, False),
        ({}, 20000.4567, 17000.0, 63.0, 20.0, False),
        ({}, 5000.0, 17000.0, 63.0, 17.6, True),  # 63 - 40 - 1 percent of 80 kWh
        ({"energy_floored": True}, 20000.0, 17000.0, 63.0, 20.0, True),
        ({}, 5000.0, 18000.0, 63.0, None, False),
        ({"grid_kwh": 18.0}, 20000.0, 17000.0, 63.0, None, False),
        ({}, None, 17000.0, 63.0, None, False),
        ({}, 20000.0, 17000.0, None, None, False),
        ({"soc_start": None}, 20000.0, 17000.0, 63.0, 19.2, False),
        ({"preconditioning_only": True}, 20000.0, 17000.0, 63.0, 20.0, False),
    ],
)
def test_the_energy_a_late_end_makes_room_for(h, record, raw, before, soc, energy, floored):
    session, charge = _open(h, soc=41.0 if "soc_start" in record else 40.0)
    session.builder = None
    charge.energy_session_raw_wh, charge.energy_session_wh = raw, before
    charge.tracking.last_soc_percent, charge.tracking.last_update = soc, h.at(59)
    old = _filed(h, **record)
    amended = _engine(h)._resettled_record(h.vin, old, 63.0)
    assert (amended.id, amended.soc_end) == (old.id, 63.0)
    assert amended.soc_start == (41.0 if "soc_start" in record else 40.0)
    assert amended.energy_kwh == pytest.approx(
        energy or 17.0, abs=1e-9 if raw != 20000.4567 else 0.0006
    )
    assert amended.energy_kwh == round(amended.energy_kwh, 3)
    assert amended.energy_floored is floored
    assert amended.preconditioning_only is False
    gained = 0.0 if energy is None else charge.energy_session_wh - before
    assert (gained > 0) is (energy is not None)
    assert charge.energy_lifetime_wh == (pytest.approx(gained) if energy else None)
    assert _signals(h) == ([("energy", h.vin)] if energy else [])


@pytest.mark.parametrize(("soc", "only"), [(39.0, True), (40.0, True), (40.5, False)])
def test_a_run_that_only_heated_the_car_stays_one(h, soc, only):
    _open(h)
    record = _filed(h, preconditioning_only=True, soc_end=39.0)
    assert _engine(h)._resettled_record(h.vin, record, soc).preconditioning_only is only
    _charge(h).energy_session_soc = record.soc_start = None
    assert _engine(h)._resettled_record(h.vin, record, soc).preconditioning_only is False


# --- the record ---------------------------------------------------------------


def _logged(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("[charge]")]


@pytest.fixture
def debug_log(monkeypatch, caplog):
    monkeypatch.setattr(load_module("vehicle_charging"), "debug_enabled", lambda: True)
    monkeypatch.setattr(load_module("charging_restart"), "debug_enabled", lambda: False)
    caplog.set_level(logging.DEBUG, logger="custom_components.bavariandata")
    return caplog


def test_a_record_that_opens(h, debug_log):
    _set_meter(h, 100.0)
    h.coordinator.pricing = pricing.PricingConfig(
        mode="fixed", fixed_price=0.3, currency="SEK", grid_energy_entity=METER
    )
    tracking = SocTracking(last_soc_percent=40.0, target_soc_percent=80.0, charging_active=True)
    tracking.soc_before_charge = 20.0
    session = _session(h)
    session.grid_meter_dip = 1.0
    session.saved_at = h.clock.now  # a moment ago, for the charge before
    _engine(h)._open_session_record(h.vin, tracking, h.at(59))
    builder = session.builder
    assert (builder.start, builder.soc_start, builder.target_soc, builder.late_start) == (
        h.at(59), 40.0, 80.0, True,
    )  # fmt: skip
    assert (builder.location, builder.location_assumed) == (None, True)
    assert (session.cost.currency, session.held.currency) == ("SEK", "SEK")
    assert session.mix.totals == energy_mix.MixAccumulator().totals
    assert (session.grid_meter_billed, builder.grid_meter_last) == (100.0, 100.0)
    assert session.grid_meter_dip is None
    assert h.coordinator.history.open_sessions()[h.vin]["start"] == h.at(59).isoformat()
    assert _logged(debug_log) == [
        f"[charge] {h.vin} OPEN at {h.at(59).isoformat()} zone=None soc=40.0 target=80.0 "
        "pricing=fixed price_now=0.3"
    ]


@pytest.mark.parametrize(
    ("soc", "floor", "end"), [(62.0, None, 62.0), (62.0, 63.0, 63.0), (62.0, 61.0, 62.0),
                              (None, 63.0, 63.0), (None, None, None)]
)  # fmt: skip
def test_the_record_a_charge_files(h, debug_log, soc, floor, end):
    session, charge = _stopping(h, soc)
    charge.tracking.target_soc_percent = 70.0
    charge.energy_session_wh = charge.energy_session_raw_wh = 17000.0
    session.cost.add(17.0, 0.3)
    session.mix.add(17.0, {"grid": 1.0})
    session.held.battery_kwh = 3.0
    _hold(h, odometer=1234.0)
    healthy = []
    h.coordinator._log_battery_health = healthy.append
    record = _engine(h)._close_session_record(h.vin, "NOCHARGING", at=h.at(55), soc_floor=floor)
    assert h.sessions() == [record]
    assert (record.start, record.end, record.end_reason) == (h.at(10), h.at(55), "NOCHARGING")
    start = None if end is None else 40.0
    assert (record.soc_start, record.soc_end, record.target_soc) == (start, end, 70.0)
    assert (record.energy_kwh, record.mileage_km) == (
        17.0, 1234.0,
    )  # fmt: skip
    assert record.cost["amount"] == pytest.approx(5.1)
    assert record.energy_mix is not None
    assert {(name, vin) for name, vin in _signals(h)} == {("energy", h.vin), ("history", h.vin)}
    assert healthy == [h.vin]
    assert (session.builder, session.cost, session.mix, session.held) == (None, None, None, None)
    [line] = [line for line in _logged(debug_log) if "CLOSE" in line]
    unpriced = record.cost.get("unpriced_kwh") or 0.0
    assert line.startswith(
        f"[charge] {h.vin} CLOSE(NOCHARGING) energy={record.energy_kwh} kWh soc={start}->{end} "
        f"zone=Home assumed=False odo=1234.0 cost={record.cost} priced/unpriced=17.0/"
    )
    assert float(line.rsplit("/", 1)[1]) == pytest.approx(unpriced, abs=0.01)


def test_a_record_without_its_figures(h):
    session, _ = _stopping(h)
    session.cost = session.mix = None
    record = _engine(h)._close_session_record(h.vin, "NOCHARGING")
    assert record.end == h.clock.now
    assert (record.cost, record.energy_mix) == (None, None)


def test_a_close_without_a_history_still_forgets_the_charge(h):
    session, _ = _stopping(h)
    h.coordinator.history, history = None, h.coordinator.history
    assert _engine(h)._close_session_record(h.vin, "NOCHARGING") is None
    assert (session.builder, session.held) == (None, None)
    h.coordinator.history = history
    assert _engine(h)._close_session_record(h.vin, "NOCHARGING") is None
    assert h.sessions() == []


@pytest.mark.parametrize("ends", [True, False])
@pytest.mark.parametrize("plugged", [True, False])
@pytest.mark.parametrize("unplugged_at", [50, 57])
def test_the_last_run_of_a_plug_in_folds_it(h, ends, plugged, unplugged_at):
    session, _ = _stopping(h)
    history = h.coordinator.history
    history.async_set_plugged_at(h.vin, h.at(5))
    session.fold_after, session.fold_ends_plug_in = (h.at(5), h.at(unplugged_at)), ends
    if plugged:
        _hold(h, plug="CONNECTED")
    folded, engine = [], _engine(h)
    engine._fold_plug_in = lambda *args: folded.append(args)
    engine._close_session_record(h.vin, "NOCHARGING", at=h.at(55))
    end = h.at(max(55, unplugged_at))
    assert folded == [(h.vin, h.at(5), end)]
    assert (session.fold_after, session.fold_ends_plug_in) == (None, False)
    assert history.plugged_at(h.vin) == ((end if plugged else None) if ends else h.at(5))


def test_the_progress_figures_of_a_charge_that_is_over(h):
    paths = load_module("vehicle_charging").CHARGE_PROGRESS_DESCRIPTORS
    assert POWER in paths
    engine = _engine(h)
    engine._clear_charge_progress(h.vin)  # a car that never sent any
    assert _signals(h) == []
    others = [path for path in paths if path != POWER]
    _hold_path(h, others[0], 0, "min", at=h.at(1))
    _hold_path(h, others[-1], 1, "min", at=h.at(1))
    _hold_path(h, POWER, 1.0, "W", at=h.at(1))
    engine._clear_charge_progress(h.vin)
    data = h.coordinator.data[h.vin]
    now = h.clock.now.isoformat()
    assert (data[POWER].value, data[POWER].unit, data[POWER].timestamp) == (0, "W", now)
    assert (data[others[-1]].value, data[others[-1]].unit) == (0, "min")
    assert data[others[0]].timestamp == h.at(1).isoformat()
    sent = [signal for signal in _signals(h) if signal[0] == "update"]
    assert sorted(sent) == sorted(("update", h.vin, path) for path in (POWER, others[-1]))
    assert _charge(h).direct_power_w == 0.0
    assert _charge(h).tracking.last_power_time == h.clock.now
    _hold_path(h, POWER, 0.0, "W", at=h.at(1))
    engine._clear_charge_progress(h.vin)
    assert _signals(h) == []


# --- leaving ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("paused", "waiting", "finishing", "asked"),
    [
        (False, False, False, "unload"),
        (False, True, False, "unload"),
        (True, False, False, "unload"),
        (True, True, False, "kept"),
        (False, False, True, None),
    ],
)
def test_a_stopped_charge_on_the_way_out(h, paused, waiting, finishing, asked):
    session, _ = _stopping(h)
    session.close_timer = lambda: None
    session.paused, session.finishing = paused, finishing
    calls, engine = [], _engine(h)
    engine._waiting_on_the_car = lambda vin: waiting
    engine._finalize_charge_close = lambda *args: calls.append(args)
    engine.async_flush_charging()
    assert calls == ([] if asked == "kept" else [(h.vin, asked)])
    assert session.close_timer is None
    assert h.vin in h.coordinator.history.open_sessions()


def test_a_close_that_fails_on_the_way_out_does_not_stop_the_rest(h):
    session, _ = _stopping(h)
    cancelled = []
    session.close_timer = lambda: None
    session.restored_timer = lambda: cancelled.append(True)
    _engine(h)._finalize_charge_close = lambda *args: 1 / 0
    _engine(h).async_flush_charging()
    assert cancelled == [True]
    assert h.vin in h.coordinator.history.open_sessions()


# --- the estimate -------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "minutes_ago", "warming"),
    [("HEATING", 45, True), ("HEATING", 45.1, False), ("HEATING", 0, True), (None, 0, False)],
)
def test_how_long_the_cars_word_on_heating_holds(h, value, minutes_ago, warming):
    if value:
        _hold_path(h, PRECONDITIONING, value, at=h.at(60 - minutes_ago))
    assert _engine(h)._conditioning(h.vin, h.clock.now) is warming


class _Tracker:
    """A tracker that answers what the test says."""

    charging_active = restored_charging = False

    def __init__(self, percent=None, rate=None, model=None, minutes=None):
        self.percent, self.rate, self.meter_model, self.minutes = percent, rate, model, minutes
        self.asked = []

    def follow_meter(self, *args):
        self.asked.append(args)

    def estimate(self, now):
        return self.percent

    def current_rate_per_hour(self):
        return self.rate

    def minutes_to_target(self):
        return self.minutes


@pytest.mark.parametrize(
    ("before", "tracker", "after", "news"),
    [
        ((None, None, "stream", 0), {}, (None, None, "stream", 0), False),
        ((None, None, None, 0), {}, (None, None, "stream", 0), True),
        ((None, None, "stream", 0), {"model": 1}, (None, None, "meter", 0), True),
        ((None, None, "stream", 5), {}, (None, None, "stream", 0), True),
        ((None, None, "stream", 0), {"rate": 1.23456}, (1.235, None, "stream", 0), True),
        ((1.235, None, "stream", 0), {"rate": 1.23456}, (1.235, None, "stream", 0), False),
        ((1.0, None, "stream", 0), {"rate": 0}, (None, None, "stream", 0), True),
        ((None, 50.0, "stream", 0), {}, (None, None, "stream", 0), True),
        ((None, None, "stream", 0), {"percent": 50.126}, (None, 50.13, "stream", 0), True),
        ((None, 50.13, "stream", 0), {"percent": 50.126}, (None, 50.13, "stream", 0), False),
    ],
)
def test_the_estimate_tells_the_entities_only_what_changed(h, before, tracker, after, news):
    charge = _charge(h)
    fields = ("soc_rate", "soc_estimate", "soc_source", "charge_eta")
    for name, value in zip(fields, before, strict=True):
        setattr(charge, name, value)
    engine = _engine(h)
    fake = _Tracker(**tracker)
    assert engine.apply_soc_estimate(h.vin, fake, h.clock.now) is news
    assert tuple(getattr(charge, name) for name in fields) == after
    assert _signals(h) == ([("soc_estimate", h.vin)] if news else [])
    assert fake.asked == [(None, None, h.clock.now)]
    for name, value in zip(fields, before, strict=True):
        setattr(charge, name, value)
    assert engine.apply_soc_estimate(h.vin, fake, h.clock.now, notify=False) is news
    assert _signals(h) == []


def test_the_estimate_follows_the_meter_of_its_own_charge(h):
    session, _ = _open(h)
    _set_meter(h, 100.0)
    asked, learned = [], object()
    h.coordinator.learned_meter_rate = lambda vin: asked.append(vin) or learned
    fake = _Tracker()
    _engine(h).apply_soc_estimate(h.vin, fake, h.clock.now)
    assert fake.asked == [(100.0, learned, h.clock.now)]
    assert asked == [h.vin]
    # the charge began away from home: the house's meter is not this car's,
    # wherever the car seems to be now
    _hold(h, lat=48.1, lon=11.5)
    session.builder.location = AWAY
    assert _engine(h)._meter_rate_if_driving(h.vin) is None
    session.builder = None
    assert _engine(h)._meter_rate_if_driving(h.vin) is learned
    _hold(h, lat=48.5)
    assert _engine(h)._meter_rate_if_driving(h.vin) is None


@pytest.mark.parametrize(
    ("meter", "charging", "minutes", "eta"),
    [(None, True, 20.0, None), (METER, False, 20.0, 0), (METER, True, 20.6, 21),
     (METER, True, None, None)],
)  # fmt: skip
def test_the_minutes_to_the_target(h, meter, charging, minutes, eta):
    h.coordinator.pricing = pricing.PricingConfig()
    h.coordinator.vehicle_pricing[h.vin] = pricing.PricingConfig(grid_energy_entity=meter)
    fake = _Tracker(minutes=minutes)
    fake.charging_active = charging
    assert _engine(h)._charge_eta_minutes(h.vin, fake) == eta
