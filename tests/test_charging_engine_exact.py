"""The charging engine's helpers, each asked directly with every limit tried.

House readings, the plug-in and the restart. The scenarios drive whole charges
through them; a limit off by one or a field left standing stayed unseen there,
as mutation testing showed.
"""

from __future__ import annotations

from datetime import timedelta
import types

import pytest

from .conftest import load_module
from .harness import DESCRIPTORS, CoordinatorHarness

SocTracking = load_module("soc_tracking").SocTracking
car_state = load_module("car_state")
energy_mix = load_module("history.energy_mix")
held_energy = load_module("history.held_energy")
pricing = load_module("history.pricing")
sessions = load_module("history.sessions")
silent_draw = load_module("history.silent_draw")

METER = "sensor.wallbox_energy"
OTHER = "WBATEST0000000002"
HOME = {"zone": "Home"}
AWAY = {"zone": None, "address": "A 1"}


@pytest.fixture
def h():
    with CoordinatorHarness(wallbox_meter=METER) as harness:
        harness.hass.add_zone("Home", 48.1, 11.5, radius_m=150)
        harness.advance_to(60)
        yield harness


def _engine(h):
    return h.coordinator.charging


def _session(h, vin=None):
    return h.coordinator._car(vin or h.vin).session


def _charge(h, vin=None):
    return h.coordinator._car(vin or h.vin).charge


def _hold(h, vin=None, **values):
    """Values as the car sent them since startup, without a step."""
    for short, value in values.items():
        path, unit = DESCRIPTORS[short]
        h.coordinator._car(vin or h.vin).live_descriptors.add(path)
        h.coordinator.data.setdefault(vin or h.vin, {})[path] = car_state.DescriptorState(
            value, unit, h.clock.now.isoformat()
        )


def _builder(h, *, start=0.0, vin=None, **fields):
    builder = sessions.SessionBuilder(vin or h.vin, h.at(start), soc_start=40.0)
    for name, value in fields.items():
        setattr(builder, name, value)
    _session(h, vin).builder = builder
    return builder


def _set_meter(h, kwh):
    h.hass.entity_states[METER] = types.SimpleNamespace(
        state=str(kwh), attributes={"unit_of_measurement": "kWh"}
    )


def _state(h, entity, value):
    h.hass.entity_states[entity] = types.SimpleNamespace(state=str(value), attributes={})


def _price(h, **config):
    h.coordinator.pricing = pricing.PricingConfig(**config)


def _signals(h, monkeypatch, module):
    """What the engine told the entities: (signal, car)."""
    sent = []
    monkeypatch.setattr(
        module, "async_dispatcher_send", lambda hass, signal, vin: sent.append((signal, vin))
    )
    return sent


# --- the house ----------------------------------------------------------------

MIX = {"grid_power_entity": "sensor.grid", "pv_power_entity": "sensor.pv"}


@pytest.mark.parametrize(
    ("battery", "config", "shares"),
    [
        (500, {"battery_power_entity": "sensor.bat"}, (0.5, 0.25, 0.25)),
        (-500, {"battery_power_entity": "sensor.bat", "battery_power_invert": True},
         (0.5, 0.25, 0.25)),
        (500, {"battery_power_entity": "sensor.bat", "battery_power_invert": True},
         (0.5, 0.0, 0.5)),
        (500, {"battery_power_invert": True}, (2 / 3, 0.0, 1 / 3)),
    ],
)  # fmt: skip
def test_which_way_the_house_battery_flows(h, battery, config, shares):
    _price(h, **MIX, **config)
    _state(h, "sensor.grid", 500)
    _state(h, "sensor.pv", 1000)
    _state(h, "sensor.bat", battery)
    assert tuple(_engine(h)._supply_shares().values()) == pytest.approx(shares)


