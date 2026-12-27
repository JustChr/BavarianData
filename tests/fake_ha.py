"""Just enough of Home Assistant to run the real coordinator in a test.

Home Assistant cannot be imported on Windows at all (a bare ``import fcntl`` in
``homeassistant/runner.py``), so the coordinator -- the integration's central
state machine -- could never be executed by this suite. It only needs eight
names from Home Assistant, though, and each is small enough to stand in for
faithfully:

=====================================  =========================================
Home Assistant                          Stand-in
=====================================  =========================================
``core.HomeAssistant`` / ``callback``   a marker class / HA's ``_hass_callback`` mark
``helpers.dispatcher``                  records every signal on the ``FakeHass``
``helpers.event.async_call_later``      a timer on the virtual clock (``@callback`` only)
``helpers.event.async_track_state_...`` a listener ``FakeHass.set_state`` calls
``helpers.issue_registry``              records raised/cleared repair issues
``helpers.storage.Store``               an in-memory store on the ``FakeHass``
``util.dt``                             the few helpers the code calls
=====================================  =========================================

The stubs are installed only while the integration's modules are imported (the
same pattern as ``test_stream_reconnect.py``) and forward to whichever
``FakeHass`` a test created, so every test gets fresh state and nothing leaks
into the HA-free tests. Keep them this dumb: a stand-in that grows behaviour of
its own starts testing itself instead of the integration.
"""

from __future__ import annotations

import copy
import math
import os
import sys
import types
from dataclasses import dataclass, field
from datetime import datetime, timedelta, UTC
from typing import Any
from collections.abc import Callable

import pytest

from .conftest import load_module


class Clock:
    """The one clock every patched module reads."""

    def __init__(self, start: datetime) -> None:
        self.now = start

    def advance(self, seconds: float) -> None:
        self.now = self.now + timedelta(seconds=seconds)


