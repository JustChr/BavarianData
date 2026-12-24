"""Map BMW CarData's REST charging history into our own session records.

Home Assistant-free on purpose (see the note in ``models.py``): the payload
shape and the enrichment/merge rules are pure data transforms, so they can be
unit-tested without an HA install. ``store.py`` orchestrates and persists.

BMW's ``GET /chargingHistory`` returns, per session, the *grid* energy actually
delivered, the displayed SoC either side, the odometer, a charging location and
a per-block power curve -- but no battery-side energy and (for home charging)
often no cost. So an imported session populates ``grid_kwh`` (the measured
figure), never the battery-side ``energy_kwh``, and gets a cost only if a fixed
tariff can be applied to the grid energy.

The tricky part is not the mapping but the merge: a charge that also streamed
live already has a session, recorded from the moment ``charging.status`` went
active -- which is seconds-to-minutes off BMW's ``startTime``, so the ids differ.
Importing must therefore *enrich the overlapping session in place* rather than
insert a duplicate.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, UTC
from typing import Any
from collections.abc import Callable

from ..readings import as_float
from .models import ChargeRun, ChargingSession
from .plug_in import MAX_CURVE_POINTS, fold_runs
from .plug_in import metered as _metered
from .pricing import entered_cost, is_entered
from .sessions import house_supplies_this_session

# A live session's start (first CHARGINGACTIVE on the stream) and BMW's own
# ``startTime`` for the same plug-in are close but not equal; this window decides
# whether an imported session enriches an existing one or is added as new.
DEFAULT_MATCH_TOLERANCE_S = 30 * 60
# A live fragment of an imported charge starts within seconds of BMW's own
# block times, but a status flap can leave it a few minutes adrift. This padding
# decides whether a live-only record lies *inside* BMW's charge window (so it is
# a fragment to absorb) rather than a distinct charge; kept far tighter than the
# match tolerance so a genuine back-to-back charge is never swallowed.
FRAGMENT_PAD_S = 5 * 60
# BMW cuts a charge into blocks of steady power. Blocks further apart than this
# are separate stretches of charging, and the time between them the car waited
# with the cable in: a price-optimised or scheduled charge plugged in at 15:00
# that charges from midnight (#484).
RUN_GAP_S = 10 * 60
# How far BMW's displayed SoC must have risen before a flat arc on our record is
# taken for a frozen reading rather than a small top-up the two sides rounded
# differently. Before v0.9.6 the SoC never reached the stream, so every charge
# stored the same stale value at both ends ("38 -> 38 %").
MIN_CONTRADICTING_SOC_RISE = 2.0

CostFn = Callable[[float | None], dict[str, Any] | None]
# (latitude, longitude) -> resolved Home Assistant zone name, or None.
ZoneFn = Callable[[float, float], str | None]


def _epoch_to_dt(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC)
    except TypeError, ValueError, OverflowError, OSError:
        return None


def _mileage_km(value: Any, units: Any) -> float | None:
    km = as_float(value)
    if km is None:
        return None
    unit = str(units or "").strip().upper()
    if unit in ("MILES", "MI"):
        return round(km * 1.609344, 1)
    return round(km, 1)


def _address_label(raw: dict[str, Any]) -> str | None:
    """BMW's own human-readable address for the charge, or ``None``.

    BMW has already reverse-geocoded the location for us (``formattedAddress`` is
    a required field of ``ChargingLocationDto``), so a public charge can be
    labelled without ever touching Nominatim.
    """

    for key in ("formattedAddress", "streetAddress"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _location(
    raw: Any, zone_fn: ZoneFn | None, *, keep_coordinates: bool = False
) -> dict[str, Any] | None:
    """Resolve BMW's charge location to an HA zone, else BMW's address string.

    Mirrors the trip path (see ``geocoding.py``): a matching HA zone (Home/Work/
    ...) is preferred because it is what costing and the card key on, and only
    when the point falls in no zone is BMW's ``formattedAddress`` kept as a
    label. The raw latitude/longitude are used and then dropped unless the user
    turned on *Remember charging locations* (``keep_coordinates``): a stored
    address *string* is no more sensitive than the trip endpoints we already
    keep, but a list of exact coordinates is, so that is the user's call.
    """

    if not isinstance(raw, dict):
        return None
    lat = as_float(raw.get("mapMatchedLatitude"))
    lon = as_float(raw.get("mapMatchedLongitude"))
    point = (lat, lon) if lat is not None and lon is not None else None
    has_point = point is not None
    zone = zone_fn(*point) if (zone_fn and point) else None
    if zone:
        location: dict[str, Any] = {"zone": zone}
    elif address := _address_label(raw):
        location = {"zone": None, "address": address}
    elif has_point:
        # Coordinates existed but resolved to nothing we can name -- record the
        # empty slot so the card shows "public" rather than "assumed home".
        location = {"zone": None}
    else:
        return None
    if keep_coordinates and point:
        location["lat"] = round(point[0], 5)
        location["lon"] = round(point[1], 5)
    return location


def _provider(raw: Any) -> str | None:
    """The charge point operator, when BMW's candidate matches agree on one.

    BMW lists *potential* matches for a public charge. Several candidates from
    different operators are a guess, not an answer, so a name is taken only
    when every candidate names the same one.
    """

    if not isinstance(raw, dict):
        return None
    matches = raw.get("potentialChargingPointMatches")
    if not isinstance(matches, list):
        return None
    names = {
        match["providerName"].strip()
        for match in matches
        if isinstance(match, dict)
        and isinstance(match.get("providerName"), str)
        and match["providerName"].strip()
    }
    return names.pop() if len(names) == 1 else None


def _location_rank(location: Any) -> int:
    """How informative a stored location is: zone (2) > address (1) > nothing.

    Used by the merge so a re-import can *upgrade* a session's location (e.g. a
    legacy import that stored ``{"zone": None}`` before imports resolved zones)
    without ever downgrading a resolved zone back to an address or blank.
    """

    if not isinstance(location, dict):
        return 0
    if location.get("zone"):
        return 2
    if location.get("address"):
        return 1
    return 0


def _blocks(blocks: Any) -> list[tuple[int, int, float | None]]:
    """BMW's charging blocks as (start, end, kW), in order; unreadable ones left out."""

    if not isinstance(blocks, list):
        return []
    found: list[tuple[int, int, float | None]] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        try:
            start, end = int(block["startTime"]), int(block["endTime"])
        except KeyError, TypeError, ValueError:
            continue
        if end > start:
            found.append((start, end, as_float(block.get("averagePowerGridKw"))))
    return sorted(found)


