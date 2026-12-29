"""Battery-health maths derived from recorded charging sessions.

Home Assistant-free (see ``models.py``) so the estimate can be unit-tested
without an HA install -- and battery health is precisely where a quietly-wrong
number does the most damage: EV owners watch state-of-health obsessively, and a
figure that jumps around erodes trust in the whole integration. Every path here
either returns a trustworthy number or admits it does not have one yet.

The estimate is deliberately simple and robust rather than clever. A charge that
adds energy ``E`` while raising the state of charge by ``ΔSoC`` implies a usable
capacity of ``E / (ΔSoC / 100)``. Two things keep that honest:

- The car's own draw while it charges (:data:`OVERHEAD_KW` for every hour power
  flows) is taken off ``E`` first. It never reaches the pack, and it is a fixed
  power, not a share of the charge: a slow solar charge carries far more of it
  per kWh than an 11 kW one. Left in, one i5 charge at 2.6 kW over 13 hours
  implied an 87.7 kWh pack where its 11 kW charges said 76-81.
- The capacity is every qualifying charge's energy over every one's SoC gain,
  pooled -- after dropping any charge whose own figure strays more than
  :data:`OUTLIER_BAND` from the median (a mid-charge unplug, a bad SoC reading).
  Pooling weights a wide charge above a narrow one, as its whole-number SoC
  deserves: one point either way is 4 % of a 25-point charge, 2 % of a 50.

On the i5's twelve charges (2026-11-21) this reads 76.3 kWh against BMW's own
``maxEnergy`` of 76; the old median of per-charge figures read 80.1.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from statistics import median
from typing import Any
from collections.abc import Iterable

from .models import ChargeRun, ChargingSession

# A charge has to span a wide SoC range before it says anything reliable about
# capacity: a 5%% top-up divides a small energy figure by a small SoC delta and
# amplifies every rounding error and every bit of measurement noise. Only
# whole-battery-ish charges are trusted as capacity samples.
#
# 40 %% was set before there was data to calibrate it against, and it turned out
# to be unreachable for anyone who tops up little and often rather than running
# the pack down -- one real car went 39 sessions without a single qualifying
# charge, leaving the sensor at "Learning (0/10)" permanently rather than
# slowly. Measured error against BMW's own ``maxEnergy`` on that car: a 21 %%
# charge implied 77 kWh against BMW's 78 (0.8 %% out), a 12 %% charge 82 kWh
# (5 %%), a 9 %% charge 123 kWh (58 %%). The error is small well below 40 %% and
# explodes below ~15 %%, so the gate sits between them.
MIN_SOC_DELTA = 25.0

# Below this many qualifying charges the sensor reads "Learning (n/10)" instead
# of a number, per the roadmap's rule 4 (never show a value we aren't sure of).
MIN_SAMPLES = 10

# How far our estimate may sit from BMW's own capacity figure before we distrust
# our own maths and fall back to "Learning". A wild divergence means an input is
# wrong (bad SoC scaling, a partial charge that slipped the ΔSoC filter), and a
# suspicious number is worse than an honest "not yet".
SANITY_TOLERANCE = 0.25

# The car's own draw while it charges, in kW: what the wallbox meter counts that
# never reaches the pack (the cooling, the electronics, the charger idling).
# Fitted on the i5's metered home charges by the SoC estimate's model
# (0.30-0.38 kW, 2026-10-10) and again by battery health's own charges
# (0.24 kW, 2026-11-21). An error of 0.1 kW moves an 11 kW charge's figure by
# under 1 %, a 2.6 kW one's by about 4 %.
OVERHEAD_KW = 0.3

# A charge whose own capacity figure strays further than this from the median
# is left out of the pooled estimate (and still drawn on the trend).
OUTLIER_BAND = 0.15

# What marks a sample as implausible against BMW's own ``maxEnergy`` (#585). A
# MINI Cooper SE works its power out from a stale phase count and the station's
# current limit: its charges came to 79-83 % of what their SoC rise proves, or,
# once the count jumped to three, the curve to 1.7-2.1 times the pack. Honest
# charges: at least 0.90 on the i5 (at any ``maxEnergy`` up to its as-new 81), 0.97
# on an X3 30e; a curve up to 1.23 on the i5 and 1.32 on an i3s, whose reported
# current runs above the wallbox's.
MIN_PROVEN_SHARE = 0.88
MAX_CURVE_SHARE = 1.5


@dataclass
class BatteryHealth:
    """A usable-capacity estimate together with the honesty metadata to show it.

    ``confident`` is the single gate the entity reads: only when it is true may a
    number be presented. ``usable_kwh`` is still populated while learning (so the
    card can show progress) but must not be surfaced as a settled figure until
    ``confident`` flips.
    """

    usable_kwh: float | None
    samples: int
    confident: bool
    nominal_kwh: float | None = None
    vs_new_percent: float | None = None
    suspicious: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "usable_kwh": self.usable_kwh,
            "samples": self.samples,
            "confident": self.confident,
            "nominal_kwh": self.nominal_kwh,
            "vs_new_percent": self.vs_new_percent,
            "suspicious": self.suspicious,
        }


def _held(session: ChargingSession, run: ChargeRun | None = None) -> list[tuple[float, float]]:
    """``(seconds, kW)`` for every curve point: how long each one's power held.

    A point holds until the next one, the last until the session ended, and only
    while a run was on: in ``run`` alone if given, else in any of a folded
    plug-in's runs. Records folded before 0.9.44 can lack the zero between two
    runs, and the first one's power then seemed to flow through the whole wait
    (#574).
    """

    curve = session.power_curve
    if not curve:
        return []
    runs = session.runs if run is None else [run]
    windows = [
        ((r.start - session.start).total_seconds(), (r.end - session.start).total_seconds())
        for r in runs
    ] or [(0.0, float("inf"))]
    last_at = curve[-1][0]
    if session.end is not None:
        last_at = max(last_at, (session.end - session.start).total_seconds())
    return [
        (sum(max(0.0, min(end, until) - max(start, since)) for since, until in windows), power)
        for (start, power), (end, _next) in pairwise([*curve, [last_at, 0.0]])
    ]


def charging_hours(session: ChargingSession, run: ChargeRun | None = None) -> float | None:
    """How long power flowed into the car, from its power curve; in ``run`` alone if given.

    Not the session's length: a car plugged in at six and charged from one sat
    idle for seven hours, drawing nothing through the wallbox. Never more than
    the session's length less its pauses either. Without a curve (an imported
    charge, an older record) ``None``: no overhead is taken off.
    """

    if not session.power_curve:
        return None
    seconds = sum(held for held, power in _held(session, run) if power > 0)
    if session.duration_s is not None:
        seconds = min(seconds, session.duration_s)
    return seconds / 3600


def _stored_kwh(session: ChargingSession) -> float | None:
    """The energy that went into the pack: the charge's, less the car's own draw."""

    energy = session.energy_kwh
    if energy is None or energy <= 0:
        return None
    hours = charging_hours(session) or 0.0
    # A plug-in folded from several runs (#369) may hold a warm-up before the
    # drive: power drawn to heat the car, with no SoC to show for it. Its
    # energy and time come off, or the pack reads that much larger.
    warm_ups = [run for run in session.runs if run.preconditioning_only]
    if any(run.energy_kwh is None for run in warm_ups):
        return None
    energy -= sum(run.energy_kwh or 0.0 for run in warm_ups)
    hours -= sum((run.end - run.start).total_seconds() for run in warm_ups) / 3600
    stored = energy - OVERHEAD_KW * max(0.0, hours)
    return stored if stored > 0 else None


def _measured_runs(session: ChargingSession) -> tuple[float, float] | None:
    """``(stored kWh, SoC gained)`` over the runs of a plug-in that were measured.

    One run raised to its SoC floor marks the whole folded record, and used to
    take the night's clean charge out of battery health with it: a sample that
    had counted while the cable was in vanished at the unplug (#574).
    """

    if session.energy_kwh is None:
        return None
    stored = gained = 0.0
    for run in session.runs:
        if not run.measured or run.preconditioning_only:
            continue
        if run.energy_kwh is None or run.soc_start is None or run.soc_end is None:
            continue
        stored += run.energy_kwh - OVERHEAD_KW * (charging_hours(session, run) or 0.0)
        gained += run.soc_end - run.soc_start
    return (stored, gained) if stored > 0 else None


def _sample_parts(session: ChargingSession) -> tuple[float, float] | None:
    """``(stored kWh, SoC gained)`` where a session can be a sample, else ``None``."""

    if not session.energy_measured:
        parts = _measured_runs(session)
    else:
        stored, delta = _stored_kwh(session), session.soc_delta
        parts = None if stored is None or delta is None else (stored, delta)
    if parts is None or parts[1] < MIN_SOC_DELTA:
        return None
    return parts


def _warm_up_kwh(session: ChargingSession) -> float:
    return sum(run.energy_kwh or 0.0 for run in session.runs if run.preconditioning_only)


def _sample_kwh(session: ChargingSession) -> float:
    """The energy behind a sample as it was filed, the car's own draw still in it."""

    if session.energy_measured:
        return (session.energy_kwh or 0.0) - _warm_up_kwh(session)
    return sum(
        run.energy_kwh or 0.0
        for run in session.runs
        if run.measured and not run.preconditioning_only
    )


def _curve_kwh(session: ChargingSession) -> float | None:
    """What the car's own power readings add up to, before the SoC ceiling cut it."""

    if not session.power_curve or session.end is None:
        return None
    return sum(power * held for held, power in _held(session)) / 3600


def _implausible(session: ChargingSession, gained: float, capacity_kwh: float | None) -> bool:
    """Whether a sample's energy can't be right for a pack of ``capacity_kwh``.

    Too little for the SoC it ``gained``, or, where no wallbox meter counted it,
    a power curve far above it. The second is filed at the SoC ceiling, which is
    worked out from BMW's capacity: divided by the rise it gives that figure
    back and looks like a perfect sample.
    """

    if not capacity_kwh or capacity_kwh <= 0:
        return False
    # One whole percent below the rise, as in ``sessions.proven_energy_kwh``.
    proven = (gained - 1.0) / 100.0 * capacity_kwh
    if _sample_kwh(session) < MIN_PROVEN_SHARE * proven:
        return True
    drawn, rise = _curve_kwh(session), session.soc_delta
    if session.grid_source == "meter" or drawn is None or rise is None:
        return False
    drawn -= _warm_up_kwh(session) + OVERHEAD_KW * (charging_hours(session) or 0.0)
    return drawn > MAX_CURVE_SHARE * rise / 100.0 * capacity_kwh


def _capacity_sample(session: ChargingSession) -> float | None:
    """The usable-capacity a single session implies, or ``None`` if it can't.

    Uses ``energy_kwh``, the integration's sum of the car's own streamed
    charging power, never ``grid_kwh``, so an imported session (BMW's grid
    figure only) can never be a capacity sample however wide its SoC span.
    BMW calls that power the battery's, but on the i5 it tracks the wallbox
    meter (56.98 vs 56.85 kWh over a clean 8 -> 80 % charge, 2026-10-18): it is
    measured at the plug, so the estimate carries the charger's losses and
    reads a few percent above the pack.

    A session that opened mid-charge is rejected outright: its energy and its
    SoC span both start late and by *different* amounts, so dividing one by the
    other is meaningless rather than merely noisy -- the case that prompted this
    implied a 123 kWh pack on a 78 kWh car.

    One that was *interrupted* -- a restart mid-charge -- is rejected for a
    sharper reason: its SoC span is complete while its energy has a hole in it,
    and the hole is filled from an estimate that already assumes a capacity
    (``coordinator._apply_gap_credit``). Dividing that by the SoC span would
    measure the assumption, not the pack. Unless it was seen to run on and its
    energy agrees with the wallbox meter, which counted through the hole
    (``ChargingSession.energy_measured``, #574). A session raised to its SoC floor
    (``energy_floored``, D#395) is left out for the same reason: its energy was
    worked out from the capacity.

    A plug-in folded from several runs is judged by its measured ones when one
    of them carries such a flag (:func:`_measured_runs`).
    """

    parts = _sample_parts(session)
    return None if parts is None else parts[0] / (parts[1] / 100.0)


def usable_capacity(
    sessions: Iterable[ChargingSession],
    *,
    nominal_kwh: float | None = None,
    sanity_kwh: float | None = None,
) -> BatteryHealth:
    """Estimate usable pack capacity from wide-SoC charges.

    ``nominal_kwh`` is the battery's as-new size (BMW's ``batterySizeMax``); it
    only sets the vs-new percentage and never gates the estimate. ``sanity_kwh``
    is BMW's own current capacity figure (``maxEnergy``) when available: if our
    estimate diverges from it by more than :data:`SANITY_TOLERANCE` we treat our
    own maths as suspect and stay in "Learning". So we do when most of the
    charges behind the estimate are implausible for that capacity
    (:func:`_implausible`, #585): they can agree with each other and still sit
    inside the tolerance. They stay counted; only the figure is withheld.
    """

    qualifying = [
        (parts, parts[0] / (parts[1] / 100.0), session)
        for session in sessions
        if (parts := _sample_parts(session)) is not None
    ]
    if not qualifying:
        return BatteryHealth(
            usable_kwh=None,
            samples=0,
            confident=False,
            nominal_kwh=nominal_kwh,
        )

    middle = median(value for _parts, value, _session in qualifying)
    near = [
        (parts, session)
        for parts, value, session in qualifying
        if abs(value - middle) <= OUTLIER_BAND * middle
    ]
    kept = [parts for parts, _session in near]
    count = len(kept)
    stored = sum(parts[0] for parts in kept)
    gained = sum(parts[1] for parts in kept)
    if not kept or gained <= 0:
        # Too few charges that disagree too much: with two, the median sits
        # between them and both can fall outside the band (D#388). Still
        # learning, with every qualifying charge counted towards it.
        return BatteryHealth(
            usable_kwh=None,
            samples=len(qualifying),
            confident=False,
            nominal_kwh=nominal_kwh,
        )
    estimate = round(stored / (gained / 100.0), 1)

    reference = sanity_kwh or nominal_kwh
    suspicious = (
        reference is not None
        and reference != 0
        and abs(estimate - reference) / reference > SANITY_TOLERANCE
    )
    doubted = sum(_implausible(session, parts[1], sanity_kwh) for parts, session in near)
    suspicious = suspicious or doubted * 2 > count
    confident = count >= MIN_SAMPLES and not suspicious

    vs_new = None
    if nominal_kwh:
        vs_new = round(estimate / nominal_kwh * 100, 1)

    return BatteryHealth(
        usable_kwh=estimate,
        samples=count,
        confident=confident,
        nominal_kwh=nominal_kwh,
        vs_new_percent=vs_new,
        suspicious=suspicious,
    )


def degradation_series(
    sessions: Iterable[ChargingSession], *, limit: int | None = None
) -> list[list[float]]:
    """``[odometer_km, usable_kwh]`` points for a capacity-vs-mileage trend.

    One point per qualifying charge that also carried an odometer reading,
    oldest mileage first. Each point is that charge's own noisy capacity sample,
    not the smoothed estimate -- the card draws the trend through the scatter.
    ``limit`` keeps the most recent points (by mileage) so the series can live in
    a sensor attribute without growing without bound.
    """

    points: list[list[float]] = []
    for session in sessions:
        sample = _capacity_sample(session)
        if sample is None or session.mileage_km is None:
            continue
        points.append([round(session.mileage_km, 1), round(sample, 1)])

    points.sort(key=lambda point: point[0])
    if limit is not None and len(points) > limit:
        points = points[-limit:]
    return points
