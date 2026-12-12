"""The live charging sensors: the estimated SoC, its rate, the time to target, the energy.

Built by ``sensor.py``; their values come from the charging engine
(``vehicle_charging.py``).
"""

from __future__ import annotations


from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .coordinator import CardataCoordinator
from .entity import CardataEntity


# String metadata values -> Home Assistant sensor enums.


from .sensor_restore import CardataRestoreSensor


class CardataSocEstimateSensor(CardataRestoreSensor):
    """The car's estimated SoC between BMW's readings (``SocTracking``).

    Restores its value and hands it back to the coordinator, so the estimate
    survives a restart.
    """

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "%"
    # Named from translations (tools/derived_entities.json) rather than a
    # hardcoded _attr_name, so German installs don't fall back to English.
    _attr_translation_key = "soc_estimate"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "soc_estimate")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        restored, _unit, last_state = await self.async_restored_native()
        if restored is not None:
            try:
                self._attr_native_value = float(restored)
            except TypeError, ValueError:
                self._attr_native_value = None
            else:
                restored_ts = last_state.attributes.get("timestamp") if last_state else None
                reference = dt_util.parse_datetime(restored_ts) if restored_ts else None
                if reference is None and last_state is not None:
                    reference = last_state.last_changed
                if reference is not None:
                    reference = dt_util.as_utc(reference)
                # Always offered: the coordinator keeps whichever of this and
                # the restored SoC reading is newer (see ``adopt_estimate``).
                meter_kwh = last_state.attributes.get("meter_reading_kwh") if last_state else None
                self._coordinator.restore_soc_cache(
                    self.vin,
                    estimate=self._attr_native_value,
                    timestamp=reference,
                    meter_kwh=meter_kwh if isinstance(meter_kwh, (int, float)) else None,
                )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_soc_estimate,
                self._handle_update,
            )
        )
        existing = self._coordinator.get_soc_estimate(self.vin)
        if existing is not None:
            self._attr_native_value = existing
            self.schedule_update_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(self._coordinator.soc_estimate_attributes(self.vin))
        return attrs

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin != self.vin:
            return
        value = self._coordinator.get_soc_estimate(vin)
        self._attr_native_value = value
        self.schedule_update_ha_state()


class CardataSocRateSensor(CardataRestoreSensor):
    """How fast the SoC is rising while charging, in percent per hour."""

    _attr_should_poll = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "%/h"
    _attr_translation_key = "soc_rate"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "soc_rate")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        restored, _unit, last_state = await self.async_restored_native()
        if restored is not None:
            try:
                self._attr_native_value = float(restored)
            except TypeError, ValueError:
                self._attr_native_value = None
            else:
                restored_ts = last_state.attributes.get("timestamp") if last_state else None
                reference = dt_util.parse_datetime(restored_ts) if restored_ts else None
                if reference is None and last_state is not None:
                    reference = last_state.last_changed
                if reference is not None:
                    reference = dt_util.as_utc(reference)
                if self._coordinator.get_soc_rate(self.vin) is None:
                    self._coordinator.restore_soc_cache(
                        self.vin,
                        rate=self._attr_native_value,
                        timestamp=reference,
                    )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_soc_estimate,
                self._handle_update,
            )
        )
        existing = self._coordinator.get_soc_rate(self.vin)
        if existing is not None:
            self._attr_native_value = existing
            self.schedule_update_ha_state()

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin != self.vin:
            return
        value = self._coordinator.get_soc_rate(vin)
        self._attr_native_value = value
        self.schedule_update_ha_state()


class CardataChargeEtaSensor(CardataEntity, SensorEntity):
    """Minutes until a home charge reaches its target, from the wallbox meter.

    Recomputed from the SoC estimate every tick, so nothing is restored: a stale
    figure is exactly what this replaces (see ``_charge_eta_minutes``).
    """

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = "min"
    _attr_translation_key = "charge_eta"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "charge_eta")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_soc_estimate,
                self._handle_update,
            )
        )
        self._attr_native_value = self._coordinator.get_charge_eta(self.vin)

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin != self.vin:
            return
        self._attr_native_value = self._coordinator.get_charge_eta(vin)
        self.schedule_update_ha_state()


class CardataChargedEnergySensor(CardataRestoreSensor):
    """Lifetime energy delivered to the battery, for the HA Energy dashboard.

    ``TOTAL_INCREASING`` + ``ENERGY`` is exactly what the Energy dashboard needs
    to track a device's consumption; the value is integrated from the streamed
    charging power so it works even though BMW never sends a kWh counter.
    """

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = "kWh"
    _attr_translation_key = "charged_energy_total"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "charged_energy_total")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._coordinator.get_lifetime_energy_kwh(self.vin) is None:
            value, _unit, last_state = await self.async_restored_native()
            if value is not None:
                try:
                    restored = float(value)
                except TypeError, ValueError:
                    restored = None
                if restored is not None:
                    self._attr_native_value = restored
                    self._coordinator.restore_lifetime_energy(self.vin, restored)
        existing = self._coordinator.get_lifetime_energy_kwh(self.vin)
        if existing is not None:
            self._attr_native_value = existing
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_energy,
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin != self.vin:
            return
        value = self._coordinator.get_lifetime_energy_kwh(vin)
        if value is not None:
            self._attr_native_value = value
            self.schedule_update_ha_state()


class CardataSessionEnergySensor(CardataRestoreSensor):
    """Energy delivered during the current charging session (resets each plug-in)."""

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "kWh"
    _attr_translation_key = "charged_energy_session"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "charged_energy_session")

    @property
    def last_reset(self) -> datetime | None:
        return self._coordinator.get_session_start(self.vin)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # While a charge runs: its start SoC, cost and solar share so far
        # (sensor_values.session_progress_attributes). Nothing between charges.
        attrs = dict(super().extra_state_attributes)
        attrs.update(self._coordinator.session_progress(self.vin) or {})
        return attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._coordinator.get_session_energy_kwh(self.vin) is None:
            value, _unit, last_state = await self.async_restored_native()
            if value is not None:
                try:
                    restored = float(value)
                except TypeError, ValueError:
                    restored = None
                if restored is not None:
                    self._attr_native_value = restored
                    start_iso = last_state.attributes.get("last_reset") if last_state else None
                    start = dt_util.parse_datetime(start_iso) if start_iso else None
                    self._coordinator.restore_session_energy(self.vin, restored, start)
        existing = self._coordinator.get_session_energy_kwh(self.vin)
        if existing is not None:
            self._attr_native_value = existing
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_energy,
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin != self.vin:
            return
        value = self._coordinator.get_session_energy_kwh(vin)
        if value is not None:
            self._attr_native_value = value
            self.schedule_update_ha_state()
