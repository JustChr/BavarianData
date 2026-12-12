"""How a reading's time and number are read, in one place.

BMW stamps every value it sends with the time the car measured it, as ISO 8601
in UTC (``2026-11-20T18:04:11.000Z``; every stamp in the recorded cars and
replays carries the ``Z``). The integration writes its own records' times the
same way, from timezone-aware datetimes. Both used to be parsed by half a dozen
private helpers that disagreed on the one case that matters: a stamp without a
timezone came back as ``None`` from some, as UTC from others, and as a *naive*
datetime from the rest -- which raises ``TypeError`` the first time it is
compared with an aware one. Ordering readings by BMW's stamp, never by arrival,
is how stale values are told from fresh ones, so the rule lives here.

Home Assistant-free, so the rule is unit-tested without an HA install.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from collections.abc import Callable, Mapping


def parse_time(value: Any) -> datetime | None:
    """A timestamp as BMW or our own stores write it, or ``None``.

    ISO 8601 with ``Z`` or an offset. A stamp without a timezone is UTC, which
    is what BMW's are and what ours were written as. Anything that is not a
    non-empty string, or does not parse, is ``None``.
    """

    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def as_float(value: Any) -> float | None:
    """``value`` as Python's ``float()`` reads it, or ``None`` if it can't.

    Deliberately lenient: numeric strings count, as BMW sends some numbers
    quoted. Callers with a stricter idea of a number (no booleans, no NaN, not
    negative) keep their own rule.
    """

    try:
        return float(value)
    except TypeError, ValueError:
        return None


def iso_utc(value: datetime | None) -> str | None:
    """A stored time as ISO 8601 in UTC, ``None`` for none: how records are written."""

    return None if value is None else value.astimezone(UTC).isoformat()


def state_number(
    state: Any, units: Mapping[str, Callable[[float], float]] | None = None
) -> float | None:
    """A Home Assistant state as a number, converted by its unit; ``None`` if unreadable.

    ``units`` maps a lowercase unit to its conversion; any other unit, or none,
    is taken as it is. One reader for the price, power and meter entities the
    charging engine reads (review G13).
    """

    if state is None or state.state in ("unknown", "unavailable", ""):
        return None
    try:
        value = float(state.state)
    except TypeError, ValueError:
        return None
    if units:
        unit = (state.attributes.get("unit_of_measurement") or "").strip().lower()
        convert = units.get(unit)
        if convert is not None:
            return convert(value)
    return value