def _stretches(blocks: Any) -> list[tuple[int, int, float | None]]:
    """The blocks joined into stretches of charging: (start, end, kWh or None)."""

    stretches: list[tuple[int, int, float | None]] = []
    for start, end, kw in _blocks(blocks):
        kwh = None if kw is None else kw * (end - start) / 3600
        if stretches and start - stretches[-1][1] <= RUN_GAP_S:
            last_start, last_end, last_kwh = stretches[-1]
            joined = None if last_kwh is None or kwh is None else last_kwh + kwh
            stretches[-1] = (last_start, max(last_end, end), joined)
        else:
            stretches.append((start, end, kwh))
    return stretches


def _runs(
    blocks: Any, start_epoch: int, end_epoch: int, grid_kwh: float | None
) -> tuple[list[ChargeRun], int]:
    """The stretches BMW charged in, and the seconds it waited between them (#484).

    BMW's record runs from plug-in to unplug. A car on a schedule or a price
    charges a few hours of it; without its runs the record's energy would be
    spread over every hour the cable was in. Each run gets its share of BMW's
    grid figure by the power BMW measured in it. A charge that used its whole
    window keeps no runs, as a live record of one stretch keeps none.
    """

    stretches = [
        (max(start, start_epoch), min(end, end_epoch), kwh)
        for start, end, kwh in _stretches(blocks)
        if end > start_epoch and start < end_epoch
    ]
    charging = sum(end - start for start, end, _kwh in stretches)
    if not stretches or end_epoch - start_epoch - charging <= RUN_GAP_S:
        return [], 0
    shares = [kwh for _start, _end, kwh in stretches]
    whole = sum(kwh or 0.0 for kwh in shares)
    known = grid_kwh is not None and whole > 0 and all(kwh is not None for kwh in shares)
    runs = [
        ChargeRun(
            start=datetime.fromtimestamp(start, tz=UTC),
            end=datetime.fromtimestamp(end, tz=UTC),
            grid_kwh=round(float(grid_kwh or 0.0) * (kwh or 0.0) / whole, 3) if known else None,
        )
        for start, end, kwh in stretches
    ]
    return runs, end_epoch - start_epoch - charging


