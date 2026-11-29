"""Hourly buckets that turn recorded history into long-term statistics.

Home Assistant-free (see ``models.py``) so the bucketing arithmetic is
unit-testable: this is the code that decides which hour a kilowatt-hour is
attributed to, and a quietly wrong bucket would show up as a phantom spike on
somebody's Energy dashboard.

Home Assistant's long-term statistics are hour-aligned in **UTC**, so everything
here works in UTC and leaves local-time month bucketing to ``summary.py``.

A record is spread across the hours it actually spans, weighted by how much of
each hour it occupied. That is an approximation of *when* the energy flowed --
we do not replay the power curve -- but the **total is exact**, and the shape is
right for the two cases that matter: an AC home charge draws near-constant power
for hours, and a DC fast charge is over inside one or two buckets.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC
from typing import Any
from collections.abc import Callable, Iterable

from .models import ChargeRun, ChargingSession
from .sessions import house_supplies_this_session
from .trips import Trip

HOUR = timedelta(hours=1)

# Beyond this a record's timeline is not believable (a stream gap left a session
# "open" for days, say). Rather than smearing the energy across two days of
# buckets, attribute the whole amount to the hour it started in: the total stays
# right even when the duration doesn't.
MAX_SPAN = timedelta(hours=48)


def floor_hour(value: datetime) -> datetime:
    """The UTC hour a timestamp falls in -- the key statistics are indexed by."""

    return value.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def spread(start: datetime, end: datetime | None, total: float | None) -> dict[datetime, float]:
    """Distribute ``total`` over the UTC hours between ``start`` and ``end``.

    Each hour gets the share of the record that fell inside it. An open-ended,
    zero-length or implausibly long record collapses into its starting hour.
    """

    if not total:
        return {}
    amount = float(total)
    begin = start.astimezone(UTC)
    first = floor_hour(begin)

    if end is None:
        return {first: amount}
    finish = end.astimezone(UTC)
    span = (finish - begin).total_seconds()
    if span <= 0 or finish - begin > MAX_SPAN:
        return {first: amount}

    buckets: dict[datetime, float] = {}
    cursor = begin
    while cursor < finish:
        hour = floor_hour(cursor)
        chunk_end = min(hour + HOUR, finish)
        share = (chunk_end - cursor).total_seconds() / span
        buckets[hour] = buckets.get(hour, 0.0) + amount * share
        cursor = chunk_end
    return buckets


def spread_session(
    session: ChargingSession,
    total: float | None,
    weight: Callable[[ChargeRun], float | None],
) -> dict[datetime, float]:
    """``total`` over the hours a session charged, not the hours it waited.

    A plug-in folded from several runs (#369) spans the evening it was plugged
    in and the morning it left; its energy flowed in the runs only. Each run
    gets the share ``weight`` gives it (its own kWh or cost), or its share of
    the charging time where a run's figure is missing.
    """

    if not session.runs:
        return spread(session.start, session.end, total)
    if not total:
        return {}
    weights = [weight(run) for run in session.runs]
    if any(value is None for value in weights) or not sum(value or 0.0 for value in weights):
        weights = [(run.end - run.start).total_seconds() for run in session.runs]
    whole = sum(value or 0.0 for value in weights)
    if not whole:
        return spread(session.start, session.end, total)
    buckets: dict[datetime, float] = {}
    for run, value in zip(session.runs, weights, strict=True):
        _accumulate(buckets, spread(run.start, run.end, float(total) * (value or 0.0) / whole))
    return buckets


def session_energy_kwh(session: ChargingSession) -> float | None:
    """The kWh figure a statistic should carry for one session.

    Thin wrapper over :attr:`ChargingSession.effective_energy_kwh` so the
    Energy-dashboard statistics, the monthly summary and the export all count a
    session's energy the same way (see the property's docstring).
    """

    return session.effective_energy_kwh


def _accumulate(target: dict[datetime, float], buckets: dict[datetime, float]) -> None:
    for hour, value in buckets.items():
        target[hour] = target.get(hour, 0.0) + value


def hourly_energy(sessions: Iterable[ChargingSession]) -> dict[datetime, float]:
    """Charged energy per UTC hour, in kWh."""

    buckets: dict[datetime, float] = {}
    for session in sessions:
        _accumulate(
            buckets,
            spread_session(session, session_energy_kwh(session), _run_energy),
        )
    return buckets


def hourly_energy_at_home(
    sessions: Iterable[ChargingSession], home_zone: str | None
) -> dict[datetime, float]:
    """Charged energy per UTC hour, in kWh, for charges at home only.

    The series for the Energy dashboard's *individual devices*, which Home
    Assistant reads as a share of what the house used. A fast charge on the
    motorway is not, and there it would push the devices past the house itself
    (#97). Same location rule as the energy mix and the tariff
    (:func:`sessions.house_supplies_this_session`): a car that reports no
    position counts as at home.
    """

    return hourly_energy(
        session for session in sessions if house_supplies_this_session(session.location, home_zone)
    )


def hourly_cost(
    sessions: Iterable[ChargingSession],
) -> tuple[dict[datetime, float], str | None]:
    """Charging cost per UTC hour, plus the currency it is denominated in.

    Mixed currencies yield no series at all: summing euros and pounds into one
    running total would be worse than publishing nothing (``summary.summarise``
    refuses the same way).
    """

    buckets: dict[datetime, float] = {}
    currencies: set[str] = set()

    for session in sessions:
        entry = session.cost or {}
        amount = entry.get("amount")
        if amount is None:
            continue
        if entry.get("currency"):
            currencies.add(entry["currency"])
        _accumulate(buckets, spread_session(session, float(amount), _run_cost))

    if len(currencies) > 1:
        return {}, None
    return buckets, next(iter(currencies), None)


def _run_energy(run: ChargeRun) -> float | None:
    return run.effective_energy_kwh


def _run_cost(run: ChargeRun) -> float | None:
    return run.cost


def hourly_distance(trips: Iterable[Trip]) -> dict[datetime, float]:
    """Driven distance per UTC hour, in km."""

    buckets: dict[datetime, float] = {}
    for trip in trips:
        _accumulate(buckets, spread(trip.start, trip.end, trip.distance_km))
    return buckets


def cumulative(buckets: dict[datetime, float], *, precision: int = 3) -> list[dict[str, Any]]:
    """Turn per-hour amounts into the running-sum rows statistics expect.

    Home Assistant stores a ``sum``-type statistic as a monotonic meter reading,
    so the caller has to hand it totals, not deltas. ``state`` mirrors ``sum``:
    there is no real meter behind these numbers, and pretending otherwise would
    only invite the two to disagree.

    The whole series is always regenerated from the store, so the sums restart
    from zero every time -- which is exactly what keeps them consistent after
    retention prunes the oldest records.
    """

    running = 0.0
    rows: list[dict[str, Any]] = []
    for hour in sorted(buckets):
        running += buckets[hour]
        value = round(running, precision)
        rows.append({"start": hour, "state": value, "sum": value})
    return rows
