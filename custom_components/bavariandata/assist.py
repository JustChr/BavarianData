"""What the car's Assist tools answer, and what they must never say.

A conversation agent (OpenAI, Google, Anthropic, Ollama...) that is given the
BavarianData LLM API can ask about the car: how it is, whether a drive fits its
range, what charging cost, how far it was driven. The answers come from the
same read services the card uses; this module turns them into small, plain
answers and strips what a cloud model has no business seeing.

Privacy is the point of the module: many agents run in somebody's cloud. No
VIN, no coordinates, no trip ids (they hold the VIN), no tracks, no power
curves. A place is a name: an HA zone, or, where a trip ended outside every
zone and address lookup is on, the address it was given (the wiki's Assist
page says so).

No Home Assistant imports; the HA side is ``assist_api.py``, the rules here are
unit-tested directly (``tests/test_assist.py``).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from collections.abc import Iterable, Mapping, Sequence

__all__ = [
    "KM_PER_MILE",
    "MAX_SESSIONS",
    "charging_answer",
    "in_unit",
    "open_items",
    "range_check",
    "ranges",
    "scrub",
    "status_answer",
]

KM_PER_MILE = 1.609344

# A list long enough to answer "what did charging cost this month", short
# enough not to fill the model's context with a year of sessions.
MAX_SESSIONS = 20

# Keys whose values are identifiers or positions. Dropped wherever they occur.
_HIDDEN_KEYS = frozenset(
    {
        "vin",
        "id",
        "trip_id",
        "track",
        "route",
        "power_curve",
        "latitude",
        "longitude",
        "lat",
        "lon",
        "coordinates",
        "gps",
    }
)
_VIN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")


def scrub(value: Any) -> Any:
    """``value`` without identifiers or positions, at any depth.

    A string that carries a VIN anyway (a label built from an id, say) has it
    replaced, so a field this module has never heard of can't leak one.
    """

    if isinstance(value, Mapping):
        return {
            key: scrub(item) for key, item in value.items() if str(key).lower() not in _HIDDEN_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [scrub(item) for item in value]
    if isinstance(value, str):
        return _VIN.sub("(hidden)", value)
    return value


def _mile_key(key: str) -> tuple[str, float | None]:
    """The miles name of a distance key, and the factor its value takes.

    ``kwh_per_100km`` and ``cost_per_100km`` grow (more per longer unit);
    every other ``km`` figure shrinks. Keys without a ``km`` part stay as they
    are (``None``).
    """

    if "per_100km" in key:
        return key.replace("per_100km", "per_100mi"), KM_PER_MILE
    if key.endswith("per_km"):
        # A lease's price and refund per km: money per distance grows too (S2).
        return key.removesuffix("per_km") + "per_mi", KM_PER_MILE
    if key == "consumption":
        # A trip's kWh/100 km (``summary.best_trip``), unnamed: beside a
        # ``distance_mi`` it would read as per 100 miles (S2).
        return "kwh_per_100mi", KM_PER_MILE
    parts = key.split("_")
    if "km" not in parts:
        return key, None
    return "_".join("mi" if part == "km" else part for part in parts), 1 / KM_PER_MILE


def _per_kwh_key(key: str, electric: str) -> str | None:
    """The name a consumption key takes as distance per kWh, or ``None``.

    Recuperation stays per 100 km or mi: it is energy won back, and "km per
    kWh recuperated" means nothing.
    """

    per = "mi_per_kwh" if electric == "mi_kwh" else "km_per_kwh"
    if "recuperation" in key:
        return None
    if "kwh_per_100km" in key:
        return key.replace("kwh_per_100km", per)
    if key == "consumption":
        # A trip's bare kWh/100 km (``summary.best_trip``).
        return per
    return None


def _per_kwh(value: float, electric: str) -> float | None:
    """kWh/100 km as km or mi per kWh; none for no consumption at all."""

    if value <= 0:
        return None
    per = 100 / value
    return round(per / KM_PER_MILE if electric == "mi_kwh" else per, 1)


def in_unit(value: Any, unit: str, electric: str = "auto") -> Any:
    """``value`` with every distance figure in ``unit`` ("km" or "mi").

    The keys say the unit (``range_km`` becomes ``range_mi``), so the model
    never has to guess what a bare number means. ``electric`` is the account's
    choice for electric consumption: ``km_kwh`` or ``mi_kwh`` turns each
    consumption into distance per kWh (``km_per_kwh``, ``mi_per_kwh``).
    """

    per_kwh = electric in ("km_kwh", "mi_kwh")
    if unit != "mi" and not per_kwh:
        return value
    if isinstance(value, Mapping):
        converted: dict[str, Any] = {}
        for key, item in value.items():
            numeric = isinstance(item, (int, float)) and not isinstance(item, bool)
            renamed = _per_kwh_key(str(key), electric) if per_kwh and numeric else None
            if renamed is not None:
                converted[renamed] = _per_kwh(item, electric)
                continue
            new_key, factor = _mile_key(str(key)) if unit == "mi" else (str(key), None)
            if factor is not None and numeric:
                # Cents per mile are lost at one decimal (0.05 €/km read 0.0).
                item = round(item * factor, 3 if new_key.endswith("per_mi") else 1)
            elif key == "consumption":
                new_key = key  # the efficiency's, a dict of its own named figures
            converted[new_key] = in_unit(item, unit, electric)
        return converted
    if isinstance(value, list):
        return [in_unit(item, unit, electric) for item in value]
    return value


# --- What is open --------------------------------------------------------

# The lock state, every door, window and lid, and the tailgate lock: the same
# set the "Car left open at night" blueprint checks. The charge flap and the
# cable lock are left out on purpose -- they are open every night the car
# charges, which is not something to warn about.
CHECKED = re.compile(
    r"^vehicle\.(cabin\.door\.status|cabin\.door\.row\d\.\w+\.isOpen"
    r"|cabin\.window\.row\d\.\w+\.status|cabin\.sunroof\.overallStatus"
    r"|cabin\.convertible\.roofStatus|body\.(trunk|hood)(\.\w+)*\.isOpen"
    r"|body\.trunk\.isLocked)$"
)
_FINE = frozenset({"closed", "secured", "locked", "closedsecured", "invalid", "unknown", ""})
_ROWS = {"row1": "front", "row2": "rear", "row3": "third-row"}
_SIDES = {"driver": "driver", "passenger": "passenger"}


def _flag(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "1", "on", "yes"):
        return True
    if text in ("false", "0", "off", "no"):
        return False
    return None


def _word(value: Any) -> str:
    return re.sub(r"[^a-z]", "", str(value).lower())


def _place(descriptor: str) -> str:
    """'front driver' for a row/side descriptor."""

    match = re.search(r"\.(row\d)\.(\w+?)\.", descriptor)
    if not match:
        return ""
    return (
        f"{_ROWS.get(match.group(1), match.group(1))} {_SIDES.get(match.group(2), match.group(2))}"
    )


def _open_item(descriptor: str, value: Any) -> str | None:
    """What is open or unlocked according to one reading, or ``None``."""

    if descriptor.endswith(".isLocked"):
        return "tailgate unlocked" if _flag(value) is False else None
    if descriptor.endswith(".isOpen"):
        if _flag(value) is not True:
            return None
        if ".door.row" in descriptor:
            return f"{_place(descriptor)} door open"
        if descriptor.startswith("vehicle.body.hood"):
            return "hood open"
        part = descriptor.removeprefix("vehicle.body.trunk.").removesuffix("isOpen").rstrip(".")
        names = {
            "": "tailgate open",
            "door": "tailgate door open",
            "window": "tailgate window open",
        }
        return names.get(part, f"tailgate ({part.split('.')[0]}) open")
    word = _word(value)
    if word in _FINE:
        return None
    if descriptor == "vehicle.cabin.door.status":
        return "doors partly locked" if word == "selectivelocked" else "doors unlocked"
    if ".window.row" in descriptor:
        how = "open" if word == "open" else "partly open"
        return f"{_place(descriptor)} window {how}"
    if ".sunroof." in descriptor:
        return "sunroof open" if word == "open" else "sunroof tilted or partly open"
    if ".convertible." in descriptor:
        return "convertible roof open"
    return None


def open_items(readings: Mapping[str, Any]) -> list[str]:
    """Everything open or unlocked, in plain words, from the car's last readings.

    ``readings`` maps descriptors to raw values; anything outside the checked
    set is ignored, and a value the car hasn't sent yet counts as fine.
    """

    items = []
    # The lock state first: "unlocked" is the headline, the doors the detail.
    for descriptor in sorted(readings, key=lambda d: (d != "vehicle.cabin.door.status", d)):
        if CHECKED.match(descriptor):
            item = _open_item(descriptor, readings[descriptor])
            if item:
                items.append(item)
    return items


# --- Answers ---------------------------------------------------------------


def _number(value: Any, digits: int = 0) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), digits) if digits else round(float(value))


def ranges(
    *,
    hybrid: bool,
    combustion: bool,
    electric_km: float | None,
    car_electric_km: float | None,
    car_total_km: float | None,
) -> tuple[float | None, float | None]:
    """The electric range and the fuel range left, each ``None`` when unknown.

    ``electric_km`` is the range the tools quote for the battery (measured
    first, else the car's); ``car_electric_km`` and ``car_total_km`` are the
    car's own electric and total readings. A battery car has no fuel range, a
    fuel car no electric one. A plug-in hybrid's fuel range is its total less
    its electric range (#203): BMW sends no fuel range of its own, and its
    total counts both. Both readings have to be there and agree -- an electric
    range above the total is a stale reading, not a negative tank.
    """

    if combustion:
        return None, _plain(car_total_km)
    if not hybrid:
        return electric_km, None
    electric = electric_km if electric_km is not None else car_electric_km
    total, battery = _plain(car_total_km), _plain(car_electric_km)
    if total is None or battery is None or battery > total:
        return electric, None
    return electric, total - battery


def _plain(value: float | None) -> float | None:
    """A reading that can be a range: a number, not below zero."""

    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return float(value)


def status_answer(
    *,
    name: str,
    soc: float | None,
    charging: bool | None,
    plugged: bool | None,
    target_soc: float | None,
    charge_power_kw: float | None,
    minutes_to_target: int | None,
    range_km: float | None,
    bmw_range_km: float | None,
    odometer_km: float | None,
    zone: str | None,
    has_position: bool,
    trip_in_progress: bool,
    open_now: Sequence[str],
    soc_updated: str | None,
    fuel_range_km: float | None = None,
    fuel_percent: float | None = None,
) -> dict[str, Any]:
    """The car as it is now. ``None`` fields are dropped: unknown, not zero.

    A car with a tank names every range for what it is: a bare ``range_km``
    next to a tank is read as the fuel range (#203), so a hybrid gets
    ``electric_range_km``, ``fuel_range_km`` and their sum.
    """

    if zone:
        location: str | None = zone
    elif has_position:
        location = "not in any zone"
    else:
        location = None
    answer = {
        "car": name,
        "battery_percent": _number(soc),
        "charging": charging,
        "plugged_in": plugged,
        "charge_target_percent": _number(target_soc),
        "charging_power_kw": _number(charge_power_kw, 1) if charging else None,
        "minutes_to_charge_target": minutes_to_target if charging else None,
        **_range_fields(range_km, bmw_range_km, fuel_range_km),
        "fuel_percent": _number(fuel_percent),
        "odometer_km": _number(odometer_km),
        "location": location,
        "driving": trip_in_progress,
        "open_or_unlocked": list(open_now),
        "battery_reading_time": soc_updated,
    }
    return {key: value for key, value in answer.items() if value is not None}


def _range_fields(
    electric_km: float | None, car_electric_km: float | None, fuel_km: float | None
) -> dict[str, float | None]:
    if fuel_km is None:
        return {"range_km": _number(electric_km), "range_shown_by_car_km": _number(car_electric_km)}
    return {
        "electric_range_km": _number(electric_km),
        "electric_range_shown_by_car_km": _number(car_electric_km),
        "fuel_range_km": _number(fuel_km),
        "total_range_km": None if electric_km is None else _number(electric_km + fuel_km),
    }


def range_check(
    distance_km: float,
    *,
    round_trip: bool,
    range_km: float | None,
    full_range_km: float | None,
    soc: float | None,
    fuel_range_km: float | None = None,
) -> dict[str, Any]:
    """Whether a drive fits the range left, with a reserve.

    The reserve is a tenth of a full battery's range, at least 20 km: enough
    for a detour or a colder day than the ones the figure was measured on. A
    drive that doesn't fit says how much more charge it needs, when the full
    range is known.

    A car with a tank (``fuel_range_km``) is judged on battery and tank
    together, with the 20 km reserve; a hybrid also says whether the drive
    fits on the battery alone. Charging is not what it needs when it falls
    short, so it gets no charge figure.
    """

    needed = float(distance_km) * (2 if round_trip else 1)
    if fuel_range_km is not None:
        return _range_check_with_fuel(needed, range_km, fuel_range_km)
    if range_km is None:
        return {"needed_km": round(needed), "verdict": "unknown", "reason": "no range reading yet"}
    reserve = max(0.1 * full_range_km, 20.0) if full_range_km else 20.0
    left = range_km - needed
    verdict = _verdict(left, reserve)
    answer: dict[str, Any] = {
        "needed_km": round(needed),
        "range_km": round(range_km),
        "range_left_on_arrival_km": round(left),
        "safety_margin_km": round(reserve),
        "verdict": verdict,
    }
    if verdict != "fits" and full_range_km and soc is not None:
        short = needed + reserve - range_km
        answer["charge_needed_percent"] = min(
            100 - round(soc), max(1, round(100 * short / full_range_km))
        )
    return answer


def _verdict(left: float, reserve: float) -> str:
    if left >= reserve:
        return "fits"
    return "tight" if left >= 0 else "does_not_fit"


def _range_check_with_fuel(
    needed: float, electric_km: float | None, fuel_km: float
) -> dict[str, Any]:
    total = (electric_km or 0.0) + fuel_km
    left = total - needed
    answer: dict[str, Any] = {"needed_km": round(needed)}
    if electric_km is not None:
        answer["electric_range_km"] = round(electric_km)
        answer["fuel_range_km"] = round(fuel_km)
        answer["fits_on_electric_alone"] = needed <= electric_km
    answer.update(
        {
            "total_range_km" if electric_km is not None else "fuel_range_km": round(total),
            "range_left_on_arrival_km": round(left),
            "safety_margin_km": 20,
            "verdict": _verdict(left, 20.0),
        }
    )
    return answer


def _charging_minutes(session: Mapping[str, Any]) -> int | None:
    """How long the charge ran, without the time it waited for a start time.

    A charge plugged in at six and set to start at one is one record from six,
    so start and end alone would tell an agent it charged for seven hours more
    than it did (``paused_s``, #369). ``None`` while it runs or without times.
    """

    try:
        start = datetime.fromisoformat(str(session["start"]))
        end = datetime.fromisoformat(str(session["end"]))
    except KeyError, TypeError, ValueError:
        return None
    paused = session.get("paused_s")
    waited = paused if isinstance(paused, (int, float)) else 0
    return max(0, round(((end - start).total_seconds() - waited) / 60))


def charging_answer(sessions: Iterable[Mapping[str, Any]], *, days: int) -> dict[str, Any]:
    """The charging sessions of the last ``days`` days, newest first, with totals.

    Totals cover every session; the list stops at :data:`MAX_SESSIONS` and
    says how many it left out. Costs are summed per currency.
    """

    rows = sorted(sessions, key=lambda s: str(s.get("start") or ""), reverse=True)
    energy = 0.0
    grid = 0.0
    costs: dict[str, float] = {}
    shown: list[dict[str, Any]] = []
    for session in rows:
        energy += session.get("energy_kwh") or 0.0
        grid += session.get("grid_kwh") or 0.0
        cost = session.get("cost") or {}
        if isinstance(cost.get("amount"), (int, float)) and cost.get("currency"):
            costs[cost["currency"]] = costs.get(cost["currency"], 0.0) + cost["amount"]
        if len(shown) < MAX_SESSIONS:
            item = {
                "start": session.get("start"),
                "end": session.get("end"),
                "charging_minutes": _charging_minutes(session),
                "place": (session.get("location") or {}).get("zone"),
                "battery_from_percent": _number(session.get("soc_start")),
                "battery_to_percent": _number(session.get("soc_end")),
                "kwh_into_battery": _number(session.get("energy_kwh"), 1),
                "kwh_from_grid": _number(session.get("grid_kwh"), 1),
                "cost": _number(cost.get("amount"), 2),
                "currency": cost.get("currency"),
                "ended_because": session.get("end_reason"),
            }
            shown.append({key: value for key, value in item.items() if value is not None})
    return {
        "days": days,
        "session_count": len(rows),
        "kwh_into_battery": round(energy, 1),
        "kwh_from_grid": round(grid, 1),
        "cost": {currency: round(amount, 2) for currency, amount in costs.items()},
        "sessions": shown,
        "sessions_not_listed": max(0, len(rows) - len(shown)),
    }
