"""Canonical measurement units, shared by the runtime and the catalogue pipeline.

BMW spells the same unit differently depending on where you read it. The
catalogue export writes ``percent``, ``Celsius``, ``degrees`` and ``l``; the live
MQTT payload for the same car writes ``kpa`` and ``degrees``. Both have to land
on one Home Assistant symbol, or one measurement ends up with two identities.

This table is the single source for both sides, loaded by
``tools/generate_metadata.py`` the way ``keys.py`` and ``catalogue_enums.py``
already are. It is one table on purpose: there used to be two, the pipeline's
with 24 entries and the runtime's with one, so ``kpa`` off the stream stayed
``kpa`` all the way to the entity while the catalogue's ``kPa`` did not.

Why this matters past cosmetics: the pipeline decides a descriptor's device class
and state class by matching the canonical string *exactly*
(``generate_metadata.device_and_state_class``). A unit it does not recognise is
passed through unchanged and matches nothing, so a catalogue export that spelled
kPa as ``kpa`` would quietly turn eight tyre-pressure sensors into unclassified
ones -- no pressure device class, no unit conversion and, because the state class
goes with it, no long-term statistics. Same shape as issue #6, where a substring
match decided what an entity was. So an unknown unit is *reported* rather than
guessed at: ``is_known`` is what the generator and the tests check, and adding a
unit here is the deliberate act of deciding what it means.
"""

from __future__ import annotations

import math
from typing import Any, cast
from collections.abc import Iterable, Mapping

# Every unit symbol the project emits. Anything reaching an entity or the
# metadata registry is one of these -- or an unrecognised string that survived
# pass-through, which the tests are there to prevent.
CANONICAL_UNITS: frozenset[str] = frozenset(
    {
        "%",
        "°",
        "°C",
        "km",
        "km/h",
        "kW",
        "kWh",
        "W",
        "V",
        "A",
        "kPa",
        "L",
        "gal",
        "m",
        "min",
        "s",
        "h",
        "weeks",
        "months",
        "stars",
        # Electric consumption, as Home Assistant spells it. BMW streams the
        # car's average as ``kWh/100km`` (an i4 M60's capture).
        "kWh/100km",
        "km/kWh",
        "mi/kWh",
    }
)

# Spellings BMW actually uses, mapped onto the symbol above. Case variants do
# not need an entry -- see the fold index below.
UNIT_ALIASES: dict[str, str] = {
    # Catalogue export.
    "percent": "%",
    "celsius": "°C",
    "degrees": "°",
    "l": "L",
    "liter": "L",
    "liters": "L",
    "litre": "L",
    "litres": "L",
    # The catalogue documents the tank in "litres or gallons". Only the litre
    # spelling has been seen (an F87 M2 streams ``l``); these cover the other
    # half without guessing past Home Assistant's own symbols.
    "gallon": "gal",
    "gallons": "gal",
    # Stream payload. Observed live on a G42 and an iX (1,034 arrivals of
    # ``kpa`` while the catalogue for the same descriptors says ``kPa``).
    "kpa": "kPa",
}

# A distance BMW reports in miles. Seen on a UK iX1 (issue #62): one range
# descriptor arrived as ``miles`` while its neighbours stayed ``km``, so the car
# decides per descriptor. Everything downstream -- the catalogue's unit, the
# trips, the ledger, the card -- speaks kilometres.
MILE_UNITS: frozenset[str] = frozenset({"mi", "mile", "miles"})
KM_PER_MILE = 1.609344

# Unit fields that mean "this reading has no unit". BMW uses all three.
NO_UNIT_TOKENS: frozenset[str] = frozenset({"", "-", "null"})


