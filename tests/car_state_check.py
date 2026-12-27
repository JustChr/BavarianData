"""What the coordinator remembers about a car is of the type it declares.

``car_state.py`` holds each car's state as dataclasses, and the type checker
reads them; at run time nothing does. An empty string where a time belongs, or
state filed under no car at all, breaks nothing on the spot -- it is falsy, or
nobody asks for that car -- and mutation testing showed no test noticed. The
harness checks both after every step, and refuses a call that names no car.
"""

from __future__ import annotations

import functools
import inspect
import types
import typing
from collections.abc import Callable
from datetime import datetime
from functools import cache
from typing import Any

from .conftest import load_module

car_state = load_module("car_state")


def _fits(value: Any, hint: Any) -> bool:
    if hint is Any:
        return True
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        return any(_fits(value, part) for part in typing.get_args(hint))
    if origin is Callable or hint is Callable:
        return callable(value)
    if origin is tuple:
        parts = typing.get_args(hint)
        return (
            isinstance(value, tuple)
            and len(value) == len(parts)
            and all(_fits(item, part) for item, part in zip(value, parts, strict=True))
        )
    kind = origin or hint
    if kind is float:
        return isinstance(value, int | float) and not isinstance(value, bool)
    if kind is int:
        return isinstance(value, int) and not isinstance(value, bool)
    # By name for our own classes: the suite loads some modules twice, with and
    # without the fake Home Assistant.
    return isinstance(value, kind) or type(value).__name__ == kind.__name__


@cache
def _hints(cls: type) -> dict[str, Any]:
    # The plain ``datetime``, not the clocked one a harness puts in its place.
    return typing.get_type_hints(cls, {**vars(car_state), "datetime": datetime})


# (class, field, type) seen to fit: this runs after every step of every scenario.
_PASSED: set[tuple[type, str, type]] = set()


def state_error(cars: dict[Any, Any]) -> str | None:
    """The first thing in the coordinator's cars that is not as declared."""

    for vin, car in cars.items():
        if not isinstance(vin, str) or not vin:
            return f"state is kept under {vin!r}, which is no car"
        parts = (car, car.charge, car.session, car.trip, car.gps, car.report)
        for part in parts:
            cls = type(part)
            for name, value in vars(part).items():
                if (cls, name, type(value)) in _PASSED:
                    continue
                hint = _hints(cls).get(name)
                if hint is None:
                    continue  # the read-only mark, no field
                if not _fits(value, hint):
                    return f"{cls.__name__}.{name} holds {value!r}"
                if not isinstance(value, tuple):  # a tuple's parts can differ next time
                    _PASSED.add((cls, name, type(value)))
    return None


def name_the_cars(coordinator: Any) -> None:
    """Every method of the coordinator and its parts refuses a call naming no car.

    A read of an unknown car answers "unset", which is right for a VIN not heard
    of yet and hides a caller that forgot to pass one. The same goes for a
    descriptor. Only parameters declared as a plain ``str`` are held to it.
    """

    parts = [part for part in vars(coordinator).values() if _is_ours(part)]
    for owner in (coordinator, *parts):
        for name, positions in _named_parameters(type(owner)).items():
            setattr(owner, name, _named(getattr(owner, name), name, positions))


def _is_ours(part: Any) -> bool:
    cls = type(part)
    return cls.__module__.startswith("custom_components.bavariandata") and hasattr(part, "__dict__")


@cache
def _named_parameters(cls: type) -> dict[str, dict[str, int]]:
    """Method name -> the position of each parameter that must name something."""

    found: dict[str, dict[str, int]] = {}
    for name in dir(cls):
        method = inspect.getattr_static(cls, name)
        if name.startswith("__") or not inspect.isfunction(method):
            continue
        declared = list(inspect.signature(method).parameters.values())[1:]
        positions = {
            parameter.name: index
            for index, parameter in enumerate(declared)
            if parameter.name in ("vin", "descriptor") and parameter.annotation == "str"
        }
        if positions:
            found[name] = positions
    return found


def _named(method: Callable[..., Any], name: str, positions: dict[str, int]) -> Callable[..., Any]:
    @functools.wraps(method)
    def named(*args: Any, **kwargs: Any) -> Any:
        for parameter, index in positions.items():
            value = args[index] if index < len(args) else kwargs.get(parameter)
            if not isinstance(value, str) or not value:
                raise AssertionError(f"{name} was called with {value!r} as its {parameter}")
        return method(*args, **kwargs)

    return named


# What ``TripLog.cap`` calls substrate: a line for every fix, door and timer.
# Only trip-capture mode may write those; ``debug_log`` keeps to the decisions.
_SUBSTRATE = ("gps", "door", "timer", "post", "raw", "seg", "watch")


def checked_cap(cap: Callable[..., None]) -> Callable[..., None]:
    """``TripLog.cap``, holding every line to its mode and to its own format."""

    def checked(message: str, *args: Any, substrate: bool = False) -> None:
        line = message % args
        tag = line[1 : line.index("]")]
        assert tag == "trip" or tag.startswith("trip."), f"an unknown trip log tag: {line}"
        heavy = tag.removeprefix("trip.") in _SUBSTRATE
        assert substrate is heavy, f"substrate={substrate!r} for: {line}"
        cap(message, *args, substrate=substrate)

    return checked
