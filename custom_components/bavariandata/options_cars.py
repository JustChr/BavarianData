"""The Configure screens with settings a car holds for itself.

Charging costs, the evcc bridge, Trips, the mileage allowance and the
configurator picture's upholstery describe a car, so an account with more than one picks the car first and the screen
stores that car's values (``vehicle_options.py``); a single-car account sees
no picker. :class:`PerCarScreens` is mixed into ``CardataOptionsFlowHandler``
(``options_flow.py``) and relies on its ``_config_entry``, ``_get_runtime``,
``_picked_vin``, ``_trips_pending``, ``_bridge_options``,
``_upholstery_choices`` and ``_spritmonitor_pending``. The arithmetic
and checks are HA-free in ``flow_answers.py``.
"""

from __future__ import annotations

from dataclasses import dataclass

from typing import TYPE_CHECKING, Any
from collections.abc import Awaitable, Callable, Mapping

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlowResult, OptionsFlow
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_BRIDGE_PREFIX,
    DEFAULT_BRIDGE_RETAIN,
    DEFAULT_BRIDGE_STREAM_HIDE_POSITION,
    DEFAULT_HISTORY_RETAIN_MONTHS,
    DEFAULT_HOME_ZONE,
    DEFAULT_STATISTICS_IMPORT,
    DEFAULT_TRIP_COMMUTE_GAP_MIN,
    DEFAULT_TRIP_DEFAULT_CLASS,
    OPTION_ABRP_API_KEY,
    OPTION_ABRP_ENABLED,
    OPTION_ABRP_POSITION,
    OPTION_ABRP_TOKEN,
    OPTION_SPRITMONITOR_APP_ID,
    OPTION_SPRITMONITOR_ENABLED,
    OPTION_SPRITMONITOR_TANK,
    OPTION_SPRITMONITOR_TOKEN,
    OPTION_SPRITMONITOR_VEHICLE,
    OPTION_BRIDGE_ENABLED,
    OPTION_BRIDGE_PREFIX,
    OPTION_BRIDGE_RETAIN,
    OPTION_BRIDGE_STREAM,
    OPTION_BRIDGE_STREAM_HIDE_POSITION,
    OPTION_CHARGE_LOCATIONS,
    OPTION_CHARGING_LOSS_PERCENT,
    OPTION_CONFIGURATOR_UPHOLSTERY,
    OPTION_GRID_ENERGY_ENTITY,
    OPTION_HISTORY_RETAIN_MONTHS,
    OPTION_PRICE_CURRENCY,
    OPTION_PRICE_ENTITY,
    OPTION_PRICE_FIXED,
    OPTION_PRICE_MODE,
    OPTION_STATISTICS_IMPORT,
    OPTION_TRIP_COMMUTE_GAP,
    OPTION_TRIP_DEBUG,
    OPTION_TRIP_DEFAULT_CLASS,
    OPTION_TRIP_DETECTION,
    OPTION_BATTERY_NOMINAL_KWH,
    OPTION_FUEL_TANK_L,
    OPTION_HOME_ZONE,
    OPTION_TRIP_GEOCODE,
    OPTION_TRIP_WEATHER,
    OPTION_TRIP_PHONE_IN_CAR,
    OPTION_TRIP_PHONE_IN_CAR_2,
    OPTION_TRIP_PHONE_TRACKER,
    OPTION_TRIP_PHONE_TRACKER_2,
    OPTION_TRIP_TRACK,
    OPTION_TRIP_WORK_ZONE,
    SIGNAL_VEHICLE_IMAGE,
    TRIP_DETECTION_CHOICES,
    TRIP_DETECTION_LIVE,
    UPHOLSTERY_DEFAULT,
)
from .abrp import AbrpConfig, api_key, async_check
from .spritmonitor import (
    SpritmonitorConfig,
    Target as SpritmonitorTarget,
    app_id as spritmonitor_app_id,
    async_targets as spritmonitor_targets,
)
from .bridge import async_clear_shared
from .configurator import async_upholstery
from .distance import car_distance_unit
from .evcc import BridgeConfig, bridge_payloads, evcc_yaml
from .flow_answers import (
    LEASE_COST_SECTION,
    SHARED_SECTION,
    abrp_check_error,
    abrp_error,
    car_labels,
    evcc_vehicles,
    mileage_prefill,
    merge_form,
    mileage_to_store,
    mileage_typed,
    phone_route_follows,
    cent_unit,
    price_display,
    price_error,
    split_shared,
    spritmonitor_error,
    spritmonitor_targets_error,
    spritmonitor_to_store,
    to_display,
)
from .history.classify import DEFAULT_CLASS_CHOICES
from .history.pricing import (
    DEFAULT_CURRENCY,
    MODE_ENTITY,
    MODE_FIXED,
    MODE_NONE,
    PricingConfig,
    vehicle_pricing,
)
from .mileage import (
    KEY_END as MILEAGE_END,
    KEY_EXTRA_PRICE as MILEAGE_EXTRA_PRICE,
    KEY_KIND as MILEAGE_KIND,
    KEY_PER_YEAR as MILEAGE_PER_YEAR,
    KEY_START as MILEAGE_START,
    KEY_START_KM as MILEAGE_START_KM,
    KEY_TOLERANCE_KM as MILEAGE_TOLERANCE_KM,
    KEY_UNUSED_REFUND as MILEAGE_UNUSED_REFUND,
    KIND_LEASE,
    KIND_NONE,
    KIND_YEARLY,
    KINDS as MILEAGE_KINDS,
    allowance_settings,
)
from .sensor_plan import is_cost_sensor
from .stream_share import sweeps
from .trip_settings import account_trip_settings, vehicle_trip_settings
from .vehicle_options import (
    ABRP_OPTIONS,
    BRIDGE_OPTIONS,
    SPRITMONITOR_OPTIONS,
    CAR_DETAILS_OPTIONS,
    CHARGING_OPTIONS,
    TRIP_OPTIONS,
    mileage_allowances,
    abrp_values,
    bridge_values,
    car_details,
    mileage_values,
    store_abrp,
    store_bridge,
    store_spritmonitor,
    spritmonitor_values,
    store_car_details,
    store_mileage,
    store_upholstery,
    store_values,
    upholstery_for,
    values_for,
)

# The vehicle picker's form field (not an option).
_VEHICLE_FIELD = "vehicle"
# The phone screen's pairs (tracker, in-car sensor), in priority order.
PHONE_PAIRS = (
    (OPTION_TRIP_PHONE_TRACKER, OPTION_TRIP_PHONE_IN_CAR),
    (OPTION_TRIP_PHONE_TRACKER_2, OPTION_TRIP_PHONE_IN_CAR_2),
)
PHONE_KEYS = tuple(key for pair in PHONE_PAIRS for key in pair)
# ``CarScreen.vin`` before a car is picked (``None`` means "no car known").
_PICK = object()
# The Spritmonitor screen's second step: the logbook vehicle and tank, as
# ``"<vehicle>:<tank>"`` (``spritmonitor.Target.key``).
_SPRITMONITOR_TARGET_FIELD = "spritmonitor_target"


