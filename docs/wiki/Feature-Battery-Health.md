# Battery health

> 🇩🇪 [Deutsch](DE-Feature-Battery-Health)

The integration learns your EV battery's **usable capacity** from the same
recorded charging sessions used for [charging history](Feature-Charging-History-and-Cost)
— no REST quota, all derived from the stream.

## How it's learned

A **wide-range charge** (say 20 → 80 %) that adds a known number of kWh implies
the capacity of the whole pack: if 30 % of the battery took *X* kWh, the pack is
roughly *X / 0.30*. The figure adds up all such charges, every one's energy
over every one's gain in charge, so a wide charge counts for more than a narrow
one. A charge whose own figure lies more than 15 % from the others' is left
out: an unplug mid-charge or a bad charge reading.

### What the figure includes

The kWh are the integration's own sum of the charging power the car streams.
BMW calls that field the *battery* charging power, but on the one car checked
against a wallbox meter (an i5 on 11 kW AC) it tracked the meter, not the pack:
57.0 kWh by the car against 56.9 kWh at the meter over one clean 8 → 80 %
charge. So it is measured at the plug, and part of it never reaches the pack:
while it charges, the car draws about **0.3 kW** for itself (cooling,
electronics). That is a fixed power, not a share of the charge, so a slow
charge carries far more of it. On the i5, a 13-hour solar charge at 2.6 kW
counted about 4 kWh the pack never saw, and alone implied an 88 kWh battery.
Before dividing, the integration therefore takes 0.3 kW off for every hour
power flowed, read from the charge's power curve (time spent plugged in but
waiting doesn't count). On that car the learned capacity reads 76 kWh, the
same as BMW's own `maxEnergy`; without the correction it read 80. Whatever
the charger loses in converting the power stays in, so read the figure as a
trend over the car's life, not as the exact pack size.

## The Battery Health sensor

Surfaces as one **Battery Health** sensor per EV:

- **State** — usable capacity in kWh.
- **Attributes** — vs-new percentage, sample count, and a capacity-vs-mileage
  trend.

## What counts as a sample

Not every charge can say something about capacity. A session qualifies only if
**all** of these hold:

- **It spans at least 25 % of SoC.** BMW streams SoC as a whole percent, so a
  narrow charge divides a small energy figure by a small, coarsely-rounded SoC
  delta. Measured on a real car against BMW's own `maxEnergy` of 78 kWh: a 21 %
  charge implied 77 kWh (0.8 % out), a 12 % charge 82 kWh (5 %), and a 9 % charge
  **123 kWh** (58 %). The error is modest above ~20 % and explodes below ~15 %.
- **It carries the car's own energy figure.** Sessions imported from BMW's
  charging history hold only BMW's *grid* figure, measured differently and not
  comparable. They are excluded however wide their SoC span — so the first
  charges after an install, which are usually imported, don't count.
- **It caught the whole charge.** If the car was already charging when the
  integration noticed — a restart mid-charge, or a status transition the stream
  never sent — both the energy and the SoC span start late by *different*
  amounts, and dividing one by the other is meaningless. Such a session is
  flagged `late_start` and skipped. Its energy and cost still count everywhere
  else, as a floor.
- **It ran end to end without an interruption.** A charge that Home Assistant
  restarted in the middle of keeps its full SoC span but has a hole in its
  energy, filled from an estimate that already assumes a pack size — so
  measuring capacity with it would measure the assumption. Such a session is
  flagged `interrupted` and skipped too. Reloading the integration counts as a
  restart, and Home Assistant does that by itself about 30 seconds after you
  enable or disable one of its entities.
  With a [wallbox meter](Feature-evcc-and-Wallbox-Bridge#inbound-your-wallboxs-meter-for-the-charging-history)
  set, the charge still counts if it carried on afterwards (`resumed`) and its
  energy matches the meter within 2 %, because the meter counted through the gap.
  This applies to charges recorded from v0.9.43 on.
- **The car reported its power from the start.** Some cars say they are charging
  long before they say how fast. With a wallbox meter set, what it counted until
  then is added, so the charge counts in full. Without one, a charge whose first
  power reading came after more than 5 % of its length is skipped: its energy
  lacks the start, and the battery would read too small.
- **Its energy was measured, not worked out.** When the car's power readings add
  up to less than the rise in SoC proves, the energy is raised to that minimum,
  which is calculated from the pack size. Such a session is flagged
  `energy_floored` and skipped for the same reason.

When you unplug, all charging since you plugged in becomes
[one session](Feature-Charging-History-and-Cost), and so one sample at most. If
only part of it was flagged, the other part still counts, as long as it spans
25 % by itself. To see why a session was skipped, look for these flags in
[`get_charging_sessions`](Services-Reference).

## Learning mode

It reads **`Learning (n/10)`** until it has enough good samples **and** the
estimate agrees with BMW's own capacity figure. A suspicious number is
**withheld rather than shown** — a health figure that jumped around would be
worse than an honest "not sure yet."

A number is also withheld when **more than half of the charges behind it can't be
right** for the battery size BMW reports, even if they agree with each other:
their energy is well below what the rise in SoC proves, or the car's own power
readings add up to more than 1.5 times what the battery could have taken and no
wallbox meter counted the charge. The `suspicious` attribute is then `true`, and
the card says it is still checking against BMW's figure. The charges stay counted.

Some cars never report their real charging power. The MINI Cooper SE (F56)
sends the station's current limit, and its phase count only comes with the daily
fetch, so the calculated power can be a third too low or twice too high. On such
a car the sensor may never show a number, and that is on purpose.

In an automation or template, the state itself is `learning_0` … `learning_10`;
*Learning (n/10)* is how Home Assistant shows it, in your language.

To reach a confident number faster, do a few **wide-range charges** (a large SoC
swing in one session) rather than many small top-ups.

> **If it sits at `Learning (0/10)`**, your charging pattern is probably the
> reason: topping up little and often from a half-full pack never produces a
> qualifying charge. Running the battery lower and charging it back in one go —
> even occasionally — is what moves the counter. Meanwhile BMW's own
> **State of health (SOCE)** sensor gives you a figure directly, if your car
> streams it. Note also that the vs-new percentage needs BMW's `batterySizeMax`,
> which some cars report as `0` (invalid); where that happens the *Battery HV Max
> size* sensor shows *unknown* rather than 0 kWh, and you can enter the size under
> [Configure → Your car → Car details](Settings-Reference#car-details). Without
> it, the percentage stays blank however many samples accumulate. The same field
> corrects a size the car sends wrong: a vs-new figure above 100 % usually means
> the car reports less than its usable size.

## Viewing it

Use the [`view: health` card](The-Dashboard-Card#battery-health-view-health): a
gauge (percentage of the as-new pack) with the capacity-vs-mileage trend below.
