"""One day of a car, written down as Home Assistant and the debug log saw it.

The scenario snapshots pin a story (estimate, rate, sessions, event names); the
refactoring gate's trace (``trace.py``) pins everything, but only against another
version of the code. Between the two sat what mutation testing kept finding: an
event's field, a stored trip's reading, a timer's delay or a log line nobody
would have missed. A :class:`DayRecord` holds those for a handful of days, short
enough to be read in a diff:

* the integration's log, debug lines and trip-capture lines included. They are
  what a user's bug report is triaged from, so a wrong one costs a wrong answer;
* events with their data, repairs, and the signals entities redraw on;
* the armed timers, by the minute they are due;
* the getters whose answer changed, but for those that only echo what was sent;
* and, at the end, each stored charge and trip in full.

A step that changed nothing is left out.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import TYPE_CHECKING, Any

from .conftest import load_module
from .trace import PER_CAR, _read, canonical

if TYPE_CHECKING:
    from .harness import CoordinatorHarness

debug = load_module("debug")

# Echoes of what was sent, or of the finished records printed at the end.
_LEFT_OUT = frozenset(
    {
        "bridge_snapshot",
        "car_profiles",
        "current_soc",
        "data",
        "descriptor_counts",
        "descriptor_diagnostics",
        "device_metadata",
        "efficiency",
        "fuel_report",
        "gps_halves_pending",
        "has_open_trip",
        "history.last_report",
        "history.odometer_log",
        "history.sessions",
        "history.trips",
        "in_open_trip_vins",
        "last_message_by_vin",
        "last_vehicle_report",
        "mileage_report",
        "names",
        "odometer_km",
        "pricing_for",
        "seen_descriptors",
        "trip_settings_for",
    }
)
# Log lines that repeat the input, tick with the watchdog, or come from the
# harness's own reload of the history after every step.
_NOT_LOGGED = ("Stream heartbeat", "Processing message", "[trip.raw]", "[history] restored")
_ENTRY = "day-record"


class _Lines(logging.Handler):
    def __init__(self, sink: list[str]) -> None:
        super().__init__(level=logging.DEBUG)
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        if not record.msg.startswith(_NOT_LOGGED):
            self._sink.append(f"{record.levelname.lower()}: {record.getMessage()}")


class DayRecord:
    """Records a harness from here on; :meth:`text` is the day so far."""

    def __init__(self, h: CoordinatorHarness) -> None:
        self._h = h
        self._lines: list[str] = []
        self._log: list[str] = []
        self._before = h._tracer  # the refactoring gate's, when it is tracing
        self._events = len(h.hass.events)
        self._signals = len(h.hass.signals)
        self._issues = dict(h.hass.issues)
        self._timers = "[]"
        self._gets = self._read_all()
        self._handler = _Lines(self._log)
        self._logger = logging.getLogger("custom_components.bavariandata")
        self._logger.addHandler(self._handler)
        debug.set_debug_enabled(True, entry_id=_ENTRY)
        h._tracer = self

    def step(self, label: str) -> None:
        """What changed since the step before (called by the harness)."""

        h = self._h
        lines = [f"  {line}" for line in self._log]
        self._log.clear()
        for name, data in h.hass.events[self._events :]:
            lines.append(f"  event {name.removeprefix('bavariandata_')} {canonical(data)}")
        self._events = len(h.hass.events)
        prefix = f"bavariandata_{h.coordinator.entry_id}_"
        sent = Counter(
            f"{signal.removeprefix(prefix)}{canonical(args)}"
            for signal, args in h.hass.signals[self._signals :]
            if not signal.endswith(("_update", "_diagnostics"))  # one per message that came in
        )
        lines += [f"  signal {signal} x{count}" for signal, count in sorted(sent.items())]
        self._signals = len(h.hass.signals)
        issues = dict(h.hass.issues)
        lines += [f"  repair -{key}" for key in sorted(set(self._issues) - set(issues))]
        lines += [f"  repair +{key}" for key in sorted(set(issues) - set(self._issues))]
        self._issues = issues
        timers = canonical(
            sorted(
                round((t.due - h.start).total_seconds() / 60, 2)
                for t in h.hass.timers
                if not t.cancelled
            )
        )
        if timers != self._timers:
            lines.append(f"  timers due at {timers}")
            self._timers = timers
        # A wait only makes durations tick; what else it changed shows on the next step.
        if not label.startswith(("wait", "advance")):
            gets = self._read_all()
            lines += [f"  {name} = {gets[name]}" for name in gets if self._gets[name] != gets[name]]
            self._gets = gets
        if lines:
            self._lines += [f"[{h.minute:.2f}] {label}", *lines]
        if self._before is not None:
            self._before.step(label)

    def _read_all(self) -> dict[str, str]:
        h = self._h
        return {
            name: _read(lambda probe=probe: probe(h.coordinator, h.vin))
            for name, probe in PER_CAR.items()
            if name not in _LEFT_OUT
        }

    def close(self) -> None:
        """Stop recording (called by the harness when it closes)."""

        self._logger.removeHandler(self._handler)
        debug.forget_entry(_ENTRY)
        if self._before is not None:
            self._before.close()

    def text(self) -> str:
        """The day, then every record it left behind."""

        stored = [
            *(f"charge {_fields(s.to_dict())}" for s in self._h.sessions()),
            *(f"trip {_fields(t.to_dict())}" for t in self._h.trips()),
        ]
        whole = "\n".join([*self._lines, "== stored", *stored])
        return whole.replace(self._h.vin, "<vin>")


def _fields(record: dict[str, Any]) -> str:
    return "\n".join(["", *(f"    {key}: {canonical(value)}" for key, value in record.items())])
