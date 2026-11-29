"""Stored trips no car could have driven, offered to the user for removal.

Until #407 one wild GPS fix far from a parked car, and the next one back home,
was stored as a trip of twice that distance in no time at all. The live
detector now ignores such a jump (``trip_builder.is_gps_jump``), but the trips
it made before are still in the history. Nothing stored proves a trip false: a
route's point times are arrival times, and a short hop can be stored with no
duration. So these are only *offered*, through a repair the user decides on,
and only the clear cases: a long distance at an impossible average speed.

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


def is_impossible(trip: Trip) -> bool:
    """True for a stored trip too long and too fast to have been driven."""

    distance = trip.distance_km
    duration = trip.duration_s  # None for a report trip's unknown duration
    if distance is None or duration is None or distance < MIN_KM:
        return False
    return distance > SEGMENT_MAX_KMH * max(duration, 1) / 3600


def impossible_trips(trips: Iterable[Trip], kept: Collection[str]) -> list[Trip]:
    """The impossible trips the user hasn't already chosen to keep, newest first."""

    found = [trip for trip in trips if trip.id not in kept and is_impossible(trip)]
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
