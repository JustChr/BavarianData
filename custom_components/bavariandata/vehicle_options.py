"""Settings a car can hold for itself, stored in the config entry's options.

An account can hold several cars, and some settings describe a car rather than
the house: how its trips are detected and filed, which wallbox meter measures
its charging and how lossy its charger is, whether it is published to evcc
and whether its whole stream is shared.
Those live per VIN (see ``OPTION_VEHICLES``)::

    {"vehicles": {VIN: {key: value, ...}}, <account-wide keys>...}

The keys come in groups -- one per Configure screen -- and a group is stored
whole: a car either has all of a group's settings of its own or none of them,
in which case the account-wide keys apply. Nothing is inherited key by key, so
what a screen shows for a car is exactly what applies to it. Only an account
with more than one car stores most groups per car; a single-car account keeps
editing the account-wide keys, so a car added later starts from the settings
already in use. What must not follow a car added later (a lease, an ABRP
token, seats, and publishing it to an MQTT broker, VIN in the topic) is always
the car's own.

No Home Assistant imports: the rules are unit-tested directly.
"""

from __future__ import annotations

from typing import Any
from collections.abc import Mapping

from .const import (
    OPTION_ABRP_ENABLED,
    OPTION_ABRP_POSITION,
    OPTION_ABRP_TOKEN,
    OPTION_SPRITMONITOR_ENABLED,
    OPTION_SPRITMONITOR_FUELSORT,
    OPTION_SPRITMONITOR_LABEL,
    OPTION_SPRITMONITOR_SINCE,
    OPTION_SPRITMONITOR_TANK,
    OPTION_SPRITMONITOR_TOKEN,
    OPTION_SPRITMONITOR_TRIP_UNIT,
    OPTION_SPRITMONITOR_VEHICLE,
    OPTION_BATTERY_NOMINAL_KWH,
    OPTION_BRIDGE_ENABLED,
    OPTION_BRIDGE_STREAM,
    OPTION_CHARGING_LOSS_PERCENT,
    OPTION_CONFIGURATOR_UPHOLSTERY,
    OPTION_FUEL_TANK_L,
    OPTION_GRID_ENERGY_ENTITY,
    OPTION_MILEAGE_ALLOWANCE_KM,
    OPTION_MILEAGE_END,
    OPTION_MILEAGE_EXTRA_PRICE,
    OPTION_MILEAGE_KIND,
    OPTION_MILEAGE_START,
    OPTION_MILEAGE_START_KM,
    OPTION_MILEAGE_TOLERANCE_KM,
    OPTION_MILEAGE_UNUSED_REFUND,
    OPTION_TRIP_COMMUTE_GAP,
    OPTION_TRIP_DEFAULT_CLASS,
    OPTION_TRIP_DETECTION,
    OPTION_TRIP_PHONE_IN_CAR,
    OPTION_TRIP_PHONE_IN_CAR_2,
    OPTION_TRIP_PHONE_TRACKER,
    OPTION_TRIP_PHONE_TRACKER_2,
    OPTION_TRIP_TRACK,
    OPTION_TRIP_WORK_ZONE,
    OPTION_VEHICLES,
)

