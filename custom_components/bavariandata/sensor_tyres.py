"""The tyre sensors, from BMW's tyre diagnosis (REST, kept in ``tyre_store.py``).

Built by ``sensor.py`` following the diagnosis' wheels.
"""

from __future__ import annotations


from typing import Any
from collections.abc import Mapping

from homeassistant.components.sensor import (
    SensorEntity,
)
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .coordinator import CardataCoordinator
from .descriptor_metadata import SECTIONS
from .entity import CardataEntity
from . import sensor_values


# String metadata values -> Home Assistant sensor enums.


class CardataTyreEntity(CardataEntity, SensorEntity):
    """Base for the sensors fed by the smart-maintenance tyre diagnosis.

    That data is REST-only -- BMW cannot stream it -- so these listen on their
    own signal rather than the stream update, and their state is read straight
    off the coordinator's stored diagnosis instead of being cached.
    """

    _attr_should_poll = False

    def __init__(self, coordinator: CardataCoordinator, vin: str, key: str) -> None:
        super().__init__(coordinator, vin, key)

    @property
    def _diagnosis(self) -> dict[str, Any]:
        return self._coordinator.tyre_diagnosis.get(self.vin) or {}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return sensor_values.tyre_attributes(
            super().extra_state_attributes, self._diagnosis, SECTIONS.get("tire", "Tire data")
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self._coordinator.signal_tyre, self._handle_update)
        )

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin == self.vin:
            self.schedule_update_ha_state()


class CardataTyreWheelSensor(CardataTyreEntity):
    """Tyre condition for one wheel.

    The state is the wear traffic light (``green``/``yellow``/``red``/``grey``)
    because that is the one field with a defined set of values; everything else
    BMW sends for the wheel -- remaining mileage, tread, season, dimension,
    dates -- rides along as attributes, which is what the card renders. Splitting
    those into ~8 entities per wheel would put 32 on the device to express one
    tyre service report.
    """

    def __init__(self, coordinator: CardataCoordinator, vin: str, position: str) -> None:
        # Set before super(): CardataEntity falls back to a computed English
        # _attr_name when it finds no translation key, and that name would then
        # win over the translated one for German installs.
        self._attr_translation_key = f"tyre_{position}"
        super().__init__(coordinator, vin, f"tyre_{position}")
        self._position = position

    @property
    def _wheel(self) -> Mapping[str, Any]:
        return sensor_values.wheel(self._diagnosis, self._position)

    @property
    def native_value(self) -> Any:
        return sensor_values.wheel_state(self._wheel)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.wheel_attributes(self._position, self._wheel))
        return attrs


class CardataTyreStatusSensor(CardataTyreEntity):
    """BMW's overall verdict on the mounted set, plus any upstream errors."""

    _attr_translation_key = "tyre_status"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "tyre_status")

    @property
    def native_value(self) -> Any:
        return sensor_values.tyre_status_state(self._diagnosis)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.tyre_status_attributes(self._diagnosis))
        return attrs