def _power_curve(blocks: Any, start_epoch: int) -> tuple[list[list[float]], float | None]:
    """[[seconds_since_start, kw], ...] downsampled, plus the peak kW.

    The peak is taken across every block before downsampling, so thinning the
    curve for storage never lowers the reported peak power. Where the car
    waited between two stretches of charging, the curve drops to zero at the
    first one's end, as a folded plug-in's does.
    """

    if not isinstance(blocks, list):
        return [], None
    points: list[list[float]] = []
    peak: float | None = None
    for block in blocks:
        if not isinstance(block, dict):
            continue
        kw = as_float(block.get("averagePowerGridKw"))
        if kw is None:
            continue
        peak = kw if peak is None else max(peak, kw)
        block_start = block.get("startTime")
        if block_start is None:
            continue
        try:
            offset = int(block_start) - int(start_epoch)
        except TypeError, ValueError:
            continue
        if offset < 0:
            continue
        points.append([float(offset), round(kw, 3)])
    stretches = _stretches(blocks)
    for (_start, end, _kwh), _after in zip(stretches, stretches[1:], strict=False):
        if end >= start_epoch:
            points.append([float(end - start_epoch), 0.0])
    points.sort(key=lambda point: point[0])
    if len(points) > MAX_CURVE_POINTS:
        stride = (len(points) + MAX_CURVE_POINTS - 1) // MAX_CURVE_POINTS
        points = [
            point for index, point in enumerate(points) if index % stride == 0 or point[1] == 0.0
        ]
    return points, (round(peak, 3) if peak is not None else None)


def session_from_cardata(
    vin: str,
    raw: Any,
    *,
    cost_fn: CostFn | None = None,
    zone_fn: ZoneFn | None = None,
    home_zone: str | None = None,
    keep_coordinates: bool = False,
) -> ChargingSession | None:
    """One BMW history entry -> a ChargingSession, or ``None`` if unusable.

    A session that has not ended yet (no ``endTime``, no grid energy -- the
    top-of-list ongoing charge) is skipped: importing a half-finished charge
    would record a wrong total and then never be corrected.
    """

    if not isinstance(raw, dict):
        return None
    start_epoch = raw.get("startTime")
    end_epoch = raw.get("endTime")
    if start_epoch is None or end_epoch is None:
        return None
    start = _epoch_to_dt(start_epoch)
    end = _epoch_to_dt(end_epoch)
    if start is None or end is None or end < start:
        return None

    grid_kwh = as_float(raw.get("energyConsumedFromPowerGridKwh"))
    curve, peak = _power_curve(raw.get("chargingBlocks"), int(start_epoch))
    runs, paused = _runs(raw.get("chargingBlocks"), int(start_epoch), int(end_epoch), grid_kwh)
    location = _location(raw.get("chargingLocation"), zone_fn, keep_coordinates=keep_coordinates)
    provider = _provider(raw.get("publicChargingPoint"))
    if provider and location is not None and not location.get("zone"):
        location["provider"] = provider
    preconditioned = raw.get("isPreconditioningActivated")
    # The tariff is the home one; a public charger's price is BMW's to report.
    house_prices = house_supplies_this_session(location, home_zone)
    return ChargingSession(
        vin=vin,
        start=start,
        end=end,
        soc_start=as_float(raw.get("displayedStartSoc")),
        soc_end=as_float(raw.get("displayedSoc")),
        grid_kwh=grid_kwh,
        grid_source=None if grid_kwh is None else "bmw",
        peak_power_kw=peak,
        power_curve=curve,
        location=location,
        location_assumed=False,
        cost=cost_fn(grid_kwh) if cost_fn is not None and house_prices else None,
        mileage_km=_mileage_km(raw.get("mileage"), raw.get("mileageUnits")),
        enriched=True,
        preconditioned=preconditioned if isinstance(preconditioned, bool) else None,
        runs=runs,
        paused_s=paused,
    )


