"""Device triggers: "arrived at a zone", "left unlocked", "the alarm went off"...

The thin Home Assistant side. Which triggers a car gets, what counts as a
situation starting or ending, and the per-automation "for N minutes" all live in
``vehicle_triggers.py`` (HA-free, unit-tested); the coordinator fires the bus
events those rules produce (``test_scenarios_triggers.py``). This module only
maps a device to its VIN, listens, and hands the automation its trigger data --
the same ``trigger.data`` shape for every type.
"""

from __future__ import annotations

from typing import Any
from collections.abc import Callable, Mapping

import voluptuous as vol

from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.const import (
    CONF_DEVICE_ID,
    CONF_DOMAIN,
    CONF_FOR,
    CONF_PLATFORM,
    CONF_TYPE,
    CONF_ZONE,
)
from homeassistant.core import CALLBACK_TYPE, Event, HassJob, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import selector
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .account import lead_entry
from .const import (
    DOMAIN,
    EVENT_ALARM,
    EVENT_CHARGING_COMPLETE,
    EVENT_CHARGING_INTERRUPTED,
    EVENT_CHARGING_PAUSED,
    EVENT_CHARGING_RESUMED,
    EVENT_CHARGING_STARTED,
    EVENT_CHECK_CONTROL,
    EVENT_PRECONDITIONING,
    EVENT_SITUATION,
    EVENT_TRIP_ENDED,
    EVENT_ZONE_ARRIVED,
    EVENT_ZONE_LEFT,
)
from .vehicle_triggers import (
    DEFAULT_DURATION_S,
    LOCK_DESCRIPTORS,
    SITUATIONS,
    TRIGGER_ALARM,
    TRIGGER_ARRIVED,
    TRIGGER_CHARGING_COMPLETE,
    TRIGGER_CHARGING_INTERRUPTED,
    TRIGGER_CHARGING_PAUSED,
    TRIGGER_CHARGING_RESUMED,
    TRIGGER_CHARGING_STARTED,
    TRIGGER_CHECK_CONTROL,
    TRIGGER_LEFT,
    TRIGGER_PRECONDITIONING_FINISHED,
    TRIGGER_PRECONDITIONING_STARTED,
    TRIGGER_TRIP_ENDED,
    TRIGGER_TYPES,
    SituationDelay,
    available_triggers,
    event_matches,
    lock_state,
)

# The bus event behind each point trigger, and which side of a two-sided event
# it is (``None``: the event has one). Situations all share EVENT_SITUATION.
_POINT_EVENTS: dict[str, tuple[str, bool | None]] = {
    TRIGGER_ARRIVED: (EVENT_ZONE_ARRIVED, None),
    TRIGGER_LEFT: (EVENT_ZONE_LEFT, None),
    TRIGGER_TRIP_ENDED: (EVENT_TRIP_ENDED, None),
    TRIGGER_CHARGING_STARTED: (EVENT_CHARGING_STARTED, None),
    TRIGGER_CHARGING_COMPLETE: (EVENT_CHARGING_COMPLETE, None),
    TRIGGER_CHARGING_INTERRUPTED: (EVENT_CHARGING_INTERRUPTED, None),
    TRIGGER_CHARGING_PAUSED: (EVENT_CHARGING_PAUSED, None),
    TRIGGER_CHARGING_RESUMED: (EVENT_CHARGING_RESUMED, None),
    TRIGGER_PRECONDITIONING_STARTED: (EVENT_PRECONDITIONING, True),
    TRIGGER_PRECONDITIONING_FINISHED: (EVENT_PRECONDITIONING, False),
    TRIGGER_ALARM: (EVENT_ALARM, True),
    TRIGGER_CHECK_CONTROL: (EVENT_CHECK_CONTROL, True),
}
_ZONE_TRIGGERS = (TRIGGER_ARRIVED, TRIGGER_LEFT)

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES),
        vol.Optional(CONF_ZONE): cv.entity_domain("zone"),
        vol.Optional(CONF_FOR): cv.positive_time_period_dict,
    }
)


def _vin_for_device(hass: HomeAssistant, device_id: str) -> str | None:
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return None
    for domain, identifier in device.identifiers:
        if domain == DOMAIN:
            return identifier
    return None


def _coordinator_for_vin(hass: HomeAssistant, vin: str) -> Any:
    entry = lead_entry(hass, vin)
    return None if entry is None else entry.runtime_data.coordinator


def _from_lead(hass: HomeAssistant, vin: str, data: Mapping[str, Any]) -> bool:
    """Whether an event came from the account the car is followed in.

    A car in two accounts is streamed, and its events fired, by both: without
    this every trigger of it ran twice (review S4).
    """

    entry = lead_entry(hass, vin)
    return entry is not None and data.get("entry_id") == entry.entry_id


