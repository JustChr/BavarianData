"""Sensor platform for BMW CarData."""

from __future__ import annotations

from typing import Any
from collections.abc import Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.const import UnitOfLength

from .const import DOMAIN
from .coordinator import CardataCoordinator
from .descriptor_metadata import DESCRIPTOR_META
from .placeholders import is_placeholder
from . import sensor_plan, sensor_values
from .units import entity_unit
from .sensor_classes import sensor_classes
from .structured_values import (
    CHECK_CONTROL,
    FAULT_MEMORY,
    ITEMS_ATTRIBUTE,
    RESOLVED_ATTRIBUTE,
    MessageHistory,
    fault_memory_counts,
    restored_items,
    saved_fault_memory_counts,
    structured_state,
)
from .sensor_account import CardataDiagnosticsSensor, CardataQuotaSensor
from .sensor_charging import (
    CardataChargedEnergySensor,
    CardataChargeEtaSensor,
    CardataSessionEnergySensor,
    CardataSocEstimateSensor,
    CardataSocRateSensor,
)
from .sensor_history import (
    CardataBatteryHealthSensor,
    CardataChargingCostMonthSensor,
    CardataChargingCostPerDistanceSensor,
    CardataChargingCostSessionSensor,
    CardataChargingEnergyMonthSensor,
    CardataDrivingDistanceMonthSensor,
    CardataLastVehicleReportSensor,
    CardataMileageAllowanceSensor,
    CardataRealRangeSensor,
)
from .sensor_restore import CardataRestoreSensor
from .sensor_tyres import CardataTyreStatusSensor, CardataTyreWheelSensor


# String metadata values -> Home Assistant sensor enums.
_DEVICE_CLASS_MAP = {
    "battery": SensorDeviceClass.BATTERY,
    "temperature": SensorDeviceClass.TEMPERATURE,
    "voltage": SensorDeviceClass.VOLTAGE,
    "current": SensorDeviceClass.CURRENT,
    "power": SensorDeviceClass.POWER,
    "energy": SensorDeviceClass.ENERGY,
    "energy_storage": SensorDeviceClass.ENERGY_STORAGE,
    "energy_distance": SensorDeviceClass.ENERGY_DISTANCE,
    "distance": SensorDeviceClass.DISTANCE,
    "speed": SensorDeviceClass.SPEED,
    "pressure": SensorDeviceClass.PRESSURE,
    "duration": SensorDeviceClass.DURATION,
    "volume": SensorDeviceClass.VOLUME,
    "volume_storage": SensorDeviceClass.VOLUME_STORAGE,
    "timestamp": SensorDeviceClass.TIMESTAMP,
}
_STATE_CLASS_MAP = {
    "measurement": SensorStateClass.MEASUREMENT,
    "total": SensorStateClass.TOTAL,
    "total_increasing": SensorStateClass.TOTAL_INCREASING,
}

PARALLEL_UPDATES = 0


