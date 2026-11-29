"""Charging cost arithmetic.

Home Assistant-free (see ``models.py``). Cost is accumulated *incrementally*,
alongside the energy integration, rather than computed once at the end: with a
dynamic tariff the price changes during the session, so a single end-of-session
multiplication would bill the whole plug-in at whatever the last price happened
to be. Sampling the price as energy arrives also means we never have to query
recorder history, which may already have been purged.

The guiding rule is that a wrong cost is worse than no cost: every path here can
return ``None``, and a partially-priced session says so instead of quietly
understating.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from collections.abc import Mapping

# The option keys are read here and written by the options flow; sharing the
# constants keeps a rename from silently reverting everyone to the defaults.
from ..vehicle_options import CHARGING_OPTIONS, cars_with_own
from ..const import (
    OPTION_BATTERY_POWER_ENTITY,
    OPTION_BATTERY_POWER_INVERT,
    OPTION_CHARGING_LOSS_PERCENT,
    OPTION_GRID_ENERGY_ENTITY,
    OPTION_GRID_POWER_ENTITY,
    OPTION_PRICE_CURRENCY,
    OPTION_PRICE_ENTITY,
    OPTION_PRICE_FIXED,
    OPTION_PRICE_MODE,
    OPTION_PRICE_SOLAR,
    OPTION_PRICE_SOLAR_ENTITY,
    OPTION_PRICE_SOLAR_MODE,
    OPTION_PV_POWER_ENTITY,
    SOLAR_MODE_IMPORT,
)

# Below this share of unpriced energy the total is treated as trustworthy --
# a single missed sample at a tariff boundary shouldn't flag a whole session.
PARTIAL_TOLERANCE = 0.05

MODE_NONE = "none"
MODE_FIXED = "fixed"
MODE_ENTITY = "entity"
DEFAULT_CURRENCY = "EUR"


@dataclass
class PricingConfig:
    """How this entry turns kWh into money.

    Parsed from the config entry's options, kept HA-free so the parsing rules
    (and the "is this even configured?" question) are testable.
    """

    mode: str = MODE_NONE
    currency: str = DEFAULT_CURRENCY
    fixed_price: float | None = None
    price_entity: str | None = None
    grid_energy_entity: str | None = None
    loss_percent: float = 0.0
    # Where the energy came from (see ``energy_mix.py``). Independent of the
    # tariff: a user with no price set can still see their solar share, and a
    # user with a tariff and no PV sensors sees costs exactly as before.
    grid_power_entity: str | None = None
    pv_power_entity: str | None = None
    battery_power_entity: str | None = None
    battery_power_invert: bool = False
    solar_price: float | None = None
    # What own solar is worth: the import price, ``solar_price``, or the state
    # of ``solar_price_entity`` (D#400). See :func:`solar_mode`.
    solar_mode: str = SOLAR_MODE_IMPORT
    solar_price_entity: str | None = None

    @property
    def mix_enabled(self) -> bool:
        """True when a charge's energy can be attributed to its sources.

        Both meters are required. With only one of them the split would have to
        assume the other, which is exactly the guesswork this feature exists to
        replace.
        """

        return bool(self.grid_power_entity and self.pv_power_entity)

    @property
    def enabled(self) -> bool:
        """True when a cost can actually be computed.

        A mode set to ``fixed`` without a price, or ``entity`` without an
        entity, is treated as not configured rather than as zero.
        """

        if self.mode == MODE_FIXED:
            return self.fixed_price is not None
        if self.mode == MODE_ENTITY:
            return bool(self.price_entity)
        return False

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> PricingConfig:
        def _float(key: str) -> float | None:
            try:
                value = options.get(key)
                return None if value is None or value == "" else float(value)
            except TypeError, ValueError:
                return None

        return cls(
            mode=options.get(OPTION_PRICE_MODE) or MODE_NONE,
            currency=options.get(OPTION_PRICE_CURRENCY) or DEFAULT_CURRENCY,
            fixed_price=_float(OPTION_PRICE_FIXED),
            price_entity=options.get(OPTION_PRICE_ENTITY) or None,
            grid_energy_entity=options.get(OPTION_GRID_ENERGY_ENTITY) or None,
            loss_percent=_float(OPTION_CHARGING_LOSS_PERCENT) or 0.0,
            grid_power_entity=options.get(OPTION_GRID_POWER_ENTITY) or None,
            pv_power_entity=options.get(OPTION_PV_POWER_ENTITY) or None,
            battery_power_entity=options.get(OPTION_BATTERY_POWER_ENTITY) or None,
            battery_power_invert=bool(options.get(OPTION_BATTERY_POWER_INVERT)),
            solar_price=_float(OPTION_PRICE_SOLAR),
            solar_mode=solar_mode(options),
            solar_price_entity=options.get(OPTION_PRICE_SOLAR_ENTITY) or None,
        )


def solar_mode(options: Mapping[str, Any]) -> str:
    """Where own solar's value comes from: ``import``, ``fixed`` or ``entity``.

    Before D#400 there was only the number, and a stored one meant "this
    value"; without one, the import price. An install from then has no mode
    key, so that is what it reads as.
    """

    mode = options.get(OPTION_PRICE_SOLAR_MODE)
    if mode in (SOLAR_MODE_IMPORT, MODE_FIXED, MODE_ENTITY):
        return str(mode)
    value = options.get(OPTION_PRICE_SOLAR)
    return MODE_FIXED if value is not None and value != "" else SOLAR_MODE_IMPORT


def vehicle_pricing(options: Mapping[str, Any]) -> dict[str, PricingConfig]:
    """The pricing of each car with its own wallbox meter or losses, by VIN.

    Only those two are per car (``vehicle_options.CHARGING_OPTIONS``); the
    tariff, currency and energy sources are the house's and come from the
    account-wide keys as before.
    """

    return {
        vin: PricingConfig.from_options({**options, **own})
        for vin, own in cars_with_own(options, CHARGING_OPTIONS).items()
    }


@dataclass
class CostAccumulator:
    """Running cost for one charging session."""

    currency: str
    amount: float = 0.0
    priced_kwh: float = 0.0
    unpriced_kwh: float = 0.0

    def add(self, energy_kwh: float | None, price_per_kwh: float | None) -> None:
        """Bill an energy delta at the price in force right now.

        A delta that arrives while the price is unknown (price entity
        unavailable, or still starting up) is remembered as unpriced instead of
        being billed at zero.
        """

        if not energy_kwh or energy_kwh <= 0:
            return
        if price_per_kwh is None:
            self.unpriced_kwh += energy_kwh
            return
        # Deliberately unrounded: rounding each delta would drift over the
        # hundreds of samples in a long session. Rounding happens in as_cost().
        self.amount += energy_kwh * price_per_kwh
        self.priced_kwh += energy_kwh

    def to_dict(self) -> dict[str, Any]:
        """Snapshot the running cost so a restart doesn't bill from zero."""

        return {
            "currency": self.currency,
            "amount": self.amount,
            "priced_kwh": self.priced_kwh,
            "unpriced_kwh": self.unpriced_kwh,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, *, currency: str) -> CostAccumulator:
        """Rebuild a snapshotted accumulator, or start a fresh one.

        ``currency`` is the one configured *now*. A snapshot taken under a
        different one is dropped rather than added to: money in two currencies
        does not sum, and half a session billed in each would be a wrong number
        wearing a right one's clothes. The energy already delivered is not lost
        -- it simply reverts to unpriced, which the record reports honestly.
        """

        fresh = cls(currency=currency)
        if not isinstance(data, dict) or data.get("currency") != currency:
            if isinstance(data, dict):
                try:
                    fresh.unpriced_kwh = float(data.get("priced_kwh") or 0.0) + float(
                        data.get("unpriced_kwh") or 0.0
                    )
                except TypeError, ValueError:
                    fresh.unpriced_kwh = 0.0
            return fresh
        try:
            fresh.amount = float(data.get("amount") or 0.0)
            fresh.priced_kwh = float(data.get("priced_kwh") or 0.0)
            fresh.unpriced_kwh = float(data.get("unpriced_kwh") or 0.0)
        except TypeError, ValueError:
            return cls(currency=currency)
        return fresh

    @property
    def total_kwh(self) -> float:
        return self.priced_kwh + self.unpriced_kwh

    @property
    def is_partial(self) -> bool:
        total = self.total_kwh
        if not total:
            return False
        return (self.unpriced_kwh / total) > PARTIAL_TOLERANCE

    def as_cost(self) -> dict[str, Any] | None:
        """The cost record, or ``None`` when nothing could be priced."""

        if self.priced_kwh <= 0:
            return None
        cost: dict[str, Any] = {
            "amount": round(self.amount, 2),
            "currency": self.currency,
            "source": "tariff",
        }
        if self.is_partial:
            # The consumer decides what to do with an understated total; it must
            # never be presented as if it were complete.
            cost["partial"] = True
            cost["unpriced_kwh"] = round(self.unpriced_kwh, 3)
        return cost


