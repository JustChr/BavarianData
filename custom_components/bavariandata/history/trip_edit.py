"""Merging stored trips into one, and taking a merged trip apart again.

A stop on the way splits a drive in two -- a charge-free coffee, a school run,
a car that went quiet for ten minutes -- and the user who wants it as one trip
in the logbook joins it here. The rules are deliberately narrow: only trips
that follow one another, with a short stop and no charge or refuel in between,
because only then do the first start and the last end describe one drive.

Nothing is thrown away. The merged trip keeps the ones it was made of
(``Trip.parts``), so it can be separated again into exactly what was there.

Home Assistant-free (see ``models.py``).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

from ..readings import parse_time
from ..vehicle_report import fuel_stats
from .models import ChargingSession
from .trips import FUEL_STATS, SOURCE_USER, Trip

# The longest stop two trips may be merged across.
MAX_STOP = timedelta(hours=2)
# A tank tells of a refuel only with the readings of the drive after it.
REFUEL_LAG = timedelta(minutes=15)

# Why trips can't be merged: keys of ``refusal.MESSAGES``.
NEEDS_TWO = "merge_needs_two"
NOT_ADJACENT = "merge_not_adjacent"
STOP_TOO_LONG = "merge_stop_too_long"
CHARGED_BETWEEN = "merge_charged_between"
IN_PROGRESS = "trip_in_progress"


def _ordered(trips: Iterable[Trip]) -> list[Trip]:
    return sorted(trips, key=lambda trip: trip.start)


def is_under_way(trip: Trip, open_start: datetime | None) -> bool:
    """Whether the drive now under way carries this stored trip on.

    A restart files a drive as far as it got, and its close writes the whole
    drive over that record, so until then an edit would be undone.
    """

    return open_start is not None and trip.start == open_start


def merge_blocker(
    selected: Collection[Trip],
    stored: Iterable[Trip],
    *,
    sessions: Iterable[ChargingSession],
    refuels: Iterable[dict[str, Any]],
    open_start: datetime | None = None,
) -> str | None:
    """Why these trips can't become one, as a refusal key; ``None`` when they can."""

    parts = _ordered(selected)
    if len(parts) < 2:
        return NEEDS_TWO
    if any(is_under_way(trip, open_start) for trip in parts):
        return IN_PROGRESS
    ids = [trip.id for trip in _ordered(stored)]
    first = ids.index(parts[0].id)
    if ids[first : first + len(parts)] != [trip.id for trip in parts]:
        return NOT_ADJACENT
    stops = [
        (before.end or before.start, after.start)
        for before, after in zip(parts, parts[1:], strict=False)
    ]
    if any(leaves - stood > MAX_STOP for stood, leaves in stops):
        return STOP_TOO_LONG
    charges = [(session.start, session.end or session.start) for session in sessions]
    filled = [at for at in (parse_time(refuel.get("t")) for refuel in refuels) if at is not None]
    for stood, leaves in stops:
        if any(began < leaves and ended > stood for began, ended in charges):
            return CHARGED_BETWEEN
        if any(stood < at <= leaves + REFUEL_LAG for at in filled):
            return CHARGED_BETWEEN
    return None


def merge(selected: Collection[Trip]) -> Trip:
    """One trip from several: from the first one's start to the last one's end."""

    parts = _ordered(selected)
    first, last = parts[0], parts[-1]
    unseen_km = _unseen_km(parts)
    distances = [trip.distance_km for trip in parts if trip.distance_km is not None]
    chosen = [trip for trip in parts if trip.classification_source == SOURCE_USER] or parts
    named = max(chosen, key=lambda trip: trip.distance_km or 0.0)
    return Trip(
        vin=first.vin,
        start=first.start,
        end=last.end or last.start,
        start_place=first.start_place,
        end_place=last.end_place,
        distance_km=round(sum(distances) + unseen_km, 1) if distances else None,
        soc_start=first.soc_start,
        soc_end=last.soc_end,
        energy_kwh=_energy(parts, unseen_km),
        classification=named.classification,
        classification_source=named.classification_source,
        stats=_stats(parts),
        location_assumed=any(trip.location_assumed for trip in parts),
        track=_track(parts),
        hybrid=any(trip.hybrid for trip in parts),
        duration_unknown=any(trip.duration_unknown for trip in parts),
        track_source=next((trip.track_source for trip in parts if trip.track_source), None),
        weather=_weather(parts),
        odometer_start_km=first.odometer_start_km,
        odometer_end_km=last.odometer_end_km,
        parts=[piece for trip in parts for piece in (trip.parts or [trip])],
    )


