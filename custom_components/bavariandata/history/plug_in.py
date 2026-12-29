"""The runs of one plug-in, folded into one charging record (#369).

Live, a charge is recorded per *run*: the car says it charges, then it stops.
A car on a schedule makes several runs on one plug-in -- a short charge at
plug-in, a wait for its start time, the night's charge, preconditioning before
it leaves -- and BMW's charging history keeps them as one record, from plug-in
to unplug. So once the cable is out (or BMW's history comes in) the runs become
one session: the meter's kWh, the energy, the tariff cost and the mix summed,
one curve with zero across the gaps, the gaps counted as paused time, and each
run kept on the record (``ChargingSession.runs``) for what has to tell them
apart.

Home Assistant-free (see ``models.py``): the charging engine decides *when*
a plug-in ended, this decides what becomes of its records.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any

from .energy_mix import SOURCE_UNKNOWN, MixAccumulator
from .models import ChargeRun, ChargingSession
from .pricing import is_entered

# Keep the stored curve small: BMW returns one block per power change (hundreds
# for a long AC charge), but the card only sketches a shape, and the record has
# to survive in a JSON store kept for years.
MAX_CURVE_POINTS = 120
# How long before the plug first read connected a run may start and still be
# this plug-in's: the batch saying "charging" can come before the one that
# says the cable is in.
PLUG_IN_PAD = timedelta(minutes=15)


def thinned(curve: list[list[float]], limit: int) -> list[list[float]]:
    """``curve`` at about ``limit`` points, every wait still in it.

    A point holds until the next one, so the zero a wait starts with and the
    point that ends it always stay: with the zero gone, the power before the
    wait seemed to flow all through it (#574).
    """

    stride = max(1, -(-len(curve) // limit))
    return [
        point
        for index, point in enumerate(curve)
        if index % stride == 0 or point[1] == 0 or curve[index - 1][1] == 0
    ]


def metered(session: ChargingSession) -> bool:
    return session.grid_source == "meter" and session.grid_kwh is not None


def runs_of(session: ChargingSession) -> list[ChargeRun]:
    """A record's runs: the ones folded into it, or itself as the one run."""

    if session.runs:
        return list(session.runs)
    end = session.end or session.start
    amount = (session.cost or {}).get("amount") if _tariff(session.cost) else None
    return [
        ChargeRun(
            start=session.start,
            end=end,
            energy_kwh=session.energy_kwh,
            grid_kwh=session.grid_kwh,
            cost=float(amount) if isinstance(amount, int | float) else None,
            preconditioning_only=session.preconditioning_only,
            soc_start=session.soc_start,
            soc_end=session.soc_end,
            measured=session.energy_measured,
        )
    ]


def plug_in_runs(
    sessions: list[ChargingSession],
    *,
    plugged_at: datetime,
    unplugged_at: datetime,
    driven_at: datetime | None = None,
) -> list[ChargingSession]:
    """The stored records of one plug-in that can be folded, oldest first.

    Every record that started after the cable went in (``PLUG_IN_PAD`` early
    at most) and after the last drive (``driven_at``: a drive means the cable
    came out, whether or not the stream said so), and ended by the unplug.
    Nothing comes back unless there are two or more, and nothing if any of
    them can't be summed: one BMW has already filled in, one with an amount the
    user entered, or a mix of metered and unmetered runs (the meter's exact
    figure can't be added to an estimate; BMW's history settles those).
    """

    since = plugged_at - PLUG_IN_PAD
    if driven_at is not None:
        since = max(since, driven_at)
    runs = sorted(
        (
            session
            for session in sessions
            if session.start >= since and session.end is not None and session.end <= unplugged_at
        ),
        key=lambda session: session.start,
    )
    if len(runs) < 2:
        return []
    if any(run.enriched or is_entered(run.cost) for run in runs):
        return []
    if len({metered(run) for run in runs}) > 1:
        return []
    if len({place for place in map(_place, runs) if place is not None}) > 1:
        return []
    return runs


def fold_runs(
    keep: ChargingSession,
    victims: list[ChargingSession],
    inc: ChargingSession | None = None,
) -> None:
    """Make ``keep`` the whole plug-in: every run's figures, summed.

    ``inc`` is BMW's record of the plug-in, when it is BMW's history that
    brought the runs together: its window, SoC and grid figure then fill what
    the runs lack. Without it (the cable came out) the record ends where the
    last run did. The meter measured each run exactly, so the sum is the
    plug-in's grid energy. The gaps between runs are time paused with the
    cable in, and the curve drops to zero across them.
    """

    records = sorted([keep, *victims], key=lambda session: session.start)
    # Before ``keep`` takes the sums: its own run is its figures now.
    runs = [run for record in records for run in runs_of(record)]
    start = records[0].start
    others = [] if inc is None else [inc]
    ends = [end for end in (*(o.end for o in others), *(r.end for r in records)) if end is not None]
    end = max(ends) if ends else keep.end

    energies = [record.energy_kwh for record in records]
    if all(value is not None for value in energies):
        keep.energy_kwh = round(sum(value for value in energies if value is not None), 3)
    if all(metered(record) for record in records):
        keep.grid_kwh = round(sum(record.grid_kwh or 0.0 for record in records), 3)
        keep.grid_source = "meter"
    elif inc is not None and inc.grid_kwh is not None:
        keep.grid_kwh = inc.grid_kwh
        keep.grid_source = inc.grid_source or "bmw"

    keep.cost = _summed_cost(keep.cost, records)
    keep.energy_mix = _summed_mix(records)
    keep.power_curve = _joined_curve(records, start)
    keep.runs = runs

    soc_starts = [
        s
        for s in (*(o.soc_start for o in others), *(r.soc_start for r in records))
        if s is not None
    ]
    soc_ends = [
        s for s in (*(o.soc_end for o in others), *(r.soc_end for r in records)) if s is not None
    ]
    if soc_starts:
        keep.soc_start = min(soc_starts)
    if soc_ends:
        keep.soc_end = max(soc_ends)
    peaks = [
        p
        for p in (*(o.peak_power_kw for o in others), *(r.peak_power_kw for r in records))
        if p is not None
    ]
    if peaks:
        keep.peak_power_kw = max(peaks)

    paused = sum(record.paused_s for record in records)
    for before, after in pairwise(records):
        if before.end is not None:
            paused += max(0, int((after.start - before.end).total_seconds()))
    if records[-1].end is not None and end is not None:
        paused += max(0, int((end - records[-1].end).total_seconds()))
    keep.paused_s = paused
    keep.start, keep.end = start, end
    keep.late_start = records[0].late_start
    keep.interrupted = any(record.interrupted for record in records)
    # Each run says for itself whether it was measured (``ChargeRun.measured``).
    keep.resumed = False
    keep.energy_floored = any(record.energy_floored for record in records)
    keep.preconditioning_only = all(record.preconditioning_only for record in records)
    keep.end_reason = records[-1].end_reason or keep.end_reason
    # The plug-in ended at its last run's target: one lowered between runs is
    # the one it stopped at.
    targets = [record.target_soc for record in records if record.target_soc is not None]
    if targets:
        keep.target_soc = targets[-1]


def fold_plug_in(
    sessions: list[ChargingSession],
    *,
    plugged_at: datetime,
    unplugged_at: datetime,
    driven_at: datetime | None = None,
) -> tuple[ChargingSession, list[ChargingSession]] | None:
    """Fold one plug-in's runs into its first; ``(kept, removed)``, or ``None``.

    The first run's record survives, so its id -- the one the plug-in's
    ``charging_started`` went out with -- stays the plug-in's.
    """

    runs = plug_in_runs(
        sessions, plugged_at=plugged_at, unplugged_at=unplugged_at, driven_at=driven_at
    )
    if not runs:
        return None
    keep, victims = runs[0], runs[1:]
    fold_runs(keep, victims)
    return keep, victims


def _place(session: ChargingSession) -> Any:
    location = session.location or {}
    return location.get("zone") or location.get("address")


def _tariff(cost: dict[str, Any] | None) -> bool:
    return cost is not None and cost.get("source") == "tariff"


def _summed_cost(
    cost: dict[str, Any] | None, records: list[ChargingSession]
) -> dict[str, Any] | None:
    """The runs' tariff costs added up; BMW's own or an entered amount stays."""

    if cost is not None and cost.get("source") != "tariff":
        return cost
    tariff = [record.cost for record in records if record.cost and _tariff(record.cost)]
    if not tariff or len({entry.get("currency") for entry in tariff}) != 1:
        return cost
    summed: dict[str, Any] = {
        "amount": round(sum(float(entry.get("amount") or 0.0) for entry in tariff), 2),
        "currency": tariff[0].get("currency"),
        "source": "tariff",
    }
    unpriced = sum(float(entry.get("unpriced_kwh") or 0.0) for entry in tariff)
    # A run with no price at all is unpriced as a whole: only the priced runs'
    # own gaps were counted, so the sum said far less than went unbilled
    # (review G9).
    unpriced += sum(record.effective_energy_kwh or 0.0 for record in records if record.cost is None)
    if any(entry.get("partial") for entry in tariff) or len(tariff) < len(records):
        summed["partial"] = True
        if unpriced:
            summed["unpriced_kwh"] = round(unpriced, 3)
    return summed


def _summed_mix(records: list[ChargingSession]) -> dict[str, Any] | None:
    """Where the plug-in's energy came from, the runs' mixes added up.

    A run the house's meters could not read adds its grid energy as
    ``unknown``, as a gap inside one run does: one such run used to wipe the
    whole plug-in's mix, though the others knew theirs.
    """

    totals: dict[str, float] = {}
    for record in records:
        if not record.energy_mix:
            unread = record.effective_energy_kwh
            if unread:
                totals[SOURCE_UNKNOWN] = totals.get(SOURCE_UNKNOWN, 0.0) + unread
            continue
        for source, value in record.energy_mix.items():
            if source != "solar_percent" and isinstance(value, int | float):
                totals[source] = totals.get(source, 0.0) + float(value)
    return MixAccumulator.from_dict({"totals": totals}).as_record()


def _joined_curve(records: list[ChargingSession], start: datetime) -> list[list[float]]:
    """The runs' curves on one timeline, at zero between them."""

    joined: list[list[float]] = []
    for index, record in enumerate(records):
        offset = (record.start - start).total_seconds()
        joined.extend([round(offset + at), power] for at, power in record.power_curve)
        if index < len(records) - 1 and record.end is not None:
            joined.append([round((record.end - start).total_seconds()), 0.0])
    return thinned(joined, MAX_CURVE_POINTS)
