"""Spritmonitor against the coordinator's plug-ins: every charge once, and whole.

The push sends a record once the plug-in it belongs to is over and never sends
it again (``spritmonitor.due``). These replay the plug-in scenarios with a
Spritmonitor that looks after every step and every heartbeat -- the worst case
of the change signal and the hourly retry together -- and check that each
final record went out exactly once, with its final window and energy: never a
run alone that a later fold would have grown.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from .conftest import load_module
from .harness import START, CoordinatorHarness
from .test_scenarios_charging import (
    _kars_night,
    _start_charge,
    _unplug_while_the_top_up_closes,
)

spritmonitor = load_module("spritmonitor")
SINCE = START - timedelta(days=1)


def _watch(h: CoordinatorHarness) -> list:
    """Send what is due after every step and heartbeat; the records sent."""

    log = spritmonitor.SentLog()
    sent: list = []

    def look() -> None:
        history = h.coordinator.history
        plugged_at = history.plugged_at(h.vin)
        for record in sorted(history.sessions(h.vin), key=lambda record: record.start):
            reason = spritmonitor.not_due_reason(
                record, since=SINCE, plugged_at=plugged_at, sent=log
            )
            # The harness sends no odometer; that rule is not what's tested.
            if reason in (None, "no_odometer"):
                sent.append((record.start, record.end, record.energy_kwh))
                log.note(record, len(sent))

    observe, tick = h._observe, h.coordinator.watchdog_tick

    def observe_and_look(step: str) -> None:
        observe(step)
        look()

    def tick_and_look() -> None:
        tick()
        look()

    h._observe = observe_and_look
    h.coordinator.watchdog_tick = tick_and_look
    return sent


def _one_charge(h):
    h.send(0, plug="CONNECTED", step="plugged in")
    _start_charge(h, 1, soc=63)
    h.send(127, soc=85, status="CHARGINGENDED", power=0, step="done")
    h.send(137, plug="DISCONNECTED", status="NOCHARGING", step="unplugged")


def _two_runs(h):
    _kars_night(h)
    h.send(800, plug="DISCONNECTED", step="unplugged")


def _restart_on_the_cable(h):
    _kars_night(h)
    h.advance_to(760)
    h.restart()
    h.send(800, plug="DISCONNECTED", step="unplugged")


def _pauses(h):
    h.send(10, plug="CONNECTED", step="plugged in")
    _start_charge(h)
    h.send(154.2, status="NOCHARGING", power=0, step="pause")
    h.send(156.8, status="CHARGINGACTIVE", power=3480, step="resume")
    h.send(242.9, status="NOCHARGING", power=0, step="pause")
    h.send(244.9, status="CHARGINGACTIVE", power=3480, step="resume")
    h.send(246.5, status="NOCHARGING", power=0, step="stopped")
    h.send(320, plug="DISCONNECTED", step="unplugged")


def _replug_while_closing(h):
    _unplug_while_the_top_up_closes(h)
    h.send(311.5, plug="CONNECTED", step="plugged back in")
    h.send(340, target=100, soc=80, status="CHARGINGACTIVE", power=11000, step="charges")
    h.send(360, soc=84, status="CHARGINGENDED", power=0, step="done")
    h.send(400, plug="DISCONNECTED", step="unplugged")


@pytest.mark.parametrize(
    "plug_in",
    [
        _one_charge,
        _two_runs,
        _unplug_while_the_top_up_closes,
        _restart_on_the_cable,
        _pauses,
        _replug_while_closing,
    ],
)
def test_each_charge_goes_out_once_and_whole(plug_in):
    with CoordinatorHarness() as h:
        sent = _watch(h)
        plug_in(h)
        h.advance_to(h.minute + 120)

        final = sorted((s.start, s.end, s.energy_kwh) for s in h.sessions())
        assert sorted(sent) == final


def test_a_plug_in_closed_after_the_car_was_plugged_back_in_goes_out_then():
    """Plugged back in while the last run closed: the earlier plug-in is over.

    The new plug-in was put at the unplug, before the folded record's end (the
    run's close, a minute or two later), so the record counted as inside the
    open plug-in and waited for the next unplug, days later on a car left on
    the cable.
    """

    with CoordinatorHarness() as h:
        sent = _watch(h)
        h.send(10, plug="CONNECTED", step="plugged in")
        _start_charge(h, 11, soc=63)
        # The cable comes out before the car says the run stopped.
        h.send(200, plug="DISCONNECTED", step="unplugged")
        h.send(203, soc=80, status="NOCHARGING", power=0, step="stops")
        h.send(204, plug="CONNECTED", step="plugged back in")
        h.advance_to(260)
        (record,) = h.sessions()
        assert [(start, end) for start, end, _ in sent] == [(record.start, record.end)]
        assert h.coordinator.history.plugged_at(h.vin) == record.end, "a plug-in of its own"