@pytest.mark.parametrize(
    ("solar", "split", "bill"),
    [
        ({}, {}, (3.0, 10.0, 0.0)),
        ({}, {"pv": 4.0, "grid": 6.0}, (3.0, 10.0, 0.0)),
        ({"solar_mode": "fixed", "solar_price": 0.1}, {"pv": 4.0, "grid": 6.0}, (2.2, 10.0, 0.0)),
        ({"solar_mode": "entity", "solar_price_entity": "sensor.sun"}, {"pv": 4.0, "grid": 6.0},
         (2.6, 10.0, 0.0)),
        ({"solar_mode": "entity", "solar_price": 0.1}, {"pv": 4.0, "grid": 6.0}, (1.8, 6.0, 4.0)),
    ],
)  # fmt: skip
def test_what_each_source_costs(h, solar, split, bill):
    _price(h, mode="fixed", fixed_price=0.3, **solar)
    _state(h, "sensor.sun", 0.2)
    cost = pricing.CostAccumulator("EUR")
    _engine(h)._bill_split(cost, 10.0, split)
    assert (cost.amount, cost.priced_kwh, cost.unpriced_kwh) == pytest.approx(bill)


def test_the_other_accounts_in_this_home(h):
    other = object()
    entries = [
        types.SimpleNamespace(),
        types.SimpleNamespace(runtime_data=None),
        types.SimpleNamespace(runtime_data=types.SimpleNamespace()),
        types.SimpleNamespace(runtime_data=types.SimpleNamespace(coordinator=h.coordinator)),
        types.SimpleNamespace(runtime_data=types.SimpleNamespace(coordinator=other)),
    ]
    asked = []
    h.hass.config_entries = types.SimpleNamespace(
        async_entries=lambda domain: asked.append(domain) or entries
    )
    assert _engine(h)._other_coordinators() == [other]
    assert asked == ["bavariandata"]


@pytest.mark.parametrize(
    ("car", "counted"),
    [
        ({}, True),
        ({"charging": False}, False),
        ({"charging": False, "restored": True}, True),
        ({"charging": False, "restored_charging": True}, False),  # not waiting any more
        ({"plug": "DISCONNECTED"}, False),
        ({"plug": "CONNECTED"}, True),
        ({"meter": "sensor.other"}, False),
        ({"location": AWAY}, False),
        ({"location": HOME}, True),
        ({"position": (48.1, 11.5)}, True),
        ({"position": (48.5, 11.5)}, False),
        # the place the charge began at counts, not where the car seems to be now
        ({"location": HOME, "position": (48.5, 11.5)}, True),
    ],
)
def test_which_cars_charge_on_a_meter(h, car, counted):
    tracking = SocTracking(charging_active=car.get("charging", True))
    restored = car.get("restored", False)
    tracking.restored_charging = restored or car.get("restored_charging", False)
    _charge(h, OTHER).tracking = tracking
    _session(h, OTHER).restored_at = h.at(50) if restored else None
    h.coordinator.vehicle_pricing[OTHER] = pricing.PricingConfig(
        grid_energy_entity=car.get("meter", METER)
    )
    if "plug" in car:
        _hold(h, OTHER, plug=car["plug"])
    if "location" in car:
        _builder(h, vin=OTHER, location=car["location"])
    if "position" in car:
        _hold(h, OTHER, lat=car["position"][0], lon=car["position"][1])
    assert _engine(h).cars_charging_on(METER) == ([OTHER] if counted else [])
    assert _engine(h).cars_charging_on(METER, exclude=OTHER) == []


def test_a_car_on_another_meter_does_not_end_the_search(h):
    third = "WBATEST0000000003"
    for vin, meter in ((OTHER, "sensor.other"), (third, METER)):
        _charge(h, vin).tracking = SocTracking(charging_active=True)
        h.coordinator.vehicle_pricing[vin] = pricing.PricingConfig(grid_energy_entity=meter)
    assert _engine(h).cars_charging_on(METER) == [third]


def test_a_meter_two_cars_share_is_nobodys(h):
    _set_meter(h, 105.0)
    builder = _builder(h, grid_meter_start=100.0, location=HOME)
    session = _session(h)
    session.grid_meter_billed = session.grid_meter_dip = 1.0
    assert _engine(h)._session_grid_meter_kwh(h.vin, builder) == 105.0
    assert (session.grid_meter_billed, builder.meter_shared) == (1.0, False)
    _charge(h, OTHER).tracking = SocTracking(charging_active=True)
    assert _engine(h)._session_grid_meter_kwh(h.vin, builder) is None
    assert (session.grid_meter_billed, session.grid_meter_dip) == (None, None)
    assert builder.meter_shared is True
    assert _engine(h)._session_grid_meter_kwh(h.vin, None) is None

    builder.location = AWAY
    h.coordinator._car(OTHER).charge.tracking.charging_active = False
    assert _engine(h)._session_grid_meter_kwh(h.vin, builder) is None