def _fold_index() -> dict[str, str]:
    """Case-insensitive lookup, built only where case cannot be load-bearing.

    Folding is what lets ``kpa``/``KPA``/``Celsius`` resolve without an entry
    each. It is built per-unit rather than applied blanket, because case *is*
    meaningful in unit symbols -- mW and MW differ by a factor of a billion. If a
    variant and a canonical unit ever fold to the same string with different
    meanings, that key is dropped and both must be spelled out exactly. Nothing
    in the current table collides; the guard is for the one that gets added
    later.
    """

    index: dict[str, str] = {}
    ambiguous = set()
    for variant, canonical in (
        *((unit, unit) for unit in CANONICAL_UNITS),
        *UNIT_ALIASES.items(),
    ):
        key = variant.casefold()
        if key in index and index[key] != canonical:
            ambiguous.add(key)
        index[key] = canonical
    for key in ambiguous:
        del index[key]
    return index


_FOLDED = _fold_index()


def normalize_unit(unit: str | None) -> str | None:
    """Return the canonical symbol for a raw BMW unit string.

    ``None`` for anything that means "no unit". An *unrecognised* unit is passed
    through unchanged rather than dropped: it is still the best label the car
    gave us, and blanking it would strip the unit off the 37 descriptors whose
    entity unit comes from the payload. Use :func:`is_known` to tell the two
    apart -- pass-through is a gap in this table, not a result.
    """

    if not isinstance(unit, str):
        return unit

    stripped = unit.strip()
    if not stripped or stripped.casefold() in NO_UNIT_TOKENS:
        return None
    if stripped in CANONICAL_UNITS:
        return stripped
    mapped = UNIT_ALIASES.get(stripped)
    if mapped is not None:
        return mapped
    folded = _FOLDED.get(stripped.casefold())
    if folded is not None:
        return folded
    return stripped


def is_known(unit: str | None) -> bool:
    """Whether this table recognises ``unit`` (including as "no unit")."""

    canonical = normalize_unit(unit)
    return canonical is None or canonical in CANONICAL_UNITS


def miles_to_km(value: Any, unit: str | None) -> tuple[Any, str | None]:
    """Convert a reading the car sent in miles to kilometres.

    When ``unit``, trimmed and case-folded, is in :data:`MILE_UNITS` and
    ``value`` is a finite number, returns the distance in kilometres, rounded
    to three decimal places, with the unit ``"km"``. The number may arrive as
    text: the stream sends ``21295.0``, but a REST answer carries
    ``"21295.0"``.

    Any other reading is returned unchanged as ``(value, unit)``, so callers
    can pass every reading through without checking it first.
    """

    if not (isinstance(unit, str) and unit.strip().casefold() in MILE_UNITS):
        return value, unit
    if not isinstance(value, (int, float, str)) or isinstance(value, bool):
        return value, unit
    try:
        number = float(value)  # may return inf, -inf, nan
    except ValueError:
        return value, unit
    if not math.isfinite(number):  # check not inf, -inf, nan etc
        return value, unit
    return round(number * KM_PER_MILE, 3), "km"


# The car's own display setting for distances, newest descriptor first. BMW
# spells the values ``km``/``miles`` in one and ``kilometers``/``miles`` in the
# other.
DESC_DISPLAY_DISTANCE = (
    "vehicle.cabin.infotainment.displayUnit.distance",
    "vehicle.cabin.infotainment.hmi.distanceUnit",
)
_KM_UNITS: frozenset[str] = frozenset({"km", "kilometer", "kilometers", "kilometre", "kilometres"})


def _mi_or_km(unit: Any) -> str | None:
    if not isinstance(unit, str):
        return None
    folded = unit.strip().casefold()
    if folded in MILE_UNITS:
        return "mi"
    if folded in _KM_UNITS:
        return "km"
    return None


