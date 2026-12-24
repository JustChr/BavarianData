"""A fuel log for petrol and diesel cars: refuels, and consumption between them.

A combustion car's only running record of what it burns is its tank reading.
BMW streams it every few minutes while the car is awake -- in litres
(``fuelSystem.remainingFuel``), as a percentage (``fuelSystem.level``) or both
-- and the counters that would say it outright (OBFCM, ``obfcm.py``) are missing
on many cars (#130: an X5 40d and a 118i send none).

So the log watches the tank for the one event that cannot be mistaken: a
**refuel**, a rise of several litres or percent. Fuel never comes back on its
own, so a rise is a fill however far the car drove before reporting it; the
log then knows the fill only by where the car first reported the fuller tank.
Between two refuels, what the tank lost over the odometer's kilometres is the
consumption. That is the brim-to-brim method drivers use with a pump receipt,
with the tank reading standing in for the receipt.

The litres and the level are two signals, and either one rising is a refuel.
Some cars send their litres only now and then (#240's 530e, D#530's X5 50e):
a litres figure that stood still through the fill must not outvote the level
that saw it, so a refuel keeps only the signals that rose with it.

A single reading is coarse: BMW calls the litres accurate to about 6 L (the
float), and #130 saw them jitter by 1 L mid-trip. Two things keep that out of
the figure. A window must cover :data:`MIN_WINDOW_KM`, so 6 L of error is at
most a few tenths of a litre per 100 km; and a refuel only counts as one when
the rise is far beyond the jitter (:data:`REFUEL_MIN_LITRES`). A window whose
figure is implausible is dropped, not shown.

What the log cannot see: a fill the tank burned back below the last reading
before the car reported again, and a top-up smaller than the thresholds. Both
leave a window that reads too low, and on a plug-in hybrid, which has no floor,
that figure is shown.

Home Assistant-free on purpose; ``store.py`` persists the log and the
coordinator feeds it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from collections.abc import Mapping, MutableMapping

from ..readings import parse_time

# A rise this large between two readings is a refuel. Far beyond the ±1 L the
# float wanders by, and below any refuel worth the stop.
REFUEL_MIN_LITRES = 5.0
# The same for the level: 8 % of a 50-60 L tank.
REFUEL_MIN_PERCENT = 8.0
# A refuel keeps a signal's before and after only if that signal rose by at
# least half its threshold: litres that stood still through the fill (D#530)
# are not the tank, and "+0 L" is not what went in.
SAW_FILL_LITRES = REFUEL_MIN_LITRES / 2
SAW_FILL_PERCENT = REFUEL_MIN_PERCENT / 2
# A refuel happens standing still, but the car may not report again until it
# has driven off, sometimes far off. The refuel keeps the odometer of the
# reading before it (where the old window ends) and of the one after (where the
# next begins), so the kilometres between are left out of both windows rather
# than credited to the wrong tank.
#
# After the pump the float settles upward for a while, and BMW may report the
# level in steps. Readings this soon after a refuel, before the car has moved,
# raise its "after" level instead of starting anything new; and readings this
# soon before one, standing, lend it their lowest level as its "before".
SETTLE = timedelta(minutes=30)
SETTLE_KM = 2.0

# A consumption window must be at least this long: 6 L of float error over
# 150 km is 4 l/100 km at worst on one window, but the average over several is
# what the view leads with, and the drift cancels across refuels.
MIN_WINDOW_KM = 150.0
# Outside this, a window is a missed refuel or a bad reading, not a car.
# A plug-in hybrid has no floor: driven mostly on electricity it really does
# burn less than 2 l/100 km (#240: 1.89 at the pump on a 530e), so any window
# that used fuel stands there.
MIN_L_PER_100KM = 2.0
MAX_L_PER_100KM = 30.0

# The average the view leads with covers the last year of windows.
AVERAGE_DAYS = 365
# Enough refuels for years of driving; the log is a few numbers each.
MAX_REFUELS = 300

FuelLog = MutableMapping[str, Any]

CHANGED_READING = "reading"
CHANGED_REFUEL = "refuel"

# Where a reading's litres came from: the car's own figure, or the level times
# the tank size entered under Car details. The two can differ by several litres
# for the same tank (#240), so litres are only ever compared within one source.
SOURCE_CAR = "car"
SOURCE_TANK = "tank"


# Litres stamped this much before the fill level are not following the tank.
# A 530e sends its litres only with the Teleservice batch, so they stood at
# 12 L for weeks while the level moved every drive (#240). The stream sends
# only what changed, so a working car's litres can lag its level -- but never
# by a day of driving.
LITRES_STALE = timedelta(days=1)


def litres_current(litres_at: datetime | None, percent_at: datetime | None) -> bool:
    """Whether a litres reading still describes the tank the level does."""

    if litres_at is None or percent_at is None:
        return True
    return percent_at - litres_at <= LITRES_STALE


# The level moving this far while the litres stand still means the litres
# stopped following the tank, however recent they are. An X5 50e sent 42 L once
# in the morning and then a refuel from 40 to 100 % in the level only (D#530);
# trips and the tank read the 42 L all day. Five points is 3 L on a 60 L tank,
# a step a car that follows its tank in litres would have sent.
LITRES_LEVEL_DRIFT = 5.0

# A level stamped this close to the litres was measured with them: a car may
# send the two in neighbouring batches.
LITRES_ANCHOR_WINDOW = timedelta(minutes=10)


def litres_follow_level(level_then: float | None, level_now: float | None) -> bool:
    """Whether litres read at ``level_then`` still describe a tank at ``level_now``."""

    if level_then is None or level_now is None:
        return True
    return abs(level_now - level_then) < LITRES_LEVEL_DRIFT


def fuel_anchor(
    anchor: tuple[datetime, float] | None,
    litres_at: datetime | None,
    level_at: datetime | None,
    level: float | None,
) -> tuple[datetime, float] | None:
    """The level the latest litres were measured at, given the newest readings.

    New litres take the level as it stands; a level stamped within
    :data:`LITRES_ANCHOR_WINDOW` of them was measured with them and replaces it.
    A later level never does: that is the drift the anchor is there to see.
    """

    if litres_at is None or level_at is None or level is None:
        return anchor
    if anchor is None or anchor[0] != litres_at:
        return (litres_at, level)
    if abs(level_at - litres_at) <= LITRES_ANCHOR_WINDOW:
        return (litres_at, level)
    return anchor


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def note_reading(
    log: FuelLog,
    when: datetime,
    *,
    litres: float | None = None,
    percent: float | None = None,
    km: float | None = None,
    source: str | None = None,
) -> str | None:
    """Feed one tank reading; what changed, or ``None`` when it was ignored.

    ``when`` is the car's own timestamp for the reading, ``km`` the odometer
    at the time (``None`` when unknown), ``source`` where the litres came from
    (:data:`SOURCE_CAR` or :data:`SOURCE_TANK`; ``None`` when unknown). A
    reading older than the last one is a replay (a REST catch-up, a restored
    state) and is ignored. Answers :data:`CHANGED_REFUEL` when a refuel was
    added or settled, which is worth saving at once, else
    :data:`CHANGED_READING`.
    """

    litres, percent = _tank_value(litres, upper=None), _tank_value(percent, upper=100.0)
    km = _num(km)
    if litres is None and percent is None:
        return None
    last = log.get("last") if isinstance(log.get("last"), dict) else None
    last_at = parse_time(last.get("t")) if last else None
    if last_at is not None and when <= last_at:
        return None

    # An odometer never runs back: a lower one is a stale value (#130 saw a
    # 118i repeat one mid-trip), so the last known reading stands in.
    last_km = _num(last.get("km")) if last else None
    if km is not None and last_km is not None and km < last_km:
        km = last_km
    if km is None:
        km = last_km

    reading: dict[str, Any] = {
        "t": when.isoformat(),
        "litres": litres,
        "percent": percent,
        "km": km,
        "src": source if litres is not None else None,
    }
    refuels = log.setdefault("refuels", [])
    if not isinstance(refuels, list):
        refuels = log["refuels"] = []

    changed = CHANGED_READING
    if last is not None and _settles(refuels, reading, when):
        changed = CHANGED_REFUEL
    elif last is not None:
        base = _base(last, when, km)
        refuel = _refuel(base, reading)
        if refuel is not None:
            refuels.append(refuel)
            if len(refuels) > MAX_REFUELS:
                del refuels[: len(refuels) - MAX_REFUELS]
            changed = CHANGED_REFUEL
        elif _standing(base, when, km):
            reading["low"] = _lowest(base, last)

    log["last"] = reading
    return changed


def _tank_value(value: Any, *, upper: float | None) -> float | None:
    """A tank reading, or ``None`` for one no tank can hold.

    An empty tank does not drive to the pump, so a zero is BMW's "no reading";
    left in, the next real value would look like a fill.
    """

    number = _num(value)
    if number is None or number <= 0 or (upper is not None and number > upper):
        return None
    return number


def _same_source(a: Any, b: Any) -> bool:
    """Whether two litres can be compared (an unknown source is any source)."""

    return a is None or b is None or a == b


def _standing(base: Mapping[str, Any], when: datetime, km: float | None) -> bool:
    """Whether ``base`` is a reading from this same stop, moments ago."""

    at = parse_time(base.get("t"))
    if at is None or when - at > SETTLE:
        return False
    base_km = _num(base.get("km"))
    return km is None or base_km is None or km - base_km <= SETTLE_KM


def _base(last: Mapping[str, Any], when: datetime, km: float | None) -> Mapping[str, Any]:
    """What a rise is measured from: the lowest reading of this stop, else the last.

    BMW may report a fill in steps (40 %, 46 %, 100 %); measured from the
    step before, the refuel would start at 46 %.
    """

    low = last.get("low")
    if isinstance(low, dict) and _standing(low, when, km):
        return low
    return last


def _lowest(base: Mapping[str, Any], last: Mapping[str, Any]) -> dict[str, Any]:
    """The lowest tank of a stop so far, for a fill that arrives in steps."""

    low = {key: base.get(key) for key in ("t", "km", "litres", "percent", "src")}
    for key in ("litres", "percent"):
        if key == "litres" and not _same_source(base.get("src"), last.get("src")):
            continue
        value, current = _num(last.get(key)), _num(low.get(key))
        if value is not None and (current is None or value < current):
            low[key] = value
    return low


def _refuel(base: Mapping[str, Any], reading: Mapping[str, Any]) -> dict[str, Any] | None:
    """The refuel between ``base`` and ``reading``, or ``None`` for none.

    Either signal rising past its threshold is a refuel. The refuel keeps a
    signal's before and after only where that signal saw the fill.
    """

    rise_l = (
        _rise(base.get("litres"), reading["litres"])
        if _same_source(base.get("src"), reading["src"])
        else None
    )
    rise_pct = _rise(base.get("percent"), reading["percent"])
    if not (
        (rise_l is not None and rise_l >= REFUEL_MIN_LITRES)
        or (rise_pct is not None and rise_pct >= REFUEL_MIN_PERCENT)
    ):
        return None
    saw_l = rise_l is not None and rise_l >= SAW_FILL_LITRES
    saw_pct = rise_pct is not None and rise_pct >= SAW_FILL_PERCENT
    return {
        "t": reading["t"],
        "km": reading["km"],
        "km_before": _num(base.get("km")),
        "before_l": _num(base.get("litres")) if saw_l else None,
        "after_l": reading["litres"] if saw_l else None,
        "src": reading["src"] if saw_l else None,
        "before_pct": _num(base.get("percent")) if saw_pct else None,
        "after_pct": reading["percent"] if saw_pct else None,
    }


def _rise(before: Any, after: float | None) -> float | None:
    start = _num(before)
    if start is None or after is None:
        return None
    return after - start


def _settles(refuels: list[dict[str, Any]], reading: dict[str, Any], when: datetime) -> bool:
    """Raise the newest refuel's "after" level if this reading is its settling.

    Only a signal the refuel kept: litres that missed the fill stay missing,
    and litres from the other source are not this tank's.
    """

    if not refuels:
        return False
    newest = refuels[-1]
    at = parse_time(newest.get("t"))
    if at is None or when - at > SETTLE:
        return False
    km, refuel_km = _num(reading["km"]), _num(newest.get("km"))
    if km is not None and refuel_km is not None and km - refuel_km > SETTLE_KM:
        return False
    for key, field in (("litres", "after_l"), ("percent", "after_pct")):
        if key == "litres" and not _same_source(newest.get("src"), reading["src"]):
            continue
        value = _num(reading[key])
        current = _num(newest.get(field))
        if value is not None and current is not None and value > current:
            newest[field] = value
    return True


def set_cost(log: Mapping[str, Any], refuel: str, cost: dict[str, Any] | None) -> bool:
    """Enter what the refuel logged at ``refuel`` cost, or take it back (D#579).

    ``False`` when the log holds no such refuel. Its time names it: settling
    raises the level after a fill, never moves its stamp.
    """

    for entry in log.get("refuels") or []:
        if isinstance(entry, dict) and entry.get("t") == refuel:
            if cost is None:
                entry.pop("cost", None)
            else:
                entry["cost"] = cost
            return True
    return False


def _cost(refuel: Mapping[str, Any], added_l: float | None) -> dict[str, Any]:
    """The refuel's cost as entered, and per liter where the liters are known."""

    cost = refuel.get("cost")
    amount = _num(cost.get("amount")) if isinstance(cost, dict) else None
    if amount is None:
        return {"cost": None, "cost_per_l": None}
    per_l = round(amount / added_l, 3) if added_l is not None and added_l > 0 else None
    return {"cost": cost, "cost_per_l": per_l}


def windows(log: Mapping[str, Any], *, hybrid: bool = False) -> list[dict[str, Any]]:
    """Consumption between consecutive refuels, oldest first.

    Only windows that can be measured in litres, cover :data:`MIN_WINDOW_KM`
    and come out plausible are returned; on a plug-in hybrid (``hybrid``) no
    figure is too low.
    """

    refuels = [r for r in (log.get("refuels") or []) if isinstance(r, dict)]
    out: list[dict[str, Any]] = []
    for start, end in zip(refuels, refuels[1:], strict=False):
        km_end = end.get("km_before") if end.get("km_before") is not None else end.get("km")
        window = _window(
            start, end.get("before_l"), km_end, end.get("t"), end.get("src"), hybrid=hybrid
        )
        if window is not None:
            out.append(window)
    return out


def _window(
    start: Mapping[str, Any],
    litres_now: Any,
    km_now: Any,
    until: Any,
    source: Any,
    *,
    hybrid: bool = False,
) -> dict[str, Any] | None:
    if not _same_source(start.get("src"), source):
        return None
    after, before = _num(start.get("after_l")), _num(litres_now)
    km_from, km_to = _num(start.get("km")), _num(km_now)
    if after is None or before is None or km_from is None or km_to is None:
        return None
    km = km_to - km_from
    used = after - before
    if km < MIN_WINDOW_KM or used <= 0:
        return None
    rate = used / km * 100.0
    if rate > MAX_L_PER_100KM or (not hybrid and rate < MIN_L_PER_100KM):
        return None
    return {
        "from": start.get("t"),
        "to": until,
        "km": round(km, 1),
        "litres": round(used, 1),
        "l_per_100km": round(rate, 1),
    }


def report(log: Mapping[str, Any], now: datetime, *, hybrid: bool = False) -> dict[str, Any]:
    """Everything the Fuel view shows, newest refuel first.

    ``average`` covers the measurable windows of the last :data:`AVERAGE_DAYS`,
    as total litres over total kilometres -- a long window weighs what it
    drove, not one vote each. ``since_refuel`` is the open window since the
    newest refuel, given a figure only once it is as long as a closed one must be.
    """

    refuels = [r for r in (log.get("refuels") or []) if isinstance(r, dict)]
    closed = windows(log, hybrid=hybrid)
    by_end = {window["to"]: window for window in closed}

    listed = []
    for refuel in reversed(refuels):
        added_l = _rise(refuel.get("before_l"), _num(refuel.get("after_l")))
        added_pct = _rise(refuel.get("before_pct"), _num(refuel.get("after_pct")))
        window = by_end.get(refuel.get("t"))
        listed.append(
            {
                "t": refuel.get("t"),
                "km": refuel.get("km"),
                "added_l": round(added_l, 1) if added_l is not None else None,
                "added_percent": round(added_pct, 1) if added_pct is not None else None,
                "after_l": refuel.get("after_l"),
                "after_percent": refuel.get("after_pct"),
                # The consumption of the window this refuel closed.
                "l_per_100km": window["l_per_100km"] if window else None,
                "window_km": window["km"] if window else None,
                "window_from": window["from"] if window else None,
                **_cost(refuel, added_l),
            }
        )

    cutoff = now - timedelta(days=AVERAGE_DAYS)
    recent = [w for w in closed if (parse_time(w["to"]) or now) >= cutoff]
    average = None
    if recent:
        km = sum(w["km"] for w in recent)
        litres = sum(w["litres"] for w in recent)
        average = {
            "l_per_100km": round(litres / km * 100.0, 1),
            "km": round(km, 1),
            "litres": round(litres, 1),
            "windows": len(recent),
        }

    since = None
    last = log.get("last") if isinstance(log.get("last"), dict) else None
    if refuels and last:
        newest = refuels[-1]
        km_from, km_to = _num(newest.get("km")), _num(last.get("km"))
        after, current = _num(newest.get("after_l")), _num(last.get("litres"))
        if not _same_source(newest.get("src"), last.get("src")):
            current = None
        since = {
            "km": (
                round(km_to - km_from, 1) if km_from is not None and km_to is not None else None
            ),
            "litres": (
                round(after - current, 1) if after is not None and current is not None else None
            ),
            "l_per_100km": None,
        }
        open_window = _window(
            newest,
            last.get("litres"),
            last.get("km"),
            last.get("t"),
            last.get("src"),
            hybrid=hybrid,
        )
        if open_window is not None:
            since["l_per_100km"] = open_window["l_per_100km"]

    return {
        "refuels": listed,
        "average": average,
        "since_refuel": since,
        # The reading as the service has always shown it; the source and the
        # stop's lowest level are the log's own bookkeeping.
        "last": {k: v for k, v in last.items() if k not in ("src", "low")} if last else None,
    }