def test_without_a_meter_nothing_is_shared(h):
    _price(h)
    _charge(h, OTHER).tracking = SocTracking(charging_active=True)
    assert _engine(h)._meter_shared(h.vin) is False


# --- the plug-in --------------------------------------------------------------


@pytest.mark.parametrize(("began", "since"), [(None, 60), (40, 40), (70, 60)])
def test_a_plug_in_begins_with_the_charge_already_running(h, began, since):
    if began is not None:
        _builder(h, start=began)
    _hold(h, plug="CONNECTED")
    _engine(h).note_plug(h.vin)
    history = h.coordinator.history
    assert history.plugged_at(h.vin) == h.at(since)
    history.async_set_plugged_at(h.vin, h.at(5))
    _engine(h).note_plug(h.vin)
    assert history.plugged_at(h.vin) == h.at(5)
    _session(h).builder = None
    _hold(h, plug="DISCONNECTED")
    _engine(h).note_plug(h.vin)
    assert history.plugged_at(h.vin) is None


@pytest.mark.parametrize(
    ("plug", "stays"), [("CONNECTED", True), ("DISCONNECTED", False), (None, False)]
)
def test_a_drive_ends_the_plug_in_unless_the_cable_is_in(h, plug, stays):
    h.coordinator.history.async_set_plugged_at(h.vin, h.at(5))
    if plug:
        _hold(h, plug=plug)
    _engine(h).drive_started(h.vin, h.at(55))
    assert (h.coordinator.history.plugged_at(h.vin) is not None) is stays


@pytest.mark.parametrize("keep_open", [True, False])
@pytest.mark.parametrize("busy", ["builder", "close_timer", None])
def test_a_plug_in_that_ends_during_a_charge_waits_for_it(h, busy, keep_open):
    h.coordinator.history.async_set_plugged_at(h.vin, h.at(5))
    folded = []
    _engine(h)._fold_plug_in = lambda *args: folded.append(args)
    session = _session(h)
    session.silent = silent_draw.SilentDraw()
    if busy == "builder":
        _builder(h)
    elif busy:
        session.close_timer = lambda: None
    _engine(h).end_plug_in(h.vin, h.at(55), keep_open=keep_open)
    assert session.silent is None
    if busy:
        assert (session.fold_after, session.fold_ends_plug_in) == (
            (h.at(5), h.at(55)),
            not keep_open,
        )
        assert folded == []
    else:
        assert folded == [(h.vin, h.at(5), h.at(55))]
    session.builder = session.close_timer = None


@pytest.mark.parametrize("kept", [True, False])
def test_the_entities_hear_of_a_fold(h, monkeypatch, kept):
    sent = _signals(h, monkeypatch, load_module("charging_plug_in"))
    healthy = []
    h.coordinator._log_battery_health = healthy.append
    whole = types.SimpleNamespace(runs=[], energy_kwh=1.0) if kept else None
    h.coordinator.history.async_fold_plug_in = lambda vin, **_more: whole
    _engine(h)._fold_plug_in(h.vin, h.at(5), h.at(55))
    assert sent == [(h.coordinator.signal_history, h.vin)]
    assert healthy == ([h.vin] if kept else [])


def _silent(h):
    """Everything a silent draw needs."""
    h.coordinator.history.async_set_plugged_at(h.vin, h.at(5))
    _hold(h, plug="CONNECTED")
    _set_meter(h, 100.0)