def _unseen_km(parts: Sequence[Trip]) -> float:
    """What the odometer moved between the trips: driven, but in none of them."""

    return sum(
        max(0.0, after.odometer_start_km - before.odometer_end_km)
        for before, after in zip(parts, parts[1:], strict=False)
        if before.odometer_end_km is not None and after.odometer_start_km is not None
    )


def _energy(parts: Sequence[Trip], unseen_km: float) -> float | None:
    """The energy of the whole drive.

    The trips' own figures added up, where each has one and they cover all of
    it. A hop too short to move the SoC has none, though, and must not cost the
    merged trip its figure: then the drop over the whole drive counts, at the
    kWh per percent the other trips show.
    """

    known = [trip.energy_kwh for trip in parts if trip.energy_kwh is not None]
    if len(known) == len(parts) and not unseen_km:
        return round(sum(known), 3)
    rated = [
        (trip.energy_kwh, trip.soc_drop)
        for trip in parts
        if trip.energy_kwh is not None and trip.soc_drop is not None and trip.soc_drop > 0
    ]
    start, end = parts[0].soc_start, parts[-1].soc_end
    if not rated or start is None or end is None or start <= end:
        return None
    per_percent = sum(kwh for kwh, _drop in rated) / sum(drop for _kwh, drop in rated)
    return round(per_percent * (start - end), 3)


def _stats(parts: Sequence[Trip]) -> dict[str, Any]:
    """BMW's per-drive figures averaged by distance; the tank from end to end."""

    merged: dict[str, Any] = {}
    for key in dict.fromkeys(key for trip in parts for key in trip.stats):
        if key in FUEL_STATS:
            continue
        values = [
            (trip.stats[key], trip.distance_km or 0.0)
            for trip in parts
            if isinstance(trip.stats.get(key), (int, float))
        ]
        if not values:
            continue
        km = sum(weight for _value, weight in values)
        merged[key] = round(
            sum(value * weight for value, weight in values) / km
            if km
            else sum(value for value, _weight in values) / len(values),
            2,
        )
    tank = fuel_stats(parts[0].stats.get("fuel_start_l"), parts[-1].stats.get("fuel_end_l"))
    return {**merged, **tank}


def _track(parts: Sequence[Trip]) -> list[list[float]]:
    """The routes one after another, their times counted from the first start.

    A track is timed throughout or not at all, so one old route without times
    takes them off the others.
    """

    timed = all(len(point) >= 3 for trip in parts for point in trip.track)
    points: list[list[float]] = []
    for trip in parts:
        shift = int((trip.start - parts[0].start).total_seconds())
        points += [
            [point[0], point[1], point[2] + shift] if timed else [point[0], point[1]]
            for point in trip.track
        ]
    return points


def _weather(parts: Sequence[Trip]) -> dict[str, Any] | None:
    """The weather of the whole drive, once every part has its own.

    Weighted by the time each part was driven: the hours parked between them
    are not weather along the way. ``None`` leaves it to the backfill.
    """

    records = [trip.weather for trip in parts if trip.weather is not None]
    if len(records) != len(parts):
        return None
    sources = {record.get("source") for record in records}
    warm = [
        (record, max(trip.duration_s or 0, 1))
        for trip, record in zip(parts, records, strict=True)
        if record.get("temp_c") is not None
    ]
    seconds = sum(weight for _record, weight in warm)
    samples = [
        {**sample, "t": sample.get("t", 0) + int((trip.start - parts[0].start).total_seconds())}
        for trip, record in zip(parts, records, strict=True)
        for sample in record.get("samples") or []
    ]
    return {
        "source": records[0].get("source") if len(sources) == 1 else "track",
        "temp_c": (
            round(sum(record["temp_c"] * weight for record, weight in warm) / seconds, 1)
            if warm
            else None
        ),
        "temp_min_c": min((_edge(record, "temp_min_c") for record, _w in warm), default=None),
        "temp_max_c": max((_edge(record, "temp_max_c") for record, _w in warm), default=None),
        "samples": samples,
    }


def _edge(record: dict[str, Any], key: str) -> float:
    value = record.get(key)
    return float(record["temp_c"] if value is None else value)
