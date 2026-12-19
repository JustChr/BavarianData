"""The sensors read off the stored history: month totals, costs, health, range, mileage.

Built by ``sensor.py``; what they show is worked out HA-free in
``sensor_values.py`` and ``history/``.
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
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.entity import EntityCategory
from homeassistant.util import dt as dt_util

from .car_signals import DESC_ODOMETER, EFFICIENCY_LIVE_DESCRIPTORS
from .coordinator import CardataCoordinator
from .entity import CardataEntity
from .history.health import degradation_series, usable_capacity
from .history.summary import (
    driving_summary,
    sessions_in_month,
    summarise,
    trips_in_month,
)
from . import sensor_values


# String metadata values -> Home Assistant sensor enums.


class CardataChargingSummarySensor(CardataEntity, SensorEntity):
    """Base for the sensors derived from recorded charging sessions.

    Values are recomputed on read rather than cached, and the state is rewritten
    both when a session lands and just after midnight -- otherwise a "this
    month" total would still show last month's figure on the 1st, which is
    exactly the sort of quietly-wrong number this feature must avoid.
    """

    _attr_should_poll = False

    def __init__(self, coordinator: CardataCoordinator, vin: str, key: str) -> None:
        super().__init__(coordinator, vin, key)

    @property
    def _summary(self) -> dict[str, Any]:
        history = self._coordinator.history
        if history is None:
            return {}
        now = dt_util.now()
        return summarise(
            sessions_in_month(
                history.sessions(self.vin),
                year=now.year,
                month=now.month,
                localize=dt_util.as_local,
            ),
            hybrid=self._coordinator.is_plug_in_hybrid(self.vin),
            battery_capacity_kwh=self._coordinator.battery_capacity_kwh(self.vin),
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_history,
                self._handle_update,
            )
        )
        self.async_on_remove(
            async_track_time_change(self.hass, self._handle_rollover, hour=0, minute=0, second=10)
        )

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin == self.vin:
            self.schedule_update_ha_state()

    @callback
    def _handle_rollover(self, _now: datetime) -> None:
        self.schedule_update_ha_state()


class _MonthTotal:
    """``last_reset`` for a ``TOTAL`` that starts again each month (E2)."""

    @property
    def last_reset(self) -> datetime | None:
        return sensor_values.month_start(dt_util.now())


class CardataChargingCostMonthSensor(_MonthTotal, CardataChargingSummarySensor):
    """What charging has cost so far this calendar month."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_translation_key = "charging_cost_month"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "charging_cost_month")
        self._attr_native_unit_of_measurement = coordinator.pricing.currency

    @property
    def native_value(self) -> Any:
        return self._summary.get("cost")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.cost_month_attributes(self._summary))
        return attrs


class CardataChargingCostSessionSensor(CardataEntity, SensorEntity):
    """What the most recently finished charging session cost."""

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_translation_key = "charging_cost_session"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "charging_cost_session")
        self._attr_native_unit_of_measurement = coordinator.pricing.currency

    @property
    def _latest(self) -> Any:
        history = self._coordinator.history
        if history is None:
            return None
        found = history.sessions(self.vin, limit=1)
        return found[0] if found else None

    @property
    def native_value(self) -> Any:
        return sensor_values.session_cost(self._latest)

    @property
    def last_reset(self) -> datetime | None:
        return sensor_values.session_reset(self._latest)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.session_cost_attributes(self._latest))
        return attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_history,
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin == self.vin:
            self.schedule_update_ha_state()


class CardataChargingEnergyMonthSensor(_MonthTotal, CardataChargingSummarySensor):
    """Energy delivered to the battery this calendar month."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "kWh"
    _attr_translation_key = "charging_energy_month"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "charging_energy_month")

    @property
    def native_value(self) -> Any:
        return self._summary.get("energy_kwh")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Adds this month's source mix (``sensor_values.energy_month_attributes``)."""

        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.energy_month_attributes(self._summary))
        return attrs


class CardataChargingCostPerDistanceSensor(CardataChargingSummarySensor):
    """Charging cost per 100 km, from the odometer read at each session.

    Only created when the odometer is actually streaming, and stays ``None``
    until two sessions have bracketed some distance -- one reading cannot
    describe a gap.
    """

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "charging_cost_per_100km"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "charging_cost_per_100km")
        self._attr_native_unit_of_measurement = f"{coordinator.pricing.currency}/100 km"

    @property
    def native_value(self) -> Any:
        return self._summary.get("cost_per_100km")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs["distance_km"] = self._summary.get("distance_km")
        return attrs