def distance_unit(
    sensor_units: Iterable[Any], car_setting: Any, system_unit: Any, choice: Any = None
) -> str:
    """``"mi"`` or ``"km"``: the unit a car's distances are entered and shown in.

    0. The account's Units setting, when it names one (``choice``); "auto" or
       nothing goes on down this list.
    1. The unit the car's distance sensors are displayed in, odometer first. A
       UK install keeps Home Assistant's metric unit system (Celsius, litres)
       and switches the distance sensors to miles, so this is the user's own
       choice for this car.
    2. The car's own display setting (:data:`DESC_DISPLAY_DISTANCE`), when the
       car streams it.
    3. Home Assistant's unit system: miles only for US customary.

    Settings screens, the service calendar and the card all follow this order
    (the card's ``_lengthUnit`` mirrors it in JavaScript), so a distance is
    never typed in one unit and stored as another (issue #126).
    """

    if choice in ("km", "mi"):
        return cast(str, choice)
    for unit in sensor_units:
        found = _mi_or_km(unit)
        if found:
            return found
    return _mi_or_km(car_setting) or ("mi" if _mi_or_km(system_unit) == "mi" else "km")


# The account's Units setting (Configure -> Units): one choice per quantity,
# "auto" unless the user named a unit. The first value of each is the default.
UNIT_CHOICES: dict[str, tuple[str, ...]] = {
    "distance": ("auto", "km", "mi"),
    "fuel": ("auto", "l", "km_l", "l_mpg_uk", "gal_us"),
    # Automatic is kWh per 100 of the distance unit; the other two are the
    # inverse, distance per kWh (higher is better). Never chosen automatically.
    "electric": ("auto", "km_kwh", "mi_kwh"),
    "temperature": ("auto", "c", "f"),
    "pressure": ("auto", "bar", "kpa", "psi"),
}


def unit_choices(stored: Mapping[str, Any]) -> dict[str, str]:
    """``{"distance": ..., "fuel": ..., ...}`` from options keyed ``unit_<quantity>``.

    Anything missing or unknown reads as "auto", so an older entry, or a value
    a later version removed, falls back to the automatic rules.
    """

    choices = {}
    for quantity, allowed in UNIT_CHOICES.items():
        value = stored.get(f"unit_{quantity}")
        choices[quantity] = value if value in allowed else allowed[0]
    return choices


def fuel_unit(choice: Any, distance: str, system_unit: Any) -> str:
    """``"l"``, ``"km_l"``, ``"l_mpg_uk"`` or ``"gal_us"``: how fuel and consumption show.

    An explicit choice wins; ``"km_l"`` (litres, consumption as km/l) is never
    chosen automatically. Automatic follows the distance: US customary means US
    gallons and US mpg; a car in miles on a metric install (the UK) buys litres
    but rates them in imperial mpg, as its own display does; everything else is
    litres and l/100 km.
    """

    if choice in UNIT_CHOICES["fuel"][1:]:
        return cast(str, choice)
    if _mi_or_km(system_unit) == "mi":
        return "gal_us"
    return "l_mpg_uk" if distance == "mi" else "l"


def consumption_unit(choice: Any, distance: str) -> str:
    """``"100km"``, ``"100mi"``, ``"km_kwh"`` or ``"mi_kwh"``: how electric consumption shows.

    An explicit choice (distance per kWh) wins; Automatic is kWh per 100 of the
    car's distance unit, the rule from before the setting existed. Display only:
    every consumption is recorded and computed in kWh/100 km.
    """

    if choice in UNIT_CHOICES["electric"][1:]:
        return cast(str, choice)
    return "100mi" if distance == "mi" else "100km"


CONSUMPTION_LABELS: dict[str, str] = {
    "100km": "kWh/100 km",
    "100mi": "kWh/100 mi",
    "km_kwh": "km/kWh",
    "mi_kwh": "mi/kWh",
}