def _interval(session: ChargingSession) -> tuple[datetime, datetime]:
    return session.start, session.end or session.start


def _find_overlaps(
    sessions: list[ChargingSession], incoming: ChargingSession, tolerance: timedelta
) -> list[ChargingSession]:
    """Every existing session whose interval overlaps ``incoming`` (padded).

    The tolerance padding keeps the same charge under two clocks matching; which
    of two neighbouring BMW charges a match belongs to is ``_mates``' to say. A
    momentary ``charging.status`` flap can
    leave *several* live fragments of one plug-in here, so all matches are
    returned, not just the closest -- the caller collapses the extras.
    """

    inc_start, inc_end = _interval(incoming)
    found: list[ChargingSession] = []
    for session in sessions:
        s_start, s_end = _interval(session)
        if inc_start <= s_end + tolerance and s_start <= inc_end + tolerance:
            found.append(session)
    return found


def _contained(inner: ChargingSession, outer: ChargingSession, pad: timedelta) -> bool:
    """True when ``inner`` falls inside ``outer``'s window (padded for skew)."""

    i_start, i_end = _interval(inner)
    o_start, o_end = _interval(outer)
    return i_start >= o_start - pad and i_end <= o_end + pad


def _shared(one: ChargingSession, other: ChargingSession) -> timedelta:
    """How long both records were charging at the same time."""

    a_start, a_end = _interval(one)
    b_start, b_end = _interval(other)
    return max(timedelta(0), min(a_end, b_end) - max(a_start, b_start))


def _same_span(one: ChargingSession, other: ChargingSession) -> bool:
    """True when the shorter of two records lies mostly inside the other.

    Half of it, not any overlap at all: a live record can end a few minutes
    late and reach into the next charge without being part of it.
    """

    if one.start == other.start:
        return True
    shared = _shared(one, other)
    shorter = min(end - start for start, end in (_interval(one), _interval(other)))
    return shared > timedelta(0) and shared * 2 >= shorter


def _distinct(incoming: list[ChargingSession]) -> list[ChargingSession]:
    """BMW's records without repeats; one listed twice fills in the first."""

    kept: list[ChargingSession] = []
    for inc in incoming:
        twin = next((other for other in kept if _same_span(other, inc)), None)
        if twin is None:
            kept.append(inc)
        else:
            _enrich_in_place(twin, inc)
    return kept


def _mates(
    existing: list[ChargingSession], incoming: list[ChargingSession], tolerance: timedelta
) -> list[list[ChargingSession]]:
    """For each BMW record, the stored records that are the same charge (#581).

    The tolerance is there for two clocks, so on its own it also reaches a
    neighbouring charge minutes away. A stored record therefore goes to the BMW
    record it fits best, and to another only if it covers that one too (the car
    never reported the pause). A record that came from BMW alone has BMW's own
    times, so for it only the same span counts.
    """

    found = [_find_overlaps(existing, inc, tolerance) for inc in incoming]
    owner: dict[int, ChargingSession] = {}
    for session in existing:
        near = [
            inc
            for inc, sessions in zip(incoming, found, strict=True)
            if any(session is other for other in sessions)
        ]
        if near:
            owner[id(session)] = max(
                near, key=lambda inc: (_shared(session, inc), -abs(session.start - inc.start))
            )

    def belongs(session: ChargingSession, inc: ChargingSession) -> bool:
        if _same_span(session, inc):
            return True
        imported = session.enriched and session.energy_kwh is None
        return not imported and owner[id(session)] is inc

    return [
        [session for session in sessions if belongs(session, inc)]
        for inc, sessions in zip(incoming, found, strict=True)
    ]


def _combined(charges: list[ChargingSession]) -> ChargingSession:
    """Several BMW charges that one stored record covers, summed into one (#581)."""

    if len(charges) == 1:
        return charges[0]
    first, *rest = sorted(charges, key=lambda charge: charge.start)
    whole = replace(first)
    fold_runs(whole, rest)
    known = [charge.grid_kwh for charge in charges if charge.grid_kwh is not None]
    # A sum with a figure missing would pass for the whole.
    complete = len(known) == len(charges)
    whole.grid_kwh = round(sum(known), 3) if complete else None
    whole.grid_source = "bmw" if complete else None
    whole.energy_mix = None
    whole.location = max((charge.location for charge in (first, *rest)), key=_location_rank)
    return whole


