# Efficiency & real range

> 🇩🇪 [Deutsch](DE-Feature-Efficiency-and-Range)

How much the car really uses, and how far that actually reaches — measured from
your own [charging history](Feature-Charging-History-and-Cost) rather than taken
from the car's own estimate. No REST quota: every figure comes from records the
stream already produced.

## How it's measured

Every charging session stores the **odometer** and the **state of charge** at the
moment it ended. Two sessions therefore bracket a window in which both the
distance driven and the energy that went in are known:

```
used     = energy delivered between the two readings
           − the charge still sitting in the battery at the end
distance = odometer at the end − odometer at the start
```

That deliberately reads **nothing from your trips**. Trip detection can miss a
drive — a dead stream, an upgrade, a garage with no signal — and dividing a full
month of charging by a partial month of driving produces a wildly inflated
figure. On a real car, one such month read 86.8 kWh/100 km off the trip
distance and 20.4 off the odometer.

### The window it uses

A window needs two charges and at least ~50 km between them, so a fixed "last 30
days" would go blank for anyone who charges rarely, and "all time" would still
be quoting last winter in June. So **the shortest window that can answer wins**:
30 days, then 90, then a year, then the whole ledger. The card and the sensor
always say which one the number came from — *last 30 days* means something
different from *all records*.

### Which side of the charger

- **Battery-side** (`from the battery`) — what the car took out of the pack.
  This is the figure comparable with the car's own display, and the only one
  range may be computed from.
- **Grid-side** (`at the plug`) — what came out of the wall, including charging
  losses. Available only when every charge in the window was actually
  *measured* at the grid (BMW's own charging history, or a wallbox energy
  entity you bound).

A figure is never a mix of the two. If one charge in a window can only be read
on one side, that side simply reports nothing rather than summing a hole.

**Preconditioning on the cable** counts on one side only. The grid-side figure
keeps it, because you paid for it to drive. The battery-side figure, and with it
the real range, leaves it out: that energy warmed or cooled the car from the
grid while it was plugged in and never came out of the battery. Without this, a
daily warm-up of about 1.5 kWh on a 35 km commute would add some 4 kWh/100 km
and make the real range read 15–20 % low.

## Real range

```
range on a full battery = usable capacity ÷ consumption × 100
range from here         = that, scaled by the current state of charge
```

The capacity is BMW's own usable-energy figure (`maxEnergy`), replaced by the
one [battery health](Feature-Battery-Health) learned as soon as that estimate
becomes confident — the sensor says which it used.

Both halves must be present. If the car never reported a capacity, or the ledger
can't yet support a consumption figure, the sensor stays **unknown** rather than
showing a range built on an assumption.

### Compared with the car's own estimate

The card shows the difference against BMW's remaining-range prediction
(`kombiRemainingElectricRange` — the number in the instrument cluster). Positive
means your measured consumption reaches *further* than the car promises.

