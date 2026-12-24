"""What the coordinator reports about a car: the read side, mixed into it.

Fuel, mileage, the battery's size, the SoC shown, the range, the outside
temperature, the evcc bridge's snapshot and the efficiency profile. Every
method reads; none changes the coordinator. A mixin rather than a helper so
the coordinator's public API -- which the engines, the entities and the
refactoring gate's probes call -- stays exactly where it was (review G).
"""

from __future__ import annotations


from datetime import datetime, UTC
from typing import TYPE_CHECKING, Any
from collections.abc import Iterable

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    OPTION_BATTERY_NOMINAL_KWH,
    OPTION_FUEL_TANK_L,
)
from .history.efficiency import TREND_MONTHS, efficiency_profile
from .history.weather_consumption import consumption_by_temperature
from .history.fuel import SOURCE_CAR, SOURCE_TANK, litres_current, litres_follow_level
from .history.health import usable_capacity
from .history.obfcm import lifetime as obfcm_lifetime
from .history.pricing import (
    PricingConfig,
)
from .evcc import BridgeSnapshot
from .plug import PLUG_DESCRIPTORS, plug_state
from .history.sessions import (
    LOCATION_UNKNOWN,
    house_supplies_this_session,
)
from .history.stretch import on_the_way, since_last_charge
from .history.stations import CHARGE_METHOD_DESCRIPTORS, KIND_DC, streamed_charge_method
from .car_signals import (
    DESC_ODOMETER,
    DESC_FUEL_L,
    DESC_FUEL_LEVEL,
    LITRES_PER_GALLON,
    DESC_BMW_RANGE,
    DESC_MAX_ENERGY,
    DESC_CHARGE_STATUS,
)
from .car_state import DescriptorState, Vehicle
from .readings import parse_time
from .mileage import mileage_report


if TYPE_CHECKING:
    from .history.store import HistoryStore


