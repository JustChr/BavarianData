"""Binary sensors and device triggers in a real Home Assistant.

The rules are tested HA-free (``tests/test_binary_sensor_plan.py``,
``tests/test_vehicle_triggers.py``); this is the half that only runs inside
Home Assistant: the entities' states and device classes, the registry bringing
them back on a reload, and a device trigger offered, attached and fired off the
bus.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.bavariandata import device_trigger
from custom_components.bavariandata.account import lead_entry
from custom_components.bavariandata.const import DOMAIN, EVENT_SITUATION, EVENT_ZONE_ARRIVED

from .conftest import VIN, make_entry, set_up

DOOR = "vehicle.cabin.door.row1.driver.isOpen"
LOCK = "vehicle.cabin.door.status"
STAMP = "2026-10-24T08:00:00Z"


async def _car(hass: HomeAssistant, no_bmw):
    entry = make_entry(vehicle_metadata={VIN: {"modelName": "i5 eDrive40", "brand": "BMW"}})
    await set_up(hass, entry)
    coordinator = entry.runtime_data.coordinator
    await coordinator.async_handle_message(
        {
            "vin": VIN,
            "data": {
                DOOR: {"value": True, "timestamp": STAMP},
                LOCK: {"value": "LOCKED", "timestamp": STAMP},
            },
        }
    )
    await hass.async_block_till_done()
    (device,) = [
        d
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        if (DOMAIN, VIN) in d.identifiers
    ]
    return entry, device


def _binary(hass: HomeAssistant, entry, suffix: str):
    registry = er.async_get(hass)
    (found,) = [
        e
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain == "binary_sensor" and e.unique_id == f"{VIN}_{suffix}"
    ]
    return found


async def test_a_streamed_boolean_is_a_binary_sensor_with_its_class(
    hass: HomeAssistant, no_bmw
) -> None:
    entry, _device = await _car(hass, no_bmw)

    door = _binary(hass, entry, DOOR)
    state = hass.states.get(door.entity_id)
    assert state.state == "on"
    assert state.attributes["device_class"] == "opening"

    trip = hass.states.get(_binary(hass, entry, "trip_in_progress").entity_id)
    assert trip.state == "off"
    assert "started" not in trip.attributes

    # A reload brings both back from the registry, as themselves.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(door.entity_id).state == "on"
    assert hass.states.get(_binary(hass, entry, "trip_in_progress").entity_id) is not None


async def test_a_restored_binary_sensor_hands_its_reading_back_to_the_coordinator(
    hass: HomeAssistant, no_bmw
) -> None:
    """Review E5: HA showed the trunk open, Assist said nothing was open.

    The sensors gave their saved state back to the coordinator; the binary
    sensors kept theirs to themselves. A lock's ``on`` (unlocked) goes back as
    BMW's ``False``.
    """

    trunk, lock = "vehicle.body.trunk.isOpen", "vehicle.body.trunk.isLocked"
    entry = make_entry()
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    ids = {
        descriptor: registry.async_get_or_create(
            "binary_sensor", DOMAIN, f"{VIN}_{descriptor}", config_entry=entry
        ).entity_id
        for descriptor in (trunk, lock)
    }
    mock_restore_cache(
        hass,
        [
            State(ids[trunk], "on", {"timestamp": STAMP}),
            State(ids[lock], "on"),  # no saved timestamp: its last change dates it
        ],
    )

    await set_up(hass, entry)

    coordinator = entry.runtime_data.coordinator
    assert coordinator.get_state(VIN, trunk).value is True
    assert coordinator.get_state(VIN, trunk).timestamp == STAMP
    assert coordinator.get_state(VIN, lock).value is False
    assert hass.states.get(ids[trunk]).state == "on"
    assert hass.states.get(ids[lock]).state == "on"


async def test_the_charging_cable_is_a_plug_sensor_off_the_port_status(
    hass: HomeAssistant, no_bmw
) -> None:
    """SpotNav#2: Home Assistant's standard "cable in", in every language."""

    entry, _device = await _car(hass, no_bmw)
    assert not [
        e
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{VIN}_charging_cable"
    ]

    async def port(value: str, stamp: str = STAMP) -> str:
        await entry.runtime_data.coordinator.async_handle_message(
            {
                "vin": VIN,
                "data": {"vehicle.body.chargingPort.status": {"value": value, "timestamp": stamp}},
            }
        )
        await hass.async_block_till_done()
        return hass.states.get(_binary(hass, entry, "charging_cable").entity_id).state

    # The car's first port reading makes the sensor.
    assert await port("CONNECTED") == "on"
    cable = hass.states.get(_binary(hass, entry, "charging_cable").entity_id)
    assert cable.attributes["device_class"] == "plug"
    # #317: when the car measured it, and by which reading.
    assert cable.attributes["timestamp"] == STAMP
    assert cable.attributes["source"] == "vehicle.body.chargingPort.status"
    assert cable.attributes["from_before_restart"] is False
    assert await port("DISCONNECTED") == "off"
    # INVALID is no answer: unknown, not "unplugged" and not the last reading.
    assert await port("INVALID") == "unknown"
    assert await port("CONNECTED") == "on"

    # A reload brings it back with the car's plug state, marked as from before
    # the reload and with the time the car measured it, not the reload's (#317).
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    cable = hass.states.get(cable.entity_id)
    assert cable.state == "on"
    assert cable.attributes["timestamp"] == STAMP
    assert cable.attributes["from_before_restart"] is True

    # The car's next plug reading confirms it.
    later = "2026-10-24T09:30:00Z"
    assert await port("DISCONNECTED", later) == "off"
    cable = hass.states.get(cable.entity_id)
    assert (cable.attributes["timestamp"], cable.attributes["from_before_restart"]) == (
        later,
        False,
    )