@pytest.mark.parametrize(
    ("change", "is_ours"),
    [
        ("nothing", True),
        ("no plug-in", False),
        ("a charge", False),
        ("a close pending", False),
        ("unplugged", False),
        ("no meter", False),
        ("away", False),
        ("another car, plugged in", False),
        ("another car, not plugged in", True),
        ("another car, unknown", True),
        ("another car on its own meter", True),
        ("another car charging", False),
    ],
)
def test_whose_a_silent_draw_is(h, change, is_ours):
    _silent(h)
    other = change.removeprefix("another car")
    if change == "no plug-in":
        h.coordinator.history.async_set_plugged_at(h.vin, None)
    elif change == "a charge":
        _builder(h)
    elif change == "a close pending":
        _session(h).close_timer = lambda: None
    elif change == "unplugged":
        _hold(h, plug="DISCONNECTED")
    elif change == "no meter":
        _price(h)
    elif change == "away":
        _hold(h, lat=48.5, lon=11.5)
    elif other != change:
        _charge(h, OTHER).tracking = SocTracking(charging_active=other == " charging")
        if other == ", plugged in":
            _hold(h, OTHER, plug="CONNECTED")
        elif other == ", not plugged in":
            _hold(h, OTHER, plug="DISCONNECTED")
        elif other == " on its own meter":
            _hold(h, OTHER, plug="CONNECTED")
            h.coordinator.vehicle_pricing[OTHER] = pricing.PricingConfig(
                grid_energy_entity="sensor.other"
            )
    assert _engine(h)._silent_draw_is_this_cars(h.vin) is is_ours
    _session(h).builder = _session(h).close_timer = None


@pytest.mark.parametrize("tracked", [True, False])
def test_a_silent_draw_becomes_a_charge_of_its_own(h, monkeypatch, tracked):
    sent = _signals(h, monkeypatch, load_module("charging_plug_in"))
    _silent(h)
    _price(h, mode="fixed", fixed_price=0.3, currency="SEK", grid_energy_entity=METER)
    _hold(h, odometer=1234.0)
    _charge(h).tracking = SocTracking(last_soc_percent=60.0) if tracked else None
    engine = _engine(h)
    for minute, kwh in ((60, 100.0), (65, 100.5), (70, 101.0), (130, 101.0)):
        _set_meter(h, kwh)
        engine.watch_silent_draw(h.vin, h.at(minute))
    [charge] = h.sessions()
    assert (charge.start, charge.end) == (h.at(60), h.at(70))
    assert (charge.energy_kwh, charge.grid_kwh, charge.grid_source) == (1.0, 1.0, "meter")
    assert (charge.soc_start, charge.soc_end) == ((60.0, 60.0) if tracked else (None, None))
    assert charge.preconditioning_only is tracked
    assert (charge.location, charge.location_assumed) == (None, True)
    assert (charge.mileage_km, charge.cost["currency"]) == (1234.0, "SEK")
    assert sent == [(h.coordinator.signal_history, h.vin)]

    _hold(h, plug="DISCONNECTED")
    engine.watch_silent_draw(h.vin, h.at(131))
    assert _session(h).silent is None


@pytest.mark.parametrize(
    ("stopped_s_ago", "plug", "closed"),
    [(120, "DISCONNECTED", True), (119, "DISCONNECTED", False), (120, "CONNECTED", False),
     (120, None, False)],
)  # fmt: skip
def test_an_unplug_closes_a_charge_that_had_stopped(h, stopped_s_ago, plug, closed):
    cancelled, finished = [], []
    session = _session(h)
    session.close_timer = lambda: cancelled.append(True)
    session.stopped = (h.clock.now - timedelta(seconds=stopped_s_ago), "CHARGINGENDED")
    _engine(h)._finalize_charge_close = finished.append
    if plug:
        _hold(h, plug=plug)
    _engine(h).close_held_charge_on_unplug(h.vin)
    assert (cancelled, finished) == (([True], [h.vin]) if closed else ([], []))
    session.close_timer = None


def test_an_unplug_without_a_pending_close_closes_nothing(h):
    finished = []
    _session(h).stopped = (h.at(1), "CHARGINGENDED")
    _engine(h)._finalize_charge_close = finished.append
    _hold(h, plug="DISCONNECTED")
    _engine(h).close_held_charge_on_unplug(h.vin)
    assert finished == []


# --- the open charge, kept for a restart --------------------------------------


def _saved(h):
    return h.coordinator.history.open_sessions().get(h.vin)


