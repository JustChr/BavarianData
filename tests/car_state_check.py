"""What the coordinator remembers about a car is of the type it declares.

``car_state.py`` holds each car's state as dataclasses, and the type checker
reads them; at run time nothing does. An empty string where a time belongs, or
state filed under no car at all, breaks nothing on the spot -- it is falsy, or
nobody asks for that car -- and mutation testing showed no test noticed. The
harness checks both after every step.
"""

from __future__ import annotations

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


def name_the_car(lookup: Callable[[str], Any]) -> Callable[[str], Any]:
    """``coordinator._peek`` / ``_car``, refusing a lookup that names no car.

    A read of an unknown car answers "unset", which is right for a VIN not
    heard of yet and hides a caller that forgot to pass one.
    """

    def named(vin: str) -> Any:
        if not isinstance(vin, str) or not vin:
            raise AssertionError(f"car state was asked for {vin!r}, which is no car")
        return lookup(vin)

    return named
