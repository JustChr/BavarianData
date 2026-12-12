"""The charging and trip engines' guarded paths: no history, a store that fails.

Each of these is a line that must never break the stream: an account with the
history switched off, or a store write that raises. The scenarios reach them
rarely; here they are called on the real engines of a harness coordinator. A
swallowed error is asserted and then cleared, so the harness's own check (it
fails on any logged error) stays meaningful for everything else.
"""

from __future__ import annotations

import pytest

from .conftest import load_module
from .harness import CoordinatorHarness

WALLBOX = "sensor.wallbox_energy"
pricing = load_module("history.pricing")
silent_draw = load_module("history.silent_draw")
energy_mix = load_module("history.energy_mix")
trips = load_module("history.trips")


def _swallowed(h: CoordinatorHarness, text: str) -> None:
    assert any(text in record.getMessage() for record in h.logged_errors), h.logged_errors
    h.logged_errors.clear()


def _raise(*_args, **_kwargs):
    raise OSError("disk full")


# -- charging ----------------------------------------------------------------------


def test_without_a_history_a_plug_in_keeps_nothing():
    with CoordinatorHarness(history=False) as h:
        charging = h.coordinator.charging
        now = h.clock.now
        charging.note_plug(h.vin)
        charging.end_plug_in(h.vin, now)
        charging._fold_plug_in(h.vin, now, now)
        charging._file_silent_run(h.vin, None)

        assert h.sessions() == []


def test_a_fold_the_store_refuses_is_logged_not_raised():
    with CoordinatorHarness() as h:
        h.coordinator.history.async_fold_plug_in = _raise
        h.coordinator.charging._fold_plug_in(h.vin, h.clock.now, h.clock.now)

        _swallowed(h, "Could not fold the charges of one plug-in")


def test_a_silent_run_the_store_refuses_is_logged_not_raised():
    with CoordinatorHarness() as h:
        h.coordinator.history.add_session = _raise
        run = silent_draw.SilentRun(
            start=h.clock.now,
            end=h.clock.now,
            kwh=1.0,
            cost=pricing.CostAccumulator(currency=None),
            mix=energy_mix.MixAccumulator(),
        )
        h.coordinator.charging._file_silent_run(h.vin, run)

        _swallowed(h, "Could not record a silent run")


def test_a_meter_another_account_shares_is_no_silent_run():
    with CoordinatorHarness(wallbox_meter=WALLBOX) as h:
        h.send(10, plug="CONNECTED", soc=60, step="plugged in")
        charging = h.coordinator.charging
        assert charging._silent_draw_is_this_cars(h.vin)

        charging._meter_shared = lambda vin: True
        assert not charging._silent_draw_is_this_cars(h.vin)


def test_an_unplug_with_no_stop_on_record_closes_nothing():
    with CoordinatorHarness() as h:
        h.send(10, plug="DISCONNECTED", step="unplugged")
        session = h.coordinator._car(h.vin).session
        session.close_timer = lambda: None
        session.stopped = None
        h.coordinator.charging.close_held_charge_on_unplug(h.vin)

        assert h.sessions() == []


# -- trips -------------------------------------------------------------------------


def _trip(h: CoordinatorHarness):
    return trips.Trip(
        vin=h.vin, start=h.clock.now, end=h.clock.now, distance_km=12.0, soc_start=60, soc_end=55
    )


def test_without_a_history_a_trip_is_not_stored():
    with CoordinatorHarness(history=False) as h:
        h.coordinator.trips.store_trip(
            h.vin, _trip(h), start_zone=None, left_fired=False, announce=True
        )

        assert h.trips() == []


@pytest.mark.parametrize(
    ("store", "message"),
    [("add_trip", "Could not record trip"), ("trips", "Could not read trip history")],
)
def test_a_trip_the_store_refuses_is_logged_not_raised(store, message):
    with CoordinatorHarness() as h:
        setattr(h.coordinator.history, store, _raise)
        h.coordinator.trips.store_trip(
            h.vin, _trip(h), start_zone=None, left_fired=False, announce=True
        )

        _swallowed(h, message)


def test_an_arrival_trigger_that_fails_is_logged_not_raised():
    with CoordinatorHarness() as h:
        h.coordinator._fire = _raise
        h.coordinator.trips.store_trip(
            h.vin, _trip(h), start_zone=None, left_fired=False, announce=True
        )

        _swallowed(h, "Arrival trigger failed")
        assert len(h.trips()) == 1


def test_a_late_reading_the_store_refuses_is_logged_not_raised():
    """The odometer's last kilometre after the close, and a store that fails then."""

    home = (48.1, 11.5)
    with CoordinatorHarness(home=home) as h:
        h.send(1, odometer=100, soc=70)
        h.fix(2, *home)
        h.send(3, door=False)
        here = home
        for i in range(1, 11):
            here = (home[0] + i * 0.009, home[1])
            h.send(3 + i, odometer=100 + i)
            h.fix(3 + i + 2 / 60, *here)
        h.send(14, door=True)
        h.fix(14.5, *here)  # standing: the trip closes here
        h.coordinator.history.add_trip = _raise
        h.send(15, odometer=111, soc=63)  # the final km, late
        h.logged_errors.clear()
        h.coordinator.trips.settle_late_reading(h.vin, moved=False)

        _swallowed(h, "Could not amend trip")