def test_the_snapshot_of_an_open_charge(h):
    builder = _builder(h)
    session, charge = _session(h), _charge(h)
    _engine(h)._snapshot_open_session(h.vin)
    assert _saved(h) == {
        **builder.to_dict(),
        "cost": None,
        "mix": None,
        "held": None,
        "energy_wh": 0.0,
        "energy_raw_wh": 0.0,
        "soc_baseline": None,
        "saved_at": h.clock.now.isoformat(),
    }
    assert session.saved_at == h.clock.now

    session.cost = pricing.CostAccumulator("EUR", 1.0, 2.0, 3.0)
    session.mix = energy_mix.MixAccumulator({"grid": 5.0})
    session.held = held_energy.HeldEnergy("EUR", battery_kwh=0.5)
    charge.energy_session_wh, charge.energy_session_raw_wh = 5000.0, 5100.0
    charge.energy_session_soc = 40.0
    _engine(h)._snapshot_open_session(h.vin)  # not yet: saved this minute
    assert _saved(h)["energy_wh"] == 0.0
    _engine(h)._snapshot_open_session(h.vin, force=True)
    saved = _saved(h)
    assert (saved["cost"], saved["mix"], saved["held"]) == (
        session.cost.to_dict(),
        session.mix.to_dict(),
        session.held.to_dict(),
    )
    assert (saved["energy_wh"], saved["energy_raw_wh"], saved["soc_baseline"]) == (
        5000.0,
        5100.0,
        40.0,
    )


@pytest.mark.parametrize(("saved_s_ago", "saves"), [(299, False), (300, True), (None, True)])
def test_a_snapshot_is_taken_every_five_minutes(h, saved_s_ago, saves):
    _builder(h)
    before = None if saved_s_ago is None else h.clock.now - timedelta(seconds=saved_s_ago)
    _session(h).saved_at = before
    _engine(h)._snapshot_open_session(h.vin)
    assert (_saved(h) is not None) is saves
    assert _session(h).saved_at == (h.clock.now if saves else before)


def test_nothing_open_nothing_saved(h):
    _engine(h)._snapshot_open_session(h.vin, force=True)
    assert _saved(h) is None
    _builder(h)
    _session(h).restored_at = h.at(50)  # not resumed yet: the old one stands
    _engine(h)._snapshot_open_session(h.vin, force=True)
    assert _saved(h) is None


def test_a_snapshot_without_a_history_is_none():
    with CoordinatorHarness(history=False) as h:
        _builder(h)
        _engine(h)._snapshot_open_session(h.vin, force=True)
        assert _session(h).saved_at is None


BOOKKEEPING = (
    "saved_at", "restored_at", "gap_credit_soc", "gap_raw_wh", "grid_meter_billed",
    "grid_meter_dip", "grid_meter_gap_from", "restored_timer", "restored_stop",
)  # fmt: skip


def test_a_closed_charge_leaves_no_bookkeeping(h):
    _builder(h)
    engine, session, cancelled = _engine(h), _session(h), []
    engine._snapshot_open_session(h.vin)
    session.saved_at = session.restored_at = h.at(1)
    session.gap_credit_soc = session.gap_raw_wh = 1.0
    session.grid_meter_billed = session.grid_meter_dip = session.grid_meter_gap_from = 1.0
    session.restored_timer, session.restored_stop = lambda: cancelled.append(True), "X"
    engine._clear_open_session(h.vin)
    assert {name: getattr(session, name) for name in BOOKKEEPING} == dict.fromkeys(BOOKKEEPING)
    assert (cancelled, _saved(h)) == ([True], None)

    h.coordinator.history.async_clear_open_session = lambda vin: 1 / 0
    engine._clear_open_session(h.vin)  # never breaks the stream


def _restore(h, snapshot):
    h.coordinator.history.async_set_open_session(h.vin, snapshot)
    _engine(h).async_restore_open_sessions()
    return _session(h), _charge(h)


def _stored(h, saved=55, **more):
    builder = sessions.SessionBuilder(h.vin, h.at(10), soc_start=40.0)
    builder.sample(h.at(50), 7.0)
    builder.note_grid_meter(104.0)
    return {**builder.to_dict(), "saved_at": None if saved is None else h.at(saved).isoformat(),
            **more}  # fmt: skip


