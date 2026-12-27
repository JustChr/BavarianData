"""Charging: the estimate between BMW's readings, the energy, and the ledger.

BMW sends the state of charge a whole percent at a time, sometimes an hour
apart, and its charging power in bursts; a car may charge for hours sending
neither. So the estimate is advanced from the charging power -- or, at home,
from the wallbox meter, which is far better (``soc_tracking``) -- and the
energy is integrated from the same power, bounded by what the pack can have
absorbed. A charge becomes a session record when it starts, survives a
restart as a snapshot, rides out status flaps and plugged-in pauses on a
debounce, and is closed with its cost and energy mix billed at the meter
where there is one (``history/``).

The rules that need no Home Assistant live in ``soc_tracking`` and
``history/``; this applies them to one car's state (``car_state.ChargeState``
and ``SessionState``) through its host, the coordinator. Bookkeeping must
never break the stream: every entry point swallows and logs.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, UTC
from typing import TYPE_CHECKING, Any, Protocol

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later

from .car_signals import (
    CHARGE_CLOSE_DEBOUNCE_S,
    CHARGE_END_REASON_DESCRIPTORS,
    CHARGE_FINISHED_LATE_SOC_S,
    CHARGE_FINISHED_SETTLE_S,
    CHARGE_FINISHED_STATUS,
    CHARGE_PAUSED_HOLD_MAX_S,
    CHARGE_PAUSED_STATUS,
    CHARGE_PLUGGED_HOLD_S,
    CHARGE_PROGRESS_DESCRIPTORS,
    CHARGE_TERMINAL_STATUSES,
    DESC_CHARGE_STATUS,
)
from .car_state import ChargeState, DescriptorState, Vehicle
from .const import (
    EVENT_CHARGING_COMPLETE,
    EVENT_CHARGING_INTERRUPTED,
    EVENT_CHARGING_PAUSED,
    EVENT_CHARGING_RESUMED,
    EVENT_CHARGING_STARTED,
    EVENT_CHARGING_STOPPED,
)
from .debug import debug_enabled, mask_vin
from .plug import PLUG_DESCRIPTORS, plug_state
from .event_payloads import ChargingEndEvent, ChargingEvent, ChargingInterruptedEvent
from .history.energy_mix import MixAccumulator
from .history.held_energy import HeldEnergy
from .history.meter_rate import MeterRate
from .history.meter_reading import ADVANCE, HOLD, RESET, judge
from .history.models import ChargingSession
from .vehicle_triggers import PRECONDITIONING_DESCRIPTOR, preconditioning_active
from .history.pricing import (
    CostAccumulator,
    PricingConfig,
    billable_energy,
    resolve_cost,
)
from .history.sessions import (
    LOCATION_UNKNOWN,
    SOC_START_FRESH,
    SessionBuilder,
    energy_ceiling_kwh,
    file_dc_without_position,
    house_supplies_this_session,
    meter_counts_this_session,
    meter_energy_bound_kwh,
    proven_energy_kwh,
    soc_is_from_session,
)
from .history.stations import CHARGE_METHOD_DESCRIPTORS, KIND_DC, streamed_charge_method
from .soc_tracking import SocTracking
from .vehicle_triggers import charging_interrupted

if TYPE_CHECKING:
    from .places import Places
    from homeassistant.core import HomeAssistant

    from .history.store import HistoryStore

from .charging_restart import ChargingRestart
from .charging_plug_in import ChargingPlugIn
from .charging_house import HouseReadings

from .car_signals import charge_complete

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")


# How long the car's word that it is heating or cooling itself holds the SoC
# estimate (``VehicleCharging._conditioning``). BMW runs it for 30 minutes at
# most; a HEATING never taken back must not freeze the rest of a charge.
CONDITIONING_FRESH_S = 45 * 60

# How long a rise in the AC power waits for the rest of its snapshot
# (``VehicleCharging._ac_unsettled``). BMW sends voltage, current and phases one
# message each, milliseconds apart.
AC_SNAPSHOT_SETTLE_S = 10


class ChargingHost(Protocol):
    """What charging reads and does, from the coordinator."""

    hass: HomeAssistant
    entry_id: str
    history: HistoryStore | None
    pricing: PricingConfig
    data: dict[str, dict[str, DescriptorState]]

    @property
    def signal_energy(self) -> str: ...
    @property
    def signal_history(self) -> str: ...
    @property
    def signal_soc_estimate(self) -> str: ...
    @property
    def signal_update(self) -> str: ...

    @property
    def _cars(self) -> dict[str, Vehicle]: ...
    def _car(self, vin: str) -> Vehicle: ...
    def _peek(self, vin: str) -> Vehicle: ...
    def _vins_where(self, test: Any) -> list[str]: ...
    def _tracked_cars(self) -> list[tuple[str, SocTracking]]: ...
    def _live_values(self, vin: str, descriptors: Any) -> dict[str, Any]: ...
    def get_state(self, vin: str, descriptor: str) -> DescriptorState | None: ...
    def _plug_state(self, vin: str) -> bool | None: ...

    places: Places

    def pricing_for(self, vin: str) -> PricingConfig: ...
    def battery_capacity_kwh(self, vin: str) -> float | None: ...
    def odometer_km(self, vin: str) -> float | None: ...
    def get_session_energy_kwh(self, vin: str) -> float | None: ...
    def learned_meter_rate(self, vin: str) -> MeterRate | None: ...
    def _log_battery_health(self, vin: str) -> None: ...
    def _fire(self, event_type: str, payload: Mapping[str, Any]) -> None: ...


class VehicleCharging(ChargingRestart, ChargingPlugIn, HouseReadings):
    """The SoC estimate, the energy counters and the charging sessions of one account."""

    def __init__(self, host: ChargingHost) -> None:
        self._host = host

    def set_direct_power(self, vin: str, power_w: float | None, timestamp: datetime | None) -> None:
        self._host._car(vin).charge.direct_power_w = None if power_w is None else max(power_w, 0.0)
        self._apply_effective_power(vin, timestamp)

    def set_ac_voltage(self, vin: str, voltage_v: float | None, timestamp: datetime | None) -> None:
        self._host._car(vin).charge.ac_voltage_v = (
            None if voltage_v is None else max(voltage_v, 0.0)
        )
        self._host._car(vin).charge.ac_voltage_at = timestamp
        self._apply_effective_power(vin, timestamp)

    def set_ac_current(self, vin: str, current_a: float | None, timestamp: datetime | None) -> None:
        self._host._car(vin).charge.ac_current_a = (
            None if current_a is None else max(current_a, 0.0)
        )
        self._host._car(vin).charge.ac_current_at = timestamp
        self._apply_effective_power(vin, timestamp)

    def set_ac_phase(self, vin: str, phase_value: Any | None, timestamp: datetime | None) -> None:
        phase_count: int | None = None
        if phase_value is None:
            phase_count = None
        elif isinstance(phase_value, (int, float)):
            try:
                parsed = int(phase_value)
            except TypeError, ValueError:
                parsed = None
            phase_count = parsed if parsed and parsed > 0 else None
        elif isinstance(phase_value, str):
            match = re.match(r"(\d+)", phase_value)
            if match:
                try:
                    parsed = int(match.group(1))
                except TypeError, ValueError:
                    parsed = None
                phase_count = parsed if parsed and parsed > 0 else None
        self._host._car(vin).charge.ac_phase_count = phase_count
        self._host._car(vin).charge.ac_phase_at = timestamp
        self._apply_effective_power(vin, timestamp)

    def _derive_ac_power(self, vin: str) -> float | None:
        charge = self._host._peek(vin).charge
        voltage, current, phases = charge.ac_voltage_v, charge.ac_current_a, charge.ac_phase_count
        if voltage is None or current is None or phases is None:
            return None
        return max(voltage * current * phases, 0.0)

    def _compute_effective_power(self, vin: str) -> float | None:
        direct = self._host._peek(vin).charge.direct_power_w
        if direct is not None:
            return direct
        return self._derive_ac_power(vin)

    def _apply_effective_power(self, vin: str, timestamp: datetime | None) -> None:
        charge = self._host._car(vin).charge
        tracking = charge.tracker()
        effective_power = self._compute_effective_power(vin)
        if self._ac_unsettled(charge, effective_power):
            return
        charge.ac_held_since = None
        charge.charging_power_w = effective_power
        if effective_power is not None:
            tracking.update_power(effective_power, timestamp)

    @staticmethod
    def _ac_unsettled(charge: ChargeState, power_w: float | None) -> bool:
        """Whether a rise in AC power mixes two of the car's snapshots.

        Voltage, current and phases arrive one message each. A 320e says
        "3 phases" as it stops, 9 ms before its voltage drops to zero: the new
        count times the old 230 V and 16 A made an 11 kW peak on a 3.7 kW charge
        (#574). So a rise waits until all three carry one stamp. A car that
        stamps them apart, or sends one of them over REST only (D#395's MINI),
        gets its figure after :data:`AC_SNAPSHOT_SETTLE_S`. A fall is taken at
        once: it can end a charge, never invent one.
        """

        stamps = {charge.ac_voltage_at, charge.ac_current_at, charge.ac_phase_at}
        if (
            charge.direct_power_w is not None
            or power_w is None
            or power_w <= (charge.charging_power_w or 0.0)
            or None in stamps
            or len(stamps) == 1
        ):
            return False
        now = datetime.now(UTC)
        if charge.ac_held_since is None:
            charge.ac_held_since = now
        return (now - charge.ac_held_since).total_seconds() < AC_SNAPSHOT_SETTLE_S

    def integrate_energy(self, vin: str, now: datetime) -> bool:
        """Accumulate delivered energy from effective charging power.

        Assumes the last-sampled power held constant since the previous tick (a
        left Riemann sum). ``energy_last_time`` is advanced every call —
        including while idle — so a resumed session never integrates over a
        stale gap.

        BMW does *not* sample charging power evenly: it arrives in bursts with
        gaps of an hour or more between them, while this runs on every batch
        *and* on the watchdog tick. Held across such a gap, one unrepresentative
        sample dominates the total — a real session integrated a 3.54 kW reading
        for 162 minutes and recorded 11.10 kWh where the battery took 5.46. So
        the running total is capped by what the pack can actually have absorbed
        (see :meth:`_session_energy_ceiling_wh`); the integration still supplies
        the timing and the curve, it just can't run away from the battery.
        """
        charge = self._host._car(vin).charge
        if charge.ac_held_since is not None:
            # The rest of its snapshot may never come: take it once it has settled.
            self._apply_effective_power(vin, now)
        last, charge.energy_last_time = charge.energy_last_time, now
        tracking = charge.tracking
        power_w = charge.charging_power_w
        if last is None or tracking is None or not tracking.charging_active:
            return False
        if self._host._peek(vin).session.restored_at is not None:
            # A run restored after a restart and not yet confirmed: its power
            # is the entity's restored reading, not the car's. Integrated, it
            # moved the run's last sample (a run then closed as over ended in
            # the grace) and its meter reading (erasing the evidence that
            # decides a resume). A resumed run is credited the gap from its SoC.
            return False
        # A session resumed across a restart is owed whatever the pack gained
        # while we were away: what the wallbox meter counted or, without one,
        # what the SoC says once a reading from this session lands. So it is
        # attempted here rather than at the resume.
        credited = self._credit_gap_from_meter(vin)
        if not credited:
            self._apply_gap_credit(vin)
        if not power_w or power_w <= 0:
            self._meter_tick(vin)
            return False
        delta_seconds = (now - last).total_seconds()
        if delta_seconds <= 0:
            return False
        # The meter's gap runs to this instant, so it holds this step already.
        wh = 0.0 if credited else power_w * (delta_seconds / 3600.0)

        # Accumulate raw, expose bounded. Capping each *increment* instead would
        # lose energy for good every time SoC lagged the charge -- and SoC always
        # lags, arriving a whole percent at a time. Bounding the running total
        # lets it catch up the moment the next reading lands, so an honest
        # session ends on its full figure while a runaway one stays pinned to
        # what the battery can hold.
        raw_before = charge.energy_session_raw_wh or self._unheard_start_wh(vin)
        raw_after = raw_before + wh
        before = charge.energy_session_wh or 0.0
        charge.energy_session_raw_wh = raw_after
        # Never below what was already released: a session that loses its meter
        # (another car plugs in, the meter resets) falls back to a SoC ceiling
        # that may sit under the meter's count.
        after = max(before, self._bounded_session_wh(vin, raw_after))

        charge.energy_session_wh = after
        # The whole increment is booked, at this instant's mix and price; the
        # ceiling only decides how much of it is released into the session.
        self._record_energy_delta(vin, now, power_w, wh / 1000.0)
        gained = after - before
        if gained <= 0:
            return False
        charge.energy_lifetime_wh = (charge.energy_lifetime_wh or 0.0) + gained
        self._release_held_energy(vin, gained / 1000.0)
        return True

    def _unheard_start_wh(self, vin: str) -> float:
        """What the wallbox meter counted before the car's first power reading.

        A 320e sent its first one 22 minutes into a charge: 1.28 kWh of 9.73
        were in nobody's sum while the SoC rise counted from the start, so
        battery health read 7 % low (#574). Joins the raw total, so the session
        is still held to the meter. A restart's hole is the gap credit's.
        """

        builder = self._host._peek(vin).session.builder
        if builder is None or builder.interrupted:
            return 0.0
        return max(0.0, builder.metered_so_far_kwh() or 0.0) * 1000.0

    def _meter_tick(self, vin: str) -> None:
        """What a sample does for an open run, on a tick with no power to integrate.

        The wallbox meter exists for the cars that stream no charging power
        (#197's i3s, D#180's MINI), so its rules can't wait for a power reading:
        each tick bills its step, notes another car on the meter, reads AC or
        DC and the SoC, and keeps the snapshot fresh, so a restart compares the meter with
        where it really stood. Not for a restored run the stream hasn't
        confirmed: whether the meter moved past its snapshot is the evidence
        that decides it, and noting the meter here would erase it.
        """

        session = self._host._peek(vin).session
        builder = session.builder
        if builder is None or session.restored_at is not None:
            return
        counted = builder.grid_meter_last
        self._book_increment(vin, 0.0)
        if builder.grid_meter_last is not None and (
            counted is None or builder.grid_meter_last > counted
        ):
            # The meter counting is the run seen running, as a power sample
            # is: a run the restart cuts ends here, not where it opened.
            builder.note_running(datetime.now(UTC))
        # The SoC too, as a power sample notes it: a reading that landed on the
        # same instant as the last integration step (zero seconds to integrate)
        # would otherwise reach neither the run nor the stop flush's snapshot.
        builder.note_soc(self._session_soc_percent(vin))
        self._note_charge_method(vin, builder)
        self._snapshot_open_session(vin)

    def _settle_session_energy(self, vin: str) -> None:
        """Release what the session's latest SoC makes room for, one last time.

        The integration only releases energy while the car is charging, but a
        car that sleeps through its charge sends its new SoC in the same batch
        as the status that ends it -- the ceiling rises after the last step that
        could have used it. A MINI Cooper SE filed every charge at the 2 %
        margin that way, 0.6 kWh for a 15 kWh night (#180). So the close looks
        once more. Only against a ceiling: one that cannot be computed (no SoC
        from this session) never releases a raw total it never checked.
        """

        charge = self._host._peek(vin).charge
        raw = charge.energy_session_raw_wh
        if raw is None or self._session_energy_ceiling_wh(vin) is None:
            return
        before = charge.energy_session_wh or 0.0
        after = self._bounded_session_wh(vin, raw)
        # Never below what the pack's rise proves (D#395, D#371): a car asleep
        # through its charge leaves one stale power reading to integrate.
        floored = self._floor_session_wh(vin, max(before, after))
        after = max(after, floored)
        gained = after - before
        if self._session_meter_bound_kwh(vin) is not None:
            # Held to the meter, what is still held is the car's power reading
            # above the wallbox's (the i5's runs ~4 % high), power held across
            # a gap the meter billed as nothing, or meter steps with no power
            # beside them (the last advance; a car that streams no power). Its
            # mix and cost were billed from the meter, so all of it is this
            # charge's.
            held = self._host._peek(vin).session.held
            if held is not None:
                held.release_all(
                    self._host._peek(vin).session.mix,
                    self._host._peek(vin).session.cost,
                )
        self._grant_session_energy(vin, gained, "at close")

    def _release_before_stop(self, vin: str) -> None:
        """Release what a running charge's latest SoC makes room for, before the snapshot.

        The integration releases on its next step, up to a tick after the SoC
        arrives. Stopped in between, the snapshot held the figure from before
        that SoC, and a charge too old to resume was filed with it: at boot
        neither the SoC nor the capacity is back yet, so its close can't look
        once more. 58 -> 63 % of 75 kWh came out as 1.5 kWh, the ceiling's bare
        margin. Never the floor: the charge may still carry on. A wallbox meter
        needs none of this, its count is in the snapshot.
        """

        car = self._host._peek(vin)
        raw = car.charge.energy_session_raw_wh
        if raw is None or car.session.restored_at is not None:
            return
        if self._session_meter_bound_kwh(vin) is not None:
            return
        if self._session_energy_ceiling_wh(vin) is None:
            return
        gained = self._bounded_session_wh(vin, raw) - (car.charge.energy_session_wh or 0.0)
        self._grant_session_energy(vin, gained, "before the stop")

    def _grant_session_energy(self, vin: str, gained_wh: float, when: str) -> None:
        """Give the session and the lifetime total energy that was still held back."""

        if gained_wh <= 0:
            return
        charge = self._host._car(vin).charge
        charge.energy_session_wh = (charge.energy_session_wh or 0.0) + gained_wh
        charge.energy_lifetime_wh = (charge.energy_lifetime_wh or 0.0) + gained_wh
        self._release_held_energy(vin, gained_wh / 1000.0)
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s SETTLE +%s kWh %s (soc %s -> %s)",
                vin,
                round(gained_wh / 1000.0, 3),
                when,
                charge.energy_session_soc,
                self._session_soc_percent(vin),
            )
        async_dispatcher_send(self._host.hass, self._host.signal_energy, vin)

    def _floor_session_wh(self, vin: str, session_wh: float) -> float:
        """``session_wh``, raised to what the session's SoC rise proves.

        Only from a starting SoC read when the charge began
        (:data:`SOC_START_FRESH`) and an end read during it. The part added was
        never sampled, so like the gap credit it gets no mix; at home it is
        counted unpriced, so a tariff's cost says it is partial rather than
        quietly short -- unless the wallbox meter billed this charge.
        """

        charge = self._host._peek(vin).charge
        read_at, began = charge.energy_session_soc_at, charge.energy_session_soc_since
        began = began or charge.energy_session_start
        if read_at is None or began is None or began - read_at > SOC_START_FRESH:
            return session_wh
        proven_kwh = proven_energy_kwh(
            charge.energy_session_soc,
            self._session_soc_percent(vin),
            self._host.battery_capacity_kwh(vin),
        )
        if proven_kwh is None or proven_kwh * 1000.0 <= session_wh:
            return session_wh
        extra_kwh = proven_kwh - session_wh / 1000.0
        session = self._host._peek(vin).session
        builder = session.builder
        if builder is not None:
            builder.energy_floored = True
        if (
            session.cost is not None
            and builder is not None
            and not builder.metered_so_far_kwh()
            and house_supplies_this_session(builder.location, self._host.places.home_zone_name())
        ):
            session.cost.add(extra_kwh, None)
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s FLOOR +%s kWh (soc %s -> %s proves %s kWh)",
                vin,
                round(extra_kwh, 3),
                charge.energy_session_soc,
                self._session_soc_percent(vin),
                round(proven_kwh, 3),
            )
        return proven_kwh * 1000.0

    def _release_held_energy(self, vin: str, kwh: float) -> None:
        held = self._host._peek(vin).session.held
        if held is not None:
            held.release(kwh, self._host._peek(vin).session.mix, self._host._peek(vin).session.cost)

    def _bounded_session_wh(self, vin: str, raw_wh: float) -> float:
        """The raw running total, held to what the pack can have absorbed.

        Without a SoC from this session there is no ceiling, but there is still
        the pack: a charge cannot put in more than fills it from where it began
        (from empty, if that is unknown). Unbounded, one power reading held
        through a silent car with its status still charging ran a 10.9 kWh
        pack's session to 36 kWh (#332).
        """

        ceiling = self._session_energy_ceiling_wh(vin)
        if ceiling is None:
            room_kwh = energy_ceiling_kwh(
                self._host._peek(vin).charge.energy_session_soc or 0.0,
                100.0,
                self._host.battery_capacity_kwh(vin),
            )
            ceiling = None if room_kwh is None else room_kwh * 1000.0
        return raw_wh if ceiling is None else min(raw_wh, ceiling)

    def _session_soc_percent(self, vin: str) -> float | None:
        """The reported SoC, but only if it was read during this session.

        A car that doesn't stream ``batteryManagement.header`` holds the same
        bootstrap reading forever, which would otherwise be recorded as both ends
        of every charge and bound every one of them to the ceiling's bare margin.
        See :func:`soc_is_from_session` for what that costs.
        """

        charge = self._host._peek(vin).charge
        tracking = charge.tracking
        if tracking is None or tracking.last_soc_percent is None:
            return None
        since = charge.energy_session_soc_since
        if not soc_is_from_session(
            tracking.last_update, since if since is not None else charge.energy_session_start
        ):
            return None
        return tracking.last_soc_percent

    def _session_energy_ceiling_wh(self, vin: str) -> float | None:
        """The live inputs for :func:`energy_ceiling_kwh`, as Wh -- or the meter's.

        The ceiling rises as SoC does, so a charge that keeps going keeps room
        to accrue, and a stream that falls silent -- taking SoC with it -- grants
        none. Reads the *reported* SoC, never the extrapolated one: the estimate
        is advanced from the very charging power this bounds, so using it would
        let the figure authorise its own growth. And never a reading from before
        the session (see :meth:`_session_soc_percent`), which would bound the
        charge by a number that predates it.
        """

        soc_start = self._host._peek(vin).charge.energy_session_soc
        soc_now = self._session_soc_percent(vin)
        capacity = self._host.battery_capacity_kwh(vin)
        metered_kwh = self._session_meter_bound_kwh(vin)
        if metered_kwh is not None:
            return metered_kwh * 1000.0
        ceiling_kwh = energy_ceiling_kwh(soc_start, soc_now, capacity)
        return None if ceiling_kwh is None else ceiling_kwh * 1000.0

    def _session_meter_bound_kwh(self, vin: str) -> float | None:
        """The bound wallbox meter's count, where it bounds this session.

        See :func:`meter_energy_bound_kwh` for when it does.
        """

        builder = self._host._peek(vin).session.builder
        return meter_energy_bound_kwh(
            None if builder is None else builder.metered_so_far_kwh(),
            self._host._peek(vin).charge.energy_session_soc,
            self._session_soc_percent(vin),
            self._host.battery_capacity_kwh(vin),
        )

    def _sample_power_curve(self, vin: str, now: datetime, power_w: float) -> None:
        """Feed the session record's curve and its running SoC.

        Split out from the energy step because the two answer different
        questions: the curve records what the car *reported*, which stays true
        even in a tick where the ceiling let no energy through.
        """

        builder = self._host._peek(vin).session.builder
        if builder is None:
            return
        builder.sample(now, power_w / 1000.0)
        builder.note_soc(self._session_soc_percent(vin))
        if not builder.preconditioning_seen and preconditioning_active(
            self._host._live_values(vin, (PRECONDITIONING_DESCRIPTOR,)).get(
                PRECONDITIONING_DESCRIPTOR
            )
        ):
            # Heating or cooling itself while it reports charging (#369).
            builder.preconditioning_seen = True
        self._note_charge_method(vin, builder)
        # Throttled inside; this is simply the one place that runs for every
        # sample of every open session, which is exactly the cadence a snapshot
        # of an open session wants.
        self._snapshot_open_session(vin)

    def _record_energy_delta(self, vin: str, now: datetime, power_w: float, kwh: float) -> None:
        """Feed the session record from the same delta that moved the counters.

        Sharing the integration step is deliberate: the curve, the energy and
        the cost then describe exactly the same samples and cannot disagree.

        The bound wallbox meter rides the same step, and for the same reason.
        Its advance over this interval is a *measured* grid delta for exactly
        the window the battery-side increment covers, so it can be billed
        directly -- which is what makes the setting's promise ("that exact grid
        figure is used instead") true of the cost and not only of the total.
        Billing the session's grid figure at close instead would price the whole
        charge at whatever the tariff happened to be when the plug came out.

        Booked into the held pool, not the session: the SoC ceiling decides
        afterwards how much of it the session gets (:meth:`_release_held_energy`).
        """

        self._sample_power_curve(vin, now, power_w)
        self._book_increment(vin, kwh)

    def _note_charge_method(self, vin: str, builder: SessionBuilder) -> None:
        """Read AC or DC off the car once it says, at the open, a sample or the close.

        A fast charge the car placed nowhere is not at the house: from then on
        no meter, house mix or home tariff (the close strips any booked before
        the car said so, ``file_dc_without_position``).
        """

        if builder.charge_method is not None:
            return
        builder.charge_method = streamed_charge_method(
            self._host._live_values(vin, CHARGE_METHOD_DESCRIPTORS)
        )
        if builder.charge_method == KIND_DC and builder.location is None:
            builder.location = dict(LOCATION_UNKNOWN)
            builder.location_assumed = False

    def _book_increment(self, vin: str, kwh: float) -> None:
        """Bill one battery-side increment, at the meter where there is one.

        Also called with nothing integrated at the close, so the meter's last
        advance -- after the final integration step, up to a whole update
        interval on a meter that reports once a minute -- is billed too.
        """

        # One read of the wallbox meter, used twice: to bill this increment and
        # to move the session's running total. ``_grid_meter_step`` advances the
        # billing cursor, so it is called on its own line rather than inline --
        # a side effect buried in an argument list is how one gets called twice.
        meter_now = self._session_grid_meter_kwh(vin, self._host._peek(vin).session.builder)
        metered_kwh = self._grid_meter_step(vin, meter_now)
        billable, _source = billable_energy(
            battery_kwh=kwh,
            grid_kwh=metered_kwh,
            loss_percent=self._host.pricing_for(vin).loss_percent,
        )
        builder = self._host._peek(vin).session.builder
        held = self._host._peek(vin).session.held
        # Away from home the house's meters and tariff describe the house, not
        # this charge: no mix, no cost (see ``house_supplies_this_session``).
        if builder is None or house_supplies_this_session(
            builder.location, self._host.places.home_zone_name()
        ):
            if held is not None:
                # One sample of the house's meters serves both the mix and the
                # cost, so the two can never describe different instants.
                split = held.hold(kwh, billable, self._supply_shares())
                self._bill_split(held.cost, billable, split)
        elif held is not None:
            held.hold(kwh, None, None)
        if builder is not None:
            builder.note_grid_meter(meter_now)

    def _grid_meter_step(self, vin: str, meter_now: float | None) -> float | None:
        """How far the wallbox meter has advanced since the last billed step.

        ``None`` when there is nothing measured to bill -- no meter bound, or
        the first step of a session (the baseline has to be established before
        a delta exists). Billing then falls back to the battery-side figure,
        exactly as it did before a meter was ever bound.

        A meter that went backwards is held, not rebased (``meter_reading``):
        the step bills a measured zero, and the next reading says whether it was
        a glitch -- billing resumes from the cursor, so the climb back to it is
        not billed a second time (#197) -- or a reset, billed from the dip.

        A meter that has not moved is a measured zero, not a missing reading. A
        wallbox that lost power while the car's last reported power was held
        across the gap delivered nothing, and a meter that updates once a
        minute bills the whole minute on its next step -- billing the
        battery-side figure in between counted those kilowatt-hours twice.
        """

        if meter_now is None:
            return None
        session = self._host._peek(vin).session
        previous, dip = session.grid_meter_billed, session.grid_meter_dip
        if previous is None:
            self._host._car(vin).session.grid_meter_billed = meter_now
            gap_from = session.grid_meter_gap_from
            if gap_from is not None:
                self._host._car(vin).session.grid_meter_gap_from = None
                if judge(gap_from, None, meter_now) == ADVANCE:
                    self._count_unpriced_gap(vin, meter_now - gap_from)
                    # The gap runs to this very reading, so it covers this
                    # step's seconds too: billed from the car's power as
                    # well, they were counted twice (review G14).
                    return 0.0
            return None
        verdict = judge(previous, dip, meter_now)
        if verdict == HOLD:
            self._host._car(vin).session.grid_meter_dip = meter_now
            return 0.0
        if verdict == RESET and dip is not None:
            previous = dip
        self._host._car(vin).session.grid_meter_billed = meter_now
        self._host._car(vin).session.grid_meter_dip = None
        return meter_now - previous

    def _count_unpriced_gap(self, vin: str, kwh: float) -> None:
        """What the meter counted across a restart: this run's, at no known price.

        Nothing was watching the house meanwhile, so it is ``unknown`` in the
        mix as well (G11: it reached ``grid_kwh`` and the cost, not the mix).
        """

        session = self._host._peek(vin).session
        builder = session.builder
        if (
            kwh <= 0
            or builder is None
            or not house_supplies_this_session(builder.location, self._host.places.home_zone_name())
        ):
            return
        if session.mix is not None:
            session.mix.add(kwh, None)
        if session.cost is not None:
            session.cost.add(kwh, None)

    def fire_charging_event(
        self,
        vin: str,
        was_charging: bool,
        tracking: SocTracking,
        status: str,
        *,
        status_at: datetime | None = None,
    ) -> None:
        """Fire a HA bus event when a charging session begins or ends.

        A stopped session that reached (or exceeded) the configured target SoC
        also fires a dedicated ``complete`` event so automations can distinguish
        "finished as planned" from "unplugged early".

        ``status_at`` is BMW's own timestamp on the status, which a late batch
        puts well before the moment we open the session.
        """
        now_charging = tracking.charging_active
        if self._host._peek(vin).session.restored_at is not None:
            # First word from the stream since a restart left a charge open.
            # Either it is still running -- the same record continues -- or it
            # ended while we were away, in which case it is closed at its last
            # sample rather than now.
            word = str(status).strip().upper()
            if now_charging:
                self._resume_restored_session(vin)
            elif word == CHARGE_FINISHED_STATUS:
                # Finished, in the car's own word: nothing to wait for.
                self._close_restored_session(vin, status)
                self._clear_charge_progress(vin)
            elif word in CHARGE_TERMINAL_STATUSES:
                # A stop. It may be the end that came while we were away, or a
                # blip that comes straight back: on 9 Nov 2026 a wallbox paused
                # for 10 s while Home Assistant started, and closing on the
                # spot split one charge into two. So it waits out the same
                # flap debounce as a stop seen live.
                self._arm_restored_stop_timer(vin, status)
            # Anything else -- initialization, a pause, a status we don't know --
            # says nothing about whether this charge is over, so the session is
            # left restored and the grace timer keeps the deadline.
            return
        if was_charging == now_charging:
            session = self._host._peek(vin).session
            if (
                not now_charging
                and str(status).strip().upper() == CHARGE_FINISHED_STATUS
                and session.close_timer is not None
                and session.builder is not None
            ):
                # Finished, in the car's own word, after a pause or a NOCHARGING
                # that left the close pending (G5): no more flap to wait for.
                # Filed at the moment it stopped, as the car says it ended, once
                # the rest of this snapshot is in.
                self._arm_finished_close(vin, status, status_at)
                return
            if (
                not now_charging
                and str(status).strip().upper() in CHARGE_TERMINAL_STATUSES
                and self._host._peek(vin).session.close_timer is None
                and self._host._peek(vin).session.builder is None
            ):
                # The car says no charge is running and none is open here: any
                # progress figure still standing is one whose close we never saw
                # -- the charge ended while Home Assistant was down, or before
                # an update that clears them -- and came back with the restore.
                self._clear_charge_progress(vin)
            return
        soc = (
            tracking.estimated_percent
            if tracking.estimated_percent is not None
            else tracking.last_soc_percent
        )
        payload = ChargingEvent(
            vin=vin,
            entry_id=self._host.entry_id,
            status=status,
            soc=None if soc is None else round(soc, 1),
            target_soc=tracking.target_soc_percent,
        )
        if now_charging:
            # Charging resumed while a close was pending: this was a brief status
            # flap, not a new plug-in. Cancel the pending close and let the same
            # session continue -- no fresh STARTED event, no split record.
            if self._cancel_charge_close_timer(vin):
                session = self._host._car(vin).session
                stopped = session.take("stopped")
                session.stopped_soc = None
                if session.paused:
                    session.paused = False
                    if stopped is not None and session.builder is not None:
                        # It waited, cable in, and carried on: the wait is no
                        # charging time (#369).
                        session.builder.note_pause((datetime.now(UTC) - stopped[0]).total_seconds())
                    self._host._fire(EVENT_CHARGING_RESUMED, payload)
                if debug_enabled():
                    _LOGGER.debug(
                        "[charge] %s RESUME after status flap; keeping session",
                        vin,
                    )
                return
            # New session: zero the session accumulator and stamp its start so
            # the session-energy sensor reports a fresh last_reset.
            started_at = datetime.now(UTC)
            charge = self._host._car(vin).charge
            charge.energy_session_wh = 0.0
            charge.energy_session_raw_wh = 0.0
            charge.energy_session_start = started_at
            # A SoC reading is checked against the session on BMW's clock where
            # BMW gave one: a batch that arrived 76 minutes late opened its
            # session on ours, rejected its own SoC, and with no ceiling held one
            # power reading through fifteen silent hours (#332).
            charge.energy_session_soc_since = (
                min(started_at, status_at) if status_at is not None else None
            )
            # The SoC this session started from, kept here rather than read off
            # the session record so the energy ceiling still applies when history
            # is switched off (the record is optional; the counters are not).
            charge.energy_session_soc = tracking.last_soc_percent
            charge.energy_session_soc_at = tracking.last_update
            self._open_session_record(vin, tracking, started_at)
            self._host._fire(EVENT_CHARGING_STARTED, payload)
            return
        if str(status).strip().upper() == CHARGE_FINISHED_STATUS:
            # Finished, in the car's own word: no flap to wait for, only the
            # rest of the snapshot that said so. (Not on the target alone: a
            # running estimate passes it before a blip as easily as after.)
            self._arm_finished_close(vin, status, status_at)
            return
        # Stopped short of the target. Debounce the close so a momentary
        # NOCHARGING blip that comes straight back doesn't split one plug-in
        # into two records.
        self._arm_charge_close_timer(vin, status)

    def _arm_charge_close_timer(self, vin: str, status: str) -> None:
        """Commit the session close only if charging stays stopped for the grace.

        Re-arming on each stop transition restarts the countdown, so the close
        fires ``CHARGE_CLOSE_DEBOUNCE_S`` after the *last* stop; a resume in
        between cancels it (see :meth:`_fire_charging_event`). If the cable is
        still in by then, the close waits on until ``CHARGE_PLUGGED_HOLD_S``
        after the stop.
        """

        self._cancel_charge_close_timer(vin)
        session = self._host._car(vin).session
        if session.stopped is None:
            # The first stop of the wait: the SoC the charge reached. A repeated
            # stop restarts the countdown, not what the charge had reached.
            session.stopped_soc = self._session_soc_percent(vin)
        session.stopped = (datetime.now(UTC), status)
        self._schedule_charge_close(vin, CHARGE_CLOSE_DEBOUNCE_S)

    def _arm_finished_close(self, vin: str, status: str, status_at: datetime | None) -> None:
        """File a finished charge once the rest of the snapshot that ended it is in.

        A car asleep through its charge sends that snapshot one field per
        message, and its new SoC can come after the status (#552). The record
        still ends when the charge stopped, and a resume in the wait carries
        the same charge on, as after any stop. A repeat of the status changes
        nothing.
        """

        session = self._host._car(vin).session
        if session.finishing and session.close_timer is not None:
            return
        stopped = session.stopped
        self._cancel_charge_close_timer(vin)
        if stopped is None:
            # The first stop: what the charge had reached (see ``stopped_soc``).
            session.stopped_soc = self._session_soc_percent(vin)
        session.stopped = (stopped[0] if stopped is not None else datetime.now(UTC), status)
        session.finishing = True
        session.finished_stamp = status_at

        @callback
        def _fire(_now: datetime) -> None:
            self._host._car(vin).session.close_timer = None
            self._finalize_charge_close(vin)

        session.close_timer = async_call_later(self._host.hass, CHARGE_FINISHED_SETTLE_S, _fire)

    def _schedule_charge_close(self, vin: str, delay_s: float) -> None:
        # @callback so HA runs it inline on the event loop; an undecorated timer
        # action is dispatched to the executor thread, and _finalize_charge_close
        # touches loop-only helpers (async_dispatcher_send).
        @callback
        def _fire(_now: datetime) -> None:
            self._host._car(vin).session.close_timer = None
            stopped = self._host._peek(vin).session.stopped
            if stopped is not None and not self._reached_target(vin):
                waited = (datetime.now(UTC) - stopped[0]).total_seconds()
                if waited < CHARGE_PAUSED_HOLD_MAX_S and self._waiting_on_the_car(vin):
                    # Paused by the car, cable in: waiting for its start time,
                    # however long that is. Kept fresh in the store, so a
                    # restart in the wait still finds the same charge.
                    self._announce_pause(vin, stopped[1])
                    self._snapshot_open_session(vin, force=True)
                    self._schedule_charge_close(vin, CHARGE_PLUGGED_HOLD_S)
                    return
            if (
                stopped is not None
                and self._plug_state_live(vin) is True
                and not self._reached_target(vin)
            ):
                waited = (datetime.now(UTC) - stopped[0]).total_seconds()
                if waited < CHARGE_PLUGGED_HOLD_S:
                    self._announce_pause(vin, stopped[1])
                    self._schedule_charge_close(vin, CHARGE_PLUGGED_HOLD_S - waited)
                    return
            self._finalize_charge_close(vin)

        self._host._car(vin).session.close_timer = async_call_later(self._host.hass, delay_s, _fire)

    def _reached_target(self, vin: str) -> bool:
        """A stopped charge at its target, past the flap debounce: done, not paused."""

        tracking = self._host._peek(vin).charge.tracking
        if tracking is None:
            return False
        soc = (
            tracking.estimated_percent
            if tracking.estimated_percent is not None
            else tracking.last_soc_percent
        )
        return charge_complete(soc, tracking.target_soc_percent)

    def _announce_pause(self, vin: str, status: str) -> None:
        """Say that a charge stopped short of its target and the cable is still in.

        Once per stop, when it outlasted the flap debounce: the record stays
        open through the plugged-in hold, but automations needn't wait for it.
        """

        session = self._host._car(vin).session
        tracking = self._host._peek(vin).charge.tracking
        if session.paused or tracking is None:
            return
        session.paused = True
        soc = (
            tracking.estimated_percent
            if tracking.estimated_percent is not None
            else tracking.last_soc_percent
        )
        self._host._fire(
            EVENT_CHARGING_PAUSED,
            ChargingEvent(
                vin=vin,
                entry_id=self._host.entry_id,
                status=status,
                soc=None if soc is None else round(soc, 1),
                target_soc=tracking.target_soc_percent,
            ),
        )

    def _plug_state_live(self, vin: str) -> bool | None:
        return plug_state(self._host._live_values(vin, PLUG_DESCRIPTORS))

    def _waiting_on_the_car(self, vin: str) -> bool:
        """Whether the car says it is paused, with the cable in.

        Read off the values the car holds now, a restored one included: after a
        restart in a long wait the stream may not repeat either for a while,
        and an unplug or a new status replaces them the moment it arrives.
        """

        state = (self._host.data.get(vin) or {}).get(DESC_CHARGE_STATUS)
        word = None if state is None else state.value
        return (
            isinstance(word, str)
            and word.strip().upper() == CHARGE_PAUSED_STATUS
            and self._host._plug_state(vin) is True
        )

    def _cancel_charge_close_timer(self, vin: str) -> bool:
        """Cancel a pending close; return whether one was actually pending."""

        cancel = self._host._peek(vin).session.take("close_timer")
        if cancel is None:
            return False
        cancel()
        session = self._host._car(vin).session
        session.finishing = False
        session.finished_stamp = None
        return True

    def _finalize_charge_close(self, vin: str, status: str | None = None) -> None:
        """Actually close the debounced session and fire the stop events.

        The record ends when the charge stopped, not when the wait for a resume
        ran out; ``status`` overrides the car's own word for the end.
        """

        stopped_at, stopped_status = self._host._peek(vin).session.take("stopped") or (None, None)
        stopped_soc = self._host._peek(vin).session.take("stopped_soc")
        finished_stamp = self._host._peek(vin).session.take("finished_stamp")
        if self._host._peek(vin).session.finishing:
            self._host._car(vin).session.finishing = False
        if self._host._peek(vin).session.paused:
            self._host._car(vin).session.paused = False
        status = status or stopped_status
        tracking = self._host._peek(vin).charge.tracking
        if tracking is None:
            return
        soc = (
            tracking.estimated_percent
            if tracking.estimated_percent is not None
            else tracking.last_soc_percent
        )
        if stopped_soc is not None and (soc is None or soc < stopped_soc):
            soc = stopped_soc
        target = tracking.target_soc_percent
        # Close the record first so its summary can ride along on the event --
        # automations then get the cost without a second lookup.
        session = self._close_session_record(vin, status, at=stopped_at, soc_floor=stopped_soc)
        self._clear_charge_progress(vin)
        if session is not None and finished_stamp is not None:
            # The snapshot that ended it may still be arriving (#552).
            self._host._car(vin).session.finished = (
                session.id,
                finished_stamp,
                datetime.now(UTC),
            )
        payload = ChargingEndEvent(
            vin=vin,
            entry_id=self._host.entry_id,
            status=status,
            soc=None if soc is None else round(soc, 1),
            target_soc=target,
            complete=charge_complete(soc, target),
        )
        if session is not None:
            payload["energy_kwh"] = session.energy_kwh
            payload["cost"] = session.cost
            payload["session_id"] = session.id
            payload["preconditioning_only"] = session.preconditioning_only
        self._host._fire(EVENT_CHARGING_STOPPED, payload)
        if payload["complete"]:
            self._host._fire(EVENT_CHARGING_COMPLETE, payload)
        elif charging_interrupted(soc, target, self._plug_state_live(vin)):
            # Short of the target with the cable still in, five minutes on (the
            # plugged-in hold) -- not a pause, and not the driver unplugging.
            self._host._fire(
                EVENT_CHARGING_INTERRUPTED,
                ChargingInterruptedEvent(**payload, reason=self._charge_end_reason(vin)),
            )

    def note_finished_soc(self, vin: str) -> None:
        """Raise the finished charge filed last with a SoC its snapshot sent late.

        For the rest of the snapshot that finished a charge arriving after the
        settle (``CHARGE_FINISHED_SETTLE_S``): a reading stamped no later than
        the status, within ``CHARGE_FINISHED_LATE_SOC_S`` of the filing, raises
        the record's end and the energy that rise makes room for, as the settle
        would have. Never lowers it; the events have gone out and stay as sent,
        and so does the cost. A newer reading, a new charge or the window's end
        stops it.
        """

        state = self._host._peek(vin).session
        if state.finished is None:
            return
        session_id, stamp, filed_at = state.finished
        tracking = self._host._peek(vin).charge.tracking
        read_at = None if tracking is None else tracking.last_update
        if (
            state.builder is not None
            or (datetime.now(UTC) - filed_at).total_seconds() > CHARGE_FINISHED_LATE_SOC_S
            or (read_at is not None and read_at > stamp)
        ):
            self._host._car(vin).session.finished = None
            return
        soc = self._session_soc_percent(vin)
        history = self._host.history
        record = None if history is None else history.find_session(vin, session_id)
        if (
            soc is None
            or history is None
            or record is None
            or record.id != session_id
            or (record.soc_end is not None and soc <= record.soc_end)
        ):
            return
        amended = self._resettled_record(vin, record, soc)
        try:
            history.add_session(amended)
        except Exception:  # noqa: BLE001 - never let bookkeeping break the stream
            _LOGGER.exception("Could not amend charging session for %s", mask_vin(vin))
            return
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s LATE END soc %s -> %s energy %s -> %s kWh",
                vin,
                record.soc_end,
                amended.soc_end,
                record.energy_kwh,
                amended.energy_kwh,
            )
        async_dispatcher_send(self._host.hass, self._host.signal_history, vin)
        self._host._log_battery_health(vin)

    def _resettled_record(self, vin: str, record: ChargingSession, soc: float) -> ChargingSession:
        """``record`` ended at ``soc``, with the energy that end makes room for.

        The settle at the close, once more: the raw total, held to the new
        ceiling and raised to what the rise proves. Not for a record the meter
        measured, whose energy the meter bounded.
        """

        charge = self._host._peek(vin).charge
        energy_kwh, floored = record.energy_kwh, record.energy_floored
        raw = charge.energy_session_raw_wh
        if (
            record.grid_kwh is None
            and raw is not None
            and self._session_energy_ceiling_wh(vin) is not None
        ):
            before = charge.energy_session_wh or 0.0
            bounded = max(before, self._bounded_session_wh(vin, raw))
            after = max(bounded, self._floor_session_wh(vin, bounded))
            if after > before:
                floored = floored or after > bounded
                car = self._host._car(vin).charge
                car.energy_session_wh = after
                car.energy_lifetime_wh = (car.energy_lifetime_wh or 0.0) + after - before
                energy_kwh = round(after / 1000.0, 3)
                async_dispatcher_send(self._host.hass, self._host.signal_energy, vin)
        soc_start = record.soc_start if record.soc_start is not None else charge.energy_session_soc
        return replace(
            record,
            soc_start=soc_start,
            soc_end=soc,
            energy_kwh=energy_kwh,
            energy_floored=floored,
            preconditioning_only=record.preconditioning_only
            and (soc_start is not None and soc <= soc_start),
        )

    def _charge_end_reason(self, vin: str) -> str | None:
        """BMW's own word for why the charge ended, when the car sent one live."""

        for value in self._host._live_values(vin, CHARGE_END_REASON_DESCRIPTORS).values():
            if isinstance(value, str) and value.strip().upper() not in ("", "INVALID", "UNKNOWN"):
                return value
        return None

    def _open_session_record(self, vin: str, tracking: SocTracking, started_at: datetime) -> None:
        if self._host.history is None:
            return
        self._stop_silent_draw(vin, run_opens_at=started_at)
        location = self._host.places.charging_location(vin)
        builder = self._host._car(vin).session.builder = SessionBuilder(
            vin,
            started_at,
            soc_start=tracking.last_soc_percent,
            target_soc=tracking.target_soc_percent,
            location=location,
            location_assumed=location is None,
            soc_before=tracking.soc_before_charge,
        )
        self._note_charge_method(vin, builder)
        self._host._car(vin).session.cost = CostAccumulator(currency=self._host.pricing.currency)
        self._host._car(vin).session.mix = MixAccumulator()
        self._host._car(vin).session.held = HeldEnergy(currency=self._host.pricing.currency)
        # Where the wallbox meter stood when the charge began. Taken here, at
        # the transition, rather than at the first energy sample -- which can be
        # minutes later, by which time the meter has already counted kilowatt-
        # hours this session would then not be credited with. The billing cursor
        # starts in the same place, so the very first increment is billed at the
        # meter rather than being skipped for want of a baseline.
        meter_at_open = self._session_grid_meter_kwh(vin, builder)
        builder.note_grid_meter(meter_at_open)
        self._host._car(vin).session.grid_meter_billed = meter_at_open
        self._host._car(vin).session.grid_meter_dip = None
        # Snapshot straight away: a restart in the first five minutes of a charge
        # is exactly as likely as one in any other five, and an unsnapshotted
        # session is the thing this whole mechanism exists to prevent.
        self._snapshot_open_session(vin, force=True)
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s OPEN at %s zone=%s soc=%s target=%s pricing=%s price_now=%s",
                vin,
                started_at.isoformat(),
                (location or {}).get("zone"),
                tracking.last_soc_percent,
                tracking.target_soc_percent,
                self._host.pricing.mode if self._host.pricing.enabled else "disabled",
                self._current_price(),
            )

    def _close_session_record(
        self,
        vin: str,
        status: str | None,
        *,
        at: datetime | None = None,
        final_meter_read: bool = True,
        soc_floor: float | None = None,
    ) -> ChargingSession | None:
        # One last look at the wallbox meter, billed and noted before the settle it
        # may bound. The final energy deltas and the close can be minutes apart on
        # a charge that tapers, and those are kilowatt-hours the meter did count.
        # Not for a restored run the charge did not survive: it ends at the last
        # sample we watched, and what the wallbox counted since -- hours, maybe
        # another car's charge -- is not this run's (review G1: a 7 kWh charge
        # filed as 46.9 after 30 h down).
        open_builder = self._host._peek(vin).session.builder
        if open_builder is not None:
            if final_meter_read:
                self._book_increment(vin, 0.0)
            self._note_charge_method(vin, open_builder)
        self._settle_session_energy(vin)
        builder: SessionBuilder | None = self._host._peek(vin).session.take("builder")
        accumulator = self._host._peek(vin).session.take("cost")
        mix = self._host._peek(vin).session.take("mix")
        # Whatever is still held, the pack's SoC never accounted for.
        self._host._car(vin).session.held = None
        # Whatever happens below, this charge is no longer in progress: the
        # snapshot has to go even when there is no history to file the record in,
        # or the next start would resurrect it.
        self._clear_open_session(vin)
        # The session sensor shows this charge's progress until told it is over;
        # a power reading of 0 that arrived before the end re-rendered it too
        # early to drop it (the i5, 2026-11-10 00:03).
        async_dispatcher_send(self._host.hass, self._host.signal_energy, vin)
        if builder is None or self._host.history is None:
            return None

        # The target the charge ended at, not the one it began with: a target
        # lowered mid-charge is the one it stopped at (the i5, 4 Dec 2026). One
        # that went unknown keeps the last the car gave.
        tracking = self._host._peek(vin).charge.tracking
        if tracking is not None and tracking.target_soc_percent is not None:
            builder.target_soc = tracking.target_soc_percent
        energy_kwh = self._host.get_session_energy_kwh(vin)
        # The SoC the charge stopped at, unless a reading since raised it: the
        # pack settling in the wait is not the charge's end.
        soc_end = self._session_soc_percent(vin)
        if soc_floor is not None and (soc_end is None or soc_end < soc_floor):
            soc_end = soc_floor
        session = builder.close(
            at or datetime.now(UTC),
            soc_end=soc_end,
            energy_kwh=energy_kwh,
            cost=resolve_cost(accumulated=accumulator.as_cost() if accumulator else None),
            reason=status,
        )
        if tracking is not None:
            tracking.note_charge_filed(session.soc_end)
        session.mileage_km = self._host.odometer_km(vin)
        session.energy_mix = None if mix is None else mix.as_record()
        # DC with no position: whatever home figures it booked, it gives back.
        file_dc_without_position(session, self._host.battery_capacity_kwh(vin))
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s CLOSE(%s) energy=%s kWh soc=%s->%s zone=%s "
                "assumed=%s odo=%s cost=%s priced/unpriced=%s/%s",
                vin,
                status,
                session.energy_kwh,
                session.soc_start,
                session.soc_end,
                (session.location or {}).get("zone"),
                session.location_assumed,
                session.mileage_km,
                session.cost,
                getattr(accumulator, "priced_kwh", None),
                getattr(accumulator, "unpriced_kwh", None),
            )
        try:
            self._host.history.add_session(session)
        except Exception:  # noqa: BLE001 - never let bookkeeping break the stream
            _LOGGER.exception("Could not record charging session for %s", mask_vin(vin))
            return None
        async_dispatcher_send(self._host.hass, self._host.signal_history, vin)
        self._host._log_battery_health(vin)
        state = self._host._car(vin).session
        fold = state.take("fold_after")
        if fold is not None:
            # The cable came out while this run was open; it was the last.
            fold_end = max(fold[1], session.end or fold[1])
            if state.fold_ends_plug_in:
                state.fold_ends_plug_in = False
                self._host.history.async_set_plugged_at(vin, None)
                if self._plug_state_live(vin) is True:
                    # Plugged back in meanwhile: a plug-in of its own, begun
                    # where the folded record ends. Put at the unplug, before
                    # a run that closed after it, it held that record back as
                    # inside an open plug-in until the next unplug
                    # (``spritmonitor.not_due_reason``).
                    self._host.history.async_set_plugged_at(vin, fold_end)
            self._fold_plug_in(vin, fold[0], fold_end)
        return session

    def _clear_charge_progress(self, vin: str) -> None:
        """Zero BMW's progress figures for a charge that is over.

        Only the ones the car has sent at all, and only when not already zero,
        so a car that never streams them gains no entity and nothing re-renders
        for nothing (see :data:`CHARGE_PROGRESS_DESCRIPTORS`).
        """

        vehicle_state = self._host.data.get(vin)
        if not vehicle_state:
            return
        now = datetime.now(UTC)
        for descriptor in CHARGE_PROGRESS_DESCRIPTORS:
            state = vehicle_state.get(descriptor)
            if state is None or state.value in (0, 0.0):
                continue
            vehicle_state[descriptor] = DescriptorState(
                value=0, unit=state.unit, timestamp=now.isoformat()
            )
            if descriptor == "vehicle.powertrain.electric.battery.charging.power":
                self.set_direct_power(vin, 0.0, now)
            async_dispatcher_send(self._host.hass, self._host.signal_update, vin, descriptor)

    def async_flush_charging(self) -> None:
        """Preserve every in-flight charge on the way out (unload or shutdown).

        Two different states need saving. A session that stopped within the last
        ``CHARGE_CLOSE_DEBOUNCE_S`` still has a timer counting down; cancelling
        it without closing would drop the session, so it is finalized here. A
        session that is still *charging* is snapshotted to the store instead, to
        be picked up by :meth:`async_restore_open_sessions` on the way back in.

        That second half used to be a deliberate omission -- the session was
        dropped, on the assumption BMW's charging-history import would recover
        it. It does not: the import is a manual, quota-costing service. Measured
        on a live instance, two restarts that happened to land mid-charge cost
        about 22 kWh in a single week, and every total built on the ledger
        (energy, cost, statistics, the driving summary's energy balance) read low
        by exactly that much.
        """

        for vin in self._host._vins_where(lambda car: car.session.close_timer is not None):
            # A charge waiting for its start time is not over: it is snapshotted
            # below like a running one, and the restart hands it back to the
            # wait (#369).
            waiting = self._host._peek(vin).session.paused and self._waiting_on_the_car(vin)
            # A finished charge waiting for the rest of its snapshot ended as
            # the car said, not on the unload.
            finishing = self._host._peek(vin).session.finishing
            if self._cancel_charge_close_timer(vin) and not waiting:
                with suppress(Exception):
                    self._finalize_charge_close(vin, None if finishing else "unload")
        for vin in self._host._vins_where(lambda car: car.session.builder is not None):
            # One last look at the meter first: a wallbox that reports once a
            # minute can step past the last tick, and after the restart that
            # step would read as the charge running on.
            self._meter_tick(vin)
            self._release_before_stop(vin)
            self._snapshot_open_session(vin, force=True)
        # Nothing is waiting on these any more, and a timer left armed across a
        # reload would fire against the outgoing coordinator.
        for vin in self._host._vins_where(lambda car: car.session.restored_timer is not None):
            self._cancel_restored_open_timer(vin)

    def _conditioning(self, vin: str, now: datetime) -> bool:
        """Whether the car says, freshly, that it is heating or cooling itself.

        BMW runs it for at most 30 minutes; a HEATING older than
        :data:`CONDITIONING_FRESH_S` the car never took back must not hold the
        estimate for the rest of a charge.
        """

        if PRECONDITIONING_DESCRIPTOR not in self._host._live_values(
            vin, (PRECONDITIONING_DESCRIPTOR,)
        ):
            return False
        state = self._host.get_state(vin, PRECONDITIONING_DESCRIPTOR)
        if state is None or preconditioning_active(state.value) is not True:
            return False
        at = state.at
        return at is None or (now - at).total_seconds() <= CONDITIONING_FRESH_S

    def apply_soc_estimate(
        self, vin: str, tracking: SocTracking, now: datetime, notify: bool = True
    ) -> bool:
        """Advance the car's estimate from ``tracking``, its SoC tracker.

        Both callers hold one: a stream message makes it first, and the
        heartbeat walks only the cars that have one.
        """

        charge = self._host._peek(vin).charge
        tracking.conditioning = self._conditioning(vin, now)
        learned = self._meter_rate_if_driving(vin)
        tracking.follow_meter(
            None
            if learned is None
            else self._session_grid_meter_kwh(vin, self._host._peek(vin).session.builder),
            learned,
            now,
        )
        source = "meter" if tracking.meter_model is not None else "stream"
        source_changed = charge.soc_source != source
        charge.soc_source = source
        percent = tracking.estimate(now)
        rate = tracking.current_rate_per_hour()

        rate_changed = False
        if rate in (None, 0):
            if charge.soc_rate is not None:
                charge.soc_rate = None
                rate_changed = True
        else:
            rounded_rate = round(rate, 3)
            if charge.soc_rate != rounded_rate:
                charge.soc_rate = rounded_rate
                rate_changed = True

        estimate_changed = False
        if percent is None:
            if charge.soc_estimate is not None:
                charge.soc_estimate = None
                estimate_changed = True
        else:
            rounded_percent = round(percent, 2)
            if charge.soc_estimate != rounded_percent:
                charge.soc_estimate = rounded_percent
                estimate_changed = True
        eta = self._charge_eta_minutes(vin, tracking)
        eta_changed = charge.charge_eta != eta
        charge.charge_eta = eta
        updated = rate_changed or estimate_changed or source_changed or eta_changed
        if notify and updated:
            async_dispatcher_send(self._host.hass, self._host.signal_soc_estimate, vin)
        return updated

    def _charge_eta_minutes(self, vin: str, tracking: SocTracking) -> int | None:
        """Minutes to the charge target, for the ``charge_eta`` sensor.

        Nothing without a bound wallbox meter: the figure is the meter's, and
        without one the sensor would only ever say 0 or nothing. With one, a
        car that isn't charging needs no time (0), and a charge the meter isn't
        driving -- away from home, the first minutes before its rate settles,
        a paused solar charge -- is ``None``, which leaves the card on BMW's
        own figure (:meth:`SocTracking.minutes_to_target`).
        """

        if not self._host.pricing_for(vin).grid_energy_entity:
            return None
        if not (tracking.charging_active or tracking.restored_charging):
            return 0
        minutes = tracking.minutes_to_target()
        return None if minutes is None else round(minutes)

    def _meter_rate_if_driving(self, vin: str) -> MeterRate | None:
        """The learned rate, if the wallbox meter may drive this car's estimate now.

        Every condition is one the meter itself cannot check, because nothing
        it reports says which car it charged: this car must be charging, not
        reporting its cable out, at home by the ledger's own rule
        (:func:`meter_counts_this_session`), and the only car charging on its
        meter -- with two on one meter, its advance is both of theirs and
        neither may claim it. Cars with a meter each don't get in each other's way. The cable check is for a charging status BMW forgot to
        end: unplugged, the car cannot be what the wallbox is charging. Anything
        else, and the stream drives exactly as it did before a meter was bound.
        """

        tracking = self._host._peek(vin).charge.tracking
        if tracking is None or not (tracking.charging_active or tracking.restored_charging):
            return None
        if self._host._plug_state(vin) is False or self._meter_shared(vin):
            return None
        builder = self._host._peek(vin).session.builder
        location = (
            builder.location if builder is not None else self._host.places.charging_location(vin)
        )
        if not meter_counts_this_session(location, self._host.places.home_zone_name()):
            return None
        return self._host.learned_meter_rate(vin)