# The groups, in the order their screen shows them.
TRIP_OPTIONS = (
    OPTION_TRIP_WORK_ZONE,
    OPTION_TRIP_DEFAULT_CLASS,
    OPTION_TRIP_COMMUTE_GAP,
    OPTION_TRIP_DETECTION,
    OPTION_TRIP_TRACK,
    # On a follow-up screen of Trips's own, shown only to a car that records
    # its route from end-of-trip reports; still one group with the rest.
    OPTION_TRIP_PHONE_TRACKER,
    OPTION_TRIP_PHONE_IN_CAR,
    OPTION_TRIP_PHONE_TRACKER_2,
    OPTION_TRIP_PHONE_IN_CAR_2,
)
CHARGING_OPTIONS = (OPTION_GRID_ENERGY_ENTITY, OPTION_CHARGING_LOSS_PERCENT)
# Always stored under the car, like the ABRP settings: a car added later is not
# published to the broker (its VIN in the topic) until someone switches it on
# (``bridge_values``). Releases before 0.9.38 kept them account-wide on a
# single-car account; ``bridge_moved_to_cars`` moves them once.
BRIDGE_OPTIONS = (OPTION_BRIDGE_ENABLED, OPTION_BRIDGE_STREAM)
# Unlike the groups above, always stored under the car -- even on a single-car
# account -- and never read from account-wide keys: a lease belongs to one car,
# and a car added later must not inherit it (``mileage_values``).
MILEAGE_OPTIONS = (
    OPTION_MILEAGE_KIND,
    OPTION_MILEAGE_START,
    OPTION_MILEAGE_END,
    OPTION_MILEAGE_ALLOWANCE_KM,
    OPTION_MILEAGE_START_KM,
    OPTION_MILEAGE_EXTRA_PRICE,
    OPTION_MILEAGE_UNUSED_REFUND,
    OPTION_MILEAGE_TOLERANCE_KM,
)
# Always stored under the car, like the mileage allowance: the token belongs to
# the car saved in the ABRP app (``abrp_values``).
ABRP_OPTIONS = (OPTION_ABRP_ENABLED, OPTION_ABRP_TOKEN, OPTION_ABRP_POSITION)
# Always stored under the car, for the same reason: the token and the logbook
# vehicle belong to one car (``spritmonitor_values``).
SPRITMONITOR_OPTIONS = (
    OPTION_SPRITMONITOR_ENABLED,
    OPTION_SPRITMONITOR_TOKEN,
    OPTION_SPRITMONITOR_VEHICLE,
    OPTION_SPRITMONITOR_TANK,
    OPTION_SPRITMONITOR_FUELSORT,
    OPTION_SPRITMONITOR_TRIP_UNIT,
    OPTION_SPRITMONITOR_LABEL,
    OPTION_SPRITMONITOR_SINCE,
)
# Always stored under the car too: seats belong to one car, and a car added
# later starts from BMW's default, not another car's (``upholstery_for``).
UPHOLSTERY_OPTIONS = (OPTION_CONFIGURATOR_UPHOLSTERY,)
# What a car doesn't send about itself (Configure -> Your car -> Car details):
# facts about one car, so always its own (``car_details``).
CAR_DETAILS_OPTIONS = (OPTION_BATTERY_NOMINAL_KWH, OPTION_FUEL_TANK_L)

# Entity selectors: Home Assistant leaves a cleared one out of the submitted
# data altogether, so its absence means "none", not "unchanged".
_CLEARABLE = frozenset(
    {
        OPTION_TRIP_WORK_ZONE,
        OPTION_TRIP_PHONE_TRACKER,
        OPTION_TRIP_PHONE_IN_CAR,
        OPTION_TRIP_PHONE_TRACKER_2,
        OPTION_TRIP_PHONE_IN_CAR_2,
        OPTION_GRID_ENERGY_ENTITY,
    }
)


def _vehicles(options: Mapping[str, Any]) -> Mapping[str, Any]:
    vehicles = options.get(OPTION_VEHICLES)
    return vehicles if isinstance(vehicles, Mapping) else {}


def own_values(
    options: Mapping[str, Any], vin: str | None, keys: tuple[str, ...]
) -> dict[str, Any] | None:
    """The car's own values for one group, or ``None`` if it has none."""

    own = _vehicles(options).get(vin) if vin else None
    if not isinstance(own, Mapping) or not any(key in own for key in keys):
        return None
    return {key: own[key] for key in keys if key in own}


def values_for(
    options: Mapping[str, Any], vin: str | None, keys: tuple[str, ...]
) -> dict[str, Any]:
    """The values of one group in force for ``vin`` (what its screen shows)."""

    own = own_values(options, vin, keys)
    if own is not None:
        return own
    return {key: options[key] for key in keys if key in options}


