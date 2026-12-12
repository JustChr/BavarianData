"""One plug-in: the cable in and out, folding its runs, and the silent draw.

Mixed into :class:`vehicle_charging.VehicleCharging` (review G). The rules are
in ``docs/reference/charging-model.md``, *The plug-in fold* and *Silent draw*.
"""

from __future__ import annotations

import logging
from datetime import datetime, UTC
from typing import TYPE_CHECKING

from homeassistant.helpers.dispatcher import async_dispatcher_send

from .car_signals import (
    CHARGE_CLOSE_DEBOUNCE_S,
)
from .debug import debug_enabled, mask_vin
from .history.models import ChargingSession
from .history.pricing import (
    CostAccumulator,
    resolve_cost,
)
from .history.silent_draw import SilentDraw, SilentRun
from .history.sessions import (
    SessionBuilder,
    meter_counts_this_session,
)

if TYPE_CHECKING:
    from .vehicle_charging import ChargingHost

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")


class ChargingPlugIn:
    """Part of the charging engine (see the module docstring)."""

    if TYPE_CHECKING:
        _host: ChargingHost

        def _bill_split(
            self, accumulator: CostAccumulator, billable_kwh: float | None, split: dict[str, float]
        ) -> None: ...
        def _cancel_charge_close_timer(self, vin: str) -> bool: ...
        def _finalize_charge_close(self, vin: str, status: str | None = None) -> None: ...
        def _meter_shared(self, vin: str) -> bool: ...
        def _plug_state_live(self, vin: str) -> bool | None: ...
        def _session_grid_meter_kwh(
            self, vin: str, builder: SessionBuilder | None
        ) -> float | None: ...
        def _supply_shares(self) -> dict[str, float] | None: ...

    def note_plug(self, vin: str) -> None:
        """The car said whether a cable is in: a plug-in begins or ends.

        BMW keeps one charging record from plug-in to unplug (#369), so the
        moment the cable went in is kept, and when it comes out the runs since
        become one session (``history/plug_in.py``). A car that never says
        whether it is plugged in keeps its runs apart until BMW's history.
        """

        self.close_held_charge_on_unplug(vin)
        history = self._host.history
        if history is None:
            return
        plugged = self._plug_state_live(vin)
        now = datetime.now(UTC)
        if plugged is True:
            if history.plugged_at(vin) is None:
                builder = self._host._peek(vin).session.builder
                # A run already under way began with the plug-in, whichever
                # batch said so first.
                start = now if builder is None else min(now, builder.start)
                history.async_set_plugged_at(vin, start)
        elif plugged is False:
            self.end_plug_in(vin, now)

    def drive_started(self, vin: str, at: datetime) -> None:
        """A drive began: whatever the plug says, the cable is out.

        The backstop for an unplug the stream never sent. A plug still reading
        connected keeps its plug-in open: if the drive was real, the next one
        starts after it (a stored drive bounds every fold), and if it was
        jitter, a later fold takes in this one's record as a run.
        """

        self.end_plug_in(vin, at, keep_open=self._plug_state_live(vin) is True)

    def end_plug_in(self, vin: str, at: datetime, *, keep_open: bool = False) -> None:
        """Fold the runs of the plug-in that ended at ``at``."""

        history = self._host.history
        if history is None:
            return
        plugged_at = history.plugged_at(vin)
        if plugged_at is None:
            return
        # A warm-up the car never announced is one of this plug-in's runs.
        self._stop_silent_draw(vin)
        session = self._host._peek(vin).session
        if session.builder is not None or session.close_timer is not None:
            # The last run is still open: folded once it has closed. The
            # plug-in stays on record until then, so nothing that waits for
            # the unplug (Spritmonitor) takes the first runs without the last.
            car = self._host._car(vin).session
            car.fold_after = (plugged_at, at)
            car.fold_ends_plug_in = not keep_open
            return
        if not keep_open:
            history.async_set_plugged_at(vin, None)
        self._fold_plug_in(vin, plugged_at, at)

    def _fold_plug_in(self, vin: str, plugged_at: datetime, unplugged_at: datetime) -> None:
        history = self._host.history
        if history is None:
            return
        try:
            kept = history.async_fold_plug_in(vin, plugged_at=plugged_at, unplugged_at=unplugged_at)
        except Exception:  # noqa: BLE001 - never let bookkeeping break the stream
            _LOGGER.exception("Could not fold the charges of one plug-in for %s", mask_vin(vin))
            return
        if kept is None:
            # Nothing to fold (one run, or runs that can't be summed), but the
            # plug-in is over all the same: whatever waits for the cable to
            # come out (Spritmonitor) must hear it now, not at its next retry.
            async_dispatcher_send(self._host.hass, self._host.signal_history, vin)
            return
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s FOLD %s runs plugged=%s..%s energy=%s kWh",
                vin,
                len(kept.runs),
                plugged_at.isoformat(),
                unplugged_at.isoformat(),
                kept.energy_kwh,
            )
        async_dispatcher_send(self._host.hass, self._host.signal_history, vin)
        self._host._log_battery_health(vin)

    def watch_silent_draw(self, vin: str, now: datetime) -> None:
        """Watch the wallbox between runs while the cable is in at home (#369).

        Preconditioning started from the app draws from the wallbox without the
        car ever saying it charges, so no run opens and the energy is lost. The
        meter counts it: a climb with no run open becomes a run of its own
        (``history/silent_draw.py``). Run from the heartbeat.
        """

        session = self._host._peek(vin).session
        if not self._silent_draw_is_this_cars(vin):
            self._stop_silent_draw(vin)
            return
        draw = session.silent
        if draw is None:
            draw = self._host._car(vin).session.silent = SilentDraw(
                currency=self._host.pricing.currency
            )
        tracking = self._host._peek(vin).charge.tracking
        run = draw.observe(
            now,
            self._session_grid_meter_kwh(vin, None),
            soc=None if tracking is None else tracking.last_soc_percent,
            shares=self._supply_shares(),
            bill=self._bill_split,
        )
        if run is not None:
            self._file_silent_run(vin, run)

    def _silent_draw_is_this_cars(self, vin: str) -> bool:
        """Whether a climb of the meter now can only be this car's draw.

        The cable in at home, no run open or closing, and no other car on the
        meter: charging (any account), or plugged in on this account, since a
        car warming itself up silently can't be told from another.
        """

        history = self._host.history
        session = self._host._peek(vin).session
        if history is None or history.plugged_at(vin) is None:
            return False
        if session.builder is not None or session.close_timer is not None:
            return False
        if self._plug_state_live(vin) is not True:
            return False
        meter = self._host.pricing_for(vin).grid_energy_entity
        if not meter or not meter_counts_this_session(
            self._host.places.charging_location(vin), self._host.places.home_zone_name()
        ):
            return False
        if self._meter_shared(vin):
            return False
        return not any(
            other != vin
            and self._host.pricing_for(other).grid_energy_entity == meter
            and self._host._plug_state(other) is True
            for other, _tracking in self._host._tracked_cars()
        )

    def _stop_silent_draw(self, vin: str, *, run_opens_at: datetime | None = None) -> None:
        """End the watch, filing a silent run that counts.

        ``run_opens_at``: the car just announced a run. A climb still going
        then is that run's own start, a tick early, and is the run's.
        """

        draw = self._host._peek(vin).session.silent
        if draw is None:
            return
        if run_opens_at is not None and draw.climbing_since(run_opens_at, CHARGE_CLOSE_DEBOUNCE_S):
            self._host._car(vin).session.silent = None
            return
        run = draw.stop()
        self._host._car(vin).session.silent = None
        if run is not None:
            self._file_silent_run(vin, run)

    def _file_silent_run(self, vin: str, run: SilentRun) -> None:
        """Store a silent run as a record; the plug-in's fold takes it in."""

        history = self._host.history
        if history is None:
            return
        location = self._host.places.charging_location(vin)
        session = ChargingSession(
            vin=vin,
            start=run.start,
            end=run.end,
            soc_start=run.soc_start,
            soc_end=run.soc_end,
            energy_kwh=run.kwh,
            grid_kwh=run.kwh,
            grid_source="meter",
            location=location,
            location_assumed=location is None,
            cost=resolve_cost(accumulated=run.cost.as_cost()),
            energy_mix=run.mix.as_record(),
            mileage_km=self._host.odometer_km(vin),
            preconditioning_only=not run.gained,
        )
        try:
            history.add_session(session)
        except Exception:  # noqa: BLE001 - never let bookkeeping break the stream
            _LOGGER.exception("Could not record a silent run for %s", mask_vin(vin))
            return
        if debug_enabled():
            _LOGGER.debug(
                "[charge] %s SILENT run %s..%s %s kWh soc=%s->%s",
                vin,
                run.start.isoformat(),
                run.end.isoformat(),
                run.kwh,
                run.soc_start,
                run.soc_end,
            )
        async_dispatcher_send(self._host.hass, self._host.signal_history, vin)

    def close_held_charge_on_unplug(self, vin: str) -> None:
        """Close a charge held for the plug as soon as the cable comes out.

        Only once the flap debounce is over: before that the pending close
        fires on its own, and an unplug inside it is the usual end of a charge.
        """

        if (
            self._host._peek(vin).session.close_timer is None
            or self._plug_state_live(vin) is not False
        ):
            return
        stopped = self._host._peek(vin).session.stopped
        if stopped is None:
            return
        if (datetime.now(UTC) - stopped[0]).total_seconds() < CHARGE_CLOSE_DEBOUNCE_S:
            return
        self._cancel_charge_close_timer(vin)
        self._finalize_charge_close(vin)
