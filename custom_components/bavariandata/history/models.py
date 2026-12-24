"""Persisted history records and their retention rules.

Home Assistant-free on purpose: the whole point of the history layer is that its
maths and bookkeeping can be unit-tested without an HA install (see
``tests/conftest.py``), so nothing here may import ``homeassistant``.

Records are stored as plain JSON via ``history.store``; every value that lands in
a record must therefore survive a ``json.dumps``/``loads`` round trip, which is
why timestamps are serialised as ISO 8601 strings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

from ..readings import iso_utc, parse_time

# Bumped whenever a record's on-disk shape changes incompatibly. ``store.py``
# refuses to load data written by a newer schema than it understands.
# v2 added the ``trips`` section alongside ``sessions`` (roadmap Phase 3).
SCHEMA_VERSION = 2

# How closely an interrupted charge's energy has to match the wallbox meter to
# count as measured. The energy is held to the meter at the top, so in practice
# this bounds how much of the gap it may have missed.
METER_AGREES = 0.02
# How much of a charge may pass before the car's first power reading and its
# energy still count as measured over the whole SoC rise. The missing share goes
# straight into the capacity, and one whole-percent SoC step on the narrowest
# sample (25 points) is already 4 %. The i5's first reading comes within 34 s
# (~150 charges, Dec 2026); a 320e's came after 12 % of the charge (#574).
MAX_UNHEARD_START = 0.05


@dataclass
class ChargeRun:
    """One stretch of charging inside a plug-in that was folded into one record.

    A car on a schedule charges briefly at plug-in, waits, charges, and
    preconditions before it leaves (#369): one session, several runs. The
    session keeps each run's window and figures, so what is spread over time
    (statistics) or divided by a SoC rise (battery health) can leave the waits
    and the warm-ups out.
    """

    start: datetime
    end: datetime
    energy_kwh: float | None = None
    grid_kwh: float | None = None
    # The run's tariff amount, in the session's currency.
    cost: float | None = None
    preconditioning_only: bool = False
    # What battery health needs to judge the run by itself (#574). ``measured``
    # is False for energy that isn't the car's own full count: caught late,
    # interrupted, or raised to the SoC floor. ``None`` on runs folded before
    # this was kept.
    soc_start: float | None = None
    soc_end: float | None = None
    measured: bool | None = None

    @property
    def effective_energy_kwh(self) -> float | None:
        return self.grid_kwh if self.grid_kwh is not None else self.energy_kwh

    def to_dict(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "start": iso_utc(self.start),
            "end": iso_utc(self.end),
            "energy_kwh": self.energy_kwh,
            "grid_kwh": self.grid_kwh,
            "cost": self.cost,
        }
        if self.preconditioning_only:
            record["preconditioning_only"] = True
        if self.measured is not None:
            record["soc_start"] = self.soc_start
            record["soc_end"] = self.soc_end
            record["measured"] = self.measured
        return record

    @classmethod
    def from_dict(cls, data: Any) -> ChargeRun | None:
        if not isinstance(data, dict):
            return None
        start, end = parse_time(data.get("start")), parse_time(data.get("end"))
        if start is None or end is None or end < start:
            return None
        return cls(
            start=start,
            end=end,
            energy_kwh=_number(data.get("energy_kwh")),
            grid_kwh=_number(data.get("grid_kwh")),
            cost=_number(data.get("cost")),
            preconditioning_only=data.get("preconditioning_only") is True,
            soc_start=_number(data.get("soc_start")),
            soc_end=_number(data.get("soc_end")),
            measured=data["measured"] if isinstance(data.get("measured"), bool) else None,
        )


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


@dataclass
class ChargingSession:
    """One plug-in, from the moment charging starts until it stops.

    ``energy_kwh`` is battery-side: it comes from integrating the streamed
    charging power, so it undercounts what the grid delivered by roughly the
    charging losses. ``grid_kwh`` is the real grid figure and is only ever
    populated from a source that actually measures it (BMW's charging history,
    or a wallbox energy entity the user bound) -- never estimated. Anything
    presenting a number to the user must say which of the two it is.
    """

    vin: str
    start: datetime
    end: datetime | None = None
    soc_start: float | None = None
    soc_end: float | None = None
    target_soc: float | None = None
    energy_kwh: float | None = None
    grid_kwh: float | None = None
    peak_power_kw: float | None = None
    # [[seconds_since_start, kw], ...] -- downsampled, bounded (see sessions.py).
    power_curve: list[list[float]] = field(default_factory=list)
    # {"zone": "Home"|"Work"|...} when the point falls in an HA zone; otherwise
    # {"zone": None, "address": "<BMW formatted address>"} for a public charge,
    # or {"zone": None} when neither is known. BMW's charging history may add
    # {"provider": "<operator>"}. Raw coordinates ("lat"/"lon") are kept only
    # while *Remember charging locations* is on (``HistoryStore.remember_locations``);
    # turning it off strips them from every record (``forget_locations``).
    location: dict[str, Any] | None = None
    # True when no GPS was available and the home tariff was applied anyway.
    location_assumed: bool = False
    # {"amount": float, "currency": "EUR", "source": "tariff"|"bmw"|"user"};
    # an entered ("user") cost keeps the figure it replaced under "replaced".
    cost: dict[str, Any] | None = None
    end_reason: str | None = None
    # Odometer at the end of the session; lets cost be expressed per distance.
    mileage_km: float | None = None
    # Set once BMW's charging history has been merged in.
    enriched: bool = False
    # True when charging had demonstrably been running before we noticed it: the
    # SoC at the moment the session opened was already well above the last
    # reading taken before it. Both the energy integration and ``soc_start``
    # then start late, by different amounts, so the record is a *floor* on what
    # was delivered and its SoC span describes only the part we watched. Nothing
    # that divides one by the other (battery-health capacity, per-session
    # efficiency) may use such a session -- one real example implied a 123 kWh
    # pack on a 78 kWh car. The energy and cost totals stay valid as floors.
    late_start: bool = False
    # True when Home Assistant restarted (or the entry reloaded) while this
    # charge was running. The session survives -- it is snapshotted to the store
    # and resumed -- but the seconds between the last snapshot and the restart
    # are integrated by nobody, so like ``late_start`` the energy figure is a
    # *floor*. Kept separate because the two say different things: a late start
    # missed the beginning, an interrupted session has a hole in the middle, and
    # only the latter still has a trustworthy ``soc_start``.
    interrupted: bool = False
    # An interrupted charge that was seen to run on afterwards, so its SoC and
    # its wallbox meter were both read to the end (#574). False for one that
    # ended while nobody watched: its SoC can be newer than its last meter
    # reading, and nothing else on the record says so.
    resumed: bool = False
    # Where this charge's energy came from, in **grid-side** kWh:
    # ``{"pv": .., "battery": .., "grid": .., "unknown": .., "solar_percent": ..}``
    # with the zero buckets left out. ``None`` means the question was never
    # asked (no PV/grid sensors configured) or nothing could be attributed --
    # which is deliberately distinct from a mix that says none of it was solar.
    # Built by ``energy_mix.MixAccumulator`` as the energy arrives.
    energy_mix: dict[str, Any] | None = None
    # Who measured ``grid_kwh``: "meter" (the bound wallbox, over exactly this
    # record's span) or "bmw" (its charging history). The meter's figure is the
    # exact one and survives a merge with BMW's; only a "meter" figure may teach
    # the meter model (``meter_rate``). ``None`` when there is no grid figure, or
    # on a record enriched before this was kept, whose figure may be either.
    grid_source: str | None = None
    # "ac" or "dc" when the car said which at the start of a live charge
    # (``chargingPort.dcStatus`` / ``charging.method``). ``None`` leaves it to
    # the peak power (``stations.charge_kind``).
    charge_method: str | None = None
    # Whether the battery was preconditioned for this charge. Only BMW's
    # charging history says so; ``None`` means nobody told us.
    preconditioned: bool | None = None
    # The car drew power to heat or cool itself, not to charge: preconditioning
    # was active while it reported charging and the battery didn't gain (#369).
    # Still a session with its energy and cost, labelled as what it was.
    preconditioning_only: bool = False
    # The energy was raised to what the SoC rise proves, because the car's own
    # power reading had gone stale (D#395). Worked out from the capacity, so it
    # is never a capacity sample (``health._capacity_sample``).
    energy_floored: bool = False
    # Seconds inside ``start``..``end`` the car spent paused with the cable in,
    # waiting -- for a start time set in the car, say (#369). Not charging time:
    # ``duration_s`` leaves them out, so the average power is the charger's.
    paused_s: int = 0
    # The runs of one plug-in folded into this record (#369), oldest first;
    # empty for a record that is one run. See ``history/plug_in.py``.
    runs: list[ChargeRun] = field(default_factory=list)

    @property
    def id(self) -> str:
        """Stable identifier, also used to deduplicate on merge."""

        return f"{self.vin}-{iso_utc(self.start)}"

    @property
    def ids(self) -> list[str]:
        """Every id this record answers to: its own and its folded runs'.

        A run's id went out on its ``charging_stopped`` event before the fold,
        so an automation holding it still finds the plug-in it became part of.
        """

        ids = [self.id]
        ids.extend(f"{self.vin}-{iso_utc(run.start)}" for run in self.runs[1:])
        return ids

    @property
    def effective_energy_kwh(self) -> float | None:
        """The kWh figure a user-facing total should count for this session.

        Prefers the measured grid figure over our integrated battery-side one:
        ``grid_kwh`` is only ever set from something that actually measured it
        (BMW's charging history, a bound wallbox), and an imported session
        carries *only* ``grid_kwh``. Falling back to ``energy_kwh`` before it
        keeps live-only sessions counting. This is the single rule every
        aggregate (monthly summary, statistics, export) must share, or imported
        charging silently drops out of one of them.
        """

        if self.grid_kwh is not None:
            return self.grid_kwh
        return self.energy_kwh

    @property
    def duration_s(self) -> int | None:
        """How long the car charged: start to end, less the pauses it waited out."""

        if self.end is None:
            return None
        return max(0, int((self.end - self.start).total_seconds()) - self.paused_s)

    @property
    def soc_delta(self) -> float | None:
        if self.soc_start is None or self.soc_end is None:
            return None
        return round(self.soc_end - self.soc_start, 1)

    @property
    def energy_measured(self) -> bool:
        """Whether ``energy_kwh`` was measured over the whole of the SoC rise.

        What battery health may divide by that rise. Caught late or raised to
        the SoC floor, it was not. An interrupted charge has a gap filled from
        an assumed capacity, unless it was seen to run on and agrees with the
        wallbox meter, which counted through the gap (#574). One whose power the
        car first reported well into it lacks its start, unless it agrees with
        the meter too. A folded plug-in is judged run by run.
        """

        if self.late_start or self.energy_floored:
            return False
        if any(run.measured is False and not run.preconditioning_only for run in self.runs):
            return False
        if self.interrupted:
            return self.resumed and self._agrees_with_meter()
        return not self._start_unheard() or self._agrees_with_meter()

    def _start_unheard(self) -> bool:
        """True when the first power reading came too late to stand for the start."""

        length = self.duration_s
        if self.runs or not self.power_curve or not length:
            return False
        return self.power_curve[0][0] > MAX_UNHEARD_START * length

    def _agrees_with_meter(self) -> bool:
        if self.grid_source != "meter":
            return False
        if not self.grid_kwh or self.energy_kwh is None:
            return False
        return abs(self.energy_kwh - self.grid_kwh) <= METER_AGREES * self.grid_kwh

    @property
    def avg_power_kw(self) -> float | None:
        """Derived from energy over time rather than averaging the curve.

        The curve is downsampled and unevenly spaced, so averaging its points
        would weight a quiet hour the same as a busy minute.
        """

        duration = self.duration_s
        if not duration or self.energy_kwh is None:
            return None
        return round(self.energy_kwh / (duration / 3600.0), 3)

    def to_dict(self) -> dict[str, Any]:
        record = self._record()
        # Only a charge that waited carries it, so every other record reads as
        # it always did.
        if self.paused_s:
            record["paused_s"] = self.paused_s
        if self.runs:
            record["runs"] = [run.to_dict() for run in self.runs]
        if self.resumed:
            record["resumed"] = True
        return record

    def _record(self) -> dict[str, Any]:
        return {
            "vin": self.vin,
            "start": iso_utc(self.start),
            "end": iso_utc(self.end),
            "soc_start": self.soc_start,
            "soc_end": self.soc_end,
            "target_soc": self.target_soc,
            "energy_kwh": self.energy_kwh,
            "grid_kwh": self.grid_kwh,
            "peak_power_kw": self.peak_power_kw,
            "power_curve": [list(point) for point in self.power_curve],
            "location": self.location,
            "location_assumed": self.location_assumed,
            "cost": self.cost,
            "end_reason": self.end_reason,
            "mileage_km": self.mileage_km,
            "enriched": self.enriched,
            "late_start": self.late_start,
            "interrupted": self.interrupted,
            "energy_mix": self.energy_mix,
            "grid_source": self.grid_source,
            "charge_method": self.charge_method,
            "preconditioned": self.preconditioned,
            "preconditioning_only": self.preconditioning_only,
            "energy_floored": self.energy_floored,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChargingSession | None:
        """Rebuild a record, or return ``None`` if it is unusable.

        A stored session without a VIN or start time can't be placed on a
        timeline, so it is dropped rather than resurrected half-formed.
        """

        vin = data.get("vin")
        start = parse_time(data.get("start"))
        if not vin or start is None:
            return None
        return cls(
            vin=vin,
            start=start,
            end=parse_time(data.get("end")),
            soc_start=data.get("soc_start"),
            soc_end=data.get("soc_end"),
            target_soc=data.get("target_soc"),
            energy_kwh=data.get("energy_kwh"),
            grid_kwh=data.get("grid_kwh"),
            peak_power_kw=data.get("peak_power_kw"),
            power_curve=[list(point) for point in data.get("power_curve") or []],
            location=data.get("location"),
            location_assumed=bool(data.get("location_assumed")),
            cost=data.get("cost"),
            end_reason=data.get("end_reason"),
            mileage_km=data.get("mileage_km"),
            enriched=bool(data.get("enriched")),
            late_start=bool(data.get("late_start")),
            interrupted=bool(data.get("interrupted")),
            resumed=data.get("resumed") is True,
            energy_mix=data.get("energy_mix") or None,
            grid_source=_grid_source(data),
            charge_method=data.get("charge_method")
            if data.get("charge_method") in ("ac", "dc")
            else None,
            preconditioned=data.get("preconditioned")
            if isinstance(data.get("preconditioned"), bool)
            else None,
            preconditioning_only=data.get("preconditioning_only") is True,
            energy_floored=data.get("energy_floored") is True,
            paused_s=_seconds(data.get("paused_s")),
            runs=_runs(data.get("runs")),
        )


def _runs(value: Any) -> list[ChargeRun]:
    """A stored record's folded runs; one unusable entry drops them all.

    Half a list would spread the energy over the wrong hours, so a record
    whose runs don't all parse reads as one run, as it did before the fold.
    """

    if not isinstance(value, list):
        return []
    runs = [ChargeRun.from_dict(item) for item in value]
    if any(run is None for run in runs):
        return []
    return sorted((run for run in runs if run is not None), key=lambda run: run.start)


def _seconds(value: Any) -> int:
    """A stored count of seconds, or 0 for anything that isn't one."""

    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    return max(0, int(value))


def _grid_source(data: dict[str, Any]) -> str | None:
    """Who measured a stored record's ``grid_kwh``, inferring it for old ones.

    Before the source was kept, a live record only ever got ``grid_kwh`` from
    the bound meter, so an un-enriched one with a figure is the meter's. An
    enriched one may carry either -- the merge used to overwrite the meter's
    figure with BMW's -- so it stays unknown and teaches nothing.
    """

    source = data.get("grid_source")
    if source in ("meter", "bmw"):
        return cast(str, source)
    if data.get("grid_kwh") is not None and not data.get("enriched"):
        return "meter"
    return None


def prune_sessions(
    sessions: list[ChargingSession],
    *,
    now: datetime,
    retain_months: int | None,
    max_entries: int,
) -> list[ChargingSession]:
    """Apply the retention policy, newest first.

    Two independent bounds: the user's retention window, and a hard cap so a
    pathological stream (or "keep forever") can't grow the store without limit.
    ``retain_months`` of ``None`` means keep forever -- the cap still applies.
    """

    ordered = sorted(sessions, key=lambda item: item.start, reverse=True)
    if retain_months:
        # Calendar months vary; 30-day months are close enough for a retention
        # window and avoid a dateutil dependency for a user-facing "12 months".
        cutoff = now - timedelta(days=30 * retain_months)
        ordered = [item for item in ordered if item.start >= cutoff]
    return ordered[:max_entries]


def merge_session(
    sessions: list[ChargingSession], session: ChargingSession
) -> list[ChargingSession]:
    """Insert or replace by ``id``, keeping the list newest-first.

    Replacement matters for enrichment: re-fetching BMW's charging history must
    update an existing session in place instead of duplicating it.
    """

    remaining = [item for item in sessions if item.id != session.id]
    remaining.append(session)
    remaining.sort(key=lambda item: item.start, reverse=True)
    return remaining
