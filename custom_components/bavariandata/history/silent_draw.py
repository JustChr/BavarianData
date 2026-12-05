"""Energy the wallbox counted while the car said nothing: a silent run (#369).

A run opens only when the car says it is charging. Preconditioning started from
the app can draw from the wallbox without that word: Kars's car warmed up for
0.79 kWh on 2 Dec 2026 and never sent a charging status, so the energy fell
between the runs the car announced and was lost. The meter saw it.

So while the cable is in at home and no run is open, the meter is watched. When
it climbs, the climb becomes a run of its own -- its times, its metered kWh, the
tariff and the mix in force while it ran -- and the plug-in's fold takes it in
like any other run (``plug_in.py``). The rules are in
``docs/reference/charging-model.md`` (*Open cases*).

Home Assistant-free (see ``models.py``): the engine decides *when* to look and
whether the meter can be this car's; this decides what the readings mean.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from .energy_mix import MixAccumulator
from .meter_reading import HOLD, RESET, judge
from .pricing import CostAccumulator

# A step the meter must make before it counts: above a meter's rounding, so a
# total that wobbles in its last digit never opens a run.
SILENT_STEP_KWH = 0.1
# How long the meter has to stand still before a silent run is over. Long, on
# purpose: a meter that reports every ten minutes or once an hour stands still
# between its reports, and a warm-up must not split into pieces. The run ends
# sooner at the unplug, a drive, or a run the car announces.
SILENT_IDLE_S = 3600.0
# A silent run smaller than this is noise, not a warm-up: the meter's smallest
# trustworthy figure (``sessions.GRID_METER_MIN_KWH``).
SILENT_MIN_KWH = 0.2


@dataclass
class SilentRun:
    """A closed silent run: what the meter counted, and when."""

    start: datetime
    end: datetime
    kwh: float
    cost: CostAccumulator
    mix: MixAccumulator
    soc_start: float | None = None
    soc_end: float | None = None

    @property
    def gained(self) -> bool:
        """Whether the battery rose: a silent charge, not a warm-up. Unknown counts as a charge."""

        if self.soc_start is None or self.soc_end is None:
            return True
        return self.soc_end > self.soc_start


@dataclass
class SilentDraw:
    """Watches one car's meter between its runs.

    ``observe`` is fed each reading while the watch holds; it returns the run
    that just ended, if one did. ``stop`` ends the watch (a run opened, the
    cable came out, the meter can't be this car's) and returns what was open.
    """

    currency: str = "EUR"
    # The reading the next step is measured from; ``None`` until the first.
    cursor_kwh: float | None = None
    # A reading below the cursor, held until the next one says whether it was
    # a glitch or a reset (``meter_reading``), as a run's own meter is.
    dip_kwh: float | None = None
    # When the meter last read the cursor without having moved: a run that
    # starts climbing began after this.
    still_at: datetime | None = None
    start: datetime | None = None
    moved_at: datetime | None = None
    kwh: float = 0.0
    cost: CostAccumulator | None = None
    mix: MixAccumulator = field(default_factory=MixAccumulator)
    soc_start: float | None = None
    soc_end: float | None = None

    def observe(
        self,
        at: datetime,
        meter_kwh: float | None,
        *,
        soc: float | None,
        shares: dict[str, float] | None,
        bill: Callable[[CostAccumulator, float, dict[str, float]], None],
    ) -> SilentRun | None:
        """Take one reading. ``bill`` prices a step by its split, as a run's are."""

        if meter_kwh is None:
            return None
        if self.cursor_kwh is None:
            # The first reading: measure from here.
            self.cursor_kwh = meter_kwh
            self.still_at = at
            return None
        verdict = judge(self.cursor_kwh, self.dip_kwh, meter_kwh)
        if verdict == HOLD:
            # Measured from a one-reading dip, the climb back was a run of its
            # own (review G4: #197's go-e, 14.3 kWh that never happened).
            self.dip_kwh = meter_kwh
            return None
        if verdict == RESET:
            # It counts on from the dip: a reset, measured from its new count.
            self.cursor_kwh = self.dip_kwh
        self.dip_kwh = None
        assert self.cursor_kwh is not None
        step = meter_kwh - self.cursor_kwh
        if step >= SILENT_STEP_KWH:
            if self.start is None:
                self.start = self.still_at or at
                self.cost = CostAccumulator(currency=self.currency)
                self.mix = MixAccumulator()
                self.soc_start = soc
            self.kwh += step
            assert self.cost is not None
            bill(self.cost, step, self.mix.add(step, shares))
            self.soc_end = soc if soc is not None else self.soc_end
            self.cursor_kwh = meter_kwh
            self.moved_at = at
            return None
        if self.start is None:
            self.still_at = at
            return None
        if self.moved_at is not None and (at - self.moved_at).total_seconds() >= SILENT_IDLE_S:
            return self._close()
        return None

    def stop(self) -> SilentRun | None:
        """End the watch: the open run, if it counts, and a fresh cursor."""

        run = self._close() if self.start is not None else None
        self.cursor_kwh = None
        self.dip_kwh = None
        self.still_at = None
        return run

    def climbing_since(self, at: datetime, within_s: float) -> bool:
        """Whether the whole open run lies within ``within_s`` before ``at``.

        A run the car announces right then is the same draw: the meter climbed a
        tick before the car's word arrived. A climb that began earlier -- a
        warm-up that rolls into the timer charge -- is a run of its own.
        """

        return (
            self.start is not None
            and self.moved_at is not None
            and (at - self.moved_at).total_seconds() <= within_s
            and (at - self.start).total_seconds() <= within_s
        )

    def _close(self) -> SilentRun | None:
        start, end, kwh, cost, mix = self.start, self.moved_at, self.kwh, self.cost, self.mix
        soc_start, soc_end = self.soc_start, self.soc_end
        self.soc_start = self.soc_end = None
        self.start = None
        self.moved_at = None
        self.kwh = 0.0
        self.cost = None
        self.mix = MixAccumulator()
        self.still_at = end
        if start is None or end is None or cost is None or kwh < SILENT_MIN_KWH:
            return None
        return SilentRun(
            start=start,
            end=end,
            kwh=round(kwh, 3),
            cost=cost,
            mix=mix,
            soc_start=soc_start,
            soc_end=soc_end,
        )
