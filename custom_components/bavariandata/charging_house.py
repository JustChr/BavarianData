"""What the house says while a car charges: the price, the meter, the supply mix.

Mixed into :class:`vehicle_charging.VehicleCharging` (review G). Reads Home
Assistant entities only, through the host's ``hass.states``; the rules are in
``docs/reference/charging-model.md``, *Energy* and *Location*.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from .readings import state_number
from .const import (
    DOMAIN,
    SOLAR_MODE_IMPORT,
)
from .history.energy_mix import SOURCE_PV, supply_shares
from .history.pricing import (
    MODE_FIXED,
    CostAccumulator,
)
from .history.sessions import (
    SessionBuilder,
    meter_counts_this_session,
)

if TYPE_CHECKING:
    from .vehicle_charging import ChargingHost

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")

# How the power and meter entities' units convert (``readings.state_number``).
# No unit is taken as watts and as kWh, as the settings' help texts say.
_TO_WATTS = {"kw": lambda value: value * 1000.0, "mw": lambda value: value * 1_000_000.0}

_TO_KWH = {"wh": lambda value: value / 1000.0, "mwh": lambda value: value * 1000.0}


class HouseReadings:
    """Part of the charging engine (see the module docstring)."""

    if TYPE_CHECKING:
        _host: ChargingHost

    def _current_price(self) -> float | None:
        """The price per kWh in force right now, or ``None`` if unknowable.

        Read live rather than at the end of the session: with a dynamic tariff
        the price moves while the car charges, so each energy delta has to be
        billed at the price that applied when it was delivered.
        """

        config = self._host.pricing
        if not config.enabled:
            return None
        if config.mode == MODE_FIXED:
            return config.fixed_price
        return self._entity_price(config.price_entity)

    def _entity_price(self, entity_id: str | None) -> float | None:
        """A price entity's state as a number, or ``None`` if it can't be read."""

        if not entity_id:
            return None
        return state_number(self._host.hass.states.get(entity_id))

    def _power_state_w(self, entity_id: str | None) -> float | None:
        """A power entity's value in watts, or ``None`` if it can't be read.

        Converts from kilowatts where the entity says so. A sensor with no unit
        at all is taken as watts (the Home Assistant default for
        ``device_class: power``), which is stated in the setting's help text --
        silently mixing kW into a watt sum would skew every attribution by a
        factor of a thousand and still look plausible.
        """

        if not entity_id:
            return None
        return state_number(self._host.hass.states.get(entity_id), _TO_WATTS)

    def _session_grid_meter_kwh(self, vin: str, builder: SessionBuilder | None) -> float | None:
        """``vin``'s wallbox meter as a charge may see it -- ``None`` away from home.

        Every read of the meter on behalf of a session goes through here, so the
        location rule in :func:`meter_counts_this_session` cannot be skipped by a
        new call site (a test pins that). With no session record open there is
        no position to judge, and the reading is returned as it always was.
        """

        if builder is not None and not meter_counts_this_session(
            builder.location, self._host.places.home_zone_name()
        ):
            return None
        if self._meter_shared(vin):
            # Its advance is both cars' now. The billing cursor goes too, or
            # the first step after the other car stops would bill its energy.
            if builder is not None:
                builder.note_meter_shared()
            self._host._car(vin).session.grid_meter_billed = None
            self._host._car(vin).session.grid_meter_dip = None
            return None
        return self._grid_meter_kwh(vin)

    def cars_charging_on(self, meter: str, *, exclude: str | None = None) -> list[str]:
        """This account's cars charging at home on ``meter`` right now.

        Asked by every account's coordinator, not just this one: a BMW and a
        MINI on two accounts share one wallbox as easily as two cars on one.
        A car charging elsewhere doesn't count, even with the same meter
        bound (a second car takes the account's meter over by default).
        """

        found: list[str] = []
        for vin, tracking in self._host._tracked_cars():
            # A charge restored across a restart counts while its session waits
            # for the stream's word, not after it is filed unconfirmed: the flag
            # outlives that until the car speaks, which a car done charging may
            # not do for hours, keeping the other car off the meter all along.
            restored = (
                tracking.restored_charging and self._host._peek(vin).session.restored_at is not None
            )
            if vin == exclude or not (tracking.charging_active or restored):
                continue
            if (
                self._host._plug_state(vin) is False
                or self._host.pricing_for(vin).grid_energy_entity != meter
            ):
                continue
            builder = self._host._peek(vin).session.builder
            location = (
                builder.location
                if builder is not None
                else self._host.places.charging_location(vin)
            )
            if meter_counts_this_session(location, self._host.places.home_zone_name()):
                found.append(vin)
        return found

    def _meter_shared(self, vin: str) -> bool:
        """Whether another car, of any account, charges on ``vin``'s meter now."""

        meter = self._host.pricing_for(vin).grid_energy_entity
        if not meter:
            return False
        if self.cars_charging_on(meter, exclude=vin):
            return True
        return any(other.cars_charging_on(meter) for other in self._other_coordinators())

    def _other_coordinators(self) -> list[Any]:
        entries = getattr(self._host.hass, "config_entries", None)
        if entries is None:
            return []
        found = []
        for entry in entries.async_entries(DOMAIN):
            other = getattr(getattr(entry, "runtime_data", None), "coordinator", None)
            if other is not None and other is not self._host:
                found.append(other)
        return found

    def _grid_meter_kwh(self, vin: str) -> float | None:
        """The cumulative total of ``vin``'s wallbox energy meter, in kWh.

        The wallbox is the only thing in this integration that can *measure*
        what a charge drew from the grid; everything else derives it. Read as a
        running total and differenced over the session (see
        ``sessions.measured_grid_kwh``) rather than trusting a per-session
        counter, because a cumulative ``total_increasing`` energy sensor is what
        every wallbox integration exposes and the only shape that survives a
        Home Assistant restart mid-charge with its history intact.

        Units are honoured -- Wh and MWh sensors are both common -- and a sensor
        with no unit is taken as kWh, which the setting's own help text states
        and is what an energy sensor without a unit almost always is.
        """

        entity_id = self._host.pricing_for(vin).grid_energy_entity
        if not entity_id:
            return None
        return state_number(self._host.hass.states.get(entity_id), _TO_KWH)

    def _supply_shares(self) -> dict[str, float] | None:
        """The site's supply mix right now, or ``None`` if it can't be known.

        Read live for the same reason the price is: a charge that starts in
        sunshine and finishes after dark is half and half, and a single reading
        at either end would describe only that end.
        """

        config = self._host.pricing
        if not config.mix_enabled:
            return None
        battery_w = self._power_state_w(config.battery_power_entity)
        if battery_w is not None and config.battery_power_invert:
            battery_w = -battery_w
        sun = self._host.hass.states.get("sun.sun")
        return supply_shares(
            pv_w=self._power_state_w(config.pv_power_entity),
            grid_w=self._power_state_w(config.grid_power_entity),
            battery_w=battery_w,
            sun_down=sun is not None and sun.state == "below_horizon",
        )

    def _bill_split(
        self,
        accumulator: CostAccumulator,
        billable_kwh: float | None,
        split: dict[str, float],
    ) -> None:
        """Bill one energy increment, each source at what that source costs.

        Own solar is billed at ``price_solar`` when the user has set one --
        usually the feed-in tariff, the money given up by not exporting. House
        battery and grid are both billed at the import price in force right now:
        the battery's contents could have come from the roof at noon or from a
        cheap-hour grid charge at three in the morning, and this integration
        cannot tell. Pricing it as solar would quietly claim a saving that may
        never have existed, so the conservative figure stands.
        """

        price_now = self._current_price()
        if not split:
            accumulator.add(billable_kwh, price_now)
            return
        config = self._host.pricing
        for source, amount in split.items():
            price = price_now
            if source == SOURCE_PV and config.solar_mode != SOLAR_MODE_IMPORT:
                # The fixed value, or the feed-in price in force right now
                # (D#400); one that can't be read leaves that part unpriced
                # rather than quietly billed at the import price.
                price = (
                    config.solar_price
                    if config.solar_mode == MODE_FIXED
                    else self._entity_price(config.solar_price_entity)
                )
            accumulator.add(amount, price)
