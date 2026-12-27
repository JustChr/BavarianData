"""The services that edit the trip list: delete, merge, separate.

Local only -- no quota. What may be merged, and what comes out, is decided in
``history/trip_edit.py``; this finds the trips a call names and stores the answer.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import service_answers
from .debug import mask_vin
from .history import trip_edit
from .history.store import HistoryStore
from .history.trips import Trip
from .readings import parse_time
from .refusal import Refusal
from .runtime import CardataRuntimeData
from .service_context import ServiceContext, invalid
from .trip_repairs import refresh_impossible_trips_issue

_CAR = {
    vol.Optional("entry_id"): str,
    vol.Optional("device_id"): str,
    vol.Optional("vin"): str,
}
_TRIP_IDS = vol.All(cv.ensure_list, [str], vol.Length(min=1))

TRIPS_SCHEMA = vol.Schema({**_CAR, vol.Required("trip_ids"): _TRIP_IDS})
MERGE_TRIPS_SCHEMA = vol.Schema(
    {
        **_CAR,
        vol.Required("trip_ids"): _TRIP_IDS,
        # Only say what would come out, or why it can't be done.
        vol.Optional("preview", default=False): bool,
    }
)
SEPARATE_TRIP_SCHEMA = vol.Schema({**_CAR, vol.Required("trip_id"): str})


class _Edit:
    """The trips one call names, and the way back into the store."""

    def __init__(self, ctx: ServiceContext, call: Any, trip_ids: list[str]) -> None:
        self._ctx = ctx
        self._entry_id, entry, runtime, vin = ctx.resolve_target(call)
        if runtime.history is None:
            raise invalid(Refusal("no_trip_history"))
        self._runtime: CardataRuntimeData = runtime
        self.history: HistoryStore = runtime.history
        if vin is None:
            # A trip id starts with its car's VIN, so it already says which.
            vin = service_answers.trip_vin(trip_ids[0], ctx.account_vins(entry, runtime))
        self.vin = ctx.pick_vin(entry, runtime, vin, required=True)
        self.trips = [self._find(trip_id) for trip_id in dict.fromkeys(trip_ids)]
        progress = runtime.coordinator.open_trip_progress(self.vin)
        self.open_start = parse_time(progress.get("start")) if progress else None

    def _find(self, trip_id: str) -> Trip:
        trip = self.history.find_trip(self.vin, trip_id)
        if trip is None:
            shown = trip_id.replace(self.vin, mask_vin(self.vin))
            raise invalid(Refusal("trip_not_found", trip=repr(shown), vin=mask_vin(self.vin)))
        return trip

    def refuse_under_way(self) -> None:
        if any(trip_edit.is_under_way(trip, self.open_start) for trip in self.trips):
            raise invalid(Refusal("trip_in_progress"))

    def store(self, add: list[Trip]) -> None:
        """Put ``add`` in the place of the named trips and tell everyone who shows them."""

        coordinator = self._runtime.coordinator
        coordinator.trips_edited(self.vin, [trip.id for trip in self.trips])
        self.history.async_replace_trips(self.vin, self.trips, add)
        async_dispatcher_send(self._ctx.hass, coordinator.signal_trips, self.vin)
        refresh_impossible_trips_issue(self._ctx.hass, self._entry_id)


async def async_handle_delete_trips(ctx: ServiceContext, call: Any) -> None:
    """Take trips out of the history for good."""

    edit = _Edit(ctx, call, call.data["trip_ids"])
    edit.refuse_under_way()
    edit.store([])


async def async_handle_merge_trips(ctx: ServiceContext, call: Any) -> dict[str, Any]:
    """Make one trip of several that follow one another.

    With ``preview`` nothing is stored: the answer is the trip it would become,
    or the ``reason`` it can't, which is what the card shows while picking.
    """

    edit = _Edit(ctx, call, call.data["trip_ids"])
    reason = trip_edit.merge_blocker(
        edit.trips,
        edit.history.trips(edit.vin),
        sessions=edit.history.sessions(edit.vin),
        refuels=edit.history.refuels(edit.vin),
        open_start=edit.open_start,
    )
    preview = call.data["preview"]
    if reason is not None:
        if not preview:
            raise invalid(Refusal(reason))
        return {"trip": None, "reason": reason}
    merged = trip_edit.merge(edit.trips)
    if not preview:
        edit.store([merged])
    return {"trip": merged.public_dict(), "reason": None}


async def async_handle_separate_trip(ctx: ServiceContext, call: Any) -> None:
    """Take a merged trip apart into the trips it was made of."""

    trip_id = call.data["trip_id"]
    edit = _Edit(ctx, call, [trip_id])
    (trip,) = edit.trips
    if not trip.parts:
        shown = trip_id.replace(edit.vin, mask_vin(edit.vin))
        raise invalid(Refusal("trip_not_merged", trip=repr(shown)))
    edit.store(trip.parts)