A car that doesn't stream that descriptor gets no comparison, and the real range
still shows. *Range Total range (last sent)* is not used in its place: on a
plug-in hybrid it includes the fuel. The other range sensors are explained in
[Which range entity to use](Feature-Entities-and-Devices#which-range-entity-to-use).

BMW's figure is scaled up to a full battery only above **20 % charge**: below
that, dividing a small remaining range by a small percentage multiplies its own
error with it.

## The Real Range sensor

One **Real Range** sensor per EV:

- **State** — how far it goes from the current charge, in km.
- **Attributes** — range on a full battery, the measured consumption with its
  side and window, the grid-side figure and the measured charging loss, the
  capacity and where it came from, BMW's own prediction and the percentage
  difference.

It is created for an EV that streams an odometer — not for a
[plug-in hybrid](#plug-in-hybrids). Until the ledger can support a figure it
reads `unknown`, and the `status` attribute says which half is missing:

- `not_enough_history` — no [window](#the-window-it-uses) has two charges with
  ~50 km between them yet. Normal on a new install; it fills in by itself after a
  few more charges with driving in between.
- `no_capacity` — the car hasn't sent its usable capacity (`maxEnergy`). Check
  that the Electric vehicle cluster is selected.
- `ok` and still `unknown` — there's no current state of charge to scale by;
  `range_full_km` already has the figure. See
  [which state-of-charge entity to use](Feature-Entities-and-Devices#which-state-of-charge-entity-to-use).

`unknown` here is never a fault in the stream: the BMW range sensors keep
updating either way.

> **Note on the charging loss shown here.** It is *measured* — grid-side
> consumption against battery-side consumption over the same window — and is a
> different thing from the **charging loss %** setting under *Charging costs &
> history*, which is an assumption you supply so cost can be grossed up when
> nothing measured the grid. If you have both, the measured figure is a good
> sanity check on the number you typed.

## Plug-in hybrids

A plug-in hybrid gets **no consumption figure and no real range** — and no
[Charging Cost per 100 km](Feature-Charging-History-and-Cost#setting-up-cost)
either. The odometer counts every kilometer, including the ones the engine
drove, and nothing the car streams says how many those were. Dividing the
charged energy by all of them reads low by exactly the share driven on fuel: a
car driven half on fuel would show half its real consumption, and a real range
twice what the battery reaches — say 186 km from a 19.7 kWh pack that really
manages about 90. So the figures are withheld rather than shown wrong, and
`get_efficiency` returns `status: plug_in_hybrid`.

What a hybrid gets instead is **BMW's own figures**, where the car sends them.
Cars type-approved in the EU since about 2021 keep lifetime counters (OBFCM) of
the fuel burnt, the grid energy charged and the distance behind each, split by
whether the engine ran. BMW serves them in the daily refresh, so they cost no
quota. From them the efficiency view shows the **electric consumption** (grid kWh
per 100 km with the engine off), the **share driven electrically**, the **fuel per
100 km** and the grid energy over all driving. They are lifetime figures, since
the car was built, and appear once they cover 500 km. A car that sends no such
counters keeps the explanation.

What still works on a hybrid: [battery health](Feature-Battery-Health), the
[charging history](Feature-Charging-History-and-Cost) with its energy and cost,
and each trip's energy. A car is treated as a hybrid once it has streamed both
high-voltage battery data and fuel data. A hybrid that got a Real Range or Charging Cost
per 100 km sensor from an earlier version has it removed at the next restart.

## Consumption by outside temperature

<a id="consumption-by-outside-temperature"></a>

With [Weather along the route](Feature-Trips#weather-along-the-route-opt-in) on,
every trip that has both a consumption figure and its weather lands in a 5 °C band
of its outside temperature: below 0, 0–5, 5–10 … 25 and above. A band's figure is
its energy over its distance, so a long motorway run counts for what it drove, and
a band shows a figure only once 30 km stand behind it.

The **cold penalty** compares the trips below 5 °C with those at 15–25 °C, once
each side has 100 km: "Below 5 °C it uses 38% more than at 15–25 °C." Until then the
card says what it is still waiting for.

**Today** is marked on the chart: once a day the integration asks for the
temperature where the car is parked, and the card lights that band and says
*Today about 6 °C where the car is*, so you can read what to expect from today's
driving. It is the midpoint of the day's low and high.

These figures are **per trip**: the battery drop over the drive, so charging losses
are not in them, and they don't match the ledger figure above one to one. A plug-in
hybrid gets none, for the same reason as above.

## Viewing it

<p align="center">
  <img src="https://raw.githubusercontent.com/JustChr/BavarianData/main/screenshots/wattfried-efficiency.png?v=2026-11-06" alt="Efficiency and range card: real range now at the current charge, how far that is under the car's own prediction, the measured consumption with the side of the charger and the window it used, the usable capacity and where it came from, and a bar chart of consumption by month, and a second bar chart of consumption by outside temperature with the cold penalty under it" width="420" />
</p>

Use the [`view: efficiency` card](The-Dashboard-Card#efficiency--range-view-efficiency):
the real range from here, the measured consumption, the charging loss, the
capacity, your cost per 100 km with the month's solar share, and a bar chart of
consumption by month — which is where the seasonal story shows up, since winter
consumption on an EV is routinely a third higher than summer. With route weather
on, a second chart shows [consumption by outside temperature](#consumption-by-outside-temperature).

Or call [`bavariandata.get_efficiency`](Services-Reference#get_efficiency)
for the whole profile including the month trend.

## Why the numbers may differ from the car

- **The car's display averages differently.** BMW's own consumption readout
  resets and weights on its own terms; this one is a straight energy-over-
  distance sum across whole charging cycles.
- **Grid-side reads higher than battery-side** by the charging losses — a
  slow AC charge in the cold can lose 10–15 %.
- **Short, cold trips cost more than the average.** The figure describes the
  whole window, so a month of nothing but 5 km hops in January will read far
  above a summer average. That is the number being right, not wrong.
