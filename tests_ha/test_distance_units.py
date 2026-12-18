"""The Units setting applied to the registry, and the unit a car counts in.

The rules are ``units.py``'s, tested in ``tests/``; this checks what
``distance.py`` reads from and writes to Home Assistant's entity registry.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.bavariandata.const import DOMAIN
from custom_components.bavariandata.distance import (
    async_apply_sensor_units,
    car_consumption_unit,
    car_distance_unit,
    car_fuel_unit,
)
from custom_components.bavariandata.units import DESC_DISPLAY_DISTANCE, unit_choices

from .conftest import VIN
from .test_services import ODOMETER, _account


def _odometer(hass: HomeAssistant) -> er.RegistryEntry:
    registry = er.async_get(hass)
    return registry.async_get(registry.async_get_entity_id("sensor", DOMAIN, f"{VIN}_{ODOMETER}"))


async def test_a_unit_choice_is_set_and_taken_back(hass: HomeAssistant, no_bmw) -> None:
    entry, runtime, _trip = await _account(hass)
    coordinator = runtime.coordinator

    coordinator.display_units = unit_choices({"unit_distance": "mi"})
    async_apply_sensor_units(hass, entry.entry_id, coordinator)
    assert _odometer(hass).options["sensor"]["unit_of_measurement"] == "mi"
    assert car_distance_unit(hass, coordinator, VIN) == "mi"

    coordinator.display_units = unit_choices({})
    async_apply_sensor_units(hass, entry.entry_id, coordinator)
    assert "unit_of_measurement" not in _odometer(hass).options["sensor"]
    assert not _odometer(hass).options.get(DOMAIN)


async def test_a_unit_the_user_picked_since_is_left_alone(hass: HomeAssistant, no_bmw) -> None:
    entry, runtime, _trip = await _account(hass)
    coordinator = runtime.coordinator
    registry = er.async_get(hass)

    coordinator.display_units = unit_choices({"unit_distance": "mi"})
    async_apply_sensor_units(hass, entry.entry_id, coordinator)
    registry.async_update_entity_options(
        _odometer(hass).entity_id, "sensor", {"unit_of_measurement": "km"}
    )

    coordinator.display_units = unit_choices({})
    async_apply_sensor_units(hass, entry.entry_id, coordinator)
    assert _odometer(hass).options["sensor"]["unit_of_measurement"] == "km"
    assert not _odometer(hass).options.get(DOMAIN)


async def test_the_car_s_own_display_setting_is_read(hass: HomeAssistant, no_bmw) -> None:
    _entry, runtime, _trip = await _account(hass)
    coordinator = runtime.coordinator
    await coordinator.async_handle_message(
        {
            "vin": VIN,
            "data": {
                DESC_DISPLAY_DISTANCE[0]: {
                    "value": "mi",
                    "unit": None,
                    "timestamp": dt_util.utcnow().isoformat(),
                }
            },
        }
    )
    await hass.async_block_till_done()

    # The odometer sensor's own unit (km) comes first.
    assert car_distance_unit(hass, coordinator, VIN) == "km"
    assert car_fuel_unit(hass, coordinator, VIN) == "l"
    assert car_distance_unit(hass, coordinator, None) == "km"


AVG_CONSUMPTION = "vehicle.drivetrain.avgElectricRangeConsumption"


async def test_electric_consumption_is_shown_per_kwh_and_stored_as_sent(
    hass: HomeAssistant, no_bmw
) -> None:
    """Configure -> Units -> Electric consumption (D#536): display only."""

    entry, runtime, _trip = await _account(hass)
    coordinator = runtime.coordinator
    await coordinator.async_handle_message(
        {
            "vin": VIN,
            "data": {
                AVG_CONSUMPTION: {
                    "value": 20.0,
                    "unit": "kWh/100km",
                    "timestamp": dt_util.utcnow().isoformat(),
                }
            },
        }
    )
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{VIN}_{AVG_CONSUMPTION}")
    assert entity_id is not None
    assert hass.states.get(entity_id).attributes["unit_of_measurement"] == "kWh/100km"
    assert car_consumption_unit(hass, coordinator, VIN) == "100km"

    coordinator.display_units = unit_choices({"unit_electric": "mi_kwh"})
    async_apply_sensor_units(hass, entry.entry_id, coordinator)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.attributes["unit_of_measurement"] == "mi/kWh"
    assert round(float(state.state), 2) == 3.11  # 100 / 20 / 1.609344
    # What the car sent is kept as it was.
    assert coordinator.get_state(VIN, AVG_CONSUMPTION).value == 20.0
    assert coordinator.get_state(VIN, AVG_CONSUMPTION).unit == "kWh/100km"
    assert car_consumption_unit(hass, coordinator, VIN) == "mi_kwh"

    coordinator.display_units = unit_choices({})
    async_apply_sensor_units(hass, entry.entry_id, coordinator)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes["unit_of_measurement"] == "kWh/100km"