@pytest.mark.parametrize(
    ("energy", "expected"),
    [
        ({"energy_wh": 5000, "energy_raw_wh": 5100}, (5000.0, 5100.0)),
        ({"energy_wh": 5000}, (5000.0, 5000.0)),
        ({}, (0.0, 0.0)),
        ({"energy_wh": "much"}, (0.0, 0.0)),
    ],
)
def test_a_charge_restored_in_full(h, energy, expected):
    session = _session(h)
    session.grid_meter_billed = session.grid_meter_dip = 1.0
    charge = _charge(h)
    charge.energy_session_soc_since = charge.energy_session_soc_at = h.at(1)
    cost = pricing.CostAccumulator("EUR", 1.0, 2.0, 3.0)
    mix = energy_mix.MixAccumulator({"grid": 5.0})
    held = held_energy.HeldEnergy("EUR", battery_kwh=0.5)
    _restore(h, _stored(h, cost=cost.to_dict(), mix=mix.to_dict(), held=held.to_dict(),
                        soc_baseline=40, **energy))  # fmt: skip
    assert session.builder.start == h.at(10)
    assert (session.cost, session.mix, session.held) == (cost, mix, held)
    assert (charge.energy_session_wh, charge.energy_session_raw_wh) == expected
    assert (charge.energy_session_start, charge.energy_session_soc) == (h.at(10), 40.0)
    assert (charge.energy_session_soc_since, charge.energy_session_soc_at) == (None, None)
    assert (session.grid_meter_billed, session.grid_meter_dip) == (None, None)
    assert session.grid_meter_gap_from == 104.0
    assert (session.saved_at, session.restored_at) == (h.at(55), h.at(55))
    assert session.restored_timer is not None


def test_a_charge_saved_without_a_time_counts_from_its_last_sample(h):
    session, _ = _restore(h, _stored(h, saved=None))
    assert (session.saved_at, session.restored_at) == (h.at(50), h.at(50))


def test_a_stored_charge_nobody_can_read_is_dropped_and_the_next_restored(h):
    history = h.coordinator.history
    history.async_set_open_session(OTHER, {"vin": None})
    session, _ = _restore(h, _stored(h))
    assert session.builder is not None
    assert OTHER not in history.open_sessions()


@pytest.mark.parametrize(("sampled", "end"), [(True, 50), (False, 10)])
def test_a_charge_too_old_to_go_on_ends_where_it_was_last_seen(h, sampled, end):
    h.advance_to(200)
    _set_meter(h, 150.0)  # what the meter counted since belongs to nobody
    stored = _stored(h, saved=100, energy_wh=5000)
    if not sampled:
        stored["last_sample_at"] = None
    session, _ = _restore(h, stored)
    assert session.builder is None
    closed = h.coordinator.history.sessions(h.vin)
    assert [charge.end for charge in closed] == [h.at(end)][: len(closed)]
    if sampled:
        assert len(closed) == 1 and closed[0].grid_kwh is None


# --- waiting for the car after a restart --------------------------------------


def _waiting(h):
    session, charge = _restore(h, _stored(h))
    charge.tracking = SocTracking(last_soc_percent=45.0)
    return session, charge


@pytest.mark.parametrize(
    ("power", "at", "meter", "running"),
    [
        (3500.0, 56, None, True),
        (3500.0, 55, None, False),  # known before the restart already
        (3500.0, None, None, False),
        (0.5, 56, None, True),
        (0.0, 56, None, False),
        (None, 56, None, False),
        (None, None, 104.125, True),
        (None, None, 104.0625, False),
    ],
)
def test_the_signs_of_a_charge_that_went_on(h, power, at, meter, running):
    _session_, charge = _waiting(h)
    charge.tracking.last_power_w = power
    charge.tracking.last_power_time = None if at is None else h.at(at)
    if meter is not None:
        _set_meter(h, meter)
    assert _engine(h)._charge_is_evidently_running(h.vin) is running


