"""A GPS fix as the trip engine takes it: whole, stamped, logged, and moving or not.

Mixed into :class:`vehicle_trips.VehicleTrips` (review G).
"""

from __future__ import annotations


import logging
from datetime import datetime
from typing import TYPE_CHECKING


from .car_signals import (
    DESC_GPS_FIX,
    DESC_GPS_HEADING,
    DESC_GPS_LAT,
    DESC_GPS_LON,
    DESC_GPS_SATS,
    GPS_PAIR_PARTS,
    GPS_PAIR_STALE_S,
    TRIP_CLOSE_DEBOUNCE_S,
)

if TYPE_CHECKING:
    pass


if TYPE_CHECKING:
    from .vehicle_trips import TripHost

_LOGGER = logging.getLogger("custom_components.bavariandata.coordinator")


class TripGps:
    """Part of the trip engine (see the module docstring)."""

    if TYPE_CHECKING:
        _host: TripHost

    def _gps_fix_ready(self, vin: str, now: datetime, parts: set[str]) -> bool:
        """True when a complete lat+lon fix is ready to process.

        BMW streams the two coordinates as separate messages, so a position is
        only settled once *both* have arrived; acting on the first would plot a
        phantom right-angle point (fresh component + the previous fix's mate) and
        double the step distance. ``parts`` is which halves this batch carried, so
        pairing is decided by *arrival* -- the one rule that cannot drift out of
        step. Comparing each component's own timestamp against its own previous
        value cannot: once a single unpaired message slips through (the first one
        after connect does, with nothing to compare against), the stale half is
        always "newer than last time" too, and every later fix pairs one message
        behind for good -- which is exactly the L-shaped track BMW's own data
        never contained.

        BMW redelivers each message, so the same fix completes its pair more than
        once; the fix's own timestamp (identical on both halves) drops the repeat.
        A half that never gets its mate within ``GPS_PAIR_STALE_S`` is processed
        anyway, so a broken pairing assumption degrades rather than stalling
        detection outright.
        """

        gps = self._host._car(vin).gps
        if gps.pending_parts is None:
            gps.pending_parts = set()
        pending = gps.pending_parts
        pending |= parts
        if not GPS_PAIR_PARTS <= pending:
            since = self._host._peek(vin).gps.pending_since
            if since is None:
                self._host._car(vin).gps.pending_since = now
                return False
            if (now - since).total_seconds() < GPS_PAIR_STALE_S:
                return False  # half a fix; wait for the mate
        self._host._peek(vin).gps.take("pending_parts")
        self._host._peek(vin).gps.take("pending_since")

        fix_ts = self._gps_fix_timestamp(vin)
        if fix_ts is not None:
            last = self._host._peek(vin).gps.last_fix_ts
            if last is not None and fix_ts <= last:
                return False  # BMW re-sent a fix already processed
            self._host._car(vin).gps.last_fix_ts = fix_ts
        return True

    def _gps_fix_timestamp(self, vin: str) -> datetime | None:
        """BMW's own time for the current fix, or None when unstamped.

        Both halves of a fix carry the same timestamp, so the newer of the two is
        that fix's time whichever message completed the pair.
        """

        stamps = []
        for descriptor in (DESC_GPS_LAT, DESC_GPS_LON):
            state = self._host.get_state(vin, descriptor)
            parsed = state.at if state is not None else None
            if parsed is not None:
                stamps.append(parsed)
        return max(stamps) if stamps else None

    def _note_capture_fix(
        self,
        vin: str,
        now: datetime,
        step_km: float,
        moving: bool,
        gap_s: float | None,
    ) -> None:
        """Fold one fix into the open trip's capture stats (for [trip.post])."""

        stats = self._host._peek(vin).trip.capture
        if stats is None:
            return
        stats["fixes"] += 1
        if moving:
            stats["moves"] += 1
        else:
            stats["holds"] += 1
        if gap_s is not None and gap_s > stats["max_gap"]:
            stats["max_gap"] = gap_s

    def _log_gps_fix(
        self,
        vin: str,
        now: datetime,
        latitude: float,
        longitude: float,
        step_km: float,
        moving: bool,
        gap_s: float | None,
        fix_ts: datetime | None,
        open_trip: bool,
    ) -> None:
        """The per-fix substrate line: every fix, moving or not."""

        last_move = self._host._peek(vin).gps.last_move
        since_move = (now - last_move).total_seconds() if last_move is not None else None
        due = self._host._peek(vin).trip.close_due
        timer = "none" if due is None else f"armed({int((due - now).total_seconds())}s)"
        latency = (now - fix_ts).total_seconds() if fix_ts is not None else None
        builder = self._host._peek(vin).trip.builder
        # GPS-quality context: distinguishes "the car stopped" from "the fix was
        # lost" when a run of fixes shows no movement.
        fix_state = self._host._value(vin, DESC_GPS_FIX)
        sats = self._host._value(vin, DESC_GPS_SATS)
        heading = self._host._value(vin, DESC_GPS_HEADING)
        self._host.trip_log.cap(
            "[trip.gps] %s fix=(%.5f,%.5f) step=%dm gap=%ss lat=%ss moving=%s "
            "sinceMove=%ss odo=%s soc=%s gpsKm=%.2f open=%s timer=%s "
            "fixState=%s sats=%s hdg=%s",
            vin,
            latitude,
            longitude,
            round(step_km * 1000),
            None if gap_s is None else int(gap_s),
            None if latency is None else int(latency),
            moving,
            None if since_move is None else int(since_move),
            self._host.odometer_km(vin),
            self._host._current_soc(vin),
            builder.gps_km if builder is not None else 0.0,
            open_trip,
            timer,
            fix_state,
            sats,
            heading,
            substrate=True,
        )

    def _gps_recently_moving(self, vin: str, now: datetime) -> bool:
        """True while the GPS track still shows the car under way.

        A car is "still moving" until its last movement fix is older than the
        stationary-close debounce -- the same window the GPS close timer uses --
        so a segment batch can't pre-empt a drive the timer would still keep
        alive. Cars that stream no GPS never set this and are never gated.

        A trip held open through stream silence counts as still moving too: the
        whole point of the hold is that we don't yet know the car stopped, and a
        segment batch is no help deciding -- the i5 emits them mid-drive.
        """

        if self._host._peek(vin).trip.held_since is not None:
            return True
        last = self._host._peek(vin).gps.last_move
        if last is None:
            return False
        return (now - last).total_seconds() < TRIP_CLOSE_DEBOUNCE_S