class CardataSensor(CardataRestoreSensor):
    """A sensor showing one BMW descriptor for one car.

    Its unit, device and state class come from the catalogue
    (``sensor_classes.py``); enum and timestamp descriptors are typed as such.
    It restores across restarts (``CardataRestoreSensor``) and updates through
    the coordinator's router. Check Control also keeps the messages that have
    since cleared.
    """

    def __init__(self, coordinator: CardataCoordinator, vin: str, descriptor: str) -> None:
        super().__init__(coordinator, vin, descriptor)
        self._attr_should_poll = False
        # Check Control keeps the messages that have since cleared, so the card
        # can list them apart from the current ones (see structured_values).
        self._history = MessageHistory() if descriptor == CHECK_CONTROL else None
        # The fault memory's counts from the previous run: a restart restores
        # its codes as a list, which no longer carries them (structured_values).
        self._saved_fault_counts: dict[str, int] = {}
        # ``True`` when the catalogue pins the unit/device class, so runtime unit
        # strings from BMW (e.g. "percent") must not override it.
        self._fixed_unit = False
        self._is_enum = False
        self._is_timestamp = False

        meta = DESCRIPTOR_META.get(descriptor)
        if meta:
            # Which classes and unit apply is decided in sensor_classes, where
            # the test suite can check it for every descriptor (issue #25).
            classes = sensor_classes(meta)
            if classes.is_enum:
                # Enum sensor: translated states come from the translation key.
                self._attr_device_class = SensorDeviceClass.ENUM
                self._attr_options = list(classes.options)
                self._is_enum = True
            else:
                self._attr_state_class = _STATE_CLASS_MAP.get(classes.state_class or "")
                if classes.unit:
                    self._attr_native_unit_of_measurement = classes.unit
                    self._fixed_unit = True
            device_class = _DEVICE_CLASS_MAP.get(classes.device_class or "")
            if device_class is not None:
                self._attr_device_class = device_class
                if classes.whole_numbers:
                    self._attr_suggested_display_precision = 0
            # Home Assistant takes only a datetime, and no unit, on a timestamp.
            self._is_timestamp = device_class is SensorDeviceClass.TIMESTAMP
            if self._is_timestamp:
                self._fixed_unit = True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if getattr(self, "_attr_native_value", None) is None:
            restored, unit, last_state = await self.async_restored_native()
            if self._history is not None and last_state is not None:
                self._history.restore(last_state.attributes)
            if self._descriptor == FAULT_MEMORY and last_state is not None:
                self._saved_fault_counts = saved_fault_memory_counts(last_state.attributes)
            if last_state is not None:
                # A list-valued descriptor saved its count as the state; the
                # list itself is in the attributes (see structured_values).
                if (items := restored_items(last_state.attributes)) is not None:
                    restored = items
            if is_placeholder(self._descriptor, restored):
                # A zero saved before BMW's "no reading" was recognised.
                restored = None
            if restored is not None:
                if self._is_enum:
                    restored, self._attr_options = sensor_values.enum_state(
                        restored, self._attr_options or []
                    )
                if self._is_timestamp:
                    # Back as HA's saved datetime, or as the old text of a
                    # build that showed the bare seconds; the coordinator keeps
                    # what BMW sent.
                    self._attr_native_value = sensor_values.timestamp_state(restored)
                    restored = sensor_values.timestamp_reading(restored)
                else:
                    self._attr_native_value, _items = structured_state(restored)
                if unit is not None and not self._fixed_unit:
                    self._attr_native_unit_of_measurement = unit
                    # If unit is a length/distance type, enable conversion. The
                    # catalogue metadata already sets this for known descriptors;
                    # this covers restored, not-yet-classified sensors.
                    # NB: read via getattr — HA's SensorEntity declares
                    # _attr_device_class as a bare annotation with no default,
                    # so a direct attribute access raises AttributeError for any
                    # sensor whose __init__ never set a device class (e.g. GPS
                    # altitude), which would abort adding the entity.
                    if getattr(self, "_attr_device_class", None) is None and unit in {
                        u.value for u in UnitOfLength
                    }:
                        self._attr_device_class = (
                            SensorDeviceClass.DISTANCE
                        )  # Enables km/mi, m/ft, etc., conversion
                timestamp = None
                if last_state is not None:
                    timestamp = last_state.attributes.get("timestamp")
                    if not timestamp and last_state.last_changed:
                        timestamp = last_state.last_changed.isoformat()
                self._coordinator.restore_descriptor_state(
                    self.vin,
                    self.descriptor,
                    restored,
                    unit,
                    timestamp,
                )
        self.async_on_remove(
            self._coordinator.router.subscribe(self.vin, (self.descriptor,), self._handle_update)
        )
        self._handle_update(self.vin, self.descriptor)

    @callback
    def _handle_update(self, vin: str, descriptor: str) -> None:
        state = self._coordinator.get_state(vin, descriptor)
        if not state:
            return
        value = state.value
        if self._is_enum:
            value, self._attr_options = sensor_values.enum_state(value, self._attr_options or [])
        # A list (service items, Check Control messages) is shown as its count:
        # stringified it overflows Home Assistant's 255-character state limit
        # and is recorded as unknown. The list itself goes out as an attribute.
        if self._is_timestamp:
            self._attr_native_value, items = sensor_values.timestamp_state(value), None
        else:
            self._attr_native_value, items = structured_state(value)
        if self._history is not None:
            self._history.update(items, state.timestamp, dt_util.utcnow().isoformat())
        if not self._fixed_unit:
            self._attr_native_unit_of_measurement = entity_unit(
                getattr(self, "_attr_device_class", None), state.unit
            )
        if not self._is_enum and (
            getattr(self, "_attr_native_unit_of_measurement", None) is not None
            or getattr(self, "_attr_state_class", None) is not None
        ):
            self._attr_native_value = sensor_values.numeric_state(self._attr_native_value)

        self.schedule_update_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = super().extra_state_attributes
        state = self._coordinator.get_state(self._vin, self._descriptor)
        if state is not None:
            _native, items = structured_state(state.value)
            if items is not None:
                attrs[ITEMS_ATTRIBUTE] = items
            if self._descriptor == FAULT_MEMORY:
                attrs.update(fault_memory_counts(state.value) or self._saved_fault_counts)
        if self._history is not None:
            attrs[RESOLVED_ATTRIBUTE] = self._history.resolved
        return attrs


