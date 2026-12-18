"""What the setup and Configure screens work out, apart from Home Assistant.

``config_flow.py``, ``options_flow.py`` and ``options_cars.py`` build the forms
and apply what is saved; the decisions between are here, where the test suite
runs them (``tests/test_flow_answers.py``): the details shown when BMW refuses
a login, the entry a login becomes, what the activator's report says on screen,
the cars' labels in a picker, the evcc block for every car, which form values
are a car's own, a tariff missing its price, the mileage form's arithmetic and
checks, and the units each car is shown in.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from collections.abc import Iterable, Mapping

from .abrp import SendResult
from .const import (
    OPTION_ABRP_API_KEY,
    OPTION_ABRP_TOKEN,
    OPTION_SPRITMONITOR_ENABLED,
    OPTION_SPRITMONITOR_FUELSORT,
    OPTION_SPRITMONITOR_LABEL,
    OPTION_SPRITMONITOR_SINCE,
    OPTION_SPRITMONITOR_TANK,
    OPTION_SPRITMONITOR_TOKEN,
    OPTION_SPRITMONITOR_TRIP_UNIT,
    OPTION_SPRITMONITOR_VEHICLE,
)
from .spritmonitor import Result as SpritmonitorResult, Target as SpritmonitorTarget
from .const import OPTION_PRICE_ENTITY, OPTION_PRICE_FIXED, OPTION_PRICE_MODE
from .const import OPTION_PRICE_SOLAR, OPTION_PRICE_SOLAR_ENTITY, OPTION_PRICE_SOLAR_MODE
from .const import SOLAR_MODE_IMPORT
from .const import OPTION_TRIP_DETECTION, OPTION_TRIP_TRACK, TRIP_DETECTION_REPORTS
from .history.pricing import MODE_ENTITY, MODE_FIXED, MODE_NONE
from .mileage import (
    KEY_END,
    KEY_EXTRA_PRICE,
    KEY_KIND,
    KEY_PER_YEAR,
    KEY_START,
    KEY_START_KM,
    KEY_TOLERANCE_KM,
    KEY_UNUSED_REFUND,
    KIND_LEASE,
    allowance_settings,
    anniversary,
    parse_date,
    yearly_period,
)
from .service_calendar import KM_PER_MILE
from .units import CONSUMPTION_LABELS

# The section holding the settings every car shares, on a screen with per-car
# settings (Trips, Charging costs, evcc bridge) of an account with two cars.
SHARED_SECTION = "all_vehicles"
# The lease screen's collapsed section: what the contract says about km over
# or under the allowance (#325).
LEASE_COST_SECTION = "lease_costs"

_FUEL_LABELS = {
    "l": "l/100 km",
    "km_l": "km/l",
    "l_mpg_uk": "mpg (UK)",
    "gal_us": "mpg (US)",
}


# --- setup ------------------------------------------------------------------


def auth_error_details(err: Any, requested_scope: str) -> str:
    """The details block on the authorize-failed screen.

    The raw OAuth pieces BMW returned (``device_flow.CardataAuthError``), so the
    user -- or a bug report -- sees what was rejected instead of one opaque line.
    """

    lines = [str(err)]
    if err.status is not None:
        lines.append(f"- HTTP status: {err.status}")
    if err.error_code:
        lines.append(f"- Error code: {err.error_code}")
    if err.error_description:
        lines.append(f"- Description: {err.error_description}")
    if err.correlation_id:
        lines.append(f"- BMW reference: {err.correlation_id}")
    # The scope is the usual culprit behind an `access_denied`, so always show
    # what we asked BMW to grant.
    lines.append(f"- Requested scope: {requested_scope}")
    return "\n".join(lines)


def token_entry_data(client_id: str, tokens: Mapping[str, Any], now: float) -> dict[str, Any]:
    """The config entry's data for a login BMW just granted."""

    return {
        "client_id": client_id,
        "access_token": tokens.get("access_token"),
        "refresh_token": tokens.get("refresh_token"),
        "id_token": tokens.get("id_token"),
        "expires_in": tokens.get("expires_in"),
        "scope": tokens.get("scope"),
        "gcid": tokens.get("gcid"),
        "token_type": tokens.get("token_type"),
        "received_at": now,
    }


def activation_done_placeholders(result: Any) -> dict[str, str]:
    """The activation-done screen's numbers, for a report or none.

    The text works for both outcomes; on a problem, the last reported error
    is an extra line (empty on success).
    """

    total = result.activated_count if result else None
    added = result.added_count if result else None
    ok = bool(result and result.activation_ok)
    error = "" if ok else (result.errors[-1] if result and result.errors else "")
    return {
        "field_count": str(total) if total is not None else "the selected",
        "added_count": str(added) if added is not None else "0",
        "error": f"\n\n⚠️ {error}" if error else "",
    }