class CardataBatteryHealthSensor(CardataEntity, SensorEntity):
    """Usable HV-battery capacity, learned from wide-SoC charges.

    The single state a user should read for "how healthy is my battery". It
    refuses to show a figure until it has enough good samples *and* those samples
    agree with BMW's own capacity number: until then the state is
    ``learning_n`` (shown as "Learning (n/10)") rather than a value that would jump around as early,
    noisy samples arrive. The degradation trend and the vs-new figure ride along
    as attributes so the card can draw them without a second data source.
    """

    _attr_should_poll = False
    _attr_translation_key = "battery_health"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "battery_health")

    @property
    def _health(self) -> Any:
        history = self._coordinator.history
        sessions = [] if history is None else history.sessions(self.vin)
        return usable_capacity(
            sessions,
            nominal_kwh=self._coordinator.battery_nominal_kwh(self.vin),
            sanity_kwh=self._coordinator.battery_capacity_kwh(self.vin),
        )

    @property
    def native_value(self) -> Any:
        return sensor_values.battery_health_state(self._health)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        history = self._coordinator.history
        trend = (
            None
            if history is None
            else degradation_series(
                history.sessions(self.vin), limit=sensor_values.HEALTH_TREND_POINTS
            )
        )
        attrs.update(sensor_values.battery_health_attributes(self._health, trend))
        return attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_history,
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin == self.vin:
            self.schedule_update_ha_state()


class CardataRealRangeSensor(CardataEntity, SensorEntity):
    """How far the car really goes from its current charge.

    The one number BMW's own estimate is always being second-guessed against,
    so it is worth the entity slot the rest of this layer spends on services and
    attributes: usable capacity divided by consumption the charging ledger
    actually measured, scaled to the state of charge right now. Everything that
    explains it -- which window the consumption came from, which side of the
    charger, whose capacity, and what the car itself is predicting -- rides as
    attributes; the seasonal trend is left to ``get_efficiency`` rather than
    rewritten into the recorder on every SoC tick.

    Stays ``unknown`` until the ledger can support a figure. There is no
    "Learning" state to fall back on here the way battery health has one: a
    distance sensor has to be a distance, and a range invented from a nameplate
    consumption is precisely the number that strands someone.
    """

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "km"
    # Whole kilometers: the inputs are a capacity good to ~1 kWh and a
    # consumption good to 0.1 kWh/100 km, so a decimal place here would be
    # precision the measurement doesn't have -- and the car's own display,
    # which this sits next to, shows whole kilometres too.
    _attr_suggested_display_precision = 0
    _attr_translation_key = "real_range"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "real_range")
        self._cached: dict[str, Any] | None = None
        # What the cached profile was computed from, so the heartbeat can tell
        # "nothing moved" from "nobody told us" without walking the ledger.
        self._inputs: tuple[Any, ...] | None = None

    @property
    def _profile(self) -> dict[str, Any]:
        """The efficiency profile, recomputed only when something moved it.

        Both the state and the attributes read this, and each state write asks
        for both; the balance behind it walks every stored session, so caching
        between signals keeps a charging car's SoC ticks cheap.
        """

        if self._cached is None:
            self._inputs = self._live_inputs()
            self._cached = self._coordinator.efficiency(self.vin, months=0)
        return self._cached

    def _live_inputs(self) -> tuple[Any, ...]:
        """The two figures the profile reads off the stream rather than the ledger.

        Both are O(1) dictionary reads, which is the point: the heartbeat can
        check them on every tick, and only the rare tick where one has actually
        moved pays for recomputing the profile.
        """

        return (
            self._coordinator.bmw_range_km(self.vin),
            self._coordinator.battery_capacity_kwh(self.vin),
        )

    @property
    def native_value(self) -> Any:
        return sensor_values.real_range_state(self._profile)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.real_range_attributes(self._profile))
        attrs.update(
            sensor_values.outside_attributes(self._coordinator.outside_temperature(self.vin))
        )
        return attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._coordinator.signal_history, self._handle_update
            )
        )
        # The range from *here* moves with every SoC tick, not only when a
        # charge lands.
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._coordinator.signal_soc_estimate, self._handle_update
            )
        )
        # ...and the two figures it is measured *against* -- BMW's own range and
        # the pack capacity -- move with neither: they are plain stream messages.
        # Without this the first write after a restart, taken before the stream
        # has delivered anything, is the last one a parked car ever gets, and the
        # card's comparison against BMW silently disappears until the next charge.
        self.async_on_remove(
            self._coordinator.router.subscribe(
                self.vin, EFFICIENCY_LIVE_DESCRIPTORS, self._handle_descriptor
            )
        )
        # A restart delivers those same two figures with no signal at all: every
        # descriptor entity restores its own state and pushes it back into the
        # coordinator, silently, in whatever order the platform adds them. This
        # entity's one write can therefore happen before the figures it is
        # measured against exist -- and on a parked car, which streams nothing
        # for hours, that first write is the last one. The stream heartbeat is
        # the tick that always comes, so it is what notices.
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._coordinator.signal_diagnostics, self._handle_heartbeat
            )
        )

    @callback
    def _handle_descriptor(self, vin: str, _descriptor: str) -> None:
        # Only the two readings the profile reads live (the router's filter):
        # recomputing it walks every stored session.
        self._handle_update(vin)

    @callback
    def _handle_heartbeat(self) -> None:
        if self._cached is not None and self._live_inputs() == self._inputs:
            return
        self._handle_update(self.vin)

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin != self.vin:
            return
        self._cached = None
        self.schedule_update_ha_state()


