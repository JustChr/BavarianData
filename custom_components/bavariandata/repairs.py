"""The repairs a user can fix from Settings → Repairs.

One so far: *Trips that can't be real* (#407), raised by
``trip_repairs.refresh_impossible_trips_issue`` when the history holds trips no
car could have driven. Its fix flow lists them, all ticked, and removes the
ones left ticked; the ones the user unticks are kept and never offered again.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.util import dt as dt_util

from .history.impossible_trips import trip_label
from .history.trips import Trip
from .runtime import CardataRuntimeData
from .trip_repairs import ISSUE_PREFIX, refresh_impossible_trips_issue

FIELD_REMOVE = "remove"


class ImpossibleTripsFlow(RepairsFlow):
    """Tick the trips to remove; unticked ones are kept for good."""

    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id
        # The trips as shown, so the answer's indexes name the same ones (a
        # trip's id holds the VIN, which stays out of the browser).
        self._shown: list[Trip] = []

    def _runtime(self) -> CardataRuntimeData | None:
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        return getattr(entry, "runtime_data", None) if entry else None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        """Home Assistant opens a repair with the issue's data, not an answer."""

        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        runtime = self._runtime()
        history = runtime.history if runtime is not None else None
        if runtime is None or history is None:
            return self.async_abort(reason="not_loaded")
        if user_input is not None:
            ticked = {int(index) for index in user_input.get(FIELD_REMOVE, [])}
            remove = [trip for index, trip in enumerate(self._shown) if index in ticked]
            keep = [trip for index, trip in enumerate(self._shown) if index not in ticked]
            history.async_settle_impossible(remove, keep)
            for vin in {trip.vin for trip in remove}:
                async_dispatcher_send(self.hass, runtime.coordinator.signal_trips, vin)
            refresh_impossible_trips_issue(self.hass, self._entry_id)
            return self.async_create_entry(data={})

        self._shown = history.impossible_trips()
        if not self._shown:
            refresh_impossible_trips_issue(self.hass, self._entry_id)
            return self.async_abort(reason="nothing_left")
        names = runtime.coordinator.names
        several = len({trip.vin for trip in history.trips()}) > 1
        options = [
            SelectOptionDict(
                value=str(index),
                label=trip_label(
                    trip,
                    local=dt_util.as_local,
                    car=names.get(trip.vin) if several else None,
                ),
            )
            for index, trip in enumerate(self._shown)
        ]
        schema = vol.Schema(
            {
                vol.Optional(
                    FIELD_REMOVE, default=[option["value"] for option in options]
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=options, multiple=True, mode=SelectSelectorMode.LIST
                    )
                )
            }
        )
        return self.async_show_form(step_id="confirm", data_schema=schema)


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    """Hand Home Assistant the fix flow for one of this integration's repairs."""

    entry_id = str((data or {}).get("entry_id") or issue_id.removeprefix(ISSUE_PREFIX))
    return ImpossibleTripsFlow(entry_id)