@dataclass(frozen=True, slots=True)
class CarScreen:
    """Which car a per-car screen edits, and how its form is laid out.

    With more than one car the screen edits the car picked first (``vin`` is
    ``_PICK`` until one has been), and the settings every car shares sit in an
    "All vehicles" section below the car's own. With one car, or none yet, it
    edits the account-wide settings on behalf of that car, in one flat form.
    """

    vehicles: list[tuple[str, str]]
    per_vehicle: bool
    vin: Any
    # The car's name for the form's description (the entry's title without one).
    label: str

    @property
    def unpicked(self) -> bool:
        """Two or more cars and none picked yet: the picker comes first."""

        return self.vin is _PICK

    def schema(
        self,
        car_fields: dict[Any, Any],
        shared_fields: dict[Any, Any],
        *,
        collapsed: bool = True,
        flat: dict[Any, Any] | None = None,
    ) -> vol.Schema:
        """The car's fields, then the shared ones: in a section with two cars.

        ``flat`` orders a one-car form differently where a screen wants that;
        by default it is the car's fields, then the shared ones.
        """

        if self.per_vehicle:
            return vol.Schema(
                {
                    **car_fields,
                    vol.Required(SHARED_SECTION): section(
                        vol.Schema(shared_fields), {"collapsed": collapsed}
                    ),
                }
            )
        return vol.Schema(flat if flat is not None else {**car_fields, **shared_fields})


if TYPE_CHECKING:
    from .runtime import CardataRuntimeData

    _FlowBase = OptionsFlow
else:
    _FlowBase = object


