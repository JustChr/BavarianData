"""A car that streams two charge targets: the real one and a repeating 100 (D#431).

harty911's iX3 G08 sends one field per MQTT message. The real target rides in
the full snapshot the car sends on events, beside the charging fields
(``stateOfCharge.displayed``, ``chargingPort.status``, ``chargingMode``); a
light snapshot every few minutes carries a 100 and none of them. What ties a
target to its snapshot is BMW's timestamp. These scenarios send each field as
its own batch, the way that car does.
"""

from __future__ import annotations

import pytest

from .harness import CoordinatorHarness

TARGET = "vehicle.powertrain.electric.battery.stateOfCharge.target"
DISPLAYED = "vehicle.powertrain.electric.battery.stateOfCharge.displayed"
PORT = "vehicle.body.chargingPort.status"
RANGE = "vehicle.drivetrain.lastRemainingRange"


@pytest.fixture
def h():
    harness = CoordinatorHarness()
    yield harness
    harness.close()


def _full(h: CoordinatorHarness, minute: float, target: float, *, marker_first: bool = True):
    """A full snapshot, one field per message; the target before or after its marker."""

    if marker_first:
        h.send(minute, extra={DISPLAYED: 73}, step=f"full {target}: displayed")
    h.send(minute, target=target, step=f"full {target}: target")
    h.send(minute, extra={PORT: "CONNECTED"}, step=f"full {target}: port")
    if not marker_first:
        h.send(minute, extra={DISPLAYED: 73}, step=f"full {target}: displayed")


def _light(h: CoordinatorHarness, minute: float, target: float = 100):
    """A light snapshot: the range and a target, no charging fields."""

    h.send(minute, extra={RANGE: 247}, step=f"light {target}: range")
    h.send(minute, target=target, step=f"light {target}: target")


def _shown(h: CoordinatorHarness) -> float | None:
    state = h.coordinator.data[h.vin].get(TARGET)
    return None if state is None else state.value


def _tracked(h: CoordinatorHarness) -> float | None:
    return h.coordinator._peek(h.vin).charge.tracking.target_soc_percent


def _learn(h: CoordinatorHarness) -> None:
    """Two cycles of full 80, light 100 twice: the car is learned as split."""

    _full(h, 10, 80)
    _light(h, 13)
    _light(h, 16)
    _full(h, 19, 80)
    _light(h, 22)
    _light(h, 25)
    _full(h, 28, 80)


def test_the_repeating_100_stops_once_the_car_is_learned(h):
    _learn(h)
    assert _shown(h) == 80

    _light(h, 31)
    _light(h, 34)

    assert _shown(h) == 80
    assert _tracked(h) == 80


def test_until_it_is_learned_every_target_shows_as_before(h):
    _full(h, 10, 80)
    _light(h, 13)

    assert _shown(h) == 100


def test_a_change_in_a_full_snapshot_still_comes_through(h):
    """D#431's capture: the target set to 85 arrived in a full snapshot."""

    _learn(h)
    _full(h, 31, 85, marker_first=False)
    assert _shown(h) == 85
    _light(h, 34)

    assert _shown(h) == 85
    assert _tracked(h) == 85


def test_a_full_target_before_its_marker_is_freed_by_it(h):
    _learn(h)
    h.send(31, target=85, step="full 85: target first")
    assert _shown(h) == 80

    h.send(31, extra={PORT: "CONNECTED"}, step="full 85: port")

    assert _shown(h) == 85


def test_a_real_change_in_a_light_message_never_teaches_the_split(h):
    """A car that sends a real change without the charging fields keeps every change."""

    _full(h, 10, 80)
    for minute in (13, 19, 25):
        _light(h, minute, 90)
        _full(h, minute + 3, 90)
        _light(h, minute + 4, 80)
        _full(h, minute + 5, 80)
    _light(h, 40, 70)

    assert _shown(h) == 70


def test_a_rest_answer_counts_as_full(h):
    _learn(h)
    h.send(31, rest=True, target=75, step="REST 75")
    _light(h, 34)

    assert _shown(h) == 75
