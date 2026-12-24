"""The driving between two stops: since the last charge, or between two refuels (D#579).

A charge knows where it left the battery and the odometer, the next one where
it found them: what the battery lost over those kilometres is the consumption,
the way a fuel log reads it off two fills. It covers everything the battery
gave between the two, so also what the car used standing without a cable. The
trips recorded on the way add how warm it was and how fast it went.

Tested on the i5's 98 stretches (Dec 2026): from 50 km the figures were
plausible, with one SoC point worth 1-5 %; below that they ran from 0 to
47 kWh/100 km, so a short stretch says its distance and nothing more.

Home Assistant-free on purpose; the coordinator's reports feed it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from collections.abc import Iterable, Sequence

from .models import ChargingSession
from .summary import (
    MAX_PLAUSIBLE_KWH_PER_100KM,
    MIN_BALANCE_DISTANCE_KM,
    MIN_PLAUSIBLE_KWH_PER_100KM,
)
from .trips import Trip

# The trips must account for this much of the odometer's kilometres before
# their weather or speed speaks for the stretch: a missed drive is often the
# long one.
MIN_COVERED = 0.8
# A charge can close a moment after the drive that ended it began.
START_SLACK = timedelta(minutes=5)


def on_the_way(
    trips: Iterable[Trip], since: datetime, until: datetime, km: float
) -> dict[str, Any]:
    """Outside temperature and average speed over the drives of one stretch.

    Both weighted by what was driven, both ``None`` where the trips that carry
    them cover less than :data:`MIN_COVERED` of ``km``. The speed is door to
    door, stops at the lights included.
    """

    drives = [
        (trip, float(trip.distance_km))
        for trip in trips
        if trip.distance_km and since - START_SLACK <= trip.start < until
    ]
    answer: dict[str, Any] = {
        "temp_c": None,
        "temp_min_c": None,
        "temp_max_c": None,
        "avg_speed_kmh": None,
    }
    if km <= 0:
        return answer

    timed = [(driven, trip.duration_s) for trip, driven in drives if trip.duration_s]
    timed_km = sum(driven for driven, _seconds in timed)
    if timed_km >= MIN_COVERED * km:
        answer["avg_speed_kmh"] = round(timed_km / sum(s for _km, s in timed) * 3600)

    felt = [
        (driven, trip.weather)
        for trip, driven in drives
        if trip.weather and _number(trip.weather.get("temp_c")) is not None
    ]
    felt_km = sum(driven for driven, _weather in felt)
    if felt_km >= MIN_COVERED * km:
        temps = [(driven, float(weather["temp_c"]), weather) for driven, weather in felt]
        answer["temp_c"] = round(sum(driven * temp for driven, temp, _w in temps) / felt_km, 1)
        lows = [_number(weather.get("temp_min_c")) for _km, _temp, weather in temps]
        highs = [_number(weather.get("temp_max_c")) for _km, _temp, weather in temps]
        means = [temp for _km, temp, _w in temps]
        answer["temp_min_c"] = min([*means, *(low for low in lows if low is not None)])
        answer["temp_max_c"] = max([*means, *(high for high in highs if high is not None)])
    return answer


def since_last_charge(
    sessions: Iterable[ChargingSession],
    trips: Sequence[Trip],
    *,
    capacity_kwh: float | None,
    hybrid: bool = False,
) -> dict[str, dict[str, Any]]:
    """The stretch each charge closed, by the charge's id; one car's records.

    A charge without one (the first, one with no odometer reading, one where the
    car had not moved) is left out. A run that only heated the car is no stop:
    it changed neither the battery nor the odometer.
    """

    charges = sorted(
        (session for session in sessions if not session.preconditioning_only),
        key=lambda session: session.start,
    )
    found: dict[str, dict[str, Any]] = {}
    for before, charge in zip(charges, charges[1:], strict=False):
        if before.mileage_km is None or charge.mileage_km is None:
            continue
        km = charge.mileage_km - before.mileage_km
        if km <= 0:
            continue
        found[charge.id] = {
            "km": round(km, 1),
            "kwh_per_100km": None if hybrid else _consumption(before, charge, km, capacity_kwh),
            **on_the_way(trips, before.end or before.start, charge.start, km),
        }
    return found


def _consumption(
    before: ChargingSession, charge: ChargingSession, km: float, capacity_kwh: float | None
) -> float | None:
    """kWh/100 km off the battery's fall, or ``None`` where it can't be trusted.

    Not for a charge caught late: its first SoC is already part-charged.
    """

    if not capacity_kwh or km < MIN_BALANCE_DISTANCE_KM or charge.late_start:
        return None
    if before.soc_end is None or charge.soc_start is None:
        return None
    rate = (before.soc_end - charge.soc_start) / 100 * capacity_kwh / km * 100
    if not MIN_PLAUSIBLE_KWH_PER_100KM <= rate <= MAX_PLAUSIBLE_KWH_PER_100KM:
        return None
    return round(rate, 1)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)