def test_a_tenth_of_a_kilowatt_hour_is_a_sign(h):
    _waiting(h)
    _session(h).builder.grid_meter_last = 0.0
    _set_meter(h, 0.1)
    assert _engine(h)._meter_counted_since_snapshot(h.vin) is True
    _session(h).builder.location = AWAY
    assert _engine(h)._meter_counted_since_snapshot(h.vin) is False
    _session(h).builder.grid_meter_last = None
    assert _engine(h)._meter_counted_since_snapshot(h.vin) is False
    _session(h).builder = None
    assert _engine(h)._meter_counted_since_snapshot(h.vin) is False


def test_no_sign_without_a_tracker_or_a_restored_charge(h):
    session, charge = _waiting(h)
    _set_meter(h, 110.0)
    charge.tracking = None
    assert _engine(h)._charge_is_evidently_running(h.vin) is False
    charge.tracking = SocTracking()
    session.restored_at = None
    assert _engine(h)._charge_is_evidently_running(h.vin) is False


def test_the_wait_for_a_restored_charge_is_called_off_once(h):
    session, _ = _waiting(h)
    assert _engine(h)._cancel_restored_open_timer(h.vin) is True
    assert session.restored_timer is None
    session.restored_stop = "CHARGINGENDED"
    assert _engine(h)._cancel_restored_open_timer(h.vin) is False
    assert session.restored_stop is None


def test_a_restored_wait_replaces_the_one_before(h):
    session, _ = _waiting(h)
    cancelled = []
    session.restored_timer = lambda: cancelled.append(True)
    _engine(h)._arm_restored_open_timer(h.vin)
    assert cancelled == [True]


@pytest.mark.parametrize(("sampled", "since"), [(True, 50), (False, 10)])
def test_a_restored_pause_is_held_open(h, sampled, since):
    session, _ = _waiting(h)
    if not sampled:
        session.builder.last_sample_at = None
    session.saved_at = h.clock.now
    asked = []
    _engine(h)._schedule_charge_close = lambda vin, delay: asked.append((vin, delay))
    _engine(h)._hold_restored_pause(h.vin)
    assert (session.restored_at, session.restored_timer) == (None, None)
    assert session.stopped == (h.at(since), "CHARGINGPAUSED")
    assert session.paused is True
    assert asked == [(h.vin, 300)]
    assert _saved(h)["saved_at"] == h.clock.now.isoformat()  # at once, not in five minutes

    session.builder = None
    _engine(h)._hold_restored_pause(h.vin)
    assert session.stopped == (h.clock.now, "CHARGINGPAUSED")


@pytest.mark.parametrize(
    ("raw", "gap_from", "soc_end", "expected"),
    [(5000.0, 104.0, 45.0, (5000.0, 45.0)), (None, 104.0, None, (0.0, None)),
     (5000.0, None, 45.0, (None, 45.0))],
)  # fmt: skip
def test_a_resumed_charge_owes_what_the_gap_brought(h, raw, gap_from, soc_end, expected):
    session, charge = _waiting(h)
    charge.energy_session_raw_wh = raw
    session.grid_meter_gap_from, session.builder.soc_end = gap_from, soc_end
    _engine(h)._resume_restored_session(h.vin)
    assert (session.gap_raw_wh, session.gap_credit_soc) == expected
    assert session.builder.resumed is True
    assert (session.restored_at, session.restored_timer) == (None, None)
    session.builder = None
    _engine(h)._resume_restored_session(h.vin)


@pytest.mark.parametrize(
    ("meter", "raw", "credited", "after"),
    [
        (106.5, 5100.0, True, 7500.0),
        (104.25, 5100.0, True, 5250.0),
        (104.0625, 5100.0, True, 5100.0),  # counted already
        (104.0, 5100.0, False, 5100.0),
        (103.0, 5100.0, False, 5100.0),
        (104.0001, None, True, 5000.1),
    ],
)
def test_the_wallbox_says_what_the_gap_brought(h, meter, raw, credited, after):
    session, charge = _waiting(h)
    session.gap_raw_wh, session.gap_credit_soc = 5000.0, 45.0
    charge.energy_session_raw_wh = raw
    _set_meter(h, meter)
    assert _engine(h)._credit_gap_from_meter(h.vin) is credited
    assert charge.energy_session_raw_wh == pytest.approx(after)
    assert session.gap_raw_wh is None
    assert session.gap_credit_soc == (None if credited else 45.0)