def guided_done_placeholders(result: Any) -> dict[str, str]:
    """The last guided screen's numbers: fields turned on, and for which car."""

    count = result.activated_count if result else None
    return {
        "field_count": str(count) if count is not None else "the selected",
        "vehicle": (result.mapped_vehicle_id[:8] + "…")
        if result and result.mapped_vehicle_id
        else "your vehicle",
    }


def in_catalogue_order(labels: Iterable[str], picked: Iterable[str]) -> list[str]:
    """The picked clusters in the catalogue's order, whatever order they were ticked in."""

    chosen = set(picked)
    return [slug for slug in labels if slug in chosen]


def typed_client_id(value: Any) -> str:
    """A client id as typed, trimmed; anything that is not text is none."""

    return value.strip() if isinstance(value, str) else ""


# --- the per-car screens ----------------------------------------------------


def car_labels(named: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """``(vin, label)`` for each car, in name order.

    Two cars of the same model share a name, so a repeated name gets the end
    of its VIN -- the picker must never offer two identical entries.
    """

    named = list(named)
    counts: dict[str, int] = {}
    for _vin, name in named:
        counts[name] = counts.get(name, 0) + 1
    labelled = [(vin, f"{name} (…{vin[-4:]})" if counts[name] > 1 else name) for vin, name in named]
    return sorted(labelled, key=lambda item: item[1].casefold())


def merge_form(
    options: Mapping[str, Any], submitted: Mapping[str, Any], clearable: Iterable[str]
) -> dict[str, Any]:
    """``options`` with a submitted form's values, a cleared field as ``None``.

    Home Assistant leaves a cleared optional field out of what it submits, so
    merging alone kept the old value: a cleared price refilled the form and
    refused every later save, and a removed meter went on being read (F2, F3).
    ``clearable`` names the form's optional fields.
    """

    merged = {**options, **submitted}
    for key in clearable:
        merged[key] = submitted.get(key)
    return merged


def split_shared(
    submitted: Mapping[str, Any], car_keys: tuple[str, ...]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(the car's own values, the shared ones)`` of a submitted form.

    With two cars the shared values arrive in their own section; with one,
    flat beside the car's, and every key that is not the car's is shared.
    """

    car = dict(submitted)
    shared = car.pop(SHARED_SECTION, None)
    if shared is None:
        shared = {key: car.pop(key) for key in list(car) if key not in car_keys}
    return car, shared


def abrp_error(*, enabled: bool, token: str, key: str) -> tuple[str, str] | None:
    """``(field, error)`` for an ABRP form that can't be checked yet, or ``None``.

    Only a car switched on needs a token and a key; switched off, whatever is
    typed is kept for next time.
    """

    if not enabled:
        return None
    if not token:
        return OPTION_ABRP_TOKEN, "abrp_token_missing"
    if not key:
        return OPTION_ABRP_API_KEY, "abrp_key_missing"
    return None


def abrp_check_error(result: SendResult) -> tuple[str, str] | None:
    """``(field, error)`` for what ABRP answered the test send, or ``None``."""

    if result is SendResult.REJECTED:
        return OPTION_ABRP_TOKEN, "abrp_token_rejected"
    if result is SendResult.UNREACHABLE:
        return "base", "abrp_unreachable"
    return None


def spritmonitor_error(*, enabled: bool, token: str) -> tuple[str, str] | None:
    """``(field, error)`` for a Spritmonitor form that can't be checked yet, or ``None``.

    As on the ABRP screen, only a car switched on needs a token; switched off,
    whatever is typed is kept for next time.
    """

    if not enabled:
        return None
    if not token:
        return OPTION_SPRITMONITOR_TOKEN, "spritmonitor_token_missing"
    return None


def spritmonitor_targets_error(
    result: SpritmonitorResult, targets: list[SpritmonitorTarget]
) -> tuple[str, str] | None:
    """``(field, error)`` for what Spritmonitor answered the vehicle lookup, or ``None``."""

    if result is SpritmonitorResult.REJECTED:
        return OPTION_SPRITMONITOR_TOKEN, "spritmonitor_token_rejected"
    if result is SpritmonitorResult.APP_REFUSED:
        return "base", "spritmonitor_app_refused"
    if result is not SpritmonitorResult.OK:
        return "base", "spritmonitor_unreachable"
    if not targets:
        return "base", "spritmonitor_no_electric_tank"
    return None


def spritmonitor_to_store(
    before: Mapping[str, Any],
    *,
    enabled: bool,
    token: str,
    target: SpritmonitorTarget | None,
    now: datetime,
) -> dict[str, Any]:
    """A car's Spritmonitor settings as saved, from what it had and what was picked.

    ``since`` (only charges that end after it are sent) starts when sending is
    switched on and again when the Spritmonitor vehicle changes, so neither sends
    the charges of a time the logbook was not being kept. Switched off, the
    pick is kept for next time and ``since`` goes: switching on again starts
    afresh.
    """

    values = {
        OPTION_SPRITMONITOR_ENABLED: enabled,
        OPTION_SPRITMONITOR_TOKEN: token,
        OPTION_SPRITMONITOR_VEHICLE: before.get(OPTION_SPRITMONITOR_VEHICLE),
        OPTION_SPRITMONITOR_TANK: before.get(OPTION_SPRITMONITOR_TANK),
        OPTION_SPRITMONITOR_FUELSORT: before.get(OPTION_SPRITMONITOR_FUELSORT),
        OPTION_SPRITMONITOR_TRIP_UNIT: before.get(OPTION_SPRITMONITOR_TRIP_UNIT),
        OPTION_SPRITMONITOR_LABEL: before.get(OPTION_SPRITMONITOR_LABEL),
        OPTION_SPRITMONITOR_SINCE: None,
    }
    if not enabled:
        return values
    same = (
        target is not None
        and before.get(OPTION_SPRITMONITOR_VEHICLE) == target.vehicle
        and before.get(OPTION_SPRITMONITOR_TANK) == target.tank
    )
    if target is not None:
        values.update(
            {
                OPTION_SPRITMONITOR_VEHICLE: target.vehicle,
                OPTION_SPRITMONITOR_TANK: target.tank,
                OPTION_SPRITMONITOR_FUELSORT: target.fuelsort,
                OPTION_SPRITMONITOR_TRIP_UNIT: target.trip_unit,
                OPTION_SPRITMONITOR_LABEL: target.label,
            }
        )
    kept = before.get(OPTION_SPRITMONITOR_SINCE)
    if same and before.get(OPTION_SPRITMONITOR_ENABLED) and isinstance(kept, str) and kept:
        values[OPTION_SPRITMONITOR_SINCE] = kept
    else:
        values[OPTION_SPRITMONITOR_SINCE] = now.isoformat()
    return values


def price_error(shared: Mapping[str, Any]) -> str | None:
    """The error a tariff missing its price gets, or ``None``.

    A price filled in under the source *None* is refused too: the screen would
    show a tariff that bills nothing (D#371).
    """

    mode = shared.get(OPTION_PRICE_MODE, MODE_NONE)
    if mode == MODE_NONE and (
        shared.get(OPTION_PRICE_FIXED) is not None or shared.get(OPTION_PRICE_ENTITY)
    ):
        return "price_source_none"
    if mode == MODE_FIXED and shared.get(OPTION_PRICE_FIXED) is None:
        return "price_required"
    if mode == MODE_ENTITY and not shared.get(OPTION_PRICE_ENTITY):
        return "price_entity_required"
    return None


def solar_price_error(values: Mapping[str, Any]) -> str | None:
    """The error a value of own solar missing its source gets, or ``None`` (D#400).

    The same rules as :func:`price_error`: a value filled in under *Import
    price* is refused, because the screen would show one that bills nothing.
    """

    mode = values.get(OPTION_PRICE_SOLAR_MODE, SOLAR_MODE_IMPORT)
    fixed = values.get(OPTION_PRICE_SOLAR)
    entity = values.get(OPTION_PRICE_SOLAR_ENTITY)
    if mode == SOLAR_MODE_IMPORT and (fixed is not None or entity):
        return "solar_source_import"
    if mode == MODE_FIXED and fixed is None:
        return "solar_fixed_required"
    if mode == MODE_ENTITY and not entity:
        return "solar_entity_required"
    return None


def phone_route_follows(values: Mapping[str, Any]) -> bool:
    """True when Trips is followed by the phone screen: a car on end-of-trip
    reports that records its route, and only such a car."""

    return values.get(OPTION_TRIP_DETECTION) == TRIP_DETECTION_REPORTS and bool(
        values.get(OPTION_TRIP_TRACK)
    )


def evcc_vehicles(blocks: list[str]) -> str:
    """Every car's evcc block under one ``vehicles:`` key.

    Repeating the key in a single YAML file is invalid and evcc refuses to
    start on it, so each block after the first loses its own.
    """

    if not blocks:
        return "(no vehicle seen yet -- wait for the first stream message)"
    joined = "\n".join(
        block if index == 0 else block.split("\n", 1)[1] for index, block in enumerate(blocks)
    )
    return joined.strip()


def units_line(cars: Iterable[tuple[str, str, str | None, str | None]]) -> str:
    """What each car is shown in right now: ``i5 eDrive40: mi · kWh/100 mi``.

    ``cars`` holds ``(label, distance unit, fuel unit or None, consumption unit
    or None)``; the fuel unit is left out when no car on the account burns fuel,
    the consumption unit when none has a battery to drive on.
    """

    lines = []
    for label, distance, fuel, electric in cars:
        parts = [distance]
        if fuel is not None:
            parts.append(_FUEL_LABELS[fuel])
        if electric is not None:
            parts.append(CONSUMPTION_LABELS[electric])
        lines.append(f"{label}: {' · '.join(parts)}")
    return "\n".join(lines) or "—"


# --- mileage allowance ------------------------------------------------------


def to_km(value: Any, miles: bool) -> float | None:
    """A distance typed in the car's unit, in km (empty is none)."""

    if value is None or value == "":
        return None
    number = float(value)
    return round(number * KM_PER_MILE if miles else number, 1)


def to_display(km: float | None, miles: bool) -> float | None:
    """A stored km distance, whole, in the car's unit."""

    if km is None:
        return None
    return round(km / KM_PER_MILE if miles else km)


def price_to_km(value: Any, miles: bool) -> float | None:
    """A price typed in cents per distance in the car's unit, stored in the
    currency per km (empty or 0 is none).

    Contracts print it in cents, "20.06 ct/km" (#325); kept in the currency
    so what beta.4 stored still reads the same.
    """

    if value is None or value == "" or not float(value):
        return None
    number = float(value) / 100
    return round(number / KM_PER_MILE if miles else number, 6)


def price_display(per_km: float | None, miles: bool) -> float | None:
    """A stored price per km, in cents per distance in the car's unit."""

    if per_km is None:
        return None
    return round((per_km * KM_PER_MILE if miles else per_km) * 100, 2)


# The hundredth of a currency as a price list writes it. One not listed is
# written "1/100 XYZ", which is clumsy but never wrong.
_CENT_NAMES = {
    "EUR": "ct",
    "USD": "¢",
    "GBP": "p",
    "CHF": "Rp.",
    "SEK": "öre",
    "NOK": "øre",
    "DKK": "øre",
    "PLN": "gr",
    "CZK": "hal",
    "AUD": "c",
    "CAD": "¢",
    "NZD": "c",
}


def cent_unit(currency: str, miles: bool) -> str:
    """The unit the lease's prices are typed in: "ct/km", "p/mi"."""

    code = (currency or "").strip().upper()
    cent = _CENT_NAMES.get(code) or f"1/100 {code or 'EUR'}"
    return f"{cent}/{'mi' if miles else 'km'}"


def mileage_typed(user_input: Mapping[str, Any], miles: bool) -> dict[str, Any]:
    """An allowance form's values as stored: dates as typed, distances in km.

    A lease's terms for km over or under come from their section, prices per km.
    """

    costs = user_input.get(LEASE_COST_SECTION) or {}
    return {
        KEY_START: user_input.get(KEY_START),
        KEY_END: user_input.get(KEY_END),
        KEY_PER_YEAR: to_km(user_input.get(KEY_PER_YEAR), miles),
        KEY_START_KM: to_km(user_input.get(KEY_START_KM), miles),
        KEY_EXTRA_PRICE: price_to_km(costs.get(KEY_EXTRA_PRICE), miles),
        KEY_UNUSED_REFUND: price_to_km(costs.get(KEY_UNUSED_REFUND), miles),
        KEY_TOLERANCE_KM: to_km(costs.get(KEY_TOLERANCE_KM), miles) or None,
    }


def mileage_prefill(values: Mapping[str, Any], kind: str, today: date) -> dict[str, Any]:
    """A fresh form's dates, when the car has none stored for this kind.

    An empty date field reads as today in Home Assistant, which made start and
    end the same day; three years is the usual lease, and the help lines say
    what to change.
    """

    filled = dict(values)
    if not filled.get(KEY_START):
        filled[KEY_START] = today.isoformat()
        if kind == KIND_LEASE:
            filled[KEY_END] = (anniversary(today, today.year + 3) - timedelta(days=1)).isoformat()
    return filled


def mileage_to_store(
    kind: str, values: Mapping[str, Any], today: date
) -> tuple[dict[str, Any], dict[str, str]]:
    """``(what is stored, the form's errors)`` for a submitted allowance.

    A yearly limit has no end, and the odometer typed in belongs to the latest
    start of the year, so that is the start stored; later years read theirs
    from the log.
    """

    stored = {KEY_KIND: kind, **values}
    if kind != KIND_LEASE:
        stored[KEY_END] = None
        for key in (KEY_EXTRA_PRICE, KEY_UNUSED_REFUND, KEY_TOLERANCE_KM):
            stored[key] = None
        if (first := parse_date(values.get(KEY_START))) is not None and first <= today:
            stored[KEY_START] = yearly_period(first, today)[0].isoformat()
    if not values.get(KEY_PER_YEAR):
        return stored, {KEY_PER_YEAR: "invalid_int"}
    if allowance_settings(stored) is None:
        return stored, {KEY_END: "mileage_end_before_start"}
    return stored, {}