_DERIVED: dict[str, Callable[[CardataCoordinator, str], SensorEntity]] = {
    "soc_estimate": CardataSocEstimateSensor,
    "soc_rate": CardataSocRateSensor,
    "charge_eta": CardataChargeEtaSensor,
    "charged_energy_total": CardataChargedEnergySensor,
    "charged_energy_session": CardataSessionEnergySensor,
    sensor_plan.CHARGING_ENERGY_MONTH: CardataChargingEnergyMonthSensor,
    "charging_cost_month": CardataChargingCostMonthSensor,
    "charging_cost_session": CardataChargingCostSessionSensor,
    sensor_plan.CHARGING_COST_PER_DISTANCE: CardataChargingCostPerDistanceSensor,
    sensor_plan.BATTERY_HEALTH: CardataBatteryHealthSensor,
    sensor_plan.DRIVING_DISTANCE: CardataDrivingDistanceMonthSensor,
    sensor_plan.REAL_RANGE: CardataRealRangeSensor,
    sensor_plan.VEHICLE_REPORT: CardataLastVehicleReportSensor,
    sensor_plan.MILEAGE_ALLOWANCE: CardataMileageAllowanceSensor,
    sensor_plan.TYRE_STATUS: CardataTyreStatusSensor,
}


def _build(coordinator: CardataCoordinator, want: sensor_plan.Want) -> SensorEntity:
    """The entity a ``sensor_plan.Want`` names."""

    if want.kind == sensor_plan.DESCRIPTOR:
        return CardataSensor(coordinator, want.vin, want.key)
    if want.kind == sensor_plan.LOCATION:
        entity = CardataSensor(coordinator, want.vin, want.key)
        # Not the metadata's ``enabled_default``: that flag also decides what
        # the stream is asked for, and the position must stay in it.
        entity._attr_entity_registry_enabled_default = False
        return entity
    if want.kind == sensor_plan.TYRE_WHEEL:
        return CardataTyreWheelSensor(coordinator, want.vin, want.key)
    return _DERIVED[want.kind](coordinator, want.vin)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    coordinator: CardataCoordinator = runtime.coordinator
    entity_registry = er.async_get(hass)

    def add(wants: list[sensor_plan.Want], update: bool) -> list[SensorEntity]:
        entities = [_build(coordinator, want) for want in wants]
        async_add_entities(entities, update)
        return entities

    plan = sensor_plan.SensorPlan(coordinator, entry.entry_id, add)

    for old_unique_id, new_unique_id in sensor_plan.legacy_unique_ids(entry.entry_id).items():
        entity_id = entity_registry.async_get_entity_id("sensor", DOMAIN, old_unique_id)
        if entity_id:
            entity_registry.async_update_entity(entity_id, new_unique_id=new_unique_id)
    for unique_id in sensor_plan.retired_unique_ids(entry.entry_id):
        if entity_id := entity_registry.async_get_entity_id("sensor", DOMAIN, unique_id):
            entity_registry.async_remove(entity_id)

    for entity_entry in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        if entity_entry.domain != "sensor":
            continue
        if entity_registry.async_get_entity_id("binary_sensor", DOMAIN, entity_entry.unique_id):
            # A boolean field is its binary sensor. Beta.8 made a text twin
            # from REST's "true"/"CLOSED", which failed on the stream's boolean.
            entity_registry.async_remove(entity_entry.entity_id)
            continue
        if entity_entry.disabled_by is not None:
            continue
        if not plan.restore(entity_entry.unique_id):
            entity_registry.async_remove(entity_entry.entity_id)

    plan.known(
        coordinator.iter_descriptors(binary=False),
        list(coordinator.data),
        list(coordinator.tyre_diagnosis),
    )

    async def async_handle_new(vin: str, descriptor: str) -> None:
        plan.descriptor(vin, descriptor)

    entry.async_on_unload(
        async_dispatcher_connect(hass, coordinator.signal_new_sensor, async_handle_new)
    )

    async def async_handle_soc_estimate(vin: str) -> None:
        plan.soc_tracking(vin)

    entry.async_on_unload(
        async_dispatcher_connect(hass, coordinator.signal_soc_estimate, async_handle_soc_estimate)
    )

    async def async_handle_new_tyre(vin: str) -> None:
        # Removing the registry entry removes the live entity with it.
        for entity in plan.tyre_diagnosis(vin):
            if entity.entity_id and entity_registry.async_get(entity.entity_id):
                entity_registry.async_remove(entity.entity_id)

    entry.async_on_unload(
        async_dispatcher_connect(hass, f"{DOMAIN}_{entry.entry_id}_new_tyre", async_handle_new_tyre)
    )

    def wanted(unique_id: str) -> bool:
        entity_id = entity_registry.async_get_entity_id("sensor", DOMAIN, unique_id)
        if not entity_id:
            return True
        registered = entity_registry.async_get(entity_id)
        state = hass.states.get(entity_id)
        return sensor_plan.add_diagnostic(
            disabled=registered is not None and registered.disabled_by is not None,
            live=state is not None and not state.attributes.get("restored", False),
        )

    diagnostic_entities: list[SensorEntity] = [
        CardataDiagnosticsSensor(
            coordinator, runtime.stream, entry.entry_id, sensor_type, runtime.quota_manager
        )
        for sensor_type in sensor_plan.DIAGNOSTIC_TYPES
        if wanted(sensor_plan.diagnostic_unique_id(entry.entry_id, sensor_type))
    ]
    if runtime.quota_manager is not None:
        quota_entity_id = entity_registry.async_get_entity_id(
            "sensor",
            DOMAIN,
            sensor_plan.diagnostic_unique_id(entry.entry_id, sensor_plan.QUOTA_SUFFIX),
        )
        quota_entry = entity_registry.async_get(quota_entity_id) if quota_entity_id else None
        if quota_entry is None or quota_entry.disabled_by is None:
            diagnostic_entities.append(
                CardataQuotaSensor(coordinator, entry.entry_id, runtime.quota_manager)
            )

    if diagnostic_entities:
        async_add_entities(diagnostic_entities, True)