class PerCarScreens(_FlowBase):
    """The per-car screens of the options flow, and the picker in front of them."""

    if TYPE_CHECKING:
        # What ``CardataOptionsFlowHandler`` provides.
        _config_entry: ConfigEntry
        _picked_vin: str | None
        _trips_pending: tuple[dict[str, Any], dict[str, Any]]
        _bridge_options: dict[str, Any] | None
        _upholstery_choices: tuple[str | None, list[tuple[str, str]]]

        def _get_runtime(self) -> CardataRuntimeData | None: ...

    # --- which car ----------------------------------------------------------

    def _vehicles(self) -> list[tuple[str, str]]:
        """``(vin, label)`` for each car on the account, in name order."""

        runtime = self._get_runtime()
        if runtime is None:
            return []
        coordinator = runtime.coordinator
        return car_labels(
            (
                vin,
                (coordinator.device_metadata.get(vin) or {}).get("name")
                or coordinator.names.get(vin)
                or vin,
            )
            for vin in coordinator.data
        )

    def _car_screen(self) -> CarScreen:
        """The car a per-car screen edits now (see :class:`CarScreen`)."""

        vehicles = self._vehicles()
        vin: Any
        if len(vehicles) > 1:
            vin = self._picked_vin if self._picked_vin in dict(vehicles) else _PICK
        else:
            vin = vehicles[0][0] if vehicles else None
        return CarScreen(vehicles, len(vehicles) > 1, vin, self._vehicle_label(vehicles, vin))

    def _car_form(
        self,
        screen: CarScreen,
        schema: vol.Schema,
        *,
        step_id: str,
        errors: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> ConfigFlowResult:
        """A per-car screen's form, its description naming the car."""

        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            errors=errors,
            description_placeholders={"vehicle": screen.label},
            **kwargs,
        )

    def _vehicle_label(self, vehicles: list[tuple[str, str]], vin: str | None) -> str:
        return dict(vehicles).get(vin or "") or self._config_entry.title

    async def _vehicle_picker(
        self,
        *,
        step_id: str,
        user_input: dict[str, Any] | None,
        then: Callable[[], Awaitable[ConfigFlowResult]],
    ) -> ConfigFlowResult:
        """Which car's settings a screen edits (only shown with two or more cars)."""

        vehicles = self._vehicles()
        if user_input is not None and user_input.get(_VEHICLE_FIELD) in dict(vehicles):
            self._picked_vin = user_input[_VEHICLE_FIELD]
            return await then()
        schema = vol.Schema(
            {
                vol.Required(_VEHICLE_FIELD, default=vehicles[0][0]): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=vin, label=label)
                            for vin, label in vehicles
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        # Not the last step: HA labels the button "Next" instead of "Submit",
        # because nothing is saved until the car's own form is submitted.
        return self.async_show_form(step_id=step_id, data_schema=schema, last_step=False)

    async def async_step_trips_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="trips_vehicle", user_input=user_input, then=self.async_step_action_trips
        )

    async def async_step_charging_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="charging_vehicle",
            user_input=user_input,
            then=self.async_step_action_charging_costs,
        )

    async def async_step_bridge_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="bridge_vehicle", user_input=user_input, then=self.async_step_action_evcc_bridge
        )

    async def async_step_abrp_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="abrp_vehicle", user_input=user_input, then=self.async_step_action_abrp
        )

    async def async_step_spritmonitor_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="spritmonitor_vehicle",
            user_input=user_input,
            then=self.async_step_action_spritmonitor,
        )

    async def async_step_mileage_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="mileage_vehicle", user_input=user_input, then=self.async_step_action_mileage
        )

    async def async_step_upholstery_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="upholstery_vehicle",
            user_input=user_input,
            then=self.async_step_action_upholstery,
        )

    async def async_step_car_details_vehicle(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._vehicle_picker(
            step_id="car_details_vehicle",
            user_input=user_input,
            then=self.async_step_action_car_details,
        )

    # --- charging costs -----------------------------------------------------

    async def async_step_action_charging_costs(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure how charging energy is turned into money.

        Deliberately not a tariff editor: users already have a price entity from
        Tibber/Nordpool/aWATTar, or a flat rate they know. Until a mode other
        than "none" is picked, no cost entity is created at all.

        The wallbox meter and the charging losses describe a car -- two cars
        can charge at two wallboxes, through two different chargers -- so an
        account with more than one car picks the car first, and the tariff,
        history and statistics settings every car shares sit in the expanded
        "All vehicles" section below that car's own. A single-car account sees
        the form as it always was.
        """

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_charging_vehicle()
        vin = screen.vin

        options = dict(self._config_entry.options)
        car = values_for(options, vin, CHARGING_OPTIONS)
        price_fields = {
            vol.Required(
                OPTION_PRICE_MODE,
                default=options.get(OPTION_PRICE_MODE, MODE_NONE),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[MODE_NONE, MODE_FIXED, MODE_ENTITY],
                    translation_key="price_mode",
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                OPTION_PRICE_FIXED,
                description={"suggested_value": options.get(OPTION_PRICE_FIXED)},
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, step="any", mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                OPTION_PRICE_ENTITY,
                description={"suggested_value": options.get(OPTION_PRICE_ENTITY)},
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["sensor", "input_number"])
            ),
            vol.Required(
                OPTION_PRICE_CURRENCY,
                default=options.get(OPTION_PRICE_CURRENCY, DEFAULT_CURRENCY),
            ): str,
        }
        car_fields = {
            vol.Optional(
                OPTION_GRID_ENERGY_ENTITY,
                description={"suggested_value": car.get(OPTION_GRID_ENERGY_ENTITY)},
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Required(
                OPTION_CHARGING_LOSS_PERCENT,
                default=car.get(OPTION_CHARGING_LOSS_PERCENT) or 0,
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=30, step=0.5, mode=selector.NumberSelectorMode.BOX
                )
            ),
        }
        history_fields = {
            vol.Required(
                OPTION_HISTORY_RETAIN_MONTHS,
                default=options.get(OPTION_HISTORY_RETAIN_MONTHS, DEFAULT_HISTORY_RETAIN_MONTHS),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0, max=120, step=1, mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                OPTION_STATISTICS_IMPORT,
                default=options.get(OPTION_STATISTICS_IMPORT, DEFAULT_STATISTICS_IMPORT),
            ): selector.BooleanSelector(),
            vol.Required(
                OPTION_CHARGE_LOCATIONS,
                default=bool(options.get(OPTION_CHARGE_LOCATIONS, False)),
            ): selector.BooleanSelector(),
        }
        schema = screen.schema(
            car_fields,
            {**price_fields, **history_fields},
            # Expanded, unlike the other screens' shared sections: the price is
            # the main thing this screen is for.
            collapsed=False,
            flat={**price_fields, **car_fields, **history_fields},
        )

        def _form(errors: dict[str, str] | None = None) -> ConfigFlowResult:
            return self._car_form(screen, schema, step_id="action_charging_costs", errors=errors)

        if user_input is None:
            return _form()

        submitted, shared = split_shared(user_input, CHARGING_OPTIONS)
        if error := price_error(shared):
            return _form({"base": error})

        options = merge_form(options, shared, (OPTION_PRICE_FIXED, OPTION_PRICE_ENTITY))
        options = store_values(
            options, submitted, CHARGING_OPTIONS, vin=vin, per_vehicle=screen.per_vehicle
        )
        # Apply immediately rather than reloading the entry: BMW allows only one
        # concurrent stream per account, so a reload risks racing the reconnect.
        runtime = self._get_runtime()
        if runtime is not None:
            if (
                runtime.coordinator.pricing.enabled
                and not PricingConfig.from_options(options).enabled
            ):
                self._remove_cost_sensors()
            runtime.coordinator.pricing = PricingConfig.from_options(options)
            runtime.coordinator.vehicle_pricing = vehicle_pricing(options)
            if runtime.history is not None:
                months = int(shared.get(OPTION_HISTORY_RETAIN_MONTHS, 0) or 0)
                runtime.history.retain_months = months if months > 0 else None
                remember = bool(shared.get(OPTION_CHARGE_LOCATIONS))
                runtime.history.remember_locations = remember
                if not remember:
                    # Off means gone, not merely "no new ones".
                    runtime.history.forget_locations()
            if runtime.statistics is not None:
                enabled = bool(shared.get(OPTION_STATISTICS_IMPORT, True))
                was_enabled = runtime.statistics.enabled
                runtime.statistics.enabled = enabled
                if enabled:
                    # A changed tariff or retention window changes the series, so
                    # rebuild rather than wait for the next recorded session.
                    await runtime.statistics.async_publish(force=True)
                elif was_enabled:
                    # Turning it off has to take the published series with it --
                    # otherwise a stale mirror lingers on the Energy dashboard.
                    await runtime.statistics.async_remove()
        return self.async_create_entry(title="", data=options)

    def _remove_cost_sensors(self) -> None:
        """The tariff was cleared: the cost sensors go, as they never come without one."""

        registry = er.async_get(self.hass)
        for entity in er.async_entries_for_config_entry(registry, self._config_entry.entry_id):
            if entity.domain == "sensor" and is_cost_sensor(entity.unique_id):
                registry.async_remove(entity.entity_id)

    # --- evcc bridge --------------------------------------------------------

    async def async_step_action_evcc_bridge(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Publish the car's live state for a charge controller to read.

        The one setting in this integration that *pushes* data to something
        which then acts on it, which is why it is off by default and why
        switching it off clears what was published rather than leaving evcc
        charging against a state of charge frozen at that moment.

        Whether a car is published -- for evcc, and its whole stream for any
        other app -- is always the car's own (a company car charged elsewhere
        stays off the broker, VIN included, and a car added later starts off,
        even on an account that had one car); the position
        rule, the topic prefix and the retained flag are shared, in the
        collapsed "All vehicles" section.
        """

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_bridge_vehicle()
        vin = screen.vin

        options = dict(self._config_entry.options)
        before = BridgeConfig.from_options(options)
        car = bridge_values(options, vin)
        car_fields = {
            vol.Required(
                OPTION_BRIDGE_ENABLED, default=bool(car.get(OPTION_BRIDGE_ENABLED))
            ): selector.BooleanSelector(),
            vol.Required(
                OPTION_BRIDGE_STREAM, default=bool(car.get(OPTION_BRIDGE_STREAM))
            ): selector.BooleanSelector(),
        }
        shared_fields = {
            vol.Required(
                OPTION_BRIDGE_STREAM_HIDE_POSITION,
                default=bool(
                    options.get(
                        OPTION_BRIDGE_STREAM_HIDE_POSITION, DEFAULT_BRIDGE_STREAM_HIDE_POSITION
                    )
                ),
            ): selector.BooleanSelector(),
            vol.Optional(
                OPTION_BRIDGE_PREFIX,
                description={
                    "suggested_value": options.get(OPTION_BRIDGE_PREFIX) or DEFAULT_BRIDGE_PREFIX
                },
            ): selector.TextSelector(),
            vol.Required(
                OPTION_BRIDGE_RETAIN,
                default=bool(options.get(OPTION_BRIDGE_RETAIN, DEFAULT_BRIDGE_RETAIN)),
            ): selector.BooleanSelector(),
        }
        schema = screen.schema(car_fields, shared_fields)

        def _form(errors: dict[str, str] | None = None) -> ConfigFlowResult:
            return self._car_form(screen, schema, step_id="action_evcc_bridge", errors=errors)

        if user_input is None:
            return _form()

        submitted, shared = split_shared(user_input, BRIDGE_OPTIONS)

        # Refuse to switch on a bridge with nowhere to publish. Tested on the
        # *presence* of an MQTT config entry, not on it being loaded: "you have
        # not set up MQTT" is unambiguous and actionable, while a broker that
        # happens to be reconnecting is not the user's mistake to fix here.
        publishing = submitted.get(OPTION_BRIDGE_ENABLED) or submitted.get(OPTION_BRIDGE_STREAM)
        if publishing and not self.hass.config_entries.async_entries("mqtt"):
            return _form({"base": "mqtt_missing"})

        options.update(shared)
        options = store_bridge(options, vin, submitted)
        after = BridgeConfig.from_options(options)
        runtime = self._get_runtime()
        bridge = None if runtime is None else runtime.bridge
        if runtime is not None and bridge is not None:
            # Switched off -- the whole bridge or one car: remove what was
            # published. Otherwise a charge controller keeps charging against a
            # state of charge that stopped updating the moment the switch was
            # cleared -- the one genuinely dangerous failure mode of pushing
            # data out.
            if before.any_enabled and not after.any_enabled:
                await bridge.async_clear_all()
            else:
                for known in runtime.coordinator.data:
                    if before.publishes(known) and not after.publishes(known):
                        await bridge.async_clear_vehicle(known)
            # Applied in place rather than by reloading the entry: BMW allows
            # one concurrent stream per account, so a reload risks racing the
            # reconnect (same reason as the energy-sources step).
            # What the shared stream leaves behind is found by asking the
            # broker, which takes a few seconds: in the background, so the
            # dialog closes at once.
            for sweep in sweeps(before, after, runtime.coordinator.data):
                self.hass.async_create_task(
                    async_clear_shared(
                        self.hass,
                        prefix=sweep.prefix,
                        vins=sweep.vins,
                        position_only=sweep.position_only,
                    )
                )
            bridge.apply_config(after)
            if bridge.enabled:
                await bridge.async_publish_all(force=True)
        if not after.publishes(vin or ""):
            # The evcc configuration is for a car published for evcc; someone
            # who only shares the stream has nothing to paste.
            return self.async_create_entry(title="", data=options)
        # Saved now, not when the snippet screen is submitted: the bridge is
        # already publishing, and a dialog closed with X there left it on until
        # the next restart switched it off again (F1).
        self.hass.config_entries.async_update_entry(self._config_entry, options=options)
        self._bridge_options = options
        return await self.async_step_evcc_snippet()

    async def async_step_evcc_snippet(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Hand over the paste-ready evcc config, then save.

        Shown here as well as through the ``get_evcc_config`` action because
        this is the moment it is wanted: the user has just switched the bridge
        on, and the next thing they do is edit ``evcc.yaml``.
        """

        options = self._bridge_options or dict(self._config_entry.options)
        if user_input is None:
            return self.async_show_form(
                step_id="evcc_snippet",
                data_schema=vol.Schema({}),
                description_placeholders={"snippet": self._evcc_snippet(options)},
            )
        return self.async_create_entry(title="", data=options)

    def _evcc_snippet(self, options: dict[str, Any]) -> str:
        """Every known car as one evcc ``vehicles:`` block.

        Only topics that are actually being published are referenced -- a
        plugin pointed at a topic no message ever arrives on makes evcc log a
        read error on every update cycle.
        """

        config = BridgeConfig.from_options(options)
        runtime = self._get_runtime()
        if not config.any_enabled or runtime is None:
            return "(the bridge is switched off -- nothing is published)"
        coordinator = runtime.coordinator
        blocks = []
        for vin in coordinator.data:
            if not config.publishes(vin):
                continue
            metadata = coordinator.device_metadata.get(vin, {})
            blocks.append(
                evcc_yaml(
                    prefix=config.prefix,
                    vin=vin,
                    title=metadata.get("name") or coordinator.names.get(vin),
                    capacity_kwh=coordinator.battery_capacity_kwh(vin),
                    topics=tuple(bridge_payloads(coordinator.bridge_snapshot(vin))) or None,
                )
            )
        return evcc_vehicles(blocks)

    # --- ABRP ---------------------------------------------------------------

    async def async_step_action_abrp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Send the car's live state to ABRP (``abrp.py``).

        The car's switch, token and position are always its own, even on a
        single-car account (a token belongs to one car in the ABRP app); the
        user's own API key is shared, in the collapsed "All vehicles" section
        when there are two cars. Switching on checks the token with a send that
        carries nothing but the time, so a wrong token is said here and not
        only in the log.
        """

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_abrp_vehicle()
        vin = screen.vin

        options = dict(self._config_entry.options)
        car = abrp_values(options, vin)
        if user_input is not None:
            submitted, shared = split_shared(user_input, ABRP_OPTIONS)
            car = submitted
            options[OPTION_ABRP_API_KEY] = shared.get(OPTION_ABRP_API_KEY)
        car_fields = {
            vol.Required(
                OPTION_ABRP_ENABLED, default=bool(car.get(OPTION_ABRP_ENABLED))
            ): selector.BooleanSelector(),
            vol.Optional(
                OPTION_ABRP_TOKEN,
                description={"suggested_value": car.get(OPTION_ABRP_TOKEN) or ""},
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            vol.Required(
                OPTION_ABRP_POSITION, default=bool(car.get(OPTION_ABRP_POSITION))
            ): selector.BooleanSelector(),
        }
        shared_fields = {
            vol.Optional(
                OPTION_ABRP_API_KEY,
                description={"suggested_value": options.get(OPTION_ABRP_API_KEY) or ""},
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }
        schema = screen.schema(car_fields, shared_fields)

        def _form(errors: dict[str, str] | None = None) -> ConfigFlowResult:
            return self._car_form(screen, schema, step_id="action_abrp", errors=errors)

        if user_input is None:
            return _form()
        if vin is None:
            return _form({"base": "no_vins"})

        own_key = (options.get(OPTION_ABRP_API_KEY) or "").strip()
        if own_key:
            options[OPTION_ABRP_API_KEY] = own_key
        else:
            options.pop(OPTION_ABRP_API_KEY, None)
        enabled = bool(car.get(OPTION_ABRP_ENABLED))
        token = (car.get(OPTION_ABRP_TOKEN) or "").strip()
        key = api_key(options)
        problem = abrp_error(enabled=enabled, token=token, key=key)
        if problem is None and enabled:
            result = await async_check(
                async_get_clientsession(self.hass), key=key, token=token, now=dt_util.utcnow()
            )
            problem = abrp_check_error(result)
        if problem is not None:
            return _form({problem[0]: problem[1]})

        options = store_abrp(
            options,
            vin,
            {
                OPTION_ABRP_ENABLED: enabled,
                OPTION_ABRP_TOKEN: token,
                OPTION_ABRP_POSITION: bool(car.get(OPTION_ABRP_POSITION)),
            },
        )
        runtime = self._get_runtime()
        push = None if runtime is None else runtime.abrp
        if push is not None:
            # In place, like every screen here: a reload would restart the stream.
            push.apply_config(AbrpConfig.from_options(options))
            push.async_schedule(vin)
        return self.async_create_entry(title="", data=options)

    # --- Spritmonitor --------------------------------------------------------

    async def async_step_action_spritmonitor(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Log the car's finished charges in Spritmonitor.de (``spritmonitor.py``).

        The switch and the token are the car's own, even on a single-car
        account (the token and the logbook vehicle belong to one car); the
        user's own application id is shared. Switching on asks Spritmonitor
        for the account's vehicles, which checks the token too, and the next
        screen picks the vehicle whose logbook the charges go into.
        """

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_spritmonitor_vehicle()
        vin = screen.vin

        options = dict(self._config_entry.options)
        car = spritmonitor_values(options, vin)
        before = dict(car)
        if user_input is not None:
            submitted, shared = split_shared(user_input, SPRITMONITOR_OPTIONS)
            # The form's own fields as submitted: an emptied token field is
            # left out of the input, and must clear the token, not keep it.
            car = {
                **car,
                OPTION_SPRITMONITOR_ENABLED: bool(submitted.get(OPTION_SPRITMONITOR_ENABLED)),
                OPTION_SPRITMONITOR_TOKEN: submitted.get(OPTION_SPRITMONITOR_TOKEN) or "",
            }
            options[OPTION_SPRITMONITOR_APP_ID] = shared.get(OPTION_SPRITMONITOR_APP_ID)
        car_fields = {
            vol.Required(
                OPTION_SPRITMONITOR_ENABLED, default=bool(car.get(OPTION_SPRITMONITOR_ENABLED))
            ): selector.BooleanSelector(),
            vol.Optional(
                OPTION_SPRITMONITOR_TOKEN,
                description={"suggested_value": car.get(OPTION_SPRITMONITOR_TOKEN) or ""},
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }
        shared_fields = {
            vol.Optional(
                OPTION_SPRITMONITOR_APP_ID,
                description={"suggested_value": options.get(OPTION_SPRITMONITOR_APP_ID) or ""},
            ): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }
        schema = screen.schema(car_fields, shared_fields)

        def _form(errors: dict[str, str] | None = None) -> ConfigFlowResult:
            return self._car_form(screen, schema, step_id="action_spritmonitor", errors=errors)

        if user_input is None:
            return _form()
        if vin is None:
            return _form({"base": "no_vins"})

        own_id = (options.get(OPTION_SPRITMONITOR_APP_ID) or "").strip()
        if own_id:
            options[OPTION_SPRITMONITOR_APP_ID] = own_id
        else:
            options.pop(OPTION_SPRITMONITOR_APP_ID, None)
        enabled = bool(car.get(OPTION_SPRITMONITOR_ENABLED))
        token = (car.get(OPTION_SPRITMONITOR_TOKEN) or "").strip()
        app = spritmonitor_app_id(options)
        problem = spritmonitor_error(enabled=enabled, token=token, app_id=app)
        if problem is not None:
            return _form({problem[0]: problem[1]})
        if not enabled:
            values = spritmonitor_to_store(
                before, enabled=False, token=token, target=None, now=dt_util.utcnow()
            )
            return self._save_spritmonitor(options, vin, values)

        result, targets = await spritmonitor_targets(
            async_get_clientsession(self.hass), app=app, token=token
        )
        problem = spritmonitor_targets_error(result, targets)
        if problem is not None:
            return _form({problem[0]: problem[1]})
        self._spritmonitor_pending = (
            {**before, OPTION_SPRITMONITOR_TOKEN: token},
            options,
            targets,
        )
        return await self.async_step_spritmonitor_target()

    async def async_step_spritmonitor_target(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Which logbook vehicle (and which of its electricity tanks) gets the charges."""

        before, options, targets = self._spritmonitor_pending
        screen = self._car_screen()
        vin = screen.vin
        by_key: dict[str, SpritmonitorTarget] = {target.key: target for target in targets}
        if not by_key or vin is None:
            return await self.async_step_action_spritmonitor()
        current = (
            f"{before.get(OPTION_SPRITMONITOR_VEHICLE)}:{before.get(OPTION_SPRITMONITOR_TANK)}"
        )
        picked = None if user_input is None else user_input.get(_SPRITMONITOR_TARGET_FIELD)
        if picked in by_key:
            values = spritmonitor_to_store(
                before,
                enabled=True,
                token=before.get(OPTION_SPRITMONITOR_TOKEN) or "",
                target=by_key[picked],
                now=dt_util.utcnow(),
            )
            return self._save_spritmonitor(options, vin, values)
        schema = vol.Schema(
            {
                vol.Required(
                    _SPRITMONITOR_TARGET_FIELD,
                    default=current if current in by_key else targets[0].key,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=target.key, label=target.label)
                            for target in targets
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self._car_form(screen, schema, step_id="spritmonitor_target")

    def _save_spritmonitor(
        self, options: dict[str, Any], vin: str, values: dict[str, Any]
    ) -> ConfigFlowResult:
        options = store_spritmonitor(options, vin, values)
        runtime = self._get_runtime()
        push = None if runtime is None else runtime.spritmonitor
        if push is not None:
            # In place, like every screen here: a reload would restart the stream.
            push.apply_config(SpritmonitorConfig.from_options(options))
            push.async_schedule(vin)
        return self.async_create_entry(title="", data=options)

    # --- the configurator picture's upholstery -------------------------------

    async def async_step_action_upholstery(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """What the car's seats are covered in, for its configurator picture.

        BMW's basic data doesn't say, so the configurator draws BMW's default
        unless the user picks the car's own from its model's list (asked once
        per car, when the screen opens). Always the car's own setting, even on
        a single-car account, so a car added later starts from the default.
        Submit redraws this car only: the plain spin while the dialog waits,
        the rest in the background. Nothing is saved when it can't be drawn;
        the form stays, with the pick and the reason.
        """

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_upholstery_vehicle()
        vin = screen.vin
        runtime = self._get_runtime()
        if runtime is None:
            return self.async_abort(reason="runtime_missing")
        if vin is None:
            return self.async_abort(reason="no_vins")
        label = screen.label
        if self._upholstery_choices[0] != vin:
            raw = (runtime.coordinator.device_metadata.get(vin) or {}).get("raw_data") or {}
            found = await async_upholstery(
                runtime.session, raw, languages=(self.hass.config.language,)
            )
            self._upholstery_choices = (vin, found)
        choices = self._upholstery_choices[1]
        if not choices:
            return self.async_abort(
                reason="upholstery_none", description_placeholders={"vehicle": label}
            )

        def _form(picked: str | None, errors: dict[str, str] | None = None) -> ConfigFlowResult:
            schema = vol.Schema(
                {
                    vol.Required(
                        OPTION_CONFIGURATOR_UPHOLSTERY,
                        default=picked if picked in dict(choices) else UPHOLSTERY_DEFAULT,
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            # BMW's own names for the model, as BMW's market
                            # names them; only "BMW's default" is translated.
                            options=[
                                selector.SelectOptionDict(
                                    value=UPHOLSTERY_DEFAULT, label=UPHOLSTERY_DEFAULT
                                ),
                                *(
                                    selector.SelectOptionDict(value=code, label=name)
                                    for code, name in choices
                                ),
                            ],
                            translation_key="upholstery",
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            )
            return self.async_show_form(
                step_id="action_upholstery",
                data_schema=schema,
                errors=errors,
                description_placeholders={"vehicle": label},
            )

        if user_input is None:
            return _form(upholstery_for(self._config_entry.options, vin))
        picked = user_input.get(OPTION_CONFIGURATOR_UPHOLSTERY)
        code = picked if picked in dict(choices) else None

        # The image platform imports Home Assistant's image component; only
        # pull it in when this screen is actually used.
        from .image import (  # noqa: PLC0415
            async_refresh_configurator_render,
            async_schedule_full_render,
        )

        options = store_upholstery(self._config_entry.options, vin, code)
        reason = await async_refresh_configurator_render(
            self.hass, runtime, vin, full=False, options=options
        )
        if reason:
            return _form(code, {OPTION_CONFIGURATOR_UPHOLSTERY: f"configurator_{reason}"})
        # Saved before the entity is told, so the full render reads the pick.
        self.hass.config_entries.async_update_entry(self._config_entry, options=options)
        async_dispatcher_send(self.hass, SIGNAL_VEHICLE_IMAGE, vin)
        async_schedule_full_render(self.hass, runtime, vin)
        return self.async_create_entry(title="", data=options)

    # --- what the car doesn't send about itself -----------------------------

    async def async_step_action_car_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The car's battery size when new, and its tank size (#381, #240).

        Only what applies to this car: the battery size for a car with a
        battery that sends 0 or nothing for it (once it sends its own, that
        wins and the field is gone), the tank size for a car with an engine.
        Always the car's own setting, even on a single-car account: a car
        added later must not inherit another's sizes. Applies at once.
        """

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_car_details_vehicle()
        vin = screen.vin
        runtime = self._get_runtime()
        if runtime is None:
            return self.async_abort(reason="runtime_missing")
        if vin is None:
            return self.async_abort(reason="no_vins")
        coordinator = runtime.coordinator
        current = car_details(self._config_entry.options).get(vin, {})
        fields: dict[Any, Any] = {}
        if (
            not coordinator.is_combustion_only(vin)
            and coordinator.bmw_battery_nominal_kwh(vin) is None
        ):
            fields[
                vol.Optional(
                    OPTION_BATTERY_NOMINAL_KWH,
                    description={"suggested_value": current.get(OPTION_BATTERY_NOMINAL_KWH)},
                )
            ] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5,
                    max=200,
                    step=0.1,
                    unit_of_measurement="kWh",
                    mode=selector.NumberSelectorMode.BOX,
                )
            )
        if coordinator.is_combustion_only(vin) or coordinator.is_plug_in_hybrid(vin):
            fields[
                vol.Optional(
                    OPTION_FUEL_TANK_L,
                    description={"suggested_value": current.get(OPTION_FUEL_TANK_L)},
                )
            ] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=10,
                    max=150,
                    step=1,
                    unit_of_measurement="L",
                    mode=selector.NumberSelectorMode.BOX,
                )
            )
        if not fields:
            return self.async_abort(
                reason="car_details_none", description_placeholders={"vehicle": screen.label}
            )
        if user_input is None:
            return self._car_form(screen, vol.Schema(fields), step_id="action_car_details")
        # A field not on this screen keeps what the car holds for it.
        shown = {str(key) for key in fields}
        values = {
            key: (user_input.get(key) if key in shown else current.get(key))
            for key in CAR_DETAILS_OPTIONS
        }
        options = store_car_details(self._config_entry.options, vin, values)
        coordinator.car_details = car_details(options)
        return self.async_create_entry(title="", data=options)

    # --- trips --------------------------------------------------------------

    async def async_step_action_trips(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure trip classification, detection and address resolution.

        Most trip settings describe a car (or whoever drives it), so an account
        with more than one car picks the car first (``trips_vehicle``) and its
        form stores a complete set for that car alone (see
        ``trip_settings.py``). A single-car account sees no picker and keeps
        editing the account-wide keys. Address resolution and the trip-capture
        diagnostics stay account-wide; with several cars they sit in a
        collapsed "All vehicles" section, so it is plain they are shared.

        The work zone drives commute classification (home <-> work); the default
        type is what every other trip gets, and the commute stop tolerance lets a
        commute survive an errand on the way (see ``history/classify.py``).
        Address resolution is off by default: turning it on sends the coordinates
        of trip endpoints outside a known zone to OpenStreetMap's Nominatim -- the
        resulting address string is stored, never the coordinates themselves.
        Route recording is a separate opt-in: turning it on stores each trip's
        GPS track (raw coordinates, each stamped with its time) so a map can draw
        where -- and when -- the car went. The one trip setting that persists
        coordinates to disk.
        """

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_trips_vehicle()
        vin = screen.vin

        options = dict(self._config_entry.options)
        # What applies to this car right now: its own settings if it has any.
        values = values_for(options, vin, TRIP_OPTIONS)
        car_fields = {
            vol.Optional(
                OPTION_TRIP_WORK_ZONE,
                description={"suggested_value": values.get(OPTION_TRIP_WORK_ZONE)},
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="zone")),
            vol.Required(
                OPTION_TRIP_DEFAULT_CLASS,
                default=values.get(OPTION_TRIP_DEFAULT_CLASS, DEFAULT_TRIP_DEFAULT_CLASS),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(DEFAULT_CLASS_CHOICES),
                    translation_key=OPTION_TRIP_DEFAULT_CLASS,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(
                OPTION_TRIP_COMMUTE_GAP,
                default=values.get(OPTION_TRIP_COMMUTE_GAP, DEFAULT_TRIP_COMMUTE_GAP_MIN),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=180,
                    step=5,
                    unit_of_measurement="min",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                OPTION_TRIP_DETECTION,
                default=values.get(OPTION_TRIP_DETECTION, TRIP_DETECTION_LIVE),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(TRIP_DETECTION_CHOICES),
                    translation_key=OPTION_TRIP_DETECTION,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(
                OPTION_TRIP_TRACK,
                default=values.get(OPTION_TRIP_TRACK, False),
            ): selector.BooleanSelector(),
        }
        # Home is the account's (#382): the zone in force, pre-filled, so a
        # home zone deleted since shows Home Assistant's Home it fell back to.
        runtime = self._get_runtime()
        home_now = (
            runtime.coordinator.places.home_entity_id()
            if runtime is not None
            else options.get(OPTION_HOME_ZONE) or DEFAULT_HOME_ZONE
        )
        home_field = {
            vol.Required(OPTION_HOME_ZONE, default=home_now): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="zone")
            ),
        }
        shared_fields = {
            **home_field,
            vol.Required(
                OPTION_TRIP_GEOCODE,
                default=options.get(OPTION_TRIP_GEOCODE, False),
            ): selector.BooleanSelector(),
            vol.Required(
                OPTION_TRIP_WEATHER,
                default=options.get(OPTION_TRIP_WEATHER, False),
            ): selector.BooleanSelector(),
            vol.Required(
                OPTION_TRIP_DEBUG,
                default=options.get(OPTION_TRIP_DEBUG, False),
            ): selector.BooleanSelector(),
        }
        # One car: home first, then the car's trip settings and the rest.
        schema = screen.schema(
            car_fields, shared_fields, flat={**home_field, **car_fields, **shared_fields}
        )

        if user_input is None:
            return self._car_form(
                screen,
                schema,
                step_id="action_trips",
                # *Next* where the phone screen follows with the settings in
                # force; a form can't know what is about to be picked.
                last_step=not phone_route_follows(values),
            )

        submitted = dict(user_input)
        shared = submitted.pop(SHARED_SECTION, None) or {
            key: submitted[key]
            for key in (
                OPTION_HOME_ZONE,
                OPTION_TRIP_GEOCODE,
                OPTION_TRIP_WEATHER,
                OPTION_TRIP_DEBUG,
            )
            if key in submitted
        }
        submitted.pop(OPTION_HOME_ZONE, None)
        # Not on this form: kept as they are unless the phone screen changes them.
        for key in PHONE_KEYS:
            submitted[key] = values.get(key)
        if phone_route_follows(submitted):
            self._trips_pending = (submitted, shared)
            return await self.async_step_trips_phone()
        return self._save_trips(submitted, shared)

    async def async_step_trips_phone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Where the route of a car on end-of-trip reports comes from.

        Shown after Trips only to a car that records its route and reports only
        once parked: such a car sends nothing while driving, so its route can
        come from a phone that rides along (``phone_route.py``).
        """

        screen = self._car_screen()
        submitted, shared = self._trips_pending
        errors: dict[str, str] = {}
        if user_input is not None:
            given = {key: user_input.get(key) or None for key in PHONE_KEYS}
            for tracker_key, in_car_key in PHONE_PAIRS:
                if given[in_car_key] and not given[tracker_key]:
                    errors[in_car_key] = "phone_required"
            if not errors:
                return self._save_trips({**submitted, **given}, shared)
            submitted = {
                **submitted,
                **{tracker_key: given[tracker_key] for tracker_key, _ in PHONE_PAIRS},
            }
        schema = vol.Schema(
            {
                vol.Optional(
                    OPTION_TRIP_PHONE_TRACKER,
                    description={"suggested_value": submitted.get(OPTION_TRIP_PHONE_TRACKER)},
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="device_tracker")),
                vol.Optional(
                    OPTION_TRIP_PHONE_IN_CAR,
                    description={"suggested_value": submitted.get(OPTION_TRIP_PHONE_IN_CAR)},
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="binary_sensor")),
                vol.Optional(
                    OPTION_TRIP_PHONE_TRACKER_2,
                    description={"suggested_value": submitted.get(OPTION_TRIP_PHONE_TRACKER_2)},
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="device_tracker")),
                vol.Optional(
                    OPTION_TRIP_PHONE_IN_CAR_2,
                    description={"suggested_value": submitted.get(OPTION_TRIP_PHONE_IN_CAR_2)},
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="binary_sensor")),
            }
        )
        return self._car_form(screen, schema, step_id="trips_phone", errors=errors)

    def _save_trips(self, submitted: dict[str, Any], shared: Mapping[str, Any]) -> ConfigFlowResult:
        screen = self._car_screen()
        options = dict(self._config_entry.options)
        options = store_values(
            options, submitted, TRIP_OPTIONS, vin=screen.vin, per_vehicle=screen.per_vehicle
        )
        options[OPTION_TRIP_GEOCODE] = bool(shared.get(OPTION_TRIP_GEOCODE))
        options[OPTION_TRIP_WEATHER] = bool(shared.get(OPTION_TRIP_WEATHER))
        options[OPTION_TRIP_DEBUG] = bool(shared.get(OPTION_TRIP_DEBUG))
        options[OPTION_HOME_ZONE] = shared.get(OPTION_HOME_ZONE) or DEFAULT_HOME_ZONE
        # Apply immediately rather than reloading (one concurrent stream per
        # account means a reload risks racing the reconnect).
        runtime = self._get_runtime()
        if runtime is not None:
            coordinator = runtime.coordinator
            # Classification settings apply to the next trip that closes; already
            # stored trips keep the class they were recorded with (correct them
            # from the card). Route recording takes effect on the next trip that
            # opens. Detection applies from the next report or fix on: a live
            # trip already open still closes on its timers; in ``reports`` mode
            # no new one opens.
            coordinator.trip_settings = account_trip_settings(options)
            coordinator.vehicle_trip_settings = vehicle_trip_settings(options)
            # A phone route starts with the next trip; positions held so far
            # are let go, since they were gathered under the old settings.
            coordinator.watch_phone_routes()
            if coordinator.geocoder is not None:
                coordinator.geocoder.enabled = options[OPTION_TRIP_GEOCODE]
            # Route weather: waypoints from the next trip on, and the stored
            # trips filled in soon after it is switched on.
            if coordinator.route_weather is not None:
                coordinator.route_weather.enabled = options[OPTION_TRIP_WEATHER]
                if options[OPTION_TRIP_WEATHER]:
                    coordinator.weather.schedule_backfill()
                    coordinator.weather.schedule_day()
                else:
                    coordinator.weather.cancel_backfill()
                    coordinator.weather.cancel_day()
            # Trip-capture diagnostics apply immediately (next message onward).
            coordinator.trip_debug = options[OPTION_TRIP_DEBUG]
            # Home: from the next trip, charge and position on.
            coordinator.home_zone_entity = options[OPTION_HOME_ZONE]
        return self.async_create_entry(title="", data=options)

    # --- mileage allowance --------------------------------------------------
    #
    # A lease or a yearly limit (insurance) per car, compared with the odometer
    # log (``mileage.py``). Always the car's own -- even on a single-car account
    # -- so a car added later never inherits a lease. Two screens: the kind,
    # then that kind's form (HA forms can't show fields conditionally).

    def _miles(self, vin: str) -> bool:
        """Whether the car counts in miles (``distance.car_distance_unit``).

        Not Home Assistant's unit system alone: a UK install is metric but its
        car counts in miles, and typed miles were stored as km (issue #126).
        """

        runtime = self._get_runtime()
        coordinator = runtime.coordinator if runtime is not None else None
        return car_distance_unit(self.hass, coordinator, vin) == "mi"

    def _mileage_number(self, *, maximum: int, miles: bool) -> selector.NumberSelector:
        return selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=maximum,
                step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="mi" if miles else "km",
            )
        )

    async def async_step_action_mileage(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Which kind of mileage allowance the car has, if any."""

        screen = self._car_screen()
        if screen.unpicked:
            return await self.async_step_mileage_vehicle()
        vin = screen.vin
        current = mileage_values(self._config_entry.options, vin)
        kind = current.get(MILEAGE_KIND) if allowance_settings(current) else KIND_NONE
        schema = vol.Schema(
            {
                vol.Required(MILEAGE_KIND, default=kind): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(MILEAGE_KINDS),
                        mode=selector.SelectSelectorMode.LIST,
                        translation_key=MILEAGE_KIND,
                    )
                )
            }
        )
        placeholders = {"vehicle": screen.label}
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = user_input.get(MILEAGE_KIND)
            if vin is None:
                errors["base"] = "no_vins"
            elif chosen == KIND_LEASE:
                return await self.async_step_mileage_lease()
            elif chosen == KIND_YEARLY:
                return await self.async_step_mileage_yearly()
            else:
                return self._save_mileage(vin, {MILEAGE_KIND: KIND_NONE})
        # Not the last step unless "None" is picked; "Next" fits every choice.
        return self.async_show_form(
            step_id="action_mileage",
            data_schema=schema,
            description_placeholders=placeholders,
            errors=errors,
            last_step=False,
        )

    def _save_mileage(self, vin: str, values: dict[str, Any]) -> ConfigFlowResult:
        options = store_mileage(dict(self._config_entry.options), vin, values)
        runtime = self._get_runtime()
        if runtime is not None:
            # Applies at once: the sensor and the card recompute on the signal.
            runtime.coordinator.mileage_allowances = mileage_allowances(options)
            async_dispatcher_send(self.hass, runtime.coordinator.signal_mileage, vin)
        return self.async_create_entry(title="", data=options)

    def _lease_cost_section(self, values: Mapping[str, Any], miles: bool) -> Any:
        """The lease's terms for km over or under (#325): collapsed until set."""

        currency = self._config_entry.options.get(OPTION_PRICE_CURRENCY) or DEFAULT_CURRENCY

        def price() -> selector.NumberSelector:
            # In cents, as contracts print it: "20.06 ct/km" (#325).
            return selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=1000,
                    step=0.01,
                    mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement=cent_unit(currency, miles),
                )
            )

        shown = {
            MILEAGE_EXTRA_PRICE: price_display(values.get(MILEAGE_EXTRA_PRICE), miles),
            MILEAGE_UNUSED_REFUND: price_display(values.get(MILEAGE_UNUSED_REFUND), miles),
            MILEAGE_TOLERANCE_KM: to_display(values.get(MILEAGE_TOLERANCE_KM), miles),
        }
        fields = {
            vol.Optional(
                MILEAGE_EXTRA_PRICE, description={"suggested_value": shown[MILEAGE_EXTRA_PRICE]}
            ): price(),
            vol.Optional(
                MILEAGE_UNUSED_REFUND,
                description={"suggested_value": shown[MILEAGE_UNUSED_REFUND]},
            ): price(),
            vol.Optional(
                MILEAGE_TOLERANCE_KM, description={"suggested_value": shown[MILEAGE_TOLERANCE_KM]}
            ): self._mileage_number(maximum=100000, miles=miles),
        }
        collapsed = not any(value for value in shown.values())
        return section(vol.Schema(fields), {"collapsed": collapsed})

    async def async_step_mileage_lease(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """A lease or financing: start, end, allowance a year, odometer at handover."""

        return await self._mileage_form(user_input, step_id="mileage_lease", kind=KIND_LEASE)

    async def async_step_mileage_yearly(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """A yearly limit: the day it renews, the allowance, the odometer that day."""

        return await self._mileage_form(user_input, step_id="mileage_yearly", kind=KIND_YEARLY)

    async def _mileage_form(
        self, user_input: dict[str, Any] | None, *, step_id: str, kind: str
    ) -> ConfigFlowResult:
        screen = self._car_screen()
        vin = screen.vin
        assert isinstance(vin, str)  # the kind step refuses an account without a car
        miles = self._miles(vin)
        current = mileage_values(self._config_entry.options, vin)
        values = dict(current) if current.get(MILEAGE_KIND) == kind else {}
        if user_input is not None:
            values = mileage_typed(user_input, miles)
        else:
            values = mileage_prefill(values, kind, dt_util.now().date())
        start_km = values.get(MILEAGE_START_KM)
        if start_km is None and user_input is None:
            # The handover reading is unknown to us; today's is the honest
            # prefill, and the field's help line says so. A car on screen means
            # a running entry: without one there are no cars to pick.
            runtime = self._get_runtime()
            start_km = None if runtime is None else runtime.coordinator.odometer_km(vin)
        fields: dict[Any, Any] = {
            vol.Required(
                MILEAGE_START, description={"suggested_value": values.get(MILEAGE_START)}
            ): selector.DateSelector(),
        }
        if kind == KIND_LEASE:
            fields[
                vol.Required(MILEAGE_END, description={"suggested_value": values.get(MILEAGE_END)})
            ] = selector.DateSelector()
        fields[
            vol.Required(
                MILEAGE_PER_YEAR,
                description={"suggested_value": to_display(values.get(MILEAGE_PER_YEAR), miles)},
            )
        ] = self._mileage_number(maximum=200000, miles=miles)
        fields[
            vol.Required(
                MILEAGE_START_KM, description={"suggested_value": to_display(start_km, miles)}
            )
        ] = self._mileage_number(maximum=2000000, miles=miles)
        if kind == KIND_LEASE:
            # Optional: a lease saved without the section keeps no terms.
            fields[vol.Optional(LEASE_COST_SECTION, default={})] = self._lease_cost_section(
                values, miles
            )
        placeholders = {"vehicle": screen.label}

        errors: dict[str, str] = {}
        if user_input is not None:
            stored, errors = mileage_to_store(kind, values, dt_util.now().date())
            if not errors:
                return self._save_mileage(vin, stored)
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(fields),
            description_placeholders=placeholders,
            errors=errors,
        )
