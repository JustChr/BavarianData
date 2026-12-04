"""Stored trips no car could have driven, offered to the user for removal.

Until #407 one wild GPS fix far from a parked car, and the next one back home,
was stored as a trip of twice that distance in no time at all. The live
detector now ignores such a jump (``trip_builder.is_gps_jump``), but the trips
it made before are still in the history. Nothing stored proves a trip false: a
route's point times are arrival times, and a short hop can be stored with no
duration. So these are only *offered*, through a repair the user decides on,
and only the clear cases: a long distance at an impossible average speed.

A trip with no duration is not fast, though. A car that tells a drive in one
burst when it parks (#426: an i3 and a 218d on live detection) stores every
trip in 0 s, and 0.9.35 offered all of them. So a trip the odometer confirms
is never offered, and neither is a 0 s trip of a car whose trips mostly come
that way: for such a car a duration of 0 says nothing.

Home Assistant-free (see ``models.py``).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable
from datetime import datetime

from .trip_builder import SEGMENT_MAX_KMH
from .trips import Trip

# Below this a trip is never offered: a real short hop can be stored with a
# start that came late (a 1 km and a 2 km drive of the i5, both "in 0 s"), and
# a ghost that short barely shows in any figure.
MIN_KM = 10.0
# The odometer confirms a trip that moved at least this share of its distance.
# A ghost from a wild fix leaves it standing; a real drive moves it all the way.
ODOMETER_CONFIRMS = 0.5
# A car with at least this many trips stored in 0 s, making up at least this
# share of its trips, tells its drives in bursts: its 0 s trips are not judged.
BURST_MIN_TRIPS = 3
BURST_SHARE = 0.5


def is_impossible(trip: Trip) -> bool:
    """True for a stored trip too long and too fast to have been driven."""

    distance = trip.distance_km
    duration = trip.duration_s  # None for a report trip's unknown duration
    if distance is None or duration is None or distance < MIN_KM:
        return False
    if _odometer_confirms(trip, distance):
        return False
    return distance > SEGMENT_MAX_KMH * max(duration, 1) / 3600


def _odometer_confirms(trip: Trip, distance: float) -> bool:
    start, end = trip.odometer_start_km, trip.odometer_end_km
    if start is None or end is None:
        return False
    return end - start >= ODOMETER_CONFIRMS * distance


def _tells_in_bursts(trips: list[Trip]) -> bool:
    """Whether one car's stored trips mostly have no duration: told on arrival."""

    timed = [trip for trip in trips if trip.duration_s is not None]
    zero = sum(1 for trip in timed if trip.duration_s == 0)
    return zero >= BURST_MIN_TRIPS and zero >= BURST_SHARE * len(timed)


def duration_counts(trips: Iterable[Trip]) -> dict[str, int | bool]:
    """How one car's stored trips are timed, as counts: what diagnostics show.

    Settles from a download what #426 could not: whether a car tells its drives
    in bursts on arrival (``zero_seconds``), reports only once parked
    (``no_duration``), or streams while it drives (``timed``), and so whether
    the repair judges its trips at all. Counts only, never a time or a place.
    """

    stored = list(trips)
    return {
        "stored": len(stored),
        "no_duration": sum(1 for trip in stored if trip.duration_s is None),
        "zero_seconds": sum(1 for trip in stored if trip.duration_s == 0),
        "timed": sum(1 for trip in stored if (trip.duration_s or 0) > 0),
        "with_odometer": sum(
            1
            for trip in stored
            if trip.odometer_start_km is not None and trip.odometer_end_km is not None
        ),
        "tells_in_bursts": _tells_in_bursts(stored),
    }


def impossible_trips(trips: Iterable[Trip], kept: Collection[str]) -> list[Trip]:
    """The impossible trips the user hasn't already chosen to keep, newest first."""

    by_car: dict[str, list[Trip]] = {}
    for trip in trips:
        by_car.setdefault(trip.vin, []).append(trip)
    found: list[Trip] = []
    for car_trips in by_car.values():
        bursts = _tells_in_bursts(car_trips)
        found.extend(
            trip
            for trip in car_trips
            if trip.id not in kept and is_impossible(trip) and not (bursts and trip.duration_s == 0)
        )
    found.sort(key=lambda trip: trip.start, reverse=True)
    return found


def trip_label(
    trip: Trip,
    *,
    local: Callable[[datetime], datetime],
    car: str | None = None,
) -> str:
    """One line naming a trip in the repair's list, in no language in particular.

    ``2026-11-23 13:44 · Home → Home · 170.3 km · 0 min``, prefixed with the
    car's name on an account with more than one.
    """

    start = local(trip.start).strftime("%Y-%m-%d %H:%M")
    origin = (trip.start_place or {}).get("label") or "?"
    destination = (trip.end_place or {}).get("label") or "?"
    minutes = round((trip.duration_s or 0) / 60)
    line = f"{start} · {origin} → {destination} · {trip.distance_km:g} km · {minutes} min"
    return f"{car} · {line}" if car else line