def cars_with_own(options: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """Each car with values of its own for one group, by VIN."""

    found = {}
    for vin in _vehicles(options):
        own = own_values(options, vin, keys)
        if own is not None:
            found[vin] = own
    return found


def store_values(
    options: Mapping[str, Any],
    values: Mapping[str, Any],
    keys: tuple[str, ...],
    *,
    vin: str | None,
    per_vehicle: bool,
) -> dict[str, Any]:
    """New options with one screen's per-car values stored.

    ``per_vehicle`` is set when the account has more than one car: the group
    then goes under that car alone, whole, next to whatever other groups the
    car holds. Otherwise the values are the account-wide keys, and a copy of the
    group the one car may still carry from a time the account had two is
    dropped -- it would silently outrank what was just saved.
    """

    updated = dict(options)
    picked = {key: values[key] for key in keys if key in values}
    for key in _CLEARABLE.intersection(keys):
        picked.setdefault(key, None)
    vehicles = {vin_: dict(own) for vin_, own in _vehicles(updated).items()}
    if per_vehicle and vin:
        own = {key: value for key, value in vehicles.get(vin, {}).items() if key not in keys}
        vehicles[vin] = {**own, **picked}
    else:
        updated.update(picked)
        if vin and vin in vehicles:
            rest = {key: value for key, value in vehicles[vin].items() if key not in keys}
            if rest:
                vehicles[vin] = rest
            else:
                del vehicles[vin]
    if vehicles:
        updated[OPTION_VEHICLES] = vehicles
    else:
        updated.pop(OPTION_VEHICLES, None)
    return updated


def mileage_values(options: Mapping[str, Any], vin: str | None) -> dict[str, Any]:
    """The car's own mileage allowance; empty when it has none."""

    return own_values(options, vin, MILEAGE_OPTIONS) or {}


_LEASE_TERMS = (
    OPTION_MILEAGE_EXTRA_PRICE,
    OPTION_MILEAGE_UNUSED_REFUND,
    OPTION_MILEAGE_TOLERANCE_KM,
)


def store_mileage(
    options: Mapping[str, Any], vin: str, values: Mapping[str, Any]
) -> dict[str, Any]:
    """New options with the car's mileage allowance replaced by ``values``.

    The whole group is rewritten, so a key the new kind does not use (a lease's
    end date after switching to a yearly limit) does not linger.
    """

    if values.get(OPTION_MILEAGE_KIND) in (None, "none"):
        # No allowance: the car keeps no mileage keys at all.
        return _without_group(options, vin, MILEAGE_OPTIONS)
    picked = {key: values.get(key) for key in MILEAGE_OPTIONS}
    # A lease's terms for km over or under are optional: unset, not stored.
    for key in _LEASE_TERMS:
        if picked[key] is None:
            del picked[key]
    return store_values(options, picked, MILEAGE_OPTIONS, vin=vin, per_vehicle=True)


def _without_group(options: Mapping[str, Any], vin: str, keys: tuple[str, ...]) -> dict[str, Any]:
    """New options in which ``vin`` holds none of ``keys`` (and nothing, if that was all)."""

    updated = dict(options)
    vehicles = {vin_: dict(own) for vin_, own in _vehicles(updated).items()}
    rest = {k: v for k, v in vehicles.get(vin, {}).items() if k not in keys}
    if rest:
        vehicles[vin] = rest
    else:
        vehicles.pop(vin, None)
    if vehicles:
        updated[OPTION_VEHICLES] = vehicles
    else:
        updated.pop(OPTION_VEHICLES, None)
    return updated


def upholstery_for(options: Mapping[str, Any], vin: str | None) -> str | None:
    """The upholstery code the car's configurator picture is drawn in, or None for BMW's default."""

    value = (own_values(options, vin, UPHOLSTERY_OPTIONS) or {}).get(OPTION_CONFIGURATOR_UPHOLSTERY)
    return value if isinstance(value, str) and value else None


def store_upholstery(options: Mapping[str, Any], vin: str, code: str | None) -> dict[str, Any]:
    """New options with the car's upholstery set to ``code``; None returns it to BMW's default."""

    if not code:
        return _without_group(options, vin, UPHOLSTERY_OPTIONS)
    picked = {OPTION_CONFIGURATOR_UPHOLSTERY: code}
    return store_values(options, picked, UPHOLSTERY_OPTIONS, vin=vin, per_vehicle=True)


def _positive(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value > 0 else None


def car_details(options: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    """Every car's own details (battery size, tank size), by VIN; only real sizes."""

    found: dict[str, dict[str, float]] = {}
    for vin, own in cars_with_own(options, CAR_DETAILS_OPTIONS).items():
        sizes = {key: size for key in own if (size := _positive(own[key])) is not None}
        if sizes:
            found[vin] = sizes
    return found


def store_car_details(
    options: Mapping[str, Any], vin: str, values: Mapping[str, Any]
) -> dict[str, Any]:
    """New options with the car's details replaced by ``values`` (empty ones dropped)."""

    picked = {
        key: size for key in CAR_DETAILS_OPTIONS if (size := _positive(values.get(key))) is not None
    }
    if not picked:
        return _without_group(options, vin, CAR_DETAILS_OPTIONS)
    without = _without_group(options, vin, CAR_DETAILS_OPTIONS)
    return store_values(without, picked, CAR_DETAILS_OPTIONS, vin=vin, per_vehicle=True)


def own_battery_size(entered: Any, car_size: float | None) -> float | None:
    """The battery size worth keeping as the owner's, or ``None`` (#472).

    The Car details field is filled in with the car's own size, so one that
    still matches it (to the field's 0.1 kWh) is the car's, not the owner's:
    keeping it would pin today's figure and hide the car's if it changes.
    """

    size = _positive(entered)
    if size is not None and car_size is not None and abs(size - car_size) < 0.05:
        return None
    return size


def abrp_values(options: Mapping[str, Any], vin: str | None) -> dict[str, Any]:
    """The car's own ABRP settings; empty when it has none."""

    return own_values(options, vin, ABRP_OPTIONS) or {}


def bridge_values(options: Mapping[str, Any], vin: str | None) -> dict[str, Any]:
    """The car's own MQTT bridge switches; empty (off) when it has none."""

    return own_values(options, vin, BRIDGE_OPTIONS) or {}


def store_bridge(options: Mapping[str, Any], vin: str, values: Mapping[str, Any]) -> dict[str, Any]:
    """New options with the car's MQTT bridge switches replaced by ``values``."""

    picked = {key: bool(values.get(key)) for key in BRIDGE_OPTIONS}
    return store_values(options, picked, BRIDGE_OPTIONS, vin=vin, per_vehicle=True)


def bridge_moved_to_cars(options: Mapping[str, Any], vins: list[str]) -> dict[str, Any] | None:
    """Options with the account-wide bridge switches moved onto ``vins``, once.

    Each car the account has now keeps publishing exactly as before: one with
    switches of its own keeps them, every other one gets the account-wide
    values. Then the account-wide keys go, so a car added later starts off.
    ``None`` when there is nothing to move, or no car to move it to (then the
    keys stay, rather than switching publishing off for a car not yet known).
    """

    account = {key: options[key] for key in BRIDGE_OPTIONS if key in options}
    if not account or not vins:
        return None
    updated = {key: value for key, value in options.items() if key not in BRIDGE_OPTIONS}
    for vin in vins:
        if own_values(updated, vin, BRIDGE_OPTIONS) is None:
            picked = {key: bool(account.get(key)) for key in BRIDGE_OPTIONS}
            updated = store_values(updated, picked, BRIDGE_OPTIONS, vin=vin, per_vehicle=True)
    return updated


def store_abrp(options: Mapping[str, Any], vin: str, values: Mapping[str, Any]) -> dict[str, Any]:
    """New options with the car's ABRP settings replaced by ``values``."""

    picked = {key: values.get(key) for key in ABRP_OPTIONS}
    return store_values(options, picked, ABRP_OPTIONS, vin=vin, per_vehicle=True)


def spritmonitor_values(options: Mapping[str, Any], vin: str | None) -> dict[str, Any]:
    """The car's own Spritmonitor settings; empty when it has none."""

    return own_values(options, vin, SPRITMONITOR_OPTIONS) or {}


def store_spritmonitor(
    options: Mapping[str, Any], vin: str, values: Mapping[str, Any]
) -> dict[str, Any]:
    """New options with the car's Spritmonitor settings replaced by ``values``."""

    picked = {key: values.get(key) for key in SPRITMONITOR_OPTIONS}
    return store_values(options, picked, SPRITMONITOR_OPTIONS, vin=vin, per_vehicle=True)


def mileage_allowances(options: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Every car's own mileage allowance, by VIN (cars without one left out)."""

    return cars_with_own(options, MILEAGE_OPTIONS)


def without_vehicle(options: Mapping[str, Any], vin: str) -> dict[str, Any]:
    """The options without anything ``vin`` holds for itself (its device was deleted)."""

    updated = dict(options)
    vehicles = dict(_vehicles(options))
    if vehicles.pop(vin, None) is None:
        return updated
    if vehicles:
        updated[OPTION_VEHICLES] = vehicles
    else:
        updated.pop(OPTION_VEHICLES, None)
    return updated
