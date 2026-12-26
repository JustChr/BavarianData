"""A charge open across a Home Assistant restart: its snapshot, its return, its end.

Mixed into :class:`vehicle_charging.VehicleCharging` (review G: the engine was
2,000 lines). The rules are in ``docs/reference/charging-model.md``, *A run's
life* -> *Across a restart*.
"""

from __future__ import annotations

import logging
from contextlib import suppress
from datetime import datetime, UTC
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later

from .readings import parse_time
from .car_signals import (
    CHARGE_CLOSE_DEBOUNCE_S,
    CHARGE_PAUSED_STATUS,
    CHARGE_PLUGGED_HOLD_S,
    METER_MOVED_KWH,
    OPEN_SESSION_SAVE_INTERVAL_S,
    RESTORED_SESSION_GRACE_S,
)
from .const import (
    EVENT_CHARGING_COMPLETE,
    EVENT_CHARGING_STOPPED,
)
from .debug import debug_enabled, mask_vin
from .event_payloads import ChargingEndEvent
from .history.energy_mix import MixAccumulator
from .history.held_energy import HeldEnergy
from .history.models import ChargingSession
from .history.pricing import (
    CostAccumulator,
)
from .history.sessions import (
    SessionBuilder,
    open_session_is_resumable,
)

if TYPE_CHECKING:
    from .vehicle_charging import ChargingHost

from .car_signals import charge_complete

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")


def _snapshot_float(value: Any) -> float | None:
    """A number out of a stored snapshot, or ``None`` if it is not one.

    Snapshots are JSON written by an older build of this integration, so every
    field in one is untrusted input: a counter that comes back as ``null`` or a
    string must leave the session unseeded rather than raise on the setup path.
    """

    try:
        return None if value is None else float(value)
    except TypeError, ValueError:
        return None