def clocked_datetime(clock: Clock) -> type:
    """A ``datetime`` whose ``now()`` is the virtual clock, for module patching."""

    class _Clocked(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: D401 - mirrors datetime.now
            # Without a zone the real one answers a naive local time, which no
            # aware stamp can be compared with: a forgotten ``UTC`` must fail here.
            value = clock.now
            return value.replace(tzinfo=None) if tz is None else value.astimezone(tz)

        @classmethod
        def utcnow(cls):
            return clock.now.replace(tzinfo=None)

    return _Clocked


@dataclass
class _Timer:
    due: datetime
    callback: Callable[[datetime], Any]
    cancelled: bool = False


@dataclass
class FakeHass:
    """The slice of ``HomeAssistant`` the coordinator touches."""

    clock: Clock
    events: list[tuple[str, dict]] = field(default_factory=list)
    signals: list[tuple[str, tuple]] = field(default_factory=list)
    issues: dict[str, dict] = field(default_factory=dict)
    storage: dict[str, Any] = field(default_factory=dict)
    # Bumped on every store write, so a reader can tell "nothing was saved".
    storage_writes: int = 0
    timers: list[_Timer] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    # Zones for ``homeassistant.components.zone.async_active_zone``.
    zones: list[Any] = field(default_factory=list)
    tasks: list[Any] = field(default_factory=list)
    # Entity states a test sets (a wallbox meter): ``entity_id -> State``-alike.
    entity_states: dict[str, Any] = field(default_factory=dict)
    # ``async_track_state_change_event`` listeners: ``(entity_ids, action)``.
    state_listeners: list[tuple[frozenset, Callable[[Any], Any]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.bus = types.SimpleNamespace(async_fire=self._fire)
        # ``zone_at`` reads ``zones``; a zone's own state (where it is, by name)
        # is what ``async_all("zone")`` lists and ``get("zone.home")`` returns.
        self.states = types.SimpleNamespace(get=self._get_state, async_all=self._all_states)
        self.config = types.SimpleNamespace(latitude=None, longitude=None, config_dir=".")
        self.config.path = lambda *parts: os.path.join(self.config.config_dir, *parts)

    def _get_state(self, entity_id: str) -> Any:
        if entity_id in self.entity_states:
            return self.entity_states[entity_id]
        return next((st for st in self._all_states("zone") if st.entity_id == entity_id), None)

    def _all_states(self, domain: str | None = None) -> list[Any]:
        if domain != "zone":
            return []
        return [
            types.SimpleNamespace(
                entity_id=zone.entity_id,
                name=zone.name,
                state="0",
                attributes={
                    "latitude": zone.latitude,
                    "longitude": zone.longitude,
                    "radius": zone.radius,
                },
            )
            for zone in self.zones
        ]

    def _fire(self, event_type: str, data: dict | None = None, **_kw) -> None:
        self.events.append((event_type, dict(data or {})))

    def async_create_task(self, coro, *_a, **_kw):
        # Queued, and run by the harness right after whatever scheduled it --
        # what HA's event loop does on its next turn. Never dropped: work the
        # coordinator hands off must not silently vanish in a test.
        self.tasks.append(coro)

    async def async_add_executor_job(self, func: Callable[..., Any], *args: Any) -> Any:
        # Run in place: the harness has one thread, and file IO done "in the
        # executor" must still happen before the step is observed.
        return func(*args)

    def call_later(self, delay: float, callback: Callable[[datetime], Any]) -> Callable[[], None]:
        timer = _Timer(self.clock.now + timedelta(seconds=delay), callback)
        self.timers.append(timer)

        def cancel() -> None:
            timer.cancelled = True

        return cancel

    def due_timers(self, until: datetime) -> list[_Timer]:
        due = sorted(
            (t for t in self.timers if not t.cancelled and t.due <= until), key=lambda t: t.due
        )
        for timer in due:
            timer.cancelled = True  # a timer fires once
        return due

    def set_state(self, entity_id: str, state: Any, **attributes: Any) -> None:
        old_state = self.entity_states.get(entity_id)
        new_state = types.SimpleNamespace(
            entity_id=entity_id, state=str(state), attributes=attributes, name=entity_id
        )
        self.entity_states[entity_id] = new_state
        event = types.SimpleNamespace(
            data={"entity_id": entity_id, "old_state": old_state, "new_state": new_state}
        )
        for entity_ids, action in list(self.state_listeners):
            if entity_id in entity_ids:
                action(event)

    def remove_state(self, entity_id: str) -> None:
        """The entity is gone: Home Assistant says so with ``new_state=None``."""

        old_state = self.entity_states.pop(entity_id, None)
        event = types.SimpleNamespace(
            data={"entity_id": entity_id, "old_state": old_state, "new_state": None}
        )
        for entity_ids, action in list(self.state_listeners):
            if entity_id in entity_ids:
                action(event)

    def event_types(self) -> list[str]:
        return [name for name, _data in self.events]

    def add_zone(self, name: str, latitude: float, longitude: float, radius_m: float = 100) -> None:
        self.zones.append(
            types.SimpleNamespace(
                name=name,
                entity_id=f"zone.{name.lower()}",
                latitude=latitude,
                longitude=longitude,
                radius=radius_m,
            )
        )


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rad = math.radians
    a = (
        math.sin(rad(lat2 - lat1) / 2) ** 2
        + math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(rad(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(a))


def _active_zone(hass: FakeHass, latitude: float, longitude: float, radius: float = 0):
    """Smallest zone containing the point, as HA picks it."""

    inside = [
        zone
        for zone in hass.zones
        if _distance_m(latitude, longitude, zone.latitude, zone.longitude) <= zone.radius
    ]
    return min(inside, key=lambda zone: zone.radius, default=None)


class _Store:
    """``helpers.storage.Store`` backed by ``FakeHass.storage``."""

    def __init__(self, hass: FakeHass, version: int, key: str, **_kw) -> None:
        self._hass = hass
        self._key = key

    async def async_load(self):
        return copy.deepcopy(self._hass.storage.get(self._key))

    # A copy in and a copy out, as Home Assistant's JSON file is: a section the
    # integration changes in place after a save must not reach "the disk"
    # without another save (the harness checks the history's against memory).
    async def async_save(self, data) -> None:
        self._hass.storage[self._key] = copy.deepcopy(data)
        self._hass.storage_writes += 1

    def async_delay_save(self, data_func: Callable[[], Any], delay: float = 0) -> None:
        # Written at once: a delayed save that a restart can outrun is the
        # production risk the flush-on-stop path exists for, and the harness
        # models that path explicitly (see ``CoordinatorHarness.restart``).
        self._hass.storage[self._key] = copy.deepcopy(data_func())
        self._hass.storage_writes += 1

    async def async_remove(self) -> None:
        self._hass.storage.pop(self._key, None)
        self._hass.storage_writes += 1


def _parse_datetime(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except TypeError, ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _stub_modules() -> dict[str, types.ModuleType]:
    def module(name: str, **attrs) -> types.ModuleType:
        mod = types.ModuleType(name)
        mod.__dict__.update(attrs)
        return mod

    def dispatcher_send(hass, signal, *args) -> None:
        assert isinstance(hass, FakeHass) and isinstance(signal, str), (hass, signal)
        assert None not in args, f"{signal} was sent about nothing: {args}"
        hass.signals.append((signal, args))

    def mark_callback(func):
        # As HA's own ``callback``: the mark is what keeps a timer on the loop.
        func._hass_callback = True
        return func

    def call_later(hass, delay, action):
        # HA runs a timer action without the mark in its executor, where every
        # loop-only helper (async_create_task, the dispatcher) refuses to run.
        assert isinstance(hass, FakeHass), hass
        if not getattr(action, "_hass_callback", False):
            raise AssertionError(f"async_call_later got {action!r} without @callback")
        return hass.call_later(delay, action)

    def track_state_change_event(hass, entity_ids, action):
        listener = (frozenset([entity_ids] if isinstance(entity_ids, str) else entity_ids), action)
        hass.state_listeners.append(listener)
        return lambda: hass.state_listeners.remove(listener)

    def create_issue(hass, domain, issue_id, **kwargs) -> None:
        hass.issues[issue_id] = kwargs

    def delete_issue(hass, domain, issue_id) -> None:
        hass.issues.pop(issue_id, None)

    dt = module(
        "homeassistant.util.dt",
        parse_datetime=_parse_datetime,
        utcnow=lambda: datetime.now(UTC),
        as_utc=lambda value: value.astimezone(UTC),
        as_local=lambda value: value,
        UTC=UTC,
    )
    package = module("homeassistant")
    package.__path__ = []
    components = module("homeassistant.components")
    components.__path__ = []
    zone = module("homeassistant.components.zone", async_active_zone=_active_zone)
    components.zone = zone
    return {
        "homeassistant": package,
        "homeassistant.components": components,
        "homeassistant.components.zone": zone,
        "homeassistant.core": module(
            "homeassistant.core", HomeAssistant=FakeHass, callback=mark_callback
        ),
        "homeassistant.helpers": module("homeassistant.helpers"),
        "homeassistant.helpers.dispatcher": module(
            "homeassistant.helpers.dispatcher", async_dispatcher_send=dispatcher_send
        ),
        "homeassistant.helpers.event": module(
            "homeassistant.helpers.event",
            async_call_later=call_later,
            async_track_state_change_event=track_state_change_event,
        ),
        "homeassistant.helpers.issue_registry": module(
            "homeassistant.helpers.issue_registry",
            IssueSeverity=types.SimpleNamespace(WARNING="warning", ERROR="error"),
            async_create_issue=create_issue,
            async_delete_issue=delete_issue,
        ),
        "homeassistant.helpers.storage": module("homeassistant.helpers.storage", Store=_Store),
        "homeassistant.util": module("homeassistant.util", dt=dt),
        "homeassistant.util.dt": dt,
    }


def install_fake_ha(patch: pytest.MonkeyPatch) -> None:
    """Keep the stand-ins importable while a harness runs.

    A few integration paths import Home Assistant lazily, at call time -- the
    zone lookup does -- so the stubs have to outlive the module import.
    """

    for mod_name, mod in _stub_modules().items():
        patch.setitem(sys.modules, mod_name, mod)


def load_with_fake_ha(name: str):
    """Import an HA-coupled integration module against the stand-ins above.

    The stubs are only in ``sys.modules`` for the duration of the import; the
    module keeps its references to them, so they forward to the ``FakeHass``
    each call is given.
    """

    with pytest.MonkeyPatch.context() as patch:
        for mod_name, mod in _stub_modules().items():
            patch.setitem(sys.modules, mod_name, mod)
        return load_module(name)
