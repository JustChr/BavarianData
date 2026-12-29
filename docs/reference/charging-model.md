# The charging model

How BavarianData turns what a car, a wallbox and BMW say into charging records.
This is the rulebook behind `vehicle_charging.py` (with its parts `charging_restart.py`, `charging_plug_in.py`, `charging_house.py`) and `history/`: **change a rule
here first, then the code.** It exists because #369 alone patched the session
model four times, each patch right on its own, against a model nobody had
written down.

Each rule says where it lives. Decisions carry their date. Unbuilt rules are
marked **(not built)**.

## Units

| Unit | What it is | Where |
|---|---|---|
| **Run** | One stretch the car reports as charging, from `CHARGINGACTIVE` until it stops for good. Live events (`bavariandata_charging_*`) are per run. | `SessionBuilder` (`history/sessions.py`) |
| **Plug-in** | Everything from cable in to cable out: the runs, the waits between them, preconditioning. BMW's charging history keeps one record per plug-in. | `history/plug_in.py` |
| **Session record** | What the store keeps and every figure reads. One run, until the plug-in ends; then one record per plug-in, its runs kept in `runs`. | `ChargingSession` (`history/models.py`) |

Live stays per run on purpose: *charging finished* has to arrive when the charge
ends, not when the cable comes out the next morning (blueprints and #180's pause
rule depend on it). The record becomes per plug-in afterwards (2026-11-29, #369).

## Sources of evidence

| Source | Tells us | Trust |
|---|---|---|
| Car stream: `charging.status` | A run started, paused, stopped, finished | Opens and closes runs. Flaps; can stay silent (see *Open cases*). |
| Car stream: charging power | Energy, by integration | Bursty, can be absent for a whole charge (a MINI's DC charge, D#180). |
| Car stream: SoC | Bounds on energy (floor and ceiling) | Whole percent, can be an hour stale. |
| Car stream: plug state | The plug-in's start and end | Missing on some cars; the next drive then ends the plug-in. |
| Car stream: `preConditioning.activity` | Heating/cooling on the cable | Labels a run, never opens one. While charging, freezes the SoC estimate (see *Preconditioning*). |
| Car stream: charge method | AC or DC (`dcStatus`, or `charging.method` `AC_…`/`DC_…`) | Read once per run, as soon as the car says. |
| Car stream: position | Which zone the charge is in | Many cars send none (MINI F56). |
| **Wallbox meter** (`grid_energy_entity`) | Grid kWh, measured | Best energy figure there is, but only for charges at home. |
| House sensors (PV, grid, battery power) | Where the energy came from (mix) | Sampled live, at home only. |
| **BMW charging history** (REST, manual fetch) | Grid kWh, window, SoC, location per plug-in | Authoritative for the plug-in's extent; costs quota. |
| The user | A cost entered by hand | Always wins over a computed cost. |

**What wins, field by field:**

| Field | Order |
|---|---|
| `grid_kwh` | meter (plausible, see *Energy*) > BMW's history > none |
| `energy_kwh` (battery side) | integrated power, clamped between the SoC floor and ceiling |
| Window (start/end) | live runs; BMW's record widens a plug-in to its own window on import |
| Cost | entered by the user > BMW's billed cost > home tariff on the metered (else estimated) kWh > none |
| Mix | live samples at home, else none; per-run gaps count as `unknown` |
| Location | live position → zone > BMW's location (never downgraded) > *Home, assumed* |
| `preconditioned` (BMW's flag) | BMW's history only, for the whole plug-in |
| `preconditioning_only` (ours) | per run, see *Preconditioning* |

## A run's life

Constants in `car_signals.py`.

- **Opens** on `CHARGINGACTIVE`, with the location, SoC and target read at that moment (`_open_session_record`).
- **Its target** is the one it ended at: a target changed mid-charge replaces the opening one at the close. A target that went unknown keeps the last the car gave.
- **A flap** (stops and comes straight back) is ridden out: the close waits `CHARGE_CLOSE_DEBOUNCE_S` = 120 s.
- **Its end SoC** is the one it had reached at the stop. A reading during the wait may raise it (BMW's last step can arrive after the stop), never lower it: a pack settling after a fast charge is not the charge (the i5, 19 Dec 2026: 42 % filed as 41). The stopped event's `soc` follows the same rule.
- **Stopped with the cable in** it waits `CHARGE_PLUGGED_HOLD_S` = 300 s for a resume (#180: a MINI paused 2–3 min mid-charge). An unplug closes it at once.
- **`CHARGINGPAUSED` with the cable in** (waiting for a start time) keeps it open, rechecked every 300 s, up to `CHARGE_PAUSED_HOLD_MAX_S` = 24 h (#369: 18:20 → 01:00).
- **`CHARGINGENDED`** closes and announces without the flap debounce, also after a pause or a `NOCHARGING` left a close pending: the run ends when it stopped, as *finished*, with no *paused* announced. It waits only `CHARGE_FINISHED_SETTLE_S` = 10 s, for the rest of the snapshot that said so: a car asleep through its charge sends that snapshot one field per message on one stamp, and its new SoC can come after the status (#552: an i3 94's 33 → 100 % filed as 33 → 33 at the 2 % margin, 40 ms before the 100). A resume in the wait carries the same run on.
  - **The rest of that snapshot after the settle**: a SoC reading stamped no later than the status, arriving within `CHARGE_FINISHED_LATE_SOC_S` = 600 s of the filing, raises the record's end and the energy that rise makes room for (the close's settle once more; not for a record the meter measured). Never lowers it. The events have gone out and stay as sent, and so does the cost. A newer reading or a new charge ends the window.
- **Across a restart** the open run is snapshotted (at most every 300 s, and on stop, which reads the meter once more first), with the meter where it last stood. Until the stream confirms a restored run it integrates nothing: its power is the entity's restored reading, and integrating it moved the run's end into the grace and its meter reading past the evidence below. A resumed run is credited the gap (see *Energy*). On start it resumes if the car still says charging. Otherwise it waits `RESTORED_SESSION_GRACE_S` = 900 s, or until the meter has moved `METER_MOVED_KWH` = 0.1 kWh past the snapshot, which proves the charge outlived the restart. A restored run is `interrupted`; one that carried on is also `resumed`.
  - **A restored run the charge didn't survive** (stale at start, or closed after the grace) ends at the last moment it was seen running: its last power sample, or the meter's last step for a car that streams no power. It takes no final meter read: what the wallbox counted since is not this run's (review G1: a 7 kWh charge was filed as 46.9 kWh after 30 h down). The car's restored "charging" goes with it, so the next `CHARGINGACTIVE` opens a new run.
- **Every tick of an open run** reads the meter, whether or not the car streams charging power: the step is billed, another car on the meter is noted, AC/DC is read, and the snapshot is kept fresh. The meter exists for the cars without power (#197, D#180), so none of its rules may wait for a power reading (review G2). Not for a restored run the stream hasn't confirmed, whose meter-moved test needs the snapshot's reading untouched.
- **Caught late** (already charging when first seen) it is `late_start`. Its energy counts as a floor, and it is no sample for battery health. Judged against the last SoC read while not charging, or the end of the last recorded charge if that is higher (#574).

## Energy

- **Battery side** (`energy_kwh`): charging power integrated over time.
  - **AC power from voltage × current × phases** (a car that streams no charging power): BMW sends the three one message each. A *rise* counts only once all three carry one stamp, or after `AC_SNAPSHOT_SETTLE_S` = 10 s for a car that stamps them apart; a fall counts at once (#574: a 320e says "3 phases" 9 ms before its voltage goes to zero as it stops, and a 3.7 kW charge peaked at 11.04).
  - **Ceiling:** the SoC rise × capacity plus a margin, so a stale power reading held over a gap can't inflate it.
  - **Floor** (`proven_energy_kwh`): (SoC rise − 1 %) × capacity, used when the integral comes out short and the start SoC was read within `SOC_START_FRESH` = 1 h. It sets `energy_floored` (D#395: a MINI's 28 → 100 % filed at 9.5 kWh).
  - **Before the first power reading** (`_unheard_start_wh`): a car can say it charges long before it says how fast (#574: a 320e, 22 min into a 3 h charge). At the first reading, what the wallbox meter counted since the start joins the integral, still held to the meter's total: the car's power runs 2-7 % above the meter, so the two simply added would exceed it. Without a meter the start stays unmeasured, and past `MAX_UNHEARD_START` = 5 % of the charge the record is no battery-health sample unless it agrees with a meter within `METER_AGREES`. The 5 % is set by what it costs (the missing share goes straight into the capacity; one SoC point on a 25-point charge is 4 %). The i5's first reading comes within 34 s, so its data can't calibrate it.
  - **At the stop** a running charge is released what its last SoC makes room for before it is snapshotted (`_release_before_stop`): the next integration step would have done it, up to 30 s later. A run too old to resume is filed from that snapshot, before the SoC and the capacity are back, so its close can't. Not the floor, since the run may carry on; not with a wallbox meter counting, which bounds the run itself.
  - **Across a restart** a resumed run is credited the gap once. With a wallbox meter that answers, it is what the meter counted from the snapshot to its first reading after the resume, less what was integrated since the resume (`_credit_gap_from_meter`); that step integrates nothing itself, since the gap runs to it. Otherwise it is the SoC rise × capacity, from the first SoC read after the restart (`_apply_gap_credit`). The meter comes first because BMW repeats its old SoC after a restart: on the i5 (26 Dec 2026) the rise came out as zero and three minutes, 0.4 kWh, were lost. Either way the session stays held to its ceiling.
- **Grid side** (`grid_kwh`), from the meter (`measured_grid_kwh`):
  - Both readings must exist and the delta must be positive. A zero delta is "the meter didn't see this charge", never a 0 kWh charge.
  - The delta must fall within 0.9× − 1.5 kWh and 1.8× the battery-side figure, unless the run is `late_start` or `interrupted`, whose battery figure is only a floor.
  - **Across a restart** the billing cursor starts again at the first reading after it. What the meter counted in between came at no known price: it is counted unpriced, so the cost says it is partial (review G7: it was billed at the tariff after the restart). It still reaches `grid_kwh`, and the mix as `unknown` (G11: it reached neither the mix nor its `unknown` share). The gap runs to that first reading, so the first tick after the restart bills a measured zero rather than the car's power on top of the gap (review G14: ~one tick twice).
  - **Mix and cost** are billed step by step from the meter. Where the meter bounds the run, the close moves *everything* still held into the record, including steps with no battery-side energy beside them (the meter's last advance after the car's last power reading, or every step of a car without power). Before review G3 those were dropped: no cost at all for a power-less car, ~9 % short for others.
- **Charging losses** (`charging_loss_percent`) gross battery-side up to grid-side when there is no meter.

## Location

A known position decides. Without one, the rule depends on the charge method:

- **Known zone Home** → home: meter, house mix and home tariff apply.
- **Known elsewhere** (another zone, or `{"zone": None}`, a position in no zone) → away: no meter, no mix, no home tariff (#97). BMW's billed cost or a cost entered by hand still counts.
- **No position at all** → *Home, assumed* (`location_assumed`). This keeps the meter and tariff working for cars without GPS (#97, settled 2026-10-12). The meter's plausibility check still applies.
  - **BMW's history places it later** (`_enrich_in_place`): its location replaces the guess and `location_assumed` goes. At Home the figures stay. Anywhere else the record becomes a known elsewhere: the meter's `grid_kwh` gives way to BMW's, the house mix and the home tariff's cost go; BMW's billed cost or an entered amount stays (review G8: a public charge kept the wallbox's kWh, the house mix and the home price).
- **DC with no position → *location unknown*** (decided 2026-12-02, D#180). A fast charge is almost never at the house. The record's location is `{"zone": None, "unknown": True}` (`LOCATION_UNKNOWN`): no meter, no house mix, no home tariff, cost entered by hand; the card's badge reads *Location unknown*, the month counts it as away, the export leaves the zone empty. AC with no position stays *Home, assumed*.
  - **DC by:** the car's word (`dcStatus` connected, or a `charging.method` starting `DC`), the peak power above `AC_MAX_KW` = 22 kW, or an average rate above it (SoC rise × capacity ÷ duration). The rate decides only over at least `DC_RATE_MIN_S` = 10 min and `DC_RATE_MIN_SOC` = 5 points: SoC comes in whole percent, so one tick in a 2.5-min run of a 105 kWh pack reads as 25 kW (found in review, 2026-12-03). See `charged_like_dc`.
  - **When:** live, the moment the car says DC (`_note_charge_method`: at the open, each sample, the close), so the meter, mix and tariff stop from then and the evcc bridge reports away. With the history off no session is open, and the bridge reads the car's method itself (`bridge_snapshot`, review G10). At the close, `file_dc_without_position` also catches DC by peak or rate and strips any home figures already booked. Stored records aren't repaired.

`meter_counts_this_session` / `house_supplies_this_session` (`history/sessions.py`) are the one place this is decided.

## Preconditioning

- **Label:** a run is `preconditioning_only` when the car reported `HEATING`/`COOLING` during it and the SoC did not rise (`sessions.py`, `_gained`). A charge that also heats while the SoC rises stays a charge. A standby preconditioning doesn't label a top-up.
- **Left out of:** battery health's capacity samples (`history/health.py`) and the meter-driven SoC model (`history/meter_rate.py`). Folding a warm-up into the night's charge made the battery look ~2 % bigger.
- **Consumption: split by side** (decided 2026-12-02; `_side_energy` / `preconditioning_kwh` in `history/summary.py`):
  - Grid-side figures (cost, grid kWh/100 km) keep the warm-up: it was paid for to drive.
  - Battery-side consumption, and so real range, leaves it out. That energy came from the grid while plugged in, never out of the battery.
  - The month shows "of which preconditioning" (`summarise` → `preconditioning_kwh`; the card's month tile).

  Before, it counted everywhere. On the i5 that was 0.3 % (30 days to 2 Dec 2026). With a daily warm-up it is about +4 kWh/100 km, and real range read 15–20 % low.
- **While a charge runs** (decided 2026-12-11, PR #490; `VehicleCharging._conditioning`, `SocTracking.conditioning`): when the car says, freshly, that it is heating or cooling, what flows in warms the cabin or the pack and adds nothing to the charge (the i5, 1 Dec 2026: 0.7 kWh on the cable while BMW's SoC fell 81 → 80).
  - **Fresh** means read live since the start (a restored value doesn't count) and stamped at most `CONDITIONING_FRESH_S` = 45 min ago: BMW runs it for 30 min at most, so a HEATING never taken back can't freeze the rest of the charge.
  - **The estimate holds.** Neither the power nor the meter moves it; the meter's baseline moves on, so what it counted meanwhile is never added later. The meter's rate starts again afterwards, and its first step after the heating (which reaches back into it) is left out.
  - **Predicted charging speed and time to target are unknown** meanwhile: the card falls back to BMW's own figure. The ETA comes back with the first rate measured after the heating (about 5 min).
  - **Not built:** a heater share (counting part of the meter's kWh into the pack). One sample so far (11 Dec 2026: 1.50 kWh metered, BMW 67 → 68 while heating): the freeze read ≥ 0.44 points low, counting it all ≥ 0.28 high. Revisit with more samples.

## The plug-in fold

`fold_plug_in` / `plug_in_runs` / `fold_runs` (`history/plug_in.py`), driven by `_fold_plug_in` in `charging_plug_in.py`.

- **When:** the plug reads disconnected, or the next drive starts (a drive means the cable came out, whether the stream said so or not). Cars without a plug signal fold only on BMW import.
- **Which records:** started after the plug-in (up to `PLUG_IN_PAD` = 15 min early: the "charging" batch can come before the "connected" one) and after the last drive, ended by the unplug. Two or more, or nothing happens.
- **Refused** (the runs stay apart) if any run is enriched by BMW, has a cost entered by hand, mixes metered with unmetered runs (an exact figure can't be added to an estimate), or sits at a different place.
- **Summed:**
  - Energy, only if every run has one.
  - Grid kWh, only if every run is metered.
  - Tariff cost; a run without one makes it `partial`, its energy counted in `unpriced_kwh` with the priced runs' own gaps (review G9).
  - Mix; a run without one adds its energy as `unknown` (#416).
  - Curve, at zero across the gaps. Thinning it to 120 points keeps every zero and the point after it (`thinned`): without the zero the power before a wait seems to flow all through it (#574).
  - Paused time = the runs' own pauses plus the gaps between them.
  - Target: the last run's (the last known one).
  - Flags: `interrupted` and `energy_floored` if any run had them; `late_start` from the first run (only it can have been caught late); `preconditioning_only` only if all did.
- **Battery health** judges a flagged record (`late_start`, `interrupted`, `energy_floored`) by its measured runs: each run keeps its own SoC and whether its energy was `measured`. One floored run used to take the night's clean charge out as well, so a sample that counted while plugged in vanished at the unplug (#574).
- **The car's own draw** (`OVERHEAD_KW`) comes off only for time inside a run, and never for more than the record's length less `paused_s`. A 320e's 29 → 100 % with a 3.6 h wait read 7.8 kWh instead of 9.3, because its stored curve had lost the wait's zero (#574); reading the runs' own times repairs such records as they are.
- **An `interrupted` run counts as measured** (`ChargingSession.energy_measured`) when it is also `resumed`, has a wallbox `grid_kwh`, and its `energy_kwh` is within `METER_AGREES` = 2 % of it: the meter counted through the gap (#574: a 320e reloaded by enabling entities mid-charge). On the i5 (Dec 2026) the eight wide interrupted charges that match the meter give 76.6 kWh, the same as the 19 uninterrupted ones; the ones that don't match read 62–72.
  - **Not without `resumed`:** a run that ended while nobody watched keeps the meter's last reading but may take a newer SoC, so its kWh matches the meter and still reads ~10 % low. Records from before `resumed` was kept stay out, since they don't say.
  - A fold clears `resumed` (its runs carry `measured`), and so does widening a record to BMW's window.
- **Kept:** the first run's id, and every run in `runs`. Each run's `charging_stopped` id still finds the folded record (`find_session`). Statistics and the Energy dashboard spread the energy over the runs' own hours, not across the waits.
- Records from before the fold existed (0.9.35-beta.3) stay as recorded.

## Silent runs

`history/silent_draw.py`, driven by `watch_silent_draw` in `charging_plug_in.py` on the 30 s heartbeat.

Some warm-ups never get the car's word: preconditioning started from the app drew 0.79 kWh from Kars's wallbox while the car never said `CHARGINGACTIVE` (#369, 2 Dec 2026). The meter counted it.

- **Watched** while the plug-in is open (`plugged_at`), the plug reads connected, no run is open or closing, the location passes the meter rule, no other car is charging on the meter (any account), and no other car of this account is plugged in on it. Two cars on one cable can't be told apart, so nothing is recorded.
- **Counts** a step of ≥ `SILENT_STEP_KWH` = 0.1 kWh, so a total wobbling in its last digit opens nothing. Each step is billed and its mix sampled like a run's (`_bill_split`, `_supply_shares`).
- **Ends** at the unplug or the next drive (filed before the fold, so the fold takes it in), at a run the car announces, or after `SILENT_IDLE_S` = 1 h without a step. The window is long because a meter that reports every 10 min or hourly stands still between reports.
- **A climb the car then announces** (the whole silent run lies within 120 s before `CHARGINGACTIVE`) is that run's own start, and is dropped rather than filed. A climb that began earlier (an app warm-up that rolls into the timer charge, the meter never still) is filed as its own run; only its last tick may belong to the announced run (found in review, 2026-12-03).
- **Filed** as a metered record (`grid_kwh` = `energy_kwh` = what the meter counted) if ≥ `SILENT_MIN_KWH` = 0.2 kWh. It is `preconditioning_only` when the SoC didn't rise; a silent rise is a charge. No `bavariandata_charging_*` event fires, since the car never charged.
- **A meter that dips** is held until the next reading says glitch or reset (`meter_reading.judge`), as a run's own meter is. Measured from a one-reading dip, the climb back was a run (review G4: #197's go-e, 14.3 kWh that never happened).
- **Limits:** in memory only, so a restart loses an open silent run. Times are on the 30 s heartbeat. A car of *another* account plugged in on the same meter but not charging isn't seen.

## BMW history import

`merge_cardata_sessions` (`history/cardata_history.py`). Manual only ("Fetch now"), one request.

- An imported plug-in **enriches** the live record that starts within `DEFAULT_MATCH_TOLERANCE_S` = 30 min of it, rather than adding a duplicate. Live runs inside BMW's window (± `FRAGMENT_PAD_S` = 5 min) fold into it.
- **Two BMW charges are two records**, however short the pause between them (#581). The tolerance bridges two clocks, so a live record goes to the BMW charge it fits best, and a record imported from BMW matches only its own span. One live record that covers both (the car never reported the pause) gets their energy and tariff cost summed, each kept in `runs`; a later fetch that brings only the second leaves the sum alone.
- It brings `grid_kwh` (BMW's measured grid figure), never `energy_kwh`. So imported-only records count for cost and grid figures, not battery health.
- **Frozen-SoC repair:** our SoC arc is flat but BMW's rose ≥ 2 % → BMW's arc is adopted, our energy and mix dropped, and the cost marked partial.

## Open cases

1. **Silent preconditioning** (#369, Kars, 2 Dec 2026): built as the *silent run*, below. Without a meter there is nothing to measure, and BMW's `preconditioned` flag stays a label.
2. **DC without position** (D#180): built (see *Location*).
3. **Preconditioning in consumption:** built (see *Preconditioning*).
4. **Charges with no power at all** (D#180, a MINI's DC 38 → 100 %, 0 kWh, on an older build): the SoC floor covers them when the start SoC is fresh. If not, they record 0 kWh. `scripts/live_checks.py` flags any charge that gained ≥ 10 % with no energy.

## Holding the model

- Scenarios: `tests/test_scenarios_charging.py`, which has sections per rule: preconditioning, *one plug-in, one record* (silent runs included), the house's sensors. Unit rules: `tests/test_plug_in.py`, `tests/test_cardata_history.py`, `tests/test_silent_draw.py`.
- Live: `scripts/live_checks.py`: no overlapping records, a folded charge has ≥ 2 runs and keeps its mix, a charge that gained SoC recorded energy.
- A change to a rule here changes its scenario in the same PR.