def _without_partial_figure(
    target: ChargingSession, charge: ChargingSession, pad: timedelta
) -> ChargingSession:
    """``charge`` without its energy when it is only the end of ``target`` (#581).

    A fetch can begin between two charges one record covers. The later one's
    smaller figure would then replace the sum an earlier fetch stored.
    """

    if (
        target.grid_source == "bmw"
        and target.grid_kwh is not None
        and charge.grid_kwh is not None
        and charge.grid_kwh < target.grid_kwh
        and target.start < charge.start - pad
    ):
        return replace(charge, grid_kwh=None, grid_source=None, cost=None)
    return charge


def _absorb_fragments(
    result: list[ChargingSession],
    candidates: list[ChargingSession],
    inc: ChargingSession,
    keep: ChargingSession,
    pad: timedelta,
) -> int:
    """Fold live-only fragments of the same plug-in into ``keep``; return count.

    A brief ``charging.status`` flap can split one physical charge into several
    live sessions (e.g. a 3-minute record then a 28-minute one); BMW reports it
    as a single charge. Every *live-only* record that falls inside BMW's charge
    window is therefore a fragment of ``keep`` -- absorbing it prevents its
    battery-side energy being counted again on top of BMW's grid figure (the
    monthly total, statistics and export all sum ``effective_energy_kwh`` per
    record). Only records that are not yet enriched and carry no ``grid_kwh`` are
    touched, so a distinct back-to-back charge -- which lies outside this
    window -- is never removed. ``candidates`` are the records matched to this
    charge, so a short one just after it that is BMW's next charge stays.
    """

    victims = [
        session
        for session in candidates
        if session is not keep
        and not session.enriched
        and (session.grid_kwh is None or _metered(session))
        and not is_entered(session.cost)
        and _contained(session, inc, pad)
    ]
    if not victims:
        return 0
    if any(_metered(victim) for victim in victims):
        # The runs of one plug-in on the wallbox meter (#369): BMW keeps one
        # record from plug-in to unplug, so they become one, their exact
        # figures summed rather than replaced by BMW's.
        fold_runs(keep, victims, inc)
        for victim in victims:
            result.remove(victim)
        return len(victims)

    # Widen ``keep`` to span the union of the fragments and BMW's own window so
    # the surviving record's timeline, SoC swing and peak describe the whole
    # charge rather than the one sliver that happened to be the merge target.
    starts = [keep.start, *(v.start for v in victims)]
    keep.start = min(starts)
    ends = [e for e in (keep.end, inc.end, *(v.end for v in victims)) if e is not None]
    if ends:
        keep.end = max(ends)
    soc_starts = [
        s for s in (keep.soc_start, inc.soc_start, *(v.soc_start for v in victims)) if s is not None
    ]
    if soc_starts:
        keep.soc_start = min(soc_starts)
    soc_ends = [
        s for s in (keep.soc_end, inc.soc_end, *(v.soc_end for v in victims)) if s is not None
    ]
    if soc_ends:
        keep.soc_end = max(soc_ends)
    peaks = [
        p
        for p in (keep.peak_power_kw, inc.peak_power_kw, *(v.peak_power_kw for v in victims))
        if p is not None
    ]
    if peaks:
        keep.peak_power_kw = max(peaks)
    # Prefer the most detailed curve available -- BMW's full-charge curve, or a
    # longer live fragment -- over the target's sliver.
    for source in (inc, *victims):
        if len(source.power_curve) > len(keep.power_curve):
            keep.power_curve = source.power_curve
    # The meter measured only ``keep``'s own stretch; widened past it, BMW's
    # figure is the one that covers the whole charge.
    if keep.grid_source == "meter" and inc.grid_kwh is not None:
        keep.grid_kwh = inc.grid_kwh
        keep.grid_source = inc.grid_source or "bmw"
    # Nor was it followed to this wider record's end.
    keep.resumed = False

    _adopt_runs(keep, inc, pad)
    for victim in victims:
        result.remove(victim)
    return len(victims)


