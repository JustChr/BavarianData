"""The running state-of-charge estimate between BMW's sparse SoC readings.

BMW streams the SoC (``batteryManagement.header``) only when it feels like it:
a charging car can go silent for hours and then jump nine percent the moment
someone opens the app and wakes it. In between, this extrapolates from the last
reading at the rate the streamed charging power implies.

Kept free of Home Assistant imports so it can be unit-tested; the coordinator
owns one instance per VIN and decides what to feed it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
from typing import Any, Protocol

from .history.meter_reading import HOLD, RESET, judge


class MeterModel(Protocol):
    """What the tracker needs of ``history.meter_rate.MeterRate``."""

    def points(self, kwh: float, hours: float) -> float: ...


# ``charging.status`` tokens that mean energy is flowing into the pack.
CHARGING_ACTIVE_STATUSES = frozenset({"CHARGINGACTIVE", "CHARGING_IN_PROGRESS"})

# The fastest a home wallbox can advance its meter: 22 kW is the AC ceiling
# (three phases at 32 A). A larger step is not this car charging -- a meter
# replaced with a higher count, or a reading after a long outage that covers
# more than the charge -- and is taken as a new baseline instead.
METER_MAX_KW = 22.0
# ...plus a fixed allowance, because a meter that reports in coarse steps can
# land one step "early" relative to our clock.
METER_SLACK_KWH = 0.5
# The least time the meter's charging rate is measured over (``_note_meter_rate``).
METER_RATE_WINDOW_S = 300.0
# After a step in the car's charging power (one phase to three, a wallbox
# current change) the pool starts again, and this much at the new power is
# enough to publish it: five minutes of the old rate showed a time to target
# 2.5 hours long (the i5, 10 Dec 2026).
METER_STEP_WINDOW_S = 60.0
# What counts as a step: the power changed by more than this share of the
# larger of the two readings. A wallbox trimming 8.4 kW to 7.7 kW is not one.
METER_STEP_SHARE = 0.25
# Where a charging estimate lands when BMW's reading says it is off: this far
# inside the reading's whole percent, on the side it came from (65.25 from
# below a 65, 65.75 from above). BMW rounds down, so a 65 is 65.0-65.99; on the
# i5's home charges (30 Nov - 10 Dec 2026) landing a quarter inside missed the
# next reading least, and moving only part of the way missed by more.
ANCHOR_INSET = 0.25
# A meter that has not moved for this long is a paused charge, rate zero. Long
# enough that a wallbox reporting in coarse steps is not mistaken for one.
METER_IDLE_S = 900.0
# How far a SoC reading's own stamp may trail what the meter last counted and
# still be taken. BMW stamps in whole seconds and delivers a reading up to ~3 s
# later (the i5, 30 days: p99 2.5 s, max 3.1 s), often a moment after another
# message of the same instant that already advanced the meter. A reading sent
# again (a reconnect, the REST catch-up) trails by 43 s or more. Anything inside
# this is the stream's normal lag, worth well under 0.1 points at 22 kW.
READING_LAG_S = 10.0


def is_charging_status(status: Any) -> bool:
    """Whether a ``charging.status`` value means the car is charging.

    Case-insensitive on purpose: the stream sends ALL_CAPS, but a value restored
    across a restart comes back as the sensor's lowercase enum slug -- and an
    exact match silently read every restored ``chargingactive`` as not charging.
    """

    return isinstance(status, str) and status.strip().upper() in CHARGING_ACTIVE_STATUSES


@dataclass
class SocTracking:
    """One car's running state-of-charge estimate.

    BMW sends the SoC rarely; between readings the estimate moves with the
    charging power, or with the wallbox meter when the history has learned
    how its kWh turn into percent (``follow_meter``). Each real reading
    re-anchors it. Also tracks the charge rate, the target and minutes to it.
    """

    energy_kwh: float | None = None
    max_energy_kwh: float | None = None
    last_update: datetime | None = None
    last_power_w: float | None = None
    last_power_time: datetime | None = None
    charging_active: bool = False
    last_soc_percent: float | None = None
    rate_per_hour: float | None = None
    estimated_percent: float | None = None
    last_estimate_time: datetime | None = None
    target_soc_percent: float | None = None
    # Last SoC seen while not charging -- the reference a new session is checked
    # against to tell whether it caught the whole charge.
    soc_before_charge: float | None = None
    # The charge was running when we last stopped, and the stream has not spoken
    # since. Keeps the *estimate* climbing across a restart -- BMW can stay silent
    # for hours mid-charge -- without claiming a live charge anywhere else:
    # ``charging_active`` drives session transitions, energy integration and
    # what a charge controller is told, and those wait for the stream.
    restored_charging: bool = False
    # Earliest moment the restored charge can have added anything, so an
    # extrapolation anchored on an older reading never reaches back past it.
    charging_since: datetime | None = None
    # When a restored estimate was last true. It outranks an older restored
    # reading, which would otherwise rewind the estimate to the last SoC BMW
    # happened to send (see ``update_actual_soc``).
    restored_estimate_at: datetime | None = None
    # BMW's timestamp on the SoC reading last taken, ``None`` when it had none;
    # a reading stamped no later is that one sent again (``update_actual_soc``).
    last_reading_stamp: datetime | None = None
    # The bound wallbox meter, while it drives the estimate (``follow_meter``).
    # ``meter_kwh`` is the reading the current estimate already accounts for,
    # ``meter_at`` when it was last accepted, ``meter_model`` what turns its
    # kWh into points (``history.meter_rate.MeterRate``) -- ``None`` whenever
    # the stream's power drives instead.
    meter_kwh: float | None = None
    meter_at: datetime | None = None
    # A reading below ``meter_kwh`` not yet known to be a glitch or a reset
    # (``history.meter_reading``), and when it was first seen.
    meter_dip: float | None = None
    meter_dip_at: datetime | None = None
    meter_model: MeterModel | None = None
    # The charging rate as the meter measures it (``_note_meter_rate``);
    # ``None`` until enough time is covered, and the stream's rate is shown
    # meanwhile.
    meter_rate_per_hour: float | None = None
    meter_window_points: float = 0.0
    meter_window_hours: float = 0.0
    # The pool started at a power step: publish after ``METER_STEP_WINDOW_S``.
    meter_window_quick: bool = False
    # The meter's first step after a power step reaches back before it (its
    # time runs from the last reading that moved), so it is kept out of the pool.
    meter_window_skip: bool = False
    # The odometer when the SoC reading last taken was measured, so anyone can
    # ask how far the car has gone on that one reading (``driven_since_reading``).
    # Set from the end of the batch that brought the reading, by the coordinator
    # (``anchor_reading_km``): a car that sends its trip's odometer and its SoC
    # in one burst on parking is then at zero, not at the whole trip.
    reading_km: float | None = None
    reading_km_pending: bool = False
    # The car says it is heating or cooling itself (``preConditioning.activity``).
    # What flows in then warms the cabin or the pack and adds nothing to the
    # charge: on the i5, 1 Dec 2026, 0.7 kWh on the cable and BMW's reading fell
    # from 81 to 80. Set by the coordinator before each step (``apply_soc_estimate``).
    conditioning: bool = False

    def update_max_energy(self, value: float | None) -> None:
        if value is None:
            return
        self.max_energy_kwh = value
        if self.last_soc_percent is not None and self.energy_kwh is None:
            self.energy_kwh = value * self.last_soc_percent / 100.0
        self._recalculate_rate()

    def update_actual_soc(
        self, percent: float, timestamp: datetime | None, *, restored: bool = False
    ) -> None:
        """Take a real SoC reading from BMW and re-anchor the estimate on it.

        Out-of-range values are ignored, and so is a reading no newer than the
        last one (BMW repeats its last values after a reconnect, stamped when
        measured). ``restored`` marks a value read back after a restart.
        """
        if not 0.0 <= percent <= 100.0:
            # Not a state of charge: a sentinel or a corrupt value. The raw
            # sensor still shows what BMW sent; the estimate and every session
            # boundary read from here, so it must not become their anchor.
            return
        if (
            timestamp is not None
            and self.last_reading_stamp is not None
            and timestamp <= self.last_reading_stamp
        ):
            # Not newer than the reading already taken: BMW sends its last
            # values again after a reconnect, still stamped when they were
            # measured. Taken again, an hour-old SoC would wipe out everything
            # the meter or the power counted since (the i5, 19 Nov 2026). Only
            # BMW's stamps are compared; Home Assistant's clock stands in for a
            # missing one and can't be ordered against them.
            return
        self.last_reading_stamp = timestamp
        self.reading_km_pending = True
        previous = self.last_soc_percent
        ts = timestamp or datetime.now(UTC)
        # Remember the last reading taken while the car was *not* charging. A
        # session that opens well above it caught only part of a charge already
        # under way (see ``sessions._is_late_start``); it is never used to
        # backdate ``soc_start``, only to judge whether the record is whole.
        if not self.charging_active:
            self.soc_before_charge = percent
        self.last_soc_percent = percent
        self.last_update = ts
        if self.max_energy_kwh:
            self.energy_kwh = self.max_energy_kwh * percent / 100.0
        else:
            self.energy_kwh = None
        if restored and self.restored_estimate_at is not None and self.restored_estimate_at > ts:
            # A restored estimate was extrapolated *from* this reading and is
            # newer; letting the reading win would throw that progress away.
            return
        if (
            self.meter_model is not None
            and self.meter_at is not None
            and ts < self.meter_at - timedelta(seconds=READING_LAG_S)
        ):
            # Taken well before what the meter has already counted, and only
            # now arrived (a late batch, a REST catch-up): anchored on it, the
            # estimate fell back by everything the meter counted since -- nine
            # points on the probe (G6). The meter's figure is the newer one.
            # The stream's own second of lag is not that: a companion message
            # of the same instant moves ``meter_at`` past the reading's stamp,
            # and every live reading of a charge was dropped (9 Dec 2026).
            return
        anchor = self._anchor(percent, previous, ts)
        if anchor is None:
            return
        self.estimated_percent = anchor
        self.last_estimate_time = ts
        # The estimate starts again from a measurement; the meter's next reading
        # becomes its new baseline, so nothing it counted before is added twice.
        self.meter_kwh = None
        self.meter_at = None
        self.meter_dip = None
        self.meter_dip_at = None

    def _anchor(self, percent: float, previous: float | None, at: datetime) -> float | None:
        """Where a reading of ``percent`` puts the estimate; ``None`` leaves it be.

        Outside a charge the reading is the estimate. During one, BMW's whole
        percent (rounded down: a 65 is 65.0-65.99) is a coarser view of what
        the estimate already counts:

        * The same value as the reading before it says nothing new. BMW sends
          one again with many batches, and it can be the value of an hour ago:
          taken each time, it set the estimate back again and again (the i5,
          10 Dec 2026).
        * A new value the estimate lies inside agrees with it, and is left be.
        * A new value it disagrees with wins, and the estimate lands
          :data:`ANCHOR_INSET` inside it, on the side it came from -- never past
          the charge target, which the car stops at.
        """

        if self.estimated_percent is None or not self._extrapolating():
            return percent
        if percent == previous:
            return None
        estimate = self.estimate(at)
        if estimate is None:
            return percent
        if percent <= estimate < percent + 1.0:
            return None
        if estimate < percent:
            anchor = percent + ANCHOR_INSET
        else:
            anchor = percent + 1.0 - ANCHOR_INSET
        target = self.target_soc_percent
        if target is not None and percent <= target < anchor:
            anchor = target
        return min(anchor, 100.0)

    def anchor_reading_km(self, km: float | None) -> None:
        """Note the odometer for the SoC reading taken since the last call.

        Called at the end of every batch; only a reading still waiting for its
        odometer takes it. Without an odometer the reading waits for the first
        one -- after a restart, that is the first the stream sends.
        """

        if self.reading_km_pending and km is not None:
            self.reading_km = km
            self.reading_km_pending = False

    def driven_since_reading(self, km: float | None) -> float | None:
        """How far the car has gone since its SoC was last read, or ``None``.

        ``None`` while either odometer is unknown: then nothing can be said,
        and the last reading stands as it always has.
        """

        if self.reading_km is None or km is None:
            return None
        return max(km - self.reading_km, 0.0)

    def adopt_estimate(
        self, percent: float, at: datetime, *, meter_kwh: float | None = None
    ) -> bool:
        """Take a restored estimate as the anchor, unless a reading is newer.

        ``meter_kwh`` is the wallbox reading that estimate accounted for, when
        the meter was driving it. Restoring it is what lets the first reading
        after a restart add exactly what the car took while Home Assistant was
        down, instead of guessing at it.
        """

        if self.last_update is not None and at <= self.last_update:
            return False
        self.estimated_percent = percent
        self.last_estimate_time = at
        self.restored_estimate_at = at
        if meter_kwh is not None:
            self.meter_kwh = meter_kwh
            self.meter_at = at
            self.meter_dip = None
            self.meter_dip_at = None
        return True

    def follow_meter(
        self, meter_kwh: float | None, model: MeterModel | None, now: datetime
    ) -> None:
        """Drive the estimate from the wallbox meter, or hand it back to the stream.

        ``model`` is what the ledger learned (``history.meter_rate``); the
        caller passes ``None`` for either argument whenever the meter may not
        be trusted for this car right now -- not charging, unplugged, away from
        home, another car charging, too few sessions learned, the meter
        unavailable. The meter then lets go, and the stream's power takes over
        *from now*: the time the meter drove is already in the estimate and
        must not be extrapolated a second time.

        While it drives, the estimate moves by what the meter counted, less the
        car's own overhead for the time it took. That covers what BMW's power
        stream misses -- hours of silence, a solar-following charge -- and,
        with ``meter_kwh`` restored, a restart.
        """

        if meter_kwh is None or model is None or self.estimated_percent is None:
            if self.meter_model is not None:
                self.last_estimate_time = now
            self.meter_model = None
            self.meter_kwh = None
            self.meter_at = None
            self.meter_dip = None
            self.meter_dip_at = None
            self._reset_meter_window(None)
            return
        if self.meter_model is None and self.meter_kwh is None:
            # Taking over from the stream: account for its stretch up to now.
            # Not after a restart that restored a meter reading -- the meter's
            # own advance covers that stretch, and both would count it twice.
            self.estimate(now)
        if self.meter_model is None:
            self._reset_meter_window(now)
        self.meter_model = model
        self.last_estimate_time = now
        if self.meter_kwh is None or self.meter_at is None:
            self.meter_kwh = meter_kwh
            self.meter_at = now
            return
        # A reading below the last one adds nothing until the next says whether
        # it was a glitch (go on from the last) or a reset (count from the dip).
        verdict = judge(self.meter_kwh, self.meter_dip, meter_kwh)
        if verdict == HOLD:
            if self.meter_dip != meter_kwh:
                self.meter_dip = meter_kwh
                self.meter_dip_at = now
            return
        if verdict == RESET and self.meter_dip is not None and self.meter_dip_at is not None:
            self.meter_kwh = self.meter_dip
            self.meter_at = self.meter_dip_at
            self._reset_meter_window(self.meter_dip_at)
        self.meter_dip = None
        self.meter_dip_at = None
        delta = meter_kwh - self.meter_kwh
        if delta != 0 and self.conditioning:
            # Counted, but not into the pack: the baseline moves on, the
            # estimate holds, and the rate starts again once it charges --
            # measured afresh, not the one from before the heating. The first
            # step after it spans the heating's last stretch: not pooled.
            self.meter_kwh = meter_kwh
            self.meter_at = now
            self._reset_meter_window(None)
            self.meter_window_skip = True
            return
        if delta != 0:
            hours = max((now - self.meter_at).total_seconds(), 0.0) / 3600.0
            if delta > METER_MAX_KW * hours + METER_SLACK_KWH:
                # A replaced meter, or a jump no wallbox can make: start counting
                # from here rather than add a figure that isn't this charge.
                self.meter_kwh = meter_kwh
                self.meter_at = now
                self._reset_meter_window(now)
                return
            previous = self.estimated_percent
            # ``hours`` runs from the last reading that *moved*, so a pause is
            # inside it; the model only charges overhead for time energy flowed.
            gained = model.points(delta, hours)
            estimate = previous + gained
            target = self.target_soc_percent
            if target is not None and previous <= target <= estimate:
                estimate = target
            self.estimated_percent = min(estimate, 100.0)
            self.meter_kwh = meter_kwh
            self.meter_at = now
            self._note_meter_rate(gained, hours)
        elif (now - self.meter_at).total_seconds() >= METER_IDLE_S:
            # Nothing has flowed for a while: a paused solar charge adds nothing.
            self.meter_rate_per_hour = 0.0
            self._reset_meter_window(now)

    def _reset_meter_window(self, now: datetime | None) -> None:
        self.meter_window_points = 0.0
        self.meter_window_hours = 0.0
        self.meter_window_quick = False
        self.meter_window_skip = False
        if now is None:
            self.meter_rate_per_hour = None

    def _note_meter_rate(self, gained: float, hours: float) -> None:
        """Publish the meter's charging rate once enough time is covered.

        Each step's points are set against the time since the *previous*
        change, so a wallbox that reports once an hour gives its hourly rate,
        not one step's worth packed into a few minutes. Steps are pooled until
        :data:`METER_RATE_WINDOW_S` is covered, so a wallbox reporting every few
        seconds does not make the rate jump on every tick; after a power step
        (``update_power``) :data:`METER_STEP_WINDOW_S` is enough.
        """

        if self.meter_window_skip:
            self.meter_window_skip = False
            return
        self.meter_window_points += gained
        self.meter_window_hours += hours
        needed = METER_STEP_WINDOW_S if self.meter_window_quick else METER_RATE_WINDOW_S
        if self.meter_window_hours * 3600.0 < needed:
            return
        self.meter_rate_per_hour = self.meter_window_points / self.meter_window_hours
        self.meter_window_points = 0.0
        self.meter_window_hours = 0.0
        self.meter_window_quick = False

    def _power_stepped(self, power_w: float) -> bool:
        """Whether ``power_w`` is a step from the last power, not a trim."""

        if power_w <= 0:
            return False
        previous = self.last_power_w
        if previous is None or previous <= 0:
            return True
        return abs(power_w - previous) > METER_STEP_SHARE * max(power_w, previous)

    def note_charge_filed(self, soc_end: float | None) -> None:
        """A charge was recorded up to ``soc_end``: the next one starts from there.

        A car that reads its SoC only while it charges left the level from
        before this charge as the reference, and the next run on the same cable
        was taken for one caught late (``sessions._is_late_start``, #574).
        """

        if soc_end is not None and soc_end > (self.soc_before_charge or 0.0):
            self.soc_before_charge = soc_end

    def update_power(self, power_w: float | None, timestamp: datetime | None) -> None:
        if power_w is None:
            return
        target_time = timestamp or datetime.now(UTC)
        # Advance the running estimate to the moment this power sample was taken
        # so the previous charging rate is accounted for before we swap in the
        # new value.
        self.estimate(target_time)
        if self.meter_model is not None and self._power_stepped(power_w):
            # What the pool holds is the old power's: start again at the new.
            self._reset_meter_window(target_time)
            self.meter_window_quick = True
            self.meter_window_skip = True
        self.last_power_w = power_w
        self.last_power_time = target_time
        self._recalculate_rate()

    def update_status(self, status: str | None) -> None:
        if status is None:
            return
        self.charging_active = is_charging_status(status)
        # The stream has spoken; the restored guess is no longer needed.
        self.restored_charging = False
        self.charging_since = None
        self._recalculate_rate()

    def restore_status(self, status: str | None, since: datetime | None) -> None:
        """Take a charging status restored across a restart.

        Only the estimate believes it (``restored_charging``); ``charging_active``
        is left off so the first live status is still a real transition. Pass
        ``since`` only when a restored charge agrees the car was charging --
        without one, the status alone is too stale to extrapolate on.
        """

        self.charging_active = False
        self.restored_charging = since is not None and is_charging_status(status)
        self.charging_since = since if self.restored_charging else None
        self._recalculate_rate()

    def update_target_soc(self, percent: float | None, timestamp: datetime | None = None) -> None:
        if percent is None:
            self.target_soc_percent = None
            return
        self.target_soc_percent = percent
        if (
            self.estimated_percent is not None
            and self.last_soc_percent is not None
            and self.last_soc_percent <= percent
            and self.estimated_percent > percent
        ):
            self.estimated_percent = percent
            self.last_estimate_time = timestamp or datetime.now(UTC)

    def estimate(self, now: datetime) -> float | None:
        """The estimated SoC at ``now``, extrapolated from the last anchor.

        Starts from the last real reading. While the meter drives the estimate, or
        the car only conditions itself, power is not extrapolated.
        """
        if self.estimated_percent is None:
            base = self.last_soc_percent
            if base is None:
                return None
            self.estimated_percent = base
            self.last_estimate_time = self.last_update or now
            return self.estimated_percent

        if self.last_estimate_time is None or self.meter_model is not None or self.conditioning:
            # While the meter drives, only ``follow_meter`` moves the estimate;
            # while the car conditions itself, its power isn't charging.
            self.last_estimate_time = now
            return self.estimated_percent

        start = self.last_estimate_time
        if self.charging_since is not None and start < self.charging_since:
            start = self.charging_since
        delta_seconds = (now - start).total_seconds()
        if delta_seconds <= 0:
            return self.estimated_percent

        rate = self.current_rate_per_hour()
        if rate in (None, 0):
            self.last_estimate_time = now
            return self.estimated_percent

        previous_estimate = self.estimated_percent
        increment = rate * (delta_seconds / 3600.0)
        self.estimated_percent = (self.estimated_percent or 0.0) + increment
        if (
            self.target_soc_percent is not None
            and rate > 0
            and previous_estimate is not None
            and previous_estimate <= self.target_soc_percent <= self.estimated_percent
        ):
            self.estimated_percent = self.target_soc_percent
        if self.estimated_percent > 100.0:
            self.estimated_percent = 100.0
        elif self.estimated_percent < 0.0:
            self.estimated_percent = 0.0
        self.last_estimate_time = now
        return self.estimated_percent

    def current_rate_per_hour(self) -> float | None:
        # While the car heats or cools itself the estimate holds, and how fast
        # the pack fills is unknown: the i5 on 11 Dec 2026 showed its rate and
        # a 97-minute time to target unchanged for twelve minutes of charging.
        if not self._extrapolating() or self.conditioning:
            return None
        if self.meter_model is not None and self.meter_rate_per_hour is not None:
            # The rate the estimate is actually climbing at, not BMW's power.
            return self.meter_rate_per_hour
        return self.rate_per_hour

    def minutes_to_target(self) -> float | None:
        """Minutes until the estimate reaches the charge target, or ``None``.

        Only while the wallbox meter drives the estimate, so only at home: the
        meter's rate is what the estimate actually climbs at, and on an AC
        charge it holds steady to the target. Backtested on the i5's 11 kW
        charge to 80 % at 1-3 min off, where BMW's own figure ran 7-26 min long.
        Away from home the only rate is BMW's power, and a DC charge tapers
        hard as the pack fills -- a straight line from the current rate would
        promise far too early -- so there BMW's own figure is the better one.
        A paused (solar) charge has no rate and so no answer either, nor does
        one the car is heating or cooling itself through.
        """

        if self.conditioning:
            return None
        rate = self.meter_rate_per_hour
        if self.meter_model is None or rate is None or rate <= 0:
            return None
        if self.estimated_percent is None or self.target_soc_percent is None:
            return None
        left = max(self.target_soc_percent - self.estimated_percent, 0.0)
        return left / rate * 60.0

    def _extrapolating(self) -> bool:
        return self.charging_active or self.restored_charging

    def _recalculate_rate(self) -> None:
        if not self._extrapolating():
            self.rate_per_hour = None
            return
        if self.last_power_w in (None, 0) or self.max_energy_kwh in (None, 0):
            return
        self.rate_per_hour = (self.last_power_w / 1000.0) / self.max_energy_kwh * 100.0
