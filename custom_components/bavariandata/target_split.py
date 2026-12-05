"""Which charge-target readings to believe, on a car that streams two of them.

The iX3 G08 streams its charge target twice (D#431, #52): the real setting in
the full snapshot it sends on events (plug, charge start or stop, wake-up), and
a 100 in the light snapshot it repeats every few minutes, which carries no
other charging data. REST always has the real one. The car sends one field per
MQTT message, so a snapshot is never one batch: what ties the target to the
charging fields beside it is BMW's ``timestamp``, which every field of one
snapshot shares, in whatever order they arrive.

So a target is *full* when a charging marker (or a REST answer) carries its
timestamp, before or after it, and *light* otherwise. A car is learned as
split only once a light target that differed from the full one was later
contradicted by a full snapshot saying the old value again, twice. A real
change that arrives in a light message is followed by full snapshots that
agree with it, so it never teaches the split. Until a car is learned, every
target is taken as it comes, as before; after, its light targets are held
back, and one is taken after all if a marker with its timestamp follows it.

What is learned lasts until a restart. REST's answer counts as full, so the
bootstrap's fetch puts the real value back first.

No Home Assistant imports.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

TARGET = "vehicle.powertrain.electric.battery.stateOfCharge.target"

# Fields that only a full snapshot carries (D#431's capture: in every message
# with the real target and never in one with the 100). ``batteryManagement.
# header`` is not one: ten of the light messages carried it too.
MARKERS = frozenset(
    {
        "vehicle.powertrain.electric.battery.stateOfCharge.displayed",
        "vehicle.body.chargingPort.status",
        "vehicle.drivetrain.electricEngine.charging.chargingMode",
    }
)

# Contradictions before a car counts as split: one could be a real change made
# in a light message and undone in a full one.
CONTRADICTIONS = 2

# Snapshot timestamps remembered as full. A snapshot's fields arrive within a
# second, so a few are plenty.
_STAMPS = 8


@dataclass
class _Held:
    """A target not yet known to be full or light."""

    timestamp: str
    payload: dict[str, Any]
    # Applied already (the car was not split when it came), so promoting it
    # later only has to file it as full.
    applied: bool


@dataclass
class TargetSplit:
    """One car's charge-target readings, sorted into full and light."""

    split: bool = False
    contradictions: int = 0
    full_value: Any = None
    # A light value that differed from ``full_value``, waiting for a full one.
    suspect: Any = None
    held: _Held | None = None
    stamps: deque[str] = field(default_factory=lambda: deque(maxlen=_STAMPS))

    def take(self, payload: dict[str, Any], *, rest: bool) -> bool:
        """Whether this target reading should be applied now."""

        value = payload.get("value")
        timestamp = payload.get("timestamp")
        if value is None or not isinstance(timestamp, str):
            return True
        if rest or timestamp in self.stamps:
            self._close_held(timestamp)
            self._full(value)
            return True
        if self.held is not None and self.held.timestamp != timestamp:
            self._light(self.held.payload.get("value"))
        apply = not self.split
        self.held = _Held(timestamp, payload, applied=apply)
        return apply

    def marker(self, timestamp: Any) -> dict[str, Any] | None:
        """Note a full snapshot's timestamp; the target it frees, if one was held back."""

        if not isinstance(timestamp, str):
            return None
        if timestamp not in self.stamps:
            self.stamps.append(timestamp)
        held = self.held
        if held is None or held.timestamp != timestamp:
            return None
        self.held = None
        self._full(held.payload.get("value"))
        return None if held.applied else held.payload

    def _close_held(self, timestamp: str) -> None:
        if self.held is not None and self.held.timestamp != timestamp:
            self._light(self.held.payload.get("value"))
        self.held = None

    def _light(self, value: Any) -> None:
        if self.full_value is not None and value != self.full_value:
            self.suspect = value

    def _full(self, value: Any) -> None:
        if (
            self.suspect is not None
            and self.full_value is not None
            and value == self.full_value
            and value != self.suspect
        ):
            self.contradictions += 1
            if self.contradictions >= CONTRADICTIONS:
                self.split = True
        self.suspect = None
        self.full_value = value
