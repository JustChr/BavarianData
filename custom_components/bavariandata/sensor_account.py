"""The account's own sensors: the stream's diagnostics and the API quota.

They sit on the account's device, not a car's. Built by ``sensor.py``.
"""

from __future__ import annotations


from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, REQUEST_LIMIT
from .coordinator import CardataCoordinator
from . import sensor_values


# String metadata values -> Home Assistant sensor enums.


ACCOUNT_DEVICE_NAME = "BMW CarData"


def _account_device_info(entry_id: str) -> DeviceInfo:
    """The account's own device, holding its diagnostics.

    "BMW CarData", the service it stands for, in every language: named after
    the cars it read like one of them. The entry above it carries the cars'
    names, which is what tells two accounts apart.
    """

    return {
        "identifiers": {(DOMAIN, entry_id)},
        "manufacturer": "BMW",
        "name": ACCOUNT_DEVICE_NAME,
    }


class CardataDiagnosticsSensor(SensorEntity, RestoreEntity):
    """One of the account device's diagnostic sensors.

    ``sensor_type`` picks which: the stream's connection status, the last
    stream message, or the last telematics REST call. The API quota is
    ``CardataQuotaSensor``.
    """

    _attr_should_poll = False
    # Without it Home Assistant ignores the translation key, and every
    # account sensor was named only after its device.
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: CardataCoordinator,
        stream_manager: Any,
        entry_id: str,
        sensor_type: str,
        quota_manager: Any,
    ) -> None:
        self._coordinator = coordinator
        self._stream = stream_manager
        self._entry_id = entry_id
        self._sensor_type = sensor_type
        self._quota = quota_manager
        # One of sensor_plan.DIAGNOSTIC_TYPES, each named from translations
        # (tools/derived_entities.json).
        self._attr_translation_key = sensor_type
        if sensor_type in {"last_message", "last_telematic_api"}:
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        self._attr_unique_id = f"{entry_id}_diagnostics_{sensor_type}"

    @property
    def device_info(self) -> DeviceInfo:
        return _account_device_info(self._entry_id)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self._sensor_type == "connection_status":
            return sensor_values.connection_attributes(
                self._stream.debug_info,
                self._coordinator.last_disconnect_reason,
                self._quota,
                self._coordinator.display_units,
                self._coordinator.login_refused,
                (
                    self._coordinator.home_zone_name()
                    if self._coordinator.places.home_is_custom()
                    else None
                ),
            )
        if self._sensor_type == "last_telematic_api":
            return sensor_values.quota_attributes(self._quota)
        return {}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._attr_native_value is None:
            last_state = await self.async_get_last_state()
            if last_state and last_state.state not in ("unknown", "unavailable"):
                if self._sensor_type in {"last_message", "last_telematic_api"}:
                    self._attr_native_value = dt_util.parse_datetime(last_state.state)
                else:
                    self._attr_native_value = last_state.state
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_diagnostics,
                self._handle_update,
            )
        )
        self._handle_update()

    @callback
    def _handle_update(self) -> None:
        if self._sensor_type == "last_message":
            value = self._coordinator.last_message_at
            if value is not None:
                self._attr_native_value = value
        elif self._sensor_type == "last_telematic_api":
            value = self._coordinator.last_telematic_api_at
            if value is not None:
                self._attr_native_value = value
        elif self._sensor_type == "connection_status":
            self._attr_native_value = self._coordinator.connection_status
        self.schedule_update_ha_state()

    @property
    def native_value(self) -> Any:
        return self._attr_native_value


class CardataQuotaSensor(SensorEntity):
    """Surface the day's REST quota (reset at 00:00 UTC) as a first-class diagnostic sensor.

    The value is the number of requests still available; ``used``, ``limit`` and
    the next-reset time ride along as attributes so an automation can warn before
    the integration runs out of calls.
    """

    _attr_should_poll = False
    # Without it Home Assistant ignores the translation key, and every
    # account sensor was named only after its device.
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "requests"
    _attr_translation_key = "api_quota_remaining"

    def __init__(self, coordinator: CardataCoordinator, entry_id: str, quota_manager: Any) -> None:
        self._coordinator = coordinator
        self._entry_id = entry_id
        self._quota = quota_manager
        self._attr_unique_id = f"{entry_id}_diagnostics_api_quota_remaining"

    @property
    def device_info(self) -> DeviceInfo:
        return _account_device_info(self._entry_id)

    @property
    def native_value(self) -> int | None:
        return self._quota.remaining if self._quota else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self._quota:
            return {}
        attrs = sensor_values.quota_attributes(self._quota, prefix="")
        attrs["limit"] = REQUEST_LIMIT
        return attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_diagnostics,
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.schedule_update_ha_state()