def _soc_arc_was_frozen(target: ChargingSession, incoming: ChargingSession, pad: timedelta) -> bool:
    """True when BMW's own record shows ``target``'s flat SoC arc was never real.

    A frozen reading can't be told apart from a genuine one on our side alone:
    a car topping up a pre-heated cabin at full charge also reads flat. BMW's
    displayed SoC for the same charge is what settles it -- flat there too means
    the arc was real and nothing is touched. Records a restart cut into are left
    alone (their SoC ends are floors by design), and so is anything reaching
    outside BMW's charge window, so a neighbouring charge matched through the
    merge tolerance is never rewritten.
    """

    if target.late_start or target.interrupted:
        return False
    if target.soc_start is None or target.soc_start != target.soc_end:
        return False
    if incoming.soc_start is None or incoming.soc_end is None:
        return False
    if incoming.soc_end - incoming.soc_start < MIN_CONTRADICTING_SOC_RISE:
        return False
    return _contained(target, incoming, pad)


def _adopt_runs(
    target: ChargingSession,
    incoming: ChargingSession,
    pad: timedelta = timedelta(seconds=FRAGMENT_PAD_S),
) -> None:
    """Give ``target`` BMW's runs when it spans BMW's whole plug-in and has none.

    A record imported before BMW's blocks became runs (#484), or a live
    fragment widened to BMW's window, would otherwise spread its energy over
    the hours the car only waited. A live record of one stretch of charging is
    narrower than BMW's window and keeps no runs: it already is the stretch.
    """

    if target.runs or not incoming.runs or incoming.end is None or target.end is None:
        return
    if target.start > incoming.start + pad or target.end < incoming.end - pad:
        return
    target.runs = list(incoming.runs)
    charging = sum((run.end - run.start).total_seconds() for run in target.runs)
    target.paused_s = max(0, int((target.end - target.start).total_seconds() - charging))
    # BMW's curve, with its zeros across the waits, when it is on the same clock.
    if incoming.power_curve and target.start == incoming.start:
        target.power_curve = incoming.power_curve


def _enrich_in_place(
    target: ChargingSession,
    incoming: ChargingSession,
    pad: timedelta = timedelta(seconds=FRAGMENT_PAD_S),
    home_zone: str | None = None,
) -> None:
    """Fold BMW's measured figures into an existing session, keeping its id.

    A grid figure the bound wallbox measured is kept over BMW's: it is the
    exact one, over exactly this record's span, and the only kind the meter
    model may learn from -- overwriting it is what used to cost every enriched
    home charge its place among the charges that teach it. The cost billed
    from it stays with it, unless BMW's is its own billed amount.
    """

    metered = target.grid_source == "meter" and target.grid_kwh is not None
    assumed = target.location_assumed
    # An amount the user entered is what was paid and stays. The rules below
    # update the figure it replaced instead, so clearing it later brings back
    # what BMW or the tariff would have said by then (#324).
    entered = target.cost if is_entered(target.cost) else None
    if entered is not None:
        target.cost = entered.get("replaced")
    if _soc_arc_was_frozen(target, incoming, pad):
        target.soc_start = incoming.soc_start
        target.soc_end = incoming.soc_end
        # A flat arc held the live energy ceiling at its bare margin, and the
        # battery-side kWh, the energy mix and the cost all accrued from that
        # capped figure. The kWh and mix can't be rebuilt, so they go rather
        # than stay wrong; the cost is kept but flagged, and a fixed tariff
        # below replaces it outright.
        target.energy_kwh = None
        # Billed and attributed from the meter's own steps, the cost and mix
        # never saw the capped figure.
        if not metered:
            target.energy_mix = None
            if target.cost and target.cost.get("source") != "bmw":
                target.cost = {**target.cost, "partial": True}
    if incoming.grid_kwh is not None and not metered:
        target.grid_kwh = incoming.grid_kwh
        target.grid_source = incoming.grid_source or "bmw"
    if target.soc_start is None:
        target.soc_start = incoming.soc_start
    if target.soc_end is None:
        target.soc_end = incoming.soc_end
    if target.mileage_km is None:
        target.mileage_km = incoming.mileage_km
    # Adopt the incoming location when it is strictly more informative -- this is
    # what lets a re-import correct a legacy record that stored no zone (or only
    # BMW's address) once the point now resolves to a zone. A resolved zone is
    # never downgraded, so a live-recorded Home isn't lost to a blank import.
    if incoming.location and (
        target.location is None
        or _location_rank(incoming.location) > _location_rank(target.location)
    ):
        target.location = incoming.location
        if assumed:
            target.location_assumed = False
            if not house_supplies_this_session(target.location, home_zone):
                # *Home, assumed* turned out to be somewhere else (review G8).
                # A known elsewhere gets no meter, no house mix and no home
                # tariff, as a charge placed there live never had them; the
                # grid figure is BMW's, and a cost is BMW's or the user's.
                if metered:
                    target.grid_kwh = incoming.grid_kwh
                    target.grid_source = None if incoming.grid_kwh is None else "bmw"
                    metered = False
                target.energy_mix = None
                if target.cost and target.cost.get("source") == "tariff":
                    target.cost = None
    elif isinstance(target.location, dict) and isinstance(incoming.location, dict):
        # Same rank, so the target keeps its place -- but BMW may know more
        # about it: the operator, or the point when locations are remembered.
        extra = {
            key: incoming.location[key]
            for key in ("lat", "lon", "provider")
            if incoming.location.get(key) is not None and target.location.get(key) is None
        }
        if extra:
            target.location = {**target.location, **extra}
    if target.preconditioned is None:
        target.preconditioned = incoming.preconditioned
    if not target.power_curve and incoming.power_curve:
        target.power_curve = incoming.power_curve
    if target.peak_power_kw is None:
        target.peak_power_kw = incoming.peak_power_kw
    if target.end is None and incoming.end is not None:
        target.end = incoming.end
    _adopt_runs(target, incoming, pad)
    # BMW's own billed cost (source "bmw") outranks a tariff estimate; otherwise
    # adopt the backfilled tariff cost so an imported session isn't left blank.
    if incoming.cost and (
        incoming.cost.get("source") == "bmw"
        if metered and target.cost
        else not target.cost or target.cost.get("source") != "bmw"
    ):
        target.cost = incoming.cost
    if entered is not None:
        target.cost = entered_cost(entered["amount"], entered["currency"], target.cost)
    target.enriched = True