def test_no_gap_or_no_meter_no_credit(h):
    session, _ = _waiting(h)
    session.gap_raw_wh = 5000.0
    assert _engine(h)._credit_gap_from_meter(h.vin) is False  # the meter has no reading yet
    assert session.gap_raw_wh == 5000.0
    _set_meter(h, 110.0)
    session.builder.location = AWAY
    assert _engine(h)._credit_gap_from_meter(h.vin) is False
    session.builder.location, session.gap_raw_wh = None, None
    assert _engine(h)._credit_gap_from_meter(h.vin) is False


@pytest.mark.parametrize(
    ("soc", "capacity", "raw", "after"),
    [
        (47.0, 80.0, 1000.0, 2600.0),
        (45.5, 80.0, None, 400.0),
        (45.5, 1.0, 1000.0, 1005.0),
        (45.0, 80.0, 1000.0, None),
        (47.0, None, 1000.0, None),
        (47.0, 0.0, 1000.0, None),
    ],
)
def test_the_charge_level_says_what_the_gap_brought(h, soc, capacity, raw, after):
    session, charge = _waiting(h)
    h.coordinator.battery_capacity_kwh = lambda vin: capacity
    engine = _engine(h)
    engine._session_soc_percent = lambda vin: soc
    engine._bounded_session_wh = lambda vin, wh: wh + 0.5
    session.gap_credit_soc, session.gap_raw_wh = 45.0, 7.0
    charge.energy_session_raw_wh, charge.energy_session_wh = raw, 1.0
    engine._apply_gap_credit(h.vin)
    assert session.gap_credit_soc is None
    if after is None:
        assert (charge.energy_session_raw_wh, charge.energy_session_wh) == (raw, 1.0)
        assert session.gap_raw_wh == 7.0
    else:
        assert charge.energy_session_raw_wh == pytest.approx(after)
        assert charge.energy_session_wh == pytest.approx(after + 0.5)
        assert session.gap_raw_wh is None


def test_a_gap_waits_for_a_charge_level(h):
    session, _ = _waiting(h)
    session.gap_credit_soc = 45.0
    _engine(h)._session_soc_percent = lambda vin: None
    _engine(h)._apply_gap_credit(h.vin)
    assert session.gap_credit_soc == 45.0


@pytest.mark.parametrize(("sampled", "end"), [(True, 50), (False, 10)])
@pytest.mark.parametrize("complete", [True, False])
def test_the_events_of_a_charge_a_restart_ended(h, sampled, end, complete):
    session, _ = _waiting(h)
    builder = session.builder
    if not sampled:
        builder.last_sample_at = None
    asked, fired = [], []
    charge = sessions.SessionBuilder(h.vin, h.at(10), soc_start=40.0, target_soc=80).close(
        h.at(50), soc_end=80 if complete else 60, energy_kwh=5.0, cost={"amount": 1}
    )
    engine = _engine(h)
    engine._close_session_record = lambda vin, status, **more: (
        asked.append((vin, status, more)) or charge
    )
    h.coordinator._fire = lambda name, payload: fired.append((name, payload))
    engine._close_restored_session(h.vin, "restart")
    assert asked == [(h.vin, "restart", {"at": h.at(end), "final_meter_read": False})]
    payload = {
        "vin": h.vin,
        "entry_id": "entry",
        "status": "restart",
        "soc": 80 if complete else 60,
        "target_soc": 80,
        "energy_kwh": 5.0,
        "cost": {"amount": 1},
        "session_id": charge.id,
        "preconditioning_only": False,
        "complete": complete,
    }
    names = ["stopped", "complete"] if complete else ["stopped"]
    assert fired == [(f"bavariandata_charging_{name}", payload) for name in names]

    session.builder, charge = None, None
    asked.clear()
    engine._close_session_record = lambda vin, status, **more: asked.append(more)
    engine._close_restored_session(h.vin, "restart")
    assert asked == [{"at": None, "final_meter_read": False}]