async def test_a_car_is_offered_only_the_triggers_it_can_fire(hass: HomeAssistant, no_bmw) -> None:
    _entry, device = await _car(hass, no_bmw)

    triggers = await device_trigger.async_get_triggers(hass, device.id)
    types = {t["type"] for t in triggers}
    assert "parked_unlocked" in types  # the lock state is known
    assert "charging_started" not in types  # never streamed a charging status
    assert all(t["device_id"] == device.id and t["domain"] == DOMAIN for t in triggers)

    assert await device_trigger.async_get_triggers(hass, "no-such-device") == []


async def test_trigger_capabilities(hass: HomeAssistant) -> None:
    zone = await device_trigger.async_get_trigger_capabilities(hass, {"type": "zone_arrived"})
    assert "zone" in zone["extra_fields"].schema
    situation = await device_trigger.async_get_trigger_capabilities(
        hass, {"type": "parked_unlocked"}
    )
    (field,) = situation["extra_fields"].schema
    assert field.default()["minutes"] == 10
    assert await device_trigger.async_get_trigger_capabilities(hass, {"type": "alarm"}) == {}


async def test_a_zone_trigger_fires_for_its_car_and_zone_only(hass: HomeAssistant, no_bmw) -> None:
    entry, device = await _car(hass, no_bmw)
    ours = {"entry_id": entry.entry_id}
    calls: list[dict] = []
    config = device_trigger.TRIGGER_SCHEMA(
        {
            "platform": "device",
            "domain": DOMAIN,
            "device_id": device.id,
            "type": "zone_arrived",
            "zone": "zone.home",
        }
    )
    detach = await device_trigger.async_attach_trigger(
        hass, config, lambda run, context=None: calls.append(run), {"trigger_data": {"id": "0"}}
    )

    hass.bus.async_fire(EVENT_ZONE_ARRIVED, {**ours, "vin": VIN, "zone_entity_id": "zone.work"})
    hass.bus.async_fire(EVENT_ZONE_ARRIVED, {**ours, "vin": "OTHER", "zone_entity_id": "zone.home"})
    hass.bus.async_fire(EVENT_ZONE_ARRIVED, {**ours, "vin": VIN, "zone_entity_id": "zone.home"})
    await hass.async_block_till_done()

    (call,) = calls
    trigger = call["trigger"]
    assert trigger["type"] == "zone_arrived"
    assert trigger["id"] == "0"
    assert trigger["data"]["zone_entity_id"] == "zone.home"

    detach()
    hass.bus.async_fire(EVENT_ZONE_ARRIVED, {**ours, "vin": VIN, "zone_entity_id": "zone.home"})
    await hass.async_block_till_done()
    assert len(calls) == 1


async def test_a_situation_fires_once_it_has_lasted(hass: HomeAssistant, no_bmw) -> None:
    entry, device = await _car(hass, no_bmw)
    calls: list[dict] = []
    config = device_trigger.TRIGGER_SCHEMA(
        {
            "platform": "device",
            "domain": DOMAIN,
            "device_id": device.id,
            "type": "parked_unlocked",
            "for": {"minutes": 2},
        }
    )
    detach = await device_trigger.async_attach_trigger(
        hass, config, lambda run, context=None: calls.append(run), {"trigger_data": {}}
    )
    started = {
        "vin": VIN,
        "entry_id": entry.entry_id,
        "situation": "parked_unlocked",
        "active": True,
    }

    # Ended before it lasted: nothing.
    hass.bus.async_fire(EVENT_SITUATION, started)
    hass.bus.async_fire(EVENT_SITUATION, {**started, "active": False})
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=3))
    await hass.async_block_till_done()
    assert calls == []

    # Another situation of the car, or another car's: nothing either.
    hass.bus.async_fire(EVENT_SITUATION, {**started, "situation": "parked_window_open"})
    hass.bus.async_fire(EVENT_SITUATION, {**started, "vin": "OTHER"})

    hass.bus.async_fire(EVENT_SITUATION, started)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=3))
    await hass.async_block_till_done()
    (call,) = calls
    assert call["trigger"]["type"] == "parked_unlocked"

    detach()