async def async_get_triggers(hass: HomeAssistant, device_id: str) -> list[dict[str, Any]]:
    """Only the triggers this car can actually fire."""

    vin = _vin_for_device(hass, device_id)
    coordinator = None if vin is None else _coordinator_for_vin(hass, vin)
    if coordinator is None:
        return []
    lock_values = {}
    for descriptor in LOCK_DESCRIPTORS:
        state = coordinator.get_state(vin, descriptor)
        if state is not None:
            lock_values[descriptor] = state.value
    types = available_triggers(
        coordinator.seen_descriptors(vin),
        lock_known=lock_state(lock_values) is not None,
        trips_enabled=coordinator.history is not None,
    )
    return [
        {
            CONF_PLATFORM: "device",
            CONF_DOMAIN: DOMAIN,
            CONF_DEVICE_ID: device_id,
            CONF_TYPE: trigger_type,
        }
        for trigger_type in types
    ]


async def async_get_trigger_capabilities(
    hass: HomeAssistant, config: ConfigType
) -> dict[str, vol.Schema]:
    trigger_type = config[CONF_TYPE]
    if trigger_type in _ZONE_TRIGGERS:
        return {
            "extra_fields": vol.Schema(
                {
                    vol.Optional(CONF_ZONE): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="zone")
                    )
                }
            )
        }
    if trigger_type in SITUATIONS:
        minutes = DEFAULT_DURATION_S[trigger_type] // 60
        return {
            "extra_fields": vol.Schema(
                {
                    vol.Optional(
                        CONF_FOR, default={"hours": 0, "minutes": minutes, "seconds": 0}
                    ): cv.positive_time_period_dict
                }
            )
        }
    return {}


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Attach one device trigger: run ``action`` when the car's event fires.

    The car is found from the device; a zone trigger also matches the zone.
    """
    trigger_type: str = config[CONF_TYPE]
    device_id: str = config[CONF_DEVICE_ID]
    vin = _vin_for_device(hass, device_id)
    zone: str | None = config.get(CONF_ZONE)
    job = HassJob(action, f"{DOMAIN} device trigger {trigger_type}")
    trigger_data = trigger_info["trigger_data"]

    def _run(data: Mapping[str, Any], context: Any) -> None:
        hass.async_run_hass_job(
            job,
            {
                "trigger": {
                    **trigger_data,
                    CONF_PLATFORM: "device",
                    CONF_DOMAIN: DOMAIN,
                    CONF_DEVICE_ID: device_id,
                    CONF_TYPE: trigger_type,
                    "data": data,
                    "description": f"{DOMAIN} {trigger_type}",
                }
            },
            context,
        )

    if trigger_type not in SITUATIONS:
        event_type, active = _POINT_EVENTS[trigger_type]

        @callback
        def _point(event: Event) -> None:
            if (
                vin is not None
                and event_matches(event.data, vin=vin, zone=zone, active=active)
                and _from_lead(hass, vin, event.data)
            ):
                _run(dict(event.data), event.context)

        return hass.bus.async_listen(event_type, _point)

    duration = config.get(CONF_FOR)
    seconds = duration.total_seconds() if duration is not None else DEFAULT_DURATION_S[trigger_type]
    contexts: dict[str, Any] = {}

    def _call_later(delay: float, due: Callable[[Any], None]) -> CALLBACK_TYPE:
        return async_call_later(hass, delay, callback(due))

    delay = SituationDelay(seconds, _call_later, lambda data: _run(data, contexts.get("start")))

    @callback
    def _situation(event: Event) -> None:
        if vin is None or not event_matches(event.data, vin=vin, situation=trigger_type):
            return
        if not _from_lead(hass, vin, event.data):
            return
        if event.data.get("active"):
            contexts["start"] = event.context
        delay.update(bool(event.data.get("active")), dict(event.data))

    remove = hass.bus.async_listen(EVENT_SITUATION, _situation)
    coordinator = None if vin is None else _coordinator_for_vin(hass, vin)
    standing = (
        None if coordinator is None else coordinator.events.standing_situation(vin, trigger_type)
    )
    began = None if standing is None else dt_util.parse_datetime(standing["since"])
    if coordinator is not None and standing is not None and began is not None:
        # As the start event carried it, with the car's name ``_fire`` adds.
        name = coordinator.names.get(vin)
        data = {**standing, "vehicle": name if name and name != vin else None}
        delay.resume(data, (dt_util.utcnow() - began).total_seconds())

    @callback
    def _detach() -> None:
        remove()
        delay.cancel()

    return _detach