class CardataDrivingDistanceMonthSensor(_MonthTotal, CardataEntity, SensorEntity):
    """How far the car has been driven this calendar month, from trip records.

    The single "how much am I driving" figure; the per-class split rides as
    attributes and the full month-in-review (consumption, recuperation, top
    destinations, cost) is served by ``get_driving_summary`` rather than spawning
    an entity per number (roadmap rule 1). Recomputed on read and rewritten both
    when a trip lands and just after midnight, so "this month" is never stale.
    """

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "km"
    # Whole kilometers: the trips' sum showed as "1,460.00 km".
    _attr_suggested_display_precision = 0
    _attr_translation_key = "driving_distance_month"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "driving_distance_month")

    @property
    def _summary(self) -> dict[str, Any]:
        history = self._coordinator.history
        if history is None:
            return {}
        now = dt_util.now()
        return driving_summary(
            trips_in_month(
                history.trips(self.vin),
                year=now.year,
                month=now.month,
                localize=dt_util.as_local,
            )
        )

    @property
    def native_value(self) -> Any:
        return self._summary.get("total_km")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.driving_month_attributes(self._summary))
        return attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                self._coordinator.signal_trips,
                self._handle_update,
            )
        )
        self.async_on_remove(
            async_track_time_change(self.hass, self._handle_rollover, hour=0, minute=0, second=10)
        )

    @callback
    def _handle_update(self, vin: str) -> None:
        if vin == self.vin:
            self.schedule_update_ha_state()

    @callback
    def _handle_rollover(self, _now: datetime) -> None:
        self.schedule_update_ha_state()


class CardataLastVehicleReportSensor(CardataEntity, SensorEntity):
    """When the car last reported its odometer, by the car's own clock.

    "Last Message Received" is when Home Assistant heard from BMW; this is when
    the car spoke. The two part ways for a car parked without reception, whose
    report arrives hours late (discussion #56). Created disabled: on a car with
    a heartbeat it changes every few minutes, and only a logbook needs it.
    """

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "last_vehicle_report"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "last_vehicle_report")

    @property
    def native_value(self) -> datetime | None:
        return self._coordinator.last_vehicle_report(self.vin)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            self._coordinator.router.subscribe(self.vin, DESC_ODOMETER, self._handle_update)
        )

    @callback
    def _handle_update(self, _vin: str, _descriptor: str) -> None:
        self.schedule_update_ha_state()


class CardataMileageAllowanceSensor(CardataEntity, SensorEntity):
    """How far the car is under (+) or over (-) its mileage allowance's plan to date.

    The one number of the mileage overview (``mileage.py``); the rest of the
    allowance -- used, remaining, km a day left, projected end -- rides as
    attributes, and the full overview is ``get_mileage_report``'s. Unknown
    while the car has no allowance (Configure -> Mileage allowance). Created
    disabled, like the roadmap's other additions.
    """

    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = "km"
    _attr_suggested_display_precision = 0
    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "mileage_allowance"

    def __init__(self, coordinator: CardataCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "mileage_allowance")

    @property
    def _allowance(self) -> dict[str, Any]:
        return self._coordinator.mileage_report(self.vin).get("allowance") or {}

    @property
    def native_value(self) -> Any:
        return self._allowance.get("balance_km")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = dict(super().extra_state_attributes)
        attrs.update(sensor_values.mileage_attributes(self._allowance))
        return attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        for unsubscribe in (
            self._coordinator.router.subscribe(self.vin, DESC_ODOMETER, self._handle_update),
            async_dispatcher_connect(
                self.hass, self._coordinator.signal_mileage, self._handle_allowance
            ),
            async_track_time_change(self.hass, self._handle_rollover, hour=0, minute=0, second=10),
        ):
            self.async_on_remove(unsubscribe)

    @callback
    def _handle_update(self, _vin: str, _descriptor: str) -> None:
        self.schedule_update_ha_state()

    @callback
    def _handle_allowance(self, vin: str) -> None:
        if vin == self.vin:
            self.schedule_update_ha_state()

    @callback
    def _handle_rollover(self, _now: datetime) -> None:
        # The plan to date grows every day even while the car stands still.
        self.schedule_update_ha_state()