def _unlocked_trigger(device, minutes: int = 2) -> dict:
    return device_trigger.TRIGGER_SCHEMA(
        {
            "platform": "device",
            "domain": DOMAIN,
            "device_id": device.id,
            "type": "parked_unlocked",
            "for": {"minutes": minutes},
        }
    )


async def test_a_trigger_saved_while_the_situation_stands_still_fires(
    hass: HomeAssistant, no_bmw
) -> None:
    """Review S5: it waited for a start that had come before it attached."""

    entry, device = await _car(hass, no_bmw)
    await entry.runtime_data.coordinator.async_handle_message(
        {
            "vin": VIN,
            "data": {LOCK: {"value": "UNLOCKED", "timestamp": dt_util.utcnow().isoformat()}},
        }
    )
    await hass.async_block_till_done()
    calls: list[dict] = []

    detach = await device_trigger.async_attach_trigger(
        hass,
        _unlocked_trigger(device),
        lambda run, context=None: calls.append(run),
        {"trigger_data": {}},
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=1))
    await hass.async_block_till_done()
    assert calls == []
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=3))
    await hass.async_block_till_done()

    (call,) = calls
    assert call["trigger"]["data"]["situation"] == "parked_unlocked"
    assert call["trigger"]["data"]["entry_id"] == entry.entry_id
    detach()


async def test_a_car_in_two_accounts_triggers_once(hass: HomeAssistant, no_bmw) -> None:
    """Review S4: both accounts stream the car and fire its events.

    A trigger matched the VIN alone and ran twice; it follows the first loaded
    account now, and the other's events pass it by.
    """

    entry, device = await _car(hass, no_bmw)
    second = make_entry(
        entry_id="account-2",
        vehicle_metadata={VIN: {"modelName": "i5 eDrive40", "brand": "BMW"}},
    )
    second.add_to_hass(hass)
    hass.config_entries.async_update_entry(second, unique_id="client-2")
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    assert lead_entry(hass, VIN) is entry

    calls: list[dict] = []
    detach = await device_trigger.async_attach_trigger(
        hass,
        device_trigger.TRIGGER_SCHEMA(
            {"platform": "device", "domain": DOMAIN, "device_id": device.id, "type": "zone_arrived"}
        ),
        lambda run, context=None: calls.append(run),
        {"trigger_data": {}},
    )
    for account in (entry, second):
        hass.bus.async_fire(
            EVENT_ZONE_ARRIVED,
            {"vin": VIN, "entry_id": account.entry_id, "zone_entity_id": "zone.home"},
        )
    await hass.async_block_till_done()

    (call,) = calls
    assert call["trigger"]["data"]["entry_id"] == entry.entry_id
    detach()

    # Unloaded, the first account leaves the car to the second.
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert lead_entry(hass, VIN) is second


async def test_the_trip_flag_follows_an_open_trip(hass: HomeAssistant, no_bmw) -> None:
    entry, _device = await _car(hass, no_bmw)
    coordinator = entry.runtime_data.coordinator
    entity_id = _binary(hass, entry, "trip_in_progress").entity_id
    progress = {"start": STAMP, "start_place": {"label": "Home"}, "distance_km": 1.0}

    with (
        patch.object(coordinator, "has_open_trip", return_value=True),
        patch.object(coordinator, "open_trip_progress", return_value=progress),
    ):
        async_dispatcher_send(hass, coordinator.signal_trip_active, VIN)
        await hass.async_block_till_done()
        state = hass.states.get(entity_id)
        assert state.state == "on"
        assert state.attributes["start_location"] == "Home"

        # Within the minute, a stream message does not rewrite the figures.
        progress["distance_km"] = 2.0
        async_dispatcher_send(hass, coordinator.signal_update, VIN, DOOR)
        await hass.async_block_till_done()
        assert hass.states.get(entity_id).attributes["distance_km"] == 1.0

    # The closing edge is written at once.
    async_dispatcher_send(hass, coordinator.signal_trip_active, VIN)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "off"
    assert "distance_km" not in hass.states.get(entity_id).attributes

    # A value that is not a boolean leaves the door sensor as it was.
    door = _binary(hass, entry, DOOR).entity_id
    await coordinator.async_handle_message(
        {"vin": VIN, "data": {DOOR: {"value": 3, "timestamp": STAMP}}}
    )
    await hass.async_block_till_done()
    assert hass.states.get(door).state == "on"