def consumption_in(kwh_per_100km: Any, unit: str) -> float | None:
    """A consumption recorded in kWh/100 km, as a number in ``unit``.

    Per 100 mi grows by the mile's length. Distance per kWh is the inverse, so
    none at all (or a negative) has nothing to show and comes back ``None``.
    """

    if kwh_per_100km is None or isinstance(kwh_per_100km, bool):
        return None
    try:
        value = float(kwh_per_100km)
    except TypeError, ValueError:
        return None
    if unit in ("km_kwh", "mi_kwh"):
        if value <= 0:
            return None
        km_per_kwh = 100 / value
        return km_per_kwh / KM_PER_MILE if unit == "mi_kwh" else km_per_kwh
    return value * KM_PER_MILE if unit == "100mi" else value


# The display unit an explicit choice gives a sensor of each device class. A
# sensor keeps storing its native unit; Home Assistant converts what it shows
# and keeps its statistics in one unit, so switching never splits a history.
# Home Assistant has no imperial gallon: UK fuel is bought in litres anyway.
_SENSOR_UNITS: dict[str, tuple[str, dict[str, str]]] = {
    "distance": ("distance", {"km": "km", "mi": "mi"}),
    "speed": ("distance", {"km": "km/h", "mi": "mph"}),
    "temperature": ("temperature", {"c": "°C", "f": "°F"}),
    "pressure": ("pressure", {"bar": "bar", "kpa": "kPa", "psi": "psi"}),
    "volume_storage": ("fuel", {"l": "L", "km_l": "L", "l_mpg_uk": "L", "gal_us": "gal"}),
    # Home Assistant has no kWh/100 mi, so Automatic leaves the sensor as sent.
    "energy_distance": ("electric", {"km_kwh": "km/kWh", "mi_kwh": "mi/kWh"}),
}

# A distance sensor follows the setting only when it counts road distance. The
# GPS altitude is a distance in metres too, and in miles it reads 0.11.
_ROAD_UNITS: dict[str, frozenset[str]] = {
    "distance": frozenset({"km", "mi"}),
    "speed": frozenset({"km/h", "mph"}),
}


def sensor_display_unit(
    device_class: Any, choices: Mapping[str, str], native: str | None = None
) -> str | None:
    """The unit a sensor should be shown in, or ``None`` to leave it to Home Assistant.

    ``native`` is the unit the sensor's value arrives in, when known; a distance
    or speed sensor in any other unit than the road's is left alone.
    """

    found = _SENSOR_UNITS.get(device_class) if isinstance(device_class, str) else None
    if found is None:
        return None
    road = _ROAD_UNITS.get(device_class)
    if road is not None and native is not None and native not in road:
        return None
    quantity, units = found
    return units.get(choices.get(quantity, "auto"))


def sensor_unit_update(
    device_class: Any,
    choices: Mapping[str, str],
    current: str | None,
    applied: str | None,
    native: str | None = None,
) -> tuple[str | None, str | None] | None:
    """What to write for one sensor: ``(display unit, our mark)``, or ``None`` for nothing.

    ``current`` is the display unit set on the entity (``None``: Home Assistant's
    default), ``applied`` the one this integration set last, ``native`` the unit
    the value arrives in. An explicit choice sets its unit. Automatic takes back
    only what we set, and leaves a unit the user has picked on the entity since
    then alone.
    """

    wanted = sensor_display_unit(device_class, choices, native)
    if wanted is not None:
        if current == wanted and applied == wanted:
            return None
        return wanted, wanted
    if applied is None:
        return None
    return (None if current == applied else current), None


# The tank's unit when the car gives none. Every car seen sends ``l`` or ``L``
# for ``fuelSystem.remainingFuel``; the catalogue allows gallons, but a car in
# gallons has a unit to say so. Without one, Home Assistant refuses a volume
# with no unit (no statistics, a warning on every update) and the card cannot
# tell litres from anything else.
DEFAULT_FUEL_UNIT = "L"


def entity_unit(device_class: str | None, unit: str | None) -> str | None:
    """The unit an entity should carry for a reading whose unit came off the stream."""

    if unit is None and device_class == "volume_storage":
        return DEFAULT_FUEL_UNIT
    return unit
