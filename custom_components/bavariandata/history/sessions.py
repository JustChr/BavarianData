"""Builds a charging session from live stream samples.

Home Assistant-free (see ``models.py``). The coordinator owns *when* a session
starts and stops -- it already detects that transition to fire the
``bavariandata_charging_*`` events -- and this module owns what the resulting
record looks like.

Energy is deliberately *not* re-integrated here: the coordinator already
integrates charging power into its own accumulator, and computing it twice from
the same samples would only create two numbers that can disagree. The builder
takes the final figure at close.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from collections.abc import Mapping

from .meter_reading import HOLD, RESET, judge
from ..readings import iso_utc, parse_time
from .models import ChargingSession
from .pricing import PARTIAL_TOLERANCE
from ..geo import distance_m
from .stations import AC_MAX_KW, KIND_DC, charge_kind

# A point per minute is plenty to draw a charging curve, and keeps a typical AC
# session well under a hundred points.
MIN_SAMPLE_INTERVAL_S = 60
# Hard bound on stored points. A very long session (or an unusually chatty
# stream) decimates instead of growing the store without limit; 480 points is
# eight hours at one per minute.
MAX_CURVE_POINTS = 480


# How far the SoC at session open may sit above the last reading taken before it
# before the charge is judged to have been running already. One percent is the
# resolution BMW streams SoC at and two is comfortably inside the jitter of two
# readings taken minutes apart; beyond that the pack genuinely gained charge we
# did not watch. Measured against real data: ordinary sessions sit at 0-1 points
# while a genuinely missed start showed 14.
LATE_START_SOC_MARGIN = 3.0


# Slack in the SoC-derived ceiling on session energy, in percentage points.
#
# BMW streams SoC as a whole percent, so a delta of *n* points really lies
# anywhere in [n-1, n+1] once both ends' rounding is allowed for -- and if the
# ends are truncated rather than rounded, up to n+2. Two points is therefore the
# smallest slack that cannot clip a genuine reading, which is the only thing
# that matters here: the ceiling exists to catch an integration that ran away by
# several kWh, not to shave the last hundred watt-hours off an honest one.
SOC_CEILING_MARGIN_PERCENT = 2.0


# How far before a session opened a state-of-charge reading may have been taken
# and still be treated as belonging to that session. BMW stamps its own
# timestamps on stream messages and they trail ours by seconds, so a reading
# that genuinely arrived at the plug-in can carry a timestamp fractionally
# before the moment the session opened. Two minutes absorbs that skew and
# nothing more: the readings this rejects are hours or days old.
SOC_SESSION_SKEW = timedelta(seconds=120)


# --- The bound wallbox meter ----------------------------------------------
# How far the meter's own delta may sit *below* the energy the pack absorbed
# before the reading is rejected. Below 1.0 by physics: the grid cannot deliver
# less than the battery took, so anything under the battery figure is either the
# wrong entity or a meter that was not counting this car. The 10 % allowance is
# for our own side of the comparison -- the battery figure is an integration of
# a bursty power stream bounded by a whole-percent SoC ceiling, not a
# measurement -- and not for real charging losses, which go the other way.
GRID_METER_MIN_RATIO = 0.9
# ...less an absolute allowance, because our side of the comparison is wrong by
# an amount that does not shrink with the charge. The battery figure is held to
# a SoC ceiling with two points of slack (``SOC_CEILING_MARGIN_PERCENT``), about
# 1.5 kWh on a typical pack, and a ratio alone cannot absorb that on a small
# session. Measured, not assumed: against a real wallbox over twelve sessions,
# the meter read a median 0.989 of our battery figure -- *below* it, which the
# grid cannot do, so it is our figure running high -- and three sessions sat
# between 0.925 and 0.939. A ratio-only floor was a few percent from refusing
# genuine measurements on exactly the charges where ours is weakest.
GRID_METER_ABS_SLACK_KWH = 1.5
# ...and how far above. AC charging losses run 5-15 %, more on a cold pack or a
# trickle charge; 80 % is not a loss, it is a different meter. This is the check
# that catches the commonest misconfiguration by far: binding the *house* import
# meter instead of the wallbox's, which would otherwise inflate every cost in
# the ledger by whatever else the house was doing.
GRID_METER_MAX_RATIO = 1.8
# Sessions this small are not worth cross-checking: on a 0.2 kWh top-up the
# ratio test is dominated by the meter's own resolution.
GRID_METER_MIN_KWH = 0.2


def measured_grid_kwh(
    meter_start: float | None,
    meter_end: float | None,
    *,
    battery_kwh: float | None = None,
    cross_check: bool = True,
) -> float | None:
    """What the bound wallbox meter says this charge drew, or ``None``.

    ``grid_kwh`` is the one field in a record that is *measured* rather than
    derived, and the whole ledger leans on that (cost, the efficiency layer's
    grid-side balance, the CSV export). So it is only ever filled in from a
    reading that survives every check available:

    - Both ends must be present and the meter must have gone **up**. A
      non-positive delta is a meter that reset, restarted at zero, or never
      counted this car -- never a charge that drew nothing, because a session
      only exists once charging was reported.
    - It must be *physically consistent* with the energy the pack absorbed.
      Delivering far less than the pack took means a meter that was counting
      something else -- the floor leaves room for our own figure running a
      little high, which it measurably does -- and delivering nearly twice is a
      different meter. See the constants.

    ``cross_check`` is turned off for a session whose own battery figure is
    known to be a floor (``late_start`` / ``interrupted``): comparing against a
    number that is admittedly short would reject exactly the measurements that
    are most valuable, since the meter is the only thing that saw the part we
    missed.
    """

    if meter_start is None or meter_end is None:
        return None
    delta = meter_end - meter_start
    if delta <= 0:
        return None
    if (
        cross_check
        and battery_kwh is not None
        and battery_kwh >= GRID_METER_MIN_KWH
        and not (
            battery_kwh * GRID_METER_MIN_RATIO - GRID_METER_ABS_SLACK_KWH
            <= delta
            <= battery_kwh * GRID_METER_MAX_RATIO
        )
    ):
        return None
    return round(delta, 3)


# How near Home's centre a point is the house itself, whatever Home's radius.
# A wallbox or a carport is; a radius widened for presence takes in the
# neighbourhood, and a public charger there is not the house (#97).
AT_HOUSE_M = 150.0


def at_the_house(latitude: float, longitude: float, home: Mapping[str, Any] | None) -> bool:
    """Whether a point is at the house: inside ``zone.home``, and near its centre.

    Home Assistant names the *smallest* zone a point lies in, so a zone drawn
    round the carport or the drive puts every charge at home in that zone
    instead -- a known elsewhere to :func:`meter_counts_this_session`, which
    then took the meter, the energy mix and the home tariff from it. ``home``
    is ``zone.home``'s attributes; without them, nothing is at the house.
    """

    if not isinstance(home, Mapping):
        return False
    try:
        centre = float(home["latitude"]), float(home["longitude"])
        radius = float(home["radius"])
    except KeyError, TypeError, ValueError:
        return False
    return distance_m(latitude, longitude, *centre) <= min(radius, AT_HOUSE_M)


def meter_counts_this_session(location: dict[str, Any] | None, home_zone: str | None) -> bool:
    """Whether the bound wallbox meter can be measuring this charge at all.

    The meter hangs on a wall at home, and nothing it reports says *which* car
    it charged. So a session the car itself places somewhere else -- work, a
    public charger -- must never read it: if another car is charging at home at
    the same moment, the meter's advance belongs to that car, and a charge of a
    similar size passes every plausibility check in :func:`measured_grid_kwh`.

    Only a *known* elsewhere vetoes. A session with no position at all (the car
    streams no GPS, or none had arrived) keeps the meter, still cross-checked:
    refusing it would switch the feature off for every car that doesn't report
    where it is, to guard against a case such a car can't tell apart anyway.
    ``{"zone": None}`` is not "no position" -- it is a known position inside no
    zone, which is what a public charger looks like.
    """

    if not isinstance(location, dict):
        return True
    zone = location.get("zone")
    if zone is None:
        return False
    return bool(zone == home_zone or zone == "zone.home")


def house_supplies_this_session(location: dict[str, Any] | None, home_zone: str | None) -> bool:
    """Whether the house's own sensors and tariff describe this charge.

    The energy mix samples the PV, house-battery and grid sensors at home, and
    the cost bills the home tariff. At a public charger neither says anything
    about what went into the car: a DC fast charge once came out as 8 kWh from
    the house battery (#97). The same rule as the meter, for the same reason --
    only a *known* elsewhere vetoes, so a car that streams no position keeps
    both, as it always has.
    """

    return meter_counts_this_session(location, home_zone)


def drop_house_figures_elsewhere(session: ChargingSession) -> bool:
    """Strip the mix and tariff cost a stored charge got away from home.

    The repair for records written before :func:`house_supplies_this_session`
    gated them. Only ``{"zone": None}`` (with or without BMW's address) is
    judged: a named zone could be Home before a rename, and a legacy import
    still holding coordinates may resolve to Home once zones load (see
    ``HistoryStore.reresolve_zones``). BMW's own billed cost is kept.
    Returns whether anything changed; idempotent.
    """

    location = session.location
    if not isinstance(location, dict) or location.get("zone") is not None:
        return False
    if location.get("lat") is not None or location.get("lon") is not None:
        return False
    changed = False
    if session.energy_mix is not None:
        session.energy_mix = None
        changed = True
    if session.cost and session.cost.get("source") == "tariff":
        session.cost = None
        changed = True
    return changed


# Where a DC charge with no position is filed: not Home (a fast charger is
# almost never at the house), and no known elsewhere either. A position in no
# zone looks like ``{"zone": None}``; this says nobody knows (D#180, 2026-12-02).
LOCATION_UNKNOWN: dict[str, Any] = {"zone": None, "unknown": True}
# The average rate decides only for a charge long and large enough for it to
# mean something. SoC comes in whole percent: one tick in a 2.5-minute run of a
# 105 kWh pack reads as 25 kW, an AC charge at home taken for DC.
DC_RATE_MIN_S = 600.0
DC_RATE_MIN_SOC = 5.0


def charged_like_dc(session: ChargingSession, capacity_kwh: float | None = None) -> bool:
    """Whether a charge was DC: the car's word, its peak, or how fast it went.

    The average rate is the last resort for a car that streams neither its
    method nor its power: more energy per hour than any BMW takes on AC, over
    at least :data:`DC_RATE_MIN_S` and :data:`DC_RATE_MIN_SOC` points of SoC.
    """

    if charge_kind(session) == KIND_DC:
        return True
    if not capacity_kwh or session.end is None:
        return False
    if session.soc_start is None or session.soc_end is None:
        return False
    seconds = (session.end - session.start).total_seconds()
    if seconds < DC_RATE_MIN_S or session.soc_end - session.soc_start < DC_RATE_MIN_SOC:
        return False
    hours = seconds / 3600.0
    gained_kwh = (session.soc_end - session.soc_start) / 100.0 * capacity_kwh
    return gained_kwh / hours > AC_MAX_KW


def file_dc_without_position(session: ChargingSession, capacity_kwh: float | None = None) -> bool:
    """File a DC charge the car placed nowhere as *location unknown*.

    Without a position a charge is taken to be at home, which keeps the meter
    and tariff working for cars without GPS (#97). For a DC charge that guess
    is almost always wrong: it gets no home figures -- no meter, no house mix,
    no home tariff -- and its cost is the user's to enter. A record the charge
    already marked so (the car said DC while it charged) is stripped of what it
    booked before. Returns whether it is filed so.
    """

    marked = session.location == LOCATION_UNKNOWN  # the car said DC while it charged
    if not marked and (session.location is not None and not session.location_assumed):
        return False
    if not marked and not charged_like_dc(session, capacity_kwh):
        return False
    session.location = dict(LOCATION_UNKNOWN)
    session.location_assumed = False
    if session.grid_source == "meter":
        session.grid_kwh = None
        session.grid_source = None
    drop_house_figures_elsewhere(session)
    return True


def flag_unbilled_meter_energy(session: ChargingSession) -> bool:
    """Mark a stored metered charge's cost partial where its mix fell short.

    The repair for records written before v0.9.22-beta.4 (#197): a car whose
    power reading ran above its SoC ceiling had most of its steps billed as
    nothing, so the mix and cost covered a fraction of the meter's count (39 %
    of 43 kWh on one i4 charge) while the cost looked complete. The prices of
    the missing steps were never recorded, so they are not invented now: the
    shortfall becomes ``unpriced_kwh``, which the card and the month's total
    already report as partial. Within :data:`PARTIAL_TOLERANCE` nothing
    changes. Returns whether anything changed; idempotent.
    """

    cost = session.cost
    if session.grid_source != "meter" or not session.grid_kwh or not session.energy_mix:
        return False
    if not cost or cost.get("source") != "tariff":
        return False
    billed = sum(v for k, v in session.energy_mix.items() if k != "solar_percent")
    shortfall = round(session.grid_kwh - billed, 3)
    if shortfall / session.grid_kwh <= PARTIAL_TOLERANCE:
        return False
    # ``max``, not a sum: energy already unpriced is part of the billed mix, and
    # a second run must find nothing left to add.
    unpriced = max(float(cost.get("unpriced_kwh") or 0.0), shortfall)
    if cost.get("partial") and cost.get("unpriced_kwh") == unpriced:
        return False
    session.cost = {**cost, "partial": True, "unpriced_kwh": unpriced}
    return True


# How stale a snapshotted in-progress session may be and still be picked up as
# the *same* charge when Home Assistant comes back. A restart takes seconds and
# an update a few minutes; beyond this the car has very likely been unplugged
# and driven, so resuming would staple two unrelated charges together. The
# snapshot is still used -- it is closed as the record it already is, ending at
# its last sample -- just never continued.
OPEN_SESSION_MAX_AGE_S = 3600.0


def open_session_is_resumable(
    saved_at: datetime | None,
    now: datetime,
    *,
    max_age_s: float = OPEN_SESSION_MAX_AGE_S,
) -> bool:
    """Whether a snapshotted session may continue as the same charge.

    A snapshot with no timestamp, or one from the future (a clock change), is
    not resumable: without a trustworthy age there is no way to tell a
    thirty-second restart from a three-day outage, and the safe answer is to
    close the record we already have rather than to keep accruing into it.
    """

    if saved_at is None:
        return False
    age = (now - saved_at).total_seconds()
    if age < 0:
        return False
    return age <= max_age_s


def soc_is_from_session(
    reading_at: datetime | None,
    session_start: datetime | None,
    *,
    skew: timedelta = SOC_SESSION_SKEW,
) -> bool:
    """Whether a SoC reading was taken during the session it would describe.

    Not every car streams ``batteryManagement.header``. On one that doesn't, the
    only SoC ever held is whatever the REST bootstrap left there, and it never
    moves again -- so a session's opening and closing readings are the same stale
    number and the delta between them is a flat zero that says nothing about the
    charge.

    Reported as an arc that zero is merely wrong ("38 -> 38%"). Fed to
    :func:`energy_ceiling_kwh` it is destructive: a rise of zero pins every
    session to the margin alone, 1.4 kWh on a 71 kWh pack however much the car
    actually took. A real iX recorded four DC charges that way, each peaking
    above 100 kW and each filed as 1.4 kWh.

    So the reading has to postdate the session's own start. That is exactly the
    condition under which a delta against ``soc_start`` means anything, and it
    fails closed: without a live SoC there is no arc and no ceiling, and the
    energy figure stands on the power integration alone.
    """

    if reading_at is None or session_start is None:
        return False
    return reading_at >= session_start - skew


def energy_ceiling_kwh(
    soc_start: float | None,
    soc_now: float | None,
    capacity_kwh: float | None,
    *,
    margin_percent: float = SOC_CEILING_MARGIN_PERCENT,
) -> float | None:
    """Most energy a session can plausibly have put into the pack, in kWh.

    Battery-side energy and state of charge measure the same thing, so the pack
    cannot have absorbed materially more than its SoC rose: ``ΔSoC × capacity``.
    That makes SoC a *physical bound* on the integrated power figure even though
    it is far too coarse to be the figure itself -- one percent is ~0.8 kWh on a
    78 kWh pack.

    The bound exists because BMW does not sample charging power evenly: it
    arrives in bursts with hour-long gaps, and a left Riemann sum holding one
    unrepresentative sample across such a gap runs away. A real session
    integrated a 3.54 kW reading for 162 minutes and claimed 11.10 kWh where the
    battery had taken 5.46.

    ``None`` when SoC or capacity is unknown -- an unbounded total is better than
    an invented limit. Never a *correction*: a session whose integration
    under-read is left alone, because nothing here can tell that it did.
    """

    if soc_start is None or soc_now is None or not capacity_kwh or capacity_kwh <= 0:
        return None
    gained = max(0.0, soc_now - soc_start)
    return (gained + margin_percent) / 100.0 * capacity_kwh


# How long before a charge began its starting SoC may have been read and still
# prove a floor under the session: one from hours before may predate a charge
# nobody saw, and would credit this session with it.
SOC_START_FRESH = timedelta(hours=1)


def proven_energy_kwh(
    soc_start: float | None, soc_now: float | None, capacity_kwh: float | None
) -> float | None:
    """The least energy a SoC rise proves the pack took, in kWh, or ``None``.

    One whole percent below the rise, since SoC arrives in whole percents.
    The other side of :func:`energy_ceiling_kwh`: battery-side energy cannot
    be materially *less* than the SoC rose either. A car that sleeps through
    its charge sends one power reading, and with a stale phase count that
    reading was a third of the real one: a MINI's 28 -> 100 % was filed at
    9.5 kWh where the pack took about 20 (D#395).
    """

    if soc_start is None or soc_now is None or not capacity_kwh or capacity_kwh <= 0:
        return None
    return max(0.0, soc_now - soc_start - 1.0) / 100.0 * capacity_kwh


def meter_energy_bound_kwh(
    metered_kwh: float | None,
    soc_start: float | None,
    soc_now: float | None,
    capacity_kwh: float | None,
) -> float | None:
    """The wallbox meter's count so far as a session's bound, or ``None``.

    At home with a meter bound, the meter is the better bound than SoC: it
    measures the charge instead of inferring it. A car that reports no SoC
    while it charges held its session to the SoC ceiling's bare margin until
    the end, and twelve of the maintainer's 42 metered charges were filed
    short that way (1.54 kWh for a charge the meter counted 3.82); the other
    way round, power held across an outage that cut the wallbox claimed what
    the meter never delivered (3.85 kWh for 3.44).

    ``None`` -- leaving the SoC ceiling in charge -- while the meter has
    counted nothing, and when it counted less than the SoC rise proves: one
    whole percent below the rise, since SoC arrives in whole percents. That
    is a meter that is stuck or measures something else, and it must not
    shrink the charge to its own figure.
    """

    if metered_kwh is None or metered_kwh <= 0:
        return None
    proven_kwh = proven_energy_kwh(soc_start, soc_now, capacity_kwh)
    if proven_kwh is not None and metered_kwh < proven_kwh:
        return None
    return metered_kwh


def _is_late_start(soc_before: float | None, soc_start: float | None) -> bool:
    """True when the pack was already fuller at open than we last saw it.

    Charging only raises SoC, so a session opening meaningfully above the last
    pre-charge reading means it had been running before we noticed -- a restart
    mid-charge, or a status transition the stream never sent.
    """

    if soc_before is None or soc_start is None:
        return False
    return soc_start - soc_before > LATE_START_SOC_MARGIN


class SessionBuilder:
    """Accumulates one in-progress charging session."""

    def __init__(
        self,
        vin: str,
        start: datetime,
        *,
        soc_start: float | None = None,
        target_soc: float | None = None,
        location: dict[str, Any] | None = None,
        location_assumed: bool = False,
        soc_before: float | None = None,
    ) -> None:
        self.vin = vin
        self.start = start
        self.soc_start = soc_start
        # Left unknown until a reading actually arrives during the session.
        # Seeding it from ``soc_start`` would turn "we never saw the end" into a
        # confident claim that the charge moved the pack not at all -- which on a
        # car that doesn't stream SoC is every session it ever records.
        self.soc_end: float | None = None
        self.target_soc = target_soc
        self.location = location
        self.location_assumed = location_assumed
        # The last SoC seen while the car was *not* charging. Only used to judge
        # whether this session caught the whole charge -- never to replace
        # ``soc_start``, because the energy integration starts when we notice the
        # charge too, and moving one end without the other would make the record
        # internally inconsistent rather than more accurate.
        self.late_start = _is_late_start(soc_before, soc_start)
        self.peak_power_kw: float | None = None
        # "ac"/"dc" once the car has said which (see ``ChargingSession.charge_method``).
        self.charge_method: str | None = None
        # True once this session has survived a restart (see
        # ``ChargingSession.interrupted``): set by :meth:`from_dict`, never here.
        self.interrupted = False
        # True once the charge was seen to run on after that restart (see
        # ``ChargingSession.resumed``). Not in the snapshot: another restart has
        # to be outlived again.
        self.resumed = False
        # Set at the close when the energy was raised to the SoC floor (D#395).
        self.energy_floored = False
        self._curve: list[list[float]] = []
        self._interval = MIN_SAMPLE_INTERVAL_S
        self._last_offset: int | None = None
        self._last_power: float | None = None
        # Wall-clock time of the most recent sample. The curve stores offsets,
        # which are useless for deciding *when* a session that was interrupted
        # should be recorded as having ended -- that has to be the last moment we
        # actually watched it charge, not whenever we noticed it had stopped.
        self.last_sample_at: datetime | None = None
        # The bound wallbox meter's own cumulative total, first and latest.
        # Sampled rather than read once at each end so the figure survives a
        # restart and so a charge that ends while the meter is briefly
        # unavailable still has a usable last reading.
        self.grid_meter_start: float | None = None
        self.grid_meter_last: float | None = None
        # A reading below ``grid_meter_last`` that is not yet known to be a glitch
        # or a reset (``meter_reading``). Not snapshotted: after a restart the
        # next reading decides afresh.
        self.grid_meter_dip: float | None = None
        # Another car charged on the same meter during this session, so its
        # advance is both cars' and this session has no measured figure.
        self.meter_shared = False
        # Seconds the car waited, paused with the cable in, before carrying on
        # (see ``ChargingSession.paused_s``).
        self.paused_s = 0
        # Preconditioning was reported active while this session was open (see
        # ``ChargingSession.preconditioning_only``).
        self.preconditioning_seen = False

    def note_pause(self, seconds: float) -> None:
        """Count a pause the charge came back from as waiting, not charging."""

        self.paused_s += max(0, int(seconds))

    def _offset(self, at: datetime) -> int:
        # Clock skew between BMW's timestamps and ours could put a sample before
        # the start; clamp rather than emitting a negative x value.
        return max(0, int((at - self.start).total_seconds()))

    def sample(self, at: datetime, power_kw: float | None) -> None:
        """Record a power reading.

        The peak comes from *every* reading, not only the stored ones -- a
        downsampled curve would otherwise miss a short spike between points.
        """

        if power_kw is None:
            return
        if self.peak_power_kw is None or power_kw > self.peak_power_kw:
            self.peak_power_kw = round(power_kw, 3)

        offset = self._offset(at)
        self._last_offset = offset
        self.last_sample_at = at
        self._last_power = round(power_kw, 3)
        if self._curve and offset - self._curve[-1][0] < self._interval:
            return
        self._curve.append([offset, self._last_power])
        if len(self._curve) > MAX_CURVE_POINTS:
            self._decimate()

    def note_running(self, at: datetime) -> None:
        """Seen charging at ``at`` without a power reading (the wallbox meter counting).

        Moves only the last time the run was seen; the curve and the peak stay
        the car's own readings.
        """

        if self.last_sample_at is None or at > self.last_sample_at:
            self.last_sample_at = at

    def _decimate(self) -> None:
        """Halve the resolution in place once the point budget is exceeded."""

        self._curve = self._curve[::2]
        self._interval *= 2

    def note_soc(self, soc: float | None) -> None:
        if soc is not None:
            self.soc_end = soc

    def note_grid_meter(self, reading: float | None) -> None:
        """Record where the bound wallbox meter stands.

        The *first* reading becomes the baseline and is never revised: a later
        one would silently shorten the window the delta covers. A reading that
        has gone backwards is held until the next one says what it was
        (``meter_reading``): a glitch leaves the measurement as it was (#197),
        while a reset means the session cannot be measured across it -- so the
        baseline starts again from the reset rather than producing a delta that
        spans a discontinuity.
        """

        if reading is None or self.meter_shared:
            return
        if self.grid_meter_start is None:
            self.grid_meter_start = reading
        elif self.grid_meter_last is not None:
            verdict = judge(self.grid_meter_last, self.grid_meter_dip, reading)
            if verdict == HOLD:
                self.grid_meter_dip = reading
                return
            if verdict == RESET:
                self.grid_meter_start = reading
        self.grid_meter_dip = None
        self.grid_meter_last = reading

    def note_meter_shared(self) -> None:
        """Another car is charging on this meter: drop the measurement for good.

        Not paused and resumed: a baseline taken once the other car stops would
        silently shorten the window the delta covers (see
        :meth:`note_grid_meter`), so the session falls back to its battery-side
        figure, as it would without a meter.
        """

        self.meter_shared = True
        self.grid_meter_start = None
        self.grid_meter_last = None
        self.grid_meter_dip = None

    def metered_so_far_kwh(self) -> float | None:
        """What the meter has counted since the session opened, unchecked."""

        if self.grid_meter_start is None or self.grid_meter_last is None:
            return None
        return self.grid_meter_last - self.grid_meter_start

    def measured_grid_kwh(self, *, battery_kwh: float | None = None) -> float | None:
        """The meter's verdict on this session, or ``None`` if unusable.

        The cross-check is skipped for a session whose battery-side energy is
        itself admittedly a floor -- see :func:`measured_grid_kwh`.
        """

        return measured_grid_kwh(
            self.grid_meter_start,
            self.grid_meter_last,
            battery_kwh=battery_kwh,
            cross_check=not (self.late_start or self.interrupted),
        )

    def to_dict(self) -> dict[str, Any]:
        """Snapshot the in-progress session so a restart cannot lose it.

        Everything the builder needs to carry on accumulating, including the
        downsampling state -- restoring a curve without its interval would make
        the resumed half of a long session denser than the first half.
        """

        snapshot = self._snapshot()
        if self.paused_s:
            snapshot["paused_s"] = self.paused_s
        if self.preconditioning_seen:
            snapshot["preconditioning_seen"] = True
        return snapshot

    def _snapshot(self) -> dict[str, Any]:
        return {
            "vin": self.vin,
            "start": iso_utc(self.start),
            "soc_start": self.soc_start,
            "soc_end": self.soc_end,
            "target_soc": self.target_soc,
            "location": self.location,
            "location_assumed": self.location_assumed,
            "late_start": self.late_start,
            "interrupted": self.interrupted,
            "peak_power_kw": self.peak_power_kw,
            "charge_method": self.charge_method,
            "curve": [list(point) for point in self._curve],
            "interval": self._interval,
            "last_offset": self._last_offset,
            "last_power": self._last_power,
            "last_sample_at": iso_utc(self.last_sample_at),
            "grid_meter_start": self.grid_meter_start,
            "grid_meter_last": self.grid_meter_last,
            "meter_shared": self.meter_shared,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionBuilder | None:
        """Rebuild a snapshotted session, or ``None`` if it is unusable.

        Always comes back with ``interrupted`` set: by definition the only way
        to be restored is to have survived something that stopped us watching.
        ``late_start`` is taken from the snapshot rather than recomputed --
        whether the charge had been running before we noticed was decided when
        the session opened, and the pre-charge reading behind that judgement is
        long gone.
        """

        if not isinstance(data, dict):
            return None
        vin = data.get("vin")
        start = parse_time(data.get("start"))
        if not vin or start is None:
            return None
        builder = cls(
            vin,
            start,
            soc_start=data.get("soc_start"),
            target_soc=data.get("target_soc"),
            location=data.get("location"),
            location_assumed=bool(data.get("location_assumed")),
        )
        builder.late_start = bool(data.get("late_start"))
        builder.interrupted = True
        builder.soc_end = data.get("soc_end")
        builder.peak_power_kw = data.get("peak_power_kw")
        if data.get("charge_method") in ("ac", "dc"):
            builder.charge_method = data["charge_method"]
        builder._curve = [list(point) for point in data.get("curve") or [] if len(point) >= 2]
        try:
            builder._interval = int(data.get("interval") or MIN_SAMPLE_INTERVAL_S)
        except TypeError, ValueError:
            builder._interval = MIN_SAMPLE_INTERVAL_S
        last_offset = data.get("last_offset")
        builder._last_offset = None if last_offset is None else int(last_offset)
        builder._last_power = data.get("last_power")
        builder.last_sample_at = parse_time(data.get("last_sample_at"))
        # Absent from snapshots written before the wallbox meter was wired up;
        # such a session simply gets no measured grid figure, which is the
        # behaviour it already had.
        builder.grid_meter_start = data.get("grid_meter_start")
        builder.grid_meter_last = data.get("grid_meter_last")
        builder.meter_shared = bool(data.get("meter_shared"))
        paused = data.get("paused_s")
        if isinstance(paused, int | float) and not isinstance(paused, bool):
            builder.note_pause(paused)
        builder.preconditioning_seen = data.get("preconditioning_seen") is True
        return builder

    def close(
        self,
        at: datetime,
        *,
        soc_end: float | None = None,
        energy_kwh: float | None = None,
        cost: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> ChargingSession:
        """Finish the session and return the record to persist."""

        self.note_soc(soc_end)
        end_offset = self._offset(at)
        # Not one SoC reading landed while this charge ran, so nothing here
        # describes what it did to the pack -- ``soc_start`` is only the last
        # value we happened to be holding, which on a car that doesn't stream
        # SoC can be days old and belong to a different charge entirely. Drop
        # the arc rather than half-assert it, which also leaves the fields open
        # for BMW's own charging history to fill in on the next import (see
        # ``cardata_history._enrich_in_place``).
        soc_start = self.soc_start if self.soc_end is not None else None
        # Carry the last reading out to the end so the curve doesn't appear to
        # stop early when the final samples fell inside the downsample window.
        if self._last_power is not None and (not self._curve or self._curve[-1][0] < end_offset):
            self._curve.append([end_offset, self._last_power])
        grid_kwh = self.measured_grid_kwh(battery_kwh=energy_kwh)

        return ChargingSession(
            vin=self.vin,
            start=self.start,
            end=at,
            soc_start=soc_start,
            soc_end=self.soc_end,
            target_soc=self.target_soc,
            energy_kwh=None if energy_kwh is None else round(energy_kwh, 3),
            peak_power_kw=self.peak_power_kw,
            power_curve=self._curve,
            charge_method=self.charge_method,
            location=self.location,
            location_assumed=self.location_assumed,
            cost=cost,
            end_reason=reason,
            late_start=self.late_start,
            interrupted=self.interrupted,
            resumed=self.resumed,
            # Measured, not derived: only ever set from the bound wallbox meter
            # (or later, from BMW's own charging history during enrichment).
            grid_kwh=grid_kwh,
            grid_source=None if grid_kwh is None else "meter",
            paused_s=self.paused_s,
            preconditioning_only=self.preconditioning_seen and not _gained(soc_start, self.soc_end),
            energy_floored=self.energy_floored,
        )


def _gained(soc_start: float | None, soc_end: float | None) -> bool:
    """Whether the battery rose over a session. Unknown counts as a charge."""

    if soc_start is None or soc_end is None:
        return True
    return soc_end > soc_start