def merge_cardata_sessions(
    existing: list[ChargingSession],
    incoming: list[ChargingSession],
    *,
    tolerance_s: int = DEFAULT_MATCH_TOLERANCE_S,
    home_zone: str | None = None,
) -> tuple[list[ChargingSession], int, int]:
    """Enrich overlapping sessions in place, add the rest; newest first.

    ``home_zone`` is what Home is called, to tell whether BMW's location for a
    charge first taken to be at home is Home after all.

    Returns the merged list plus counts of (added, updated). Idempotent: a
    second import of the same data matches the sessions it created last time,
    changes nothing and counts nothing, so it saves nothing either.
    """

    tolerance = timedelta(seconds=max(0, tolerance_s))
    pad = timedelta(seconds=FRAGMENT_PAD_S)
    result = list(existing)
    added = updated = 0
    incoming = _distinct(incoming)
    # Every BMW record finds its stored one before any is changed, so the order
    # BMW lists them in decides nothing.
    groups: dict[int, tuple[ChargingSession, list[ChargingSession], list[ChargingSession]]] = {}
    for inc, mates in zip(incoming, _mates(existing, incoming, tolerance), strict=True):
        if not mates:
            result.append(inc)
            added += 1
            continue
        # Prefer an already-enriched overlap as the survivor so a re-import heals
        # a previously-split charge (the enriched half is kept, the live-only
        # fragments are absorbed) instead of enriching a fragment and orphaning
        # the other. Otherwise keep the closest-start match, as before.
        enriched = [session for session in mates if session.enriched]
        target = min(enriched or mates, key=lambda session: abs(session.start - inc.start))
        _target, charges, matched = groups.setdefault(id(target), (target, [], []))
        charges.append(inc)
        matched.extend(mates)
    for target, charges, matched in groups.values():
        whole = _without_partial_figure(target, _combined(charges), pad)
        candidates = [session for session in matched if id(session) not in groups]
        before = target.to_dict()
        _enrich_in_place(target, whole, pad, home_zone)
        absorbed = _absorb_fragments(result, candidates, whole, target, pad)
        if absorbed or target.to_dict() != before:
            updated += 1
    result.sort(key=lambda item: item.start, reverse=True)
    return result, added, updated