def fixed_cost(
    energy_kwh: float | None, price_per_kwh: float | None, currency: str
) -> dict[str, Any] | None:
    """Cost at a single flat price -- for a fixed tariff or a backfilled session."""

    if not energy_kwh or energy_kwh <= 0 or price_per_kwh is None:
        return None
    return {
        "amount": round(energy_kwh * price_per_kwh, 2),
        "currency": currency,
        "source": "tariff",
    }


def bmw_cost(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalise BMW's ``chargingCostInformation`` into our cost record.

    BMW bills the session itself for public charging, so where it has a figure
    that figure wins -- it reflects what was actually charged to the card,
    including session fees our tariff maths knows nothing about.
    """

    if not payload:
        return None
    amount = payload.get("calculatedChargingCost")
    currency = payload.get("currency")
    if amount is None or not currency:
        return None
    cost: dict[str, Any] = {
        "amount": round(float(amount), 2),
        "currency": currency,
        "source": "bmw",
    }
    savings = payload.get("calculatedSavings")
    if savings is not None:
        cost["savings"] = round(float(savings), 2)
    return cost


# A cost typed in by hand (a public charger's receipt, #324). It is what was
# paid, so it outranks BMW's figure and the tariff's; whatever it replaced rides
# along under ``replaced``, so clearing it brings that figure back.
SOURCE_USER = "user"


def entered_cost(
    amount: float,
    currency: str,
    previous: dict[str, Any] | None,
    *,
    fees: float | None = None,
) -> dict[str, Any]:
    """The cost record for an amount the user entered, keeping what it replaces.

    Entering a second amount keeps the *original* figure, not the first typed one.
    ``fees`` is the part of ``amount`` that was not energy -- a public charger's
    time or parking fee (D#398) -- kept apart so the energy cost can be told
    from it; ``amount`` stays the receipt's total.
    """

    underneath = previous.get("replaced") if previous and is_entered(previous) else previous
    cost: dict[str, Any] = {
        "amount": round(float(amount), 2),
        "currency": currency,
        "source": SOURCE_USER,
    }
    if fees:
        cost["fees"] = round(float(fees), 2)
    if underneath:
        cost["replaced"] = underneath
    return cost


def cleared_cost(cost: dict[str, Any] | None) -> dict[str, Any] | None:
    """The cost once an entered amount is taken back: the figure it replaced."""

    if is_entered(cost):
        return (cost or {}).get("replaced") or None
    return cost


def is_entered(cost: dict[str, Any] | None) -> bool:
    """True when ``cost`` is an amount the user entered."""

    return bool(cost) and (cost or {}).get("source") == SOURCE_USER


def resolve_cost(
    *,
    bmw: dict[str, Any] | None = None,
    accumulated: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Pick the cost to store: BMW's own figure, then ours, then nothing."""

    return bmw or accumulated or None


def billable_energy(
    *,
    battery_kwh: float | None,
    grid_kwh: float | None = None,
    loss_percent: float = 0.0,
) -> tuple[float | None, str]:
    """Return the energy to bill and a label for where it came from.

    A measured grid figure always wins. Otherwise we bill the battery-side
    energy we integrated, optionally grossed up by a user-supplied loss
    percentage -- which defaults to zero because inventing a plausible-looking
    correction would present an estimate as a measurement.

    Unrounded, because it is called on every 30-second step: rounding each one
    to the watt-hour lost 0.3 % of a session's mix and cost. The accumulators
    round once, at the end.
    """

    if grid_kwh is not None and grid_kwh >= 0:
        # Zero included: a meter that measured nothing is a measurement.
        return grid_kwh, "grid"
    if battery_kwh is None or battery_kwh <= 0:
        return None, "none"
    if loss_percent:
        grossed = battery_kwh / (1 - min(loss_percent, 90.0) / 100.0)
        return grossed, "battery_adjusted"
    return battery_kwh, "battery"