class ChargingRestart:
    """Part of the charging engine (see the module docstring)."""

    if TYPE_CHECKING:
        _host: ChargingHost

        def _bounded_session_wh(self, vin: str, raw_wh: float) -> float: ...
        def _clear_charge_progress(self, vin: str) -> None: ...
        def _close_session_record(
            self,
            vin: str,
            status: str | None,
            *,
            at: datetime | None = None,
            final_meter_read: bool = True,
            soc_floor: float | None = None,
        ) -> ChargingSession | None: ...
        def _schedule_charge_close(self, vin: str, delay_s: float) -> None: ...
        def _session_grid_meter_kwh(
            self, vin: str, builder: SessionBuilder | None
        ) -> float | None: ...
        def _session_soc_percent(self, vin: str) -> float | None: ...
        def _waiting_on_the_car(self, vin: str) -> bool: ...

    def _snapshot_open_session(self, vin: str, *, force: bool = False) -> None:
        """Write the in-progress charge to the store so a restart can resume it.

        Throttled to ``OPEN_SESSION_SAVE_INTERVAL_S``: every write rewrites the
        whole history document, and a charge samples for hours. ``force`` skips
        the throttle for the moments that matter -- the session opening, and the
        way out on unload or shutdown.
        """

        builder = self._host._peek(vin).session.builder
        if builder is None or self._host.history is None:
            return
        if self._host._peek(vin).session.restored_at is not None:
            # Restored but not yet confirmed by the stream: nothing has been
            # sampled into it since, so there is nothing new to write -- and
            # rewriting it would stamp a fresh ``saved_at`` on an old charge,
            # which is exactly the staleness test that decides whether it may be
            # resumed at all.
            return
        now = datetime.now(UTC)
        if not force:
            last_saved = self._host._peek(vin).session.saved_at
            if (
                last_saved is not None
                and (now - last_saved).total_seconds() < OPEN_SESSION_SAVE_INTERVAL_S
            ):
                return

        snapshot = builder.to_dict()
        accumulator = self._host._peek(vin).session.cost
        snapshot["cost"] = None if accumulator is None else accumulator.to_dict()
        mix = self._host._peek(vin).session.mix
        snapshot["mix"] = None if mix is None else mix.to_dict()
        held = self._host._peek(vin).session.held
        snapshot["held"] = None if held is None else held.to_dict()
        # The counters live on the coordinator, not on the builder (they exist
        # even with history switched off), so they have to ride along or a
        # resumed session would integrate from zero.
        charge = self._host._peek(vin).charge
        snapshot["energy_wh"] = charge.energy_session_wh or 0.0
        snapshot["energy_raw_wh"] = charge.energy_session_raw_wh or 0.0
        snapshot["soc_baseline"] = charge.energy_session_soc
        snapshot["saved_at"] = now.isoformat()
        try:
            self._host.history.async_set_open_session(vin, snapshot)
        except Exception:  # noqa: BLE001 - bookkeeping must not break the stream
            _LOGGER.exception("Could not snapshot the in-progress charge for %s", mask_vin(vin))
            return
        self._host._car(vin).session.saved_at = now

    def _clear_open_session(self, vin: str) -> None:
        """Forget the in-progress charge for one VIN, in store and in memory."""

        self._host._car(vin).session.saved_at = None
        self._host._car(vin).session.restored_at = None
        self._host._car(vin).session.gap_credit_soc = None
        self._host._car(vin).session.gap_raw_wh = None
        self._host._car(vin).session.grid_meter_billed = None
        self._host._car(vin).session.grid_meter_dip = None
        self._host._car(vin).session.grid_meter_gap_from = None
        self._cancel_restored_open_timer(vin)
        if self._host.history is None:
            return
        with suppress(Exception):
            self._host.history.async_clear_open_session(vin)

    def async_restore_open_sessions(self) -> None:
        """Pick up charges that were still running when we last stopped.

        Runs once at setup, after the store has loaded and before the stream
        connects. A session young enough to still be the same charge is held
        open until the stream says otherwise (see :meth:`_fire_charging_event`);
        an older one is filed immediately as what it already is.
        """

        if self._host.history is None:
            return
        now = datetime.now(UTC)
        for vin, snapshot in self._host.history.open_sessions().items():
            builder = SessionBuilder.from_dict(snapshot)
            if builder is None:
                self._clear_open_session(vin)
                continue
            self._host._car(vin).session.builder = builder
            self._host._car(vin).session.cost = CostAccumulator.from_dict(
                snapshot.get("cost"), currency=self._host.pricing.currency
            )
            self._host._car(vin).session.mix = MixAccumulator.from_dict(snapshot.get("mix"))
            self._host._car(vin).session.held = HeldEnergy.from_dict(
                snapshot.get("held"), currency=self._host.pricing.currency
            )
            energy_wh = _snapshot_float(snapshot.get("energy_wh")) or 0.0
            charge = self._host._car(vin).charge
            charge.energy_session_wh = energy_wh
            charge.energy_session_raw_wh = (
                _snapshot_float(snapshot.get("energy_raw_wh")) or energy_wh
            )
            charge.energy_session_start = builder.start
            charge.energy_session_soc_since = None
            charge.energy_session_soc = _snapshot_float(snapshot.get("soc_baseline"))
            charge.energy_session_soc_at = None
            # The billing cursor starts again at the first reading after the
            # restart, so the kilowatt-hours the wallbox counted while we were
            # away are not billed at whatever the tariff happens to be now: they
            # are counted unpriced (``grid_meter_gap_from``), and the cost says it
            # is partial. They still reach the record's ``grid_kwh`` -- the
            # meter's own span covers the gap -- the same division of labour the
            # battery-side gap credit makes: honest total, no invented price.
            self._host._car(vin).session.grid_meter_billed = None
            self._host._car(vin).session.grid_meter_dip = None
            self._host._car(vin).session.grid_meter_gap_from = builder.grid_meter_last
            saved_at = parse_time(snapshot.get("saved_at")) or builder.last_sample_at
            self._host._car(vin).session.saved_at = saved_at or now

            if not open_session_is_resumable(saved_at, now):
                if debug_enabled():
                    _LOGGER.debug(
                        "[charge] %s RESTORED stale (saved %s); closing at %s",
                        vin,
                        None if saved_at is None else saved_at.isoformat(),
                        None
                        if builder.last_sample_at is None
                        else builder.last_sample_at.isoformat(),
                    )
                self._close_session_record(
                    vin,
                    "restart",
                    at=builder.last_sample_at or builder.start,
                    final_meter_read=False,
                )
                continue

            self._host._car(vin).session.restored_at = saved_at or now
            self._arm_restored_open_timer(vin)
            if debug_enabled():
                _LOGGER.debug(
                    "[charge] %s RESTORED open session from %s energy=%s kWh "
                    "soc=%s->%s; awaiting the stream",
                    vin,
                    builder.start.isoformat(),
                    round(energy_wh / 1000.0, 3),
                    builder.soc_start,
                    builder.soc_end,
                )

    def _arm_restored_open_timer(self, vin: str) -> None:
        """Close a restored session the stream never confirmed either way."""

        self._cancel_restored_open_timer(vin)

        # @callback so HA runs it on the event loop: the close touches
        # async_dispatcher_send, which is loop-only.
        @callback
        def _fire(_now: datetime) -> None:
            self._host._car(vin).session.restored_timer = None
            if self._charge_is_evidently_running(vin):
                # BMW has not re-sent the status, but it is still reporting
                # charging power stamped after the snapshot -- which only a
                # running charge produces. Resume rather than split one plug-in
                # into two records.
                self._resume_restored_session(vin)
                tracking = self._host._peek(vin).charge.tracking
                if tracking is not None:
                    tracking.charging_active = True
                return
            if self._waiting_on_the_car(vin):
                self._hold_restored_pause(vin)
                return
            self._close_restored_session(vin, "restart")
            # The charge is over, whatever the restored status said: the next
            # CHARGINGACTIVE is a new charge, not more of a running one.
            tracking = self._host._peek(vin).charge.tracking
            if tracking is not None:
                tracking.charging_active = False

        self._host._car(vin).session.restored_timer = async_call_later(
            self._host.hass, RESTORED_SESSION_GRACE_S, _fire
        )

    def _hold_restored_pause(self, vin: str) -> None:
        """Carry a restored charge on as the wait it was when we went down (#369).

        The car still says it is paused with the cable in, so this is the same
        charge waiting for its start time: it goes back to the live hold, stopped
        where we last saw it charge. The pause was announced before the restart
        and is not announced again.
        """

        session = self._host._car(vin).session
        session.restored_at = None
        self._cancel_restored_open_timer(vin)
        builder = session.builder
        stopped_at = None if builder is None else (builder.last_sample_at or builder.start)
        session.stopped = (stopped_at or datetime.now(UTC), CHARGE_PAUSED_STATUS)
        session.paused = True
        self._snapshot_open_session(vin, force=True)
        self._schedule_charge_close(vin, CHARGE_PLUGGED_HOLD_S)

    def _arm_restored_stop_timer(self, vin: str, status: str) -> None:
        """Close a restored session on a stop, unless charging comes back first.

        Counts from the first stop: a repeat of it keeps the timer that runs.
        A resume in between continues the session (``_resume_restored_session``
        cancels this timer); otherwise it closes at its last sample, as a stop
        found right away would have.
        """

        if self._host._peek(vin).session.restored_stop is not None:
            return
        self._cancel_restored_open_timer(vin)

        # @callback so HA runs it on the event loop: the close touches
        # async_dispatcher_send, which is loop-only.
        @callback
        def _fire(_now: datetime) -> None:
            session = self._host._car(vin).session
            session.restored_timer = None
            session.restored_stop = None
            self._close_restored_session(vin, status)
            self._clear_charge_progress(vin)

        session = self._host._car(vin).session
        session.restored_stop = status
        session.restored_timer = async_call_later(self._host.hass, CHARGE_CLOSE_DEBOUNCE_S, _fire)

    def _charge_is_evidently_running(self, vin: str) -> bool:
        """Whether the stream still shows this restored charge under way.

        Charging power arriving with a timestamp *after* the snapshot can only
        come from a charge that outlived the restart: an open session is
        snapshotted continuously while it samples, so anything newer than the
        last snapshot was reported while we were away or since we came back.
        Deliberately not a plain "is the last power reading non-zero" test --
        that value lingers at its final figure long after the plug comes out.

        A car that streams sparsely may send neither status nor power for the
        whole grace (#197: an i3s, which then charged on for an hour with no
        session). The wallbox meter answers for it: counting on past the
        snapshot's last reading, at home and with no other car on it, is the
        charge still running.
        """

        tracking = self._host._peek(vin).charge.tracking
        saved_at = self._host._peek(vin).session.restored_at
        if tracking is None or saved_at is None:
            return False
        if self._meter_counted_since_snapshot(vin):
            return True
        last_power_time = tracking.last_power_time
        if last_power_time is None or last_power_time <= saved_at:
            return False
        return bool(tracking.last_power_w and tracking.last_power_w > 0)

    def _meter_counted_since_snapshot(self, vin: str) -> bool:
        builder = self._host._peek(vin).session.builder
        if builder is None or builder.grid_meter_last is None:
            return False
        meter_now = self._session_grid_meter_kwh(vin, builder)
        return meter_now is not None and meter_now - builder.grid_meter_last >= METER_MOVED_KWH

    def _cancel_restored_open_timer(self, vin: str) -> bool:
        if self._host._peek(vin).session.restored_stop is not None:
            self._host._car(vin).session.restored_stop = None
        cancel = self._host._peek(vin).session.take("restored_timer")
        if cancel is None:
            return False
        cancel()
        return True

    def _resume_restored_session(self, vin: str) -> None:
        """Carry on with a restored session the stream says is still charging."""

        self._host._car(vin).session.restored_at = None
        self._cancel_restored_open_timer(vin)
        builder = self._host._peek(vin).session.builder
        if builder is not None:
            builder.resumed = True
            if self._host._peek(vin).session.grid_meter_gap_from is not None:
                # The wallbox meter counted through the gap: its claim comes
                # first (see :meth:`_credit_gap_from_meter`).
                self._host._car(vin).session.gap_raw_wh = (
                    self._host._peek(vin).charge.energy_session_raw_wh or 0.0
                )
        if builder is not None and builder.soc_end is not None:
            # Claim the charge that ran while nobody was watching, once a SoC
            # reading from *this* session arrives to measure it (see
            # :meth:`_apply_gap_credit`). The pack's SoC rose; that energy is as
            # real as the integrated kind, and the same ceiling bounds both.
            self._host._car(vin).session.gap_credit_soc = builder.soc_end
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s RESUME restored session (energy=%s kWh so far)",
                vin,
                self._host.get_session_energy_kwh(vin),
            )

    def _close_restored_session(self, vin: str, status: str) -> None:
        """File a restored session the charge did not survive.

        Ends at the last sample we actually watched, never at the moment we
        found out: the car stopped charging somewhere in the gap, and stretching
        the record to now would inflate its duration and its average power.
        """

        builder = self._host._peek(vin).session.builder
        end_at = None if builder is None else (builder.last_sample_at or builder.start)
        session = self._close_session_record(vin, status, at=end_at, final_meter_read=False)
        if session is None:
            return
        payload = ChargingEndEvent(
            vin=vin,
            entry_id=self._host.entry_id,
            status=status,
            soc=session.soc_end,
            target_soc=session.target_soc,
            energy_kwh=session.energy_kwh,
            cost=session.cost,
            session_id=session.id,
            preconditioning_only=session.preconditioning_only,
            complete=charge_complete(session.soc_end, session.target_soc),
        )
        self._host._fire(EVENT_CHARGING_STOPPED, payload)
        if payload["complete"]:
            # It reached its target while nobody watched: still the news an
            # automation waits for, by the same rule as a charge seen ending.
            self._host._fire(EVENT_CHARGING_COMPLETE, payload)

    def _credit_gap_from_meter(self, vin: str) -> bool:
        """Credit a resumed session what the wallbox meter counted in the gap.

        BMW repeats its last SoC after a restart (the catch-up fetches it), so
        the SoC credit measured a rise of nothing and was used up: an i5's
        charge lost the three minutes around a restart. The meter counted them.

        Less what was integrated since the resume, for a meter that answers a
        few ticks late. The gap runs to this very reading, so the caller must
        not integrate this step on top. ``True`` when the credit was taken;
        only the raw total moves, and the session is still held to the meter.
        Runs before the step is billed, which uses the gap's start up.
        """

        session = self._host._peek(vin).session
        raw_at_resume, gap_from = session.gap_raw_wh, session.grid_meter_gap_from
        if raw_at_resume is None or gap_from is None:
            return False
        meter_now = self._session_grid_meter_kwh(vin, session.builder)
        if meter_now is None:
            return False
        self._host._car(vin).session.gap_raw_wh = None
        if meter_now <= gap_from:
            return False
        self._host._car(vin).session.gap_credit_soc = None
        charge = self._host._car(vin).charge
        raw = charge.energy_session_raw_wh or 0.0
        charge.energy_session_raw_wh = max(raw, raw_at_resume + (meter_now - gap_from) * 1000.0)
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s GAP credit %s kWh (wallbox meter %s -> %s across the restart)",
                vin,
                round((charge.energy_session_raw_wh - raw) / 1000.0, 3),
                gap_from,
                meter_now,
            )
        return True

    def _apply_gap_credit(self, vin: str) -> None:
        """Credit the SoC a resumed session gained while we were not watching.

        Applied once, and only from a reading taken during the session itself --
        the same test the energy ceiling uses. Added to the *raw* total so the
        ceiling still has the last word: this can give back energy the restart
        cost us, never invent energy the pack never took.
        """

        baseline = self._host._peek(vin).session.gap_credit_soc
        if baseline is None:
            return
        soc_now = self._session_soc_percent(vin)
        if soc_now is None:
            return
        self._host._car(vin).session.gap_credit_soc = None
        capacity = self._host.battery_capacity_kwh(vin)
        gained = soc_now - baseline
        if not capacity or capacity <= 0 or gained <= 0:
            return
        # One gap, one credit: a meter that answers later has nothing to add.
        self._host._car(vin).session.gap_raw_wh = None
        credit_wh = gained / 100.0 * capacity * 1000.0
        charge = self._host._car(vin).charge
        charge.energy_session_raw_wh = (charge.energy_session_raw_wh or 0.0) + credit_wh
        charge.energy_session_wh = self._bounded_session_wh(vin, charge.energy_session_raw_wh)
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s GAP credit %s kWh (soc %s -> %s across the restart)",
                vin,
                round(credit_wh / 1000.0, 3),
                baseline,
                soc_now,
            )