class CarReports:
    """The coordinator's read-side methods (see the module docstring)."""

    if TYPE_CHECKING:
        # What ``CardataCoordinator`` provides.
        hass: HomeAssistant
        data: dict[str, dict[str, DescriptorState]]
        history: HistoryStore | None
        coverage: Any
        charging: Any
        places: Any
        pricing: PricingConfig
        vehicle_pricing: dict[str, PricingConfig]
        trip_settings: Any
        vehicle_trip_settings: dict[str, Any]
        device_metadata: dict[str, dict[str, Any]]
        car_details: dict[str, dict[str, Any]]
        mileage_allowances: dict[str, Any]

        def _peek(self, vin: str) -> Vehicle: ...
        def get_state(self, vin: str, descriptor: str) -> DescriptorState | None: ...
        def _live_values(self, vin: str, descriptors: Iterable[str]) -> dict[str, Any]: ...
        def _value(self, vin: str, descriptor: str) -> Any: ...
        def _current_soc(self, vin: str) -> float | None: ...
        def is_plug_in_hybrid(self, vin: str) -> bool: ...
        def is_combustion_only(self, vin: str) -> bool: ...
        def is_battery_electric(self, vin: str) -> bool: ...
        def pricing_for(self, vin: str) -> PricingConfig: ...
        def home_zone_name(self) -> str | None: ...

    def odometer_km(self, vin: str) -> float | None:
        """Cumulative odometer in km, for trip distance and distance-based costing.

        Reads whichever odometer descriptor the car actually streams (see
        ``DESC_ODOMETER``) -- notably the i5's ``travelledDistance``, which the
        trip builder prefers over its GPS-track fallback. Coarse (1 km integer
        steps), so a sub-km trip that doesn't tick it still falls through to GPS.
        """

        for descriptor in DESC_ODOMETER:
            state = self.get_state(vin, descriptor)
            if state is None or state.value is None:
                continue
            try:
                return float(state.value)
            except TypeError, ValueError:
                continue
        return None

    def _fuel_litres(self, vin: str) -> float | None:
        """The fuel in the tank, in litres, or ``None``.

        ``None`` too for litres that stopped following the fill level
        (``history.fuel.litres_current``, ``litres_follow_level``): a stale figure would show a tank
        that never changes and hide every refuel the level sees. With a tank
        size under Car details, the fill level stands in for them instead.
        """

        return self._fuel_reading(vin)[0]

    def _fuel_reading(self, vin: str) -> tuple[float | None, str | None]:
        """The litres :meth:`_fuel_litres` gives, and where they came from.

        The car's own figure (``SOURCE_CAR``) and the level times the tank size
        (``SOURCE_TANK``) can differ by several litres for the same tank (#240),
        so the fuel log never compares one with the other. Nothing on a battery
        car: it streams tank fields too, and a report trip of an i3s then showed
        0 L of fuel (D#473).
        """

        if self.is_battery_electric(vin):
            return None, None
        state = self.get_state(vin, DESC_FUEL_L)
        level = self.get_state(vin, DESC_FUEL_LEVEL)
        anchor = self._peek(vin).fuel_anchor
        level_then = (
            anchor[1]
            if anchor is not None and state is not None and anchor[0] == state.at
            else None
        )
        if litres_current(
            state.at if state else None, level.at if level else None
        ) and litres_follow_level(level_then, self._numeric(vin, DESC_FUEL_LEVEL)):
            litres = self._numeric(vin, DESC_FUEL_L)
            if litres is not None:
                if state is not None and state.unit == "gal":
                    litres *= LITRES_PER_GALLON
                return litres, SOURCE_CAR
        # No current litres: the fill level times the tank size the user
        # entered under Car details (#240), when there is one.
        tank = self.car_details.get(vin, {}).get(OPTION_FUEL_TANK_L)
        percent = self._numeric(vin, DESC_FUEL_LEVEL)
        if tank and percent is not None and 0 <= percent <= 100:
            return round(tank * percent / 100, 1), SOURCE_TANK
        return None, None

    def fuel_report(self, vin: str) -> dict[str, Any]:
        """The Fuel view: tank now, refuels, consumption, BMW's lifetime figures."""

        now = datetime.now(UTC)
        report = (
            self.history.fuel_report(vin, now, hybrid=self.is_plug_in_hybrid(vin))
            if self.history is not None
            else {}
        )
        report = dict(report)
        report["tank"] = {
            "litres": self._fuel_litres(vin),
            "percent": self._numeric(vin, DESC_FUEL_LEVEL),
            "range_km": self._numeric(vin, "vehicle.drivetrain.lastRemainingRange"),
        }
        report["bmw_lifetime"] = self.obfcm_lifetime(vin)
        # What an amount entered on a refuel is taken to be in.
        report["currency"] = self.pricing_for(vin).currency
        trips = self.history.trips(vin) if self.history is not None else []
        for refuel in report.get("refuels", []):
            since, until = parse_time(refuel["window_from"]), parse_time(refuel["t"])
            if since is not None and until is not None:
                refuel["on_the_way"] = on_the_way(trips, since, until, refuel["window_km"])
        return report

    def since_last_charge(self, vin: str) -> dict[str, dict[str, Any]]:
        """The driving each charge closed, by its id (``history/stretch.py``)."""

        if self.history is None:
            return {}
        return since_last_charge(
            self.history.sessions(vin),
            self.history.trips(vin),
            capacity_kwh=self.battery_capacity_kwh(vin),
            hybrid=self.is_plug_in_hybrid(vin),
        )

    def obfcm_lifetime(self, vin: str) -> dict[str, Any] | None:
        """BMW's lifetime consumption counters (``history/obfcm.py``)."""

        return obfcm_lifetime(
            lambda descriptor: self._numeric(vin, descriptor),
            hybrid=self.is_plug_in_hybrid(vin),
        )

    def mileage_report(self, vin: str) -> dict[str, Any]:
        """How far the car is driven, and where it stands against its allowance."""

        log = self.history.odometer_log(vin) if self.history is not None else {}
        today = dt_util.as_local(datetime.now(UTC)).date()
        return mileage_report(log, today, self.mileage_allowances.get(vin), self.pricing.currency)

    def km_per_day(self, vin: str) -> float | None:
        """The car's average km a day over the last 90 days, or ``None``."""

        if self.history is None:
            return None
        return self.history.km_per_day(vin, dt_util.as_local(datetime.now(UTC)).date())

    def _odometer_timestamp(self, vin: str) -> str | None:
        """The car's own timestamp on the odometer reading ``_odometer_km`` uses."""

        for descriptor in DESC_ODOMETER:
            state = self.get_state(vin, descriptor)
            if state is not None and state.value is not None:
                return state.timestamp
        return None

    def last_vehicle_report(self, vin: str) -> datetime | None:
        """When the car last reported its odometer, by the car's clock.

        The odometer rather than the newest timestamp of anything: a parked car's
        service-demand and Check Control fields arrive on BMW's own schedule, some
        with dates months old, so "anything" would say the car reported at 9 pm
        when its last drive ended at 9 am (discussion #56).
        """

        timestamp = self._odometer_timestamp(vin)
        return parse_time(timestamp)

    def numeric(self, vin: str, descriptor: str) -> float | None:
        """A descriptor's last value as a number, or ``None`` (for ``assist_api``)."""

        return self._numeric(vin, descriptor)

    def _numeric(self, vin: str, descriptor: str) -> float | None:
        state = self.get_state(vin, descriptor)
        if state is None or isinstance(state.value, bool):
            return None
        try:
            return float(state.value)
        except TypeError, ValueError:
            return None

    def _battery_kwh(self, vin: str, descriptor: str) -> float | None:
        state = self.get_state(vin, descriptor)
        if state is None or state.value is None:
            return None
        try:
            value = float(state.value)
        except TypeError, ValueError:
            return None
        # BMW streams a sentinel (0 / "INVALID") before the value is known; a
        # zero capacity would poison both the vs-new ratio and the sanity check.
        return value if value > 0 else None

    def battery_nominal_kwh(self, vin: str) -> float | None:
        """As-new HV battery size in kWh, for the battery-health vs-new figure.

        The size the user entered under Car details wins: some cars send a
        size that isn't their usable one (#472: an i3s 120Ah sends 36.7 kWh,
        BMW publishes 37.9). Without one, the car's own figure (#381).
        """

        return self.car_details.get(vin, {}).get(
            OPTION_BATTERY_NOMINAL_KWH
        ) or self.bmw_battery_nominal_kwh(vin)

    def bmw_battery_nominal_kwh(self, vin: str) -> float | None:
        """The as-new battery size the car itself sends, or ``None``."""

        return self._battery_kwh(vin, "vehicle.drivetrain.batteryManagement.batterySizeMax")

    def battery_capacity_kwh(self, vin: str) -> float | None:
        """BMW's own current full-pack capacity in kWh, used to sanity-check ours.

        The SoC tracker already learns this from the ``maxEnergy`` stream (it
        scales SoC into energy with it), so prefer that; fall back to the raw
        descriptor for a car that streams it without an active SoC track yet.
        """

        tracking = self._peek(vin).charge.tracking
        if tracking is not None and tracking.max_energy_kwh:
            return tracking.max_energy_kwh
        return self._battery_kwh(vin, DESC_MAX_ENERGY)

    def current_soc(self, vin: str) -> float | None:
        """The best state of charge we have, live estimate first.

        Public because anything that scales the pack into something else --
        remaining real range, most obviously -- needs exactly the chain the
        internal one walks: the tracker's extrapolated figure while charging,
        the last reading otherwise.
        """

        return self._current_soc(vin)

    def outside_temperature(self, vin: str) -> dict[str, Any] | None:
        """Today's outside temperature where the car is parked, or ``None``.

        Asked once a local day while route weather is on (``trip_weather``):
        ``date``, ``temp_c`` (midpoint of the day's low and high),
        ``temp_min_c``, ``temp_max_c`` and ``source`` (``car``, or ``home``
        for a car that never sent a position). A copy; never a position.
        """

        reading = self._peek(vin).outside
        if reading is None and self.history is not None:
            # Right after a restart, until the day's first check adopts it:
            # the reading stored before the restart, if it is today's.
            stored = self.history.outside(vin)
            today = dt_util.as_local(datetime.now(UTC)).date().isoformat()
            if stored is not None and stored.get("date") == today:
                return stored
        return dict(reading) if reading is not None else None

    def bmw_range_km(self, vin: str) -> float | None:
        """BMW's own remaining *electric* range, as shown in the cluster.

        Deliberately only ``kombiRemainingElectricRange``: it is the number on
        the car's display, which is what a comparison against our measured one
        means to a user. ``lastRemainingRange`` looks like a drop-in fallback
        and is identical on a battery car, but on a plug-in hybrid it includes
        the fuel range -- comparing that against an electric range would make
        BMW's estimate look wildly optimistic for a reason that has nothing to
        do with either car's efficiency.
        """

        state = self.get_state(vin, DESC_BMW_RANGE)
        if state is None or state.value is None:
            return None
        try:
            value = float(state.value)
        except TypeError, ValueError:
            return None
        return value if value > 0 else None

    def _drive_started(self, vin: str, at: datetime) -> None:
        """A drive began: the trips engine tells charging, which ends the plug-in."""

        self.charging.drive_started(vin, at)

    def _plug_state(self, vin: str) -> bool | None:
        """Whether a cable is in the car, or ``None`` if the car doesn't say.

        Only gathers the car's current values: which descriptors count, in what
        order, and how their words are read all live in ``plug.plug_state``,
        where they are unit-tested. Entity-side code in this file is not.
        """

        values: dict[str, Any] = {}
        for descriptor in PLUG_DESCRIPTORS:
            state = self.get_state(vin, descriptor)
            if state is not None:
                values[descriptor] = state.value
        return plug_state(values)

    def _charging_state(self, vin: str) -> bool | None:
        """Whether the car is charging, or ``None`` if it has never said.

        The distinction matters here in a way it does not elsewhere: everywhere
        else in this integration "not charging" is a safe default, but a charge
        controller told ``status: A`` (not connected) may stop charging the car
        it is plugged into. So a car that has never streamed a charging status
        publishes no status at all rather than a confident negative.
        """

        if self.get_state(vin, DESC_CHARGE_STATUS) is None:
            return None
        tracking = self._peek(vin).charge.tracking
        return None if tracking is None else tracking.charging_active

    def bridge_snapshot(self, vin: str) -> BridgeSnapshot:
        """This car as a charge controller sees it (see ``bridge.py``).

        The SoC is the same figure the integration's own sensor and card show --
        extrapolated while charging, the last reading otherwise -- so evcc can
        never disagree with the dashboard about the percentage.

        Charging power is published only when the car is known to be charging.
        BMW's power reading *lingers at its final value* long after the plug
        comes out (the charging ledger has the same problem and solves it with a
        ceiling), so a parked car would otherwise advertise 11 kW forever.

        ``updated`` is deliberately the last *measured* SoC, not "now": the
        extrapolated figure is always current by construction, so quoting its
        own freshness would tell a user nothing about whether to trust it.
        """

        tracking = self._peek(vin).charge.tracking
        charging = self._charging_state(vin)
        # Where the car is, as the charging ledger judges it: the open session's
        # place, else the current fix. See ``BridgeSnapshot.away``.
        builder = self._peek(vin).session.builder
        location = builder.location if builder is not None else self.places.charging_location(vin)
        if (
            builder is None
            and location is None
            and charging is True
            and streamed_charge_method(self._live_values(vin, CHARGE_METHOD_DESCRIPTORS)) == KIND_DC
        ):
            # No session open (the history is off): the ledger's rule all the
            # same, a fast charge the car placed nowhere is not at the house
            # (review G10; ``VehicleCharging._note_charge_method``).
            location = LOCATION_UNKNOWN
        power_kw: float | None = None
        if charging is True:
            power_w = self._peek(vin).charge.charging_power_w
            power_kw = None if power_w is None else max(power_w, 0.0) / 1000.0
        elif charging is False:
            power_kw = 0.0
        return BridgeSnapshot(
            vin=vin,
            soc=self.current_soc(vin),
            charging=charging,
            plugged=self._plug_state(vin),
            range_km=self.bmw_range_km(vin),
            odometer_km=self.odometer_km(vin),
            limit_soc=None if tracking is None else tracking.target_soc_percent,
            charge_power_kw=power_kw,
            updated=None if tracking is None else tracking.last_update,
            away=not house_supplies_this_session(location, self.places.home_zone_name()),
        )

    def efficiency(self, vin: str, *, months: int = TREND_MONTHS) -> dict[str, Any]:
        """Measured consumption, the range it implies, and the seasonal trend.

        One code path for all three consumers -- the real-range entity, the
        ``get_efficiency`` service and the card's efficiency view -- so none of
        them can quote a figure the others would disagree with.

        The capacity fed to the range arithmetic is our own learned one *only
        once battery health is confident in it*; until then BMW's ``maxEnergy``
        stands in. Both are battery-side usable energy, which is what makes
        dividing a battery-side consumption figure by it legitimate.
        """

        sessions = [] if self.history is None else self.history.sessions(vin)
        bmw_capacity = self.battery_capacity_kwh(vin)
        health = usable_capacity(
            sessions,
            nominal_kwh=self.battery_nominal_kwh(vin),
            sanity_kwh=bmw_capacity,
        )
        profile = efficiency_profile(
            sessions,
            battery_capacity_kwh=bmw_capacity,
            usable_capacity_kwh=health.usable_kwh if health.confident else None,
            soc_percent=self.current_soc(vin),
            bmw_range_km=self.bmw_range_km(vin),
            now=dt_util.utcnow(),
            localize=dt_util.as_local,
            months=months,
            hybrid=self.is_plug_in_hybrid(vin),
        )
        # Per trip rather than from the ledger: the cold penalty needs to know
        # when the energy went, which only a trip with its weather can say.
        profile["by_temperature"] = consumption_by_temperature(
            [] if self.history is None else self.history.trips(vin),
            hybrid=self.is_plug_in_hybrid(vin),
        )
        return profile
