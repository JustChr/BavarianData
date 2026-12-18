# Troubleshooting: a value looks wrong

> 🇩🇪 [Deutsch](DE-Troubleshooting-Values)

Part of [Troubleshooting & FAQ](Troubleshooting-and-FAQ). A sensor that is stuck, missing, absurd or unchanged, and what BavarianData can't do.

- [The battery level stands still while the car charges](#the-battery-level-stands-still-while-the-car-charges)
- [One sensor reads unknown or looks stuck while the rest update](#one-sensor-reads-unknown)
- [A field the portal lists never shows up](#field-never-arrives)
- [A sensor shows an absurd value, or reads unknown after an update](#sensor-value-looks-wrong)
- ["Doors lock" hasn't changed in days](#doors-lock-hasnt-changed-in-days)
- [The fuel in litres never changes](#fuel-litres-never-change)
- [The car can't be controlled](#the-car-cant-be-controlled)
- [Does BavarianData work with a BMW motorcycle?](#does-bavariandata-work-with-a-bmw-motorcycle)

## The battery level stands still while the car charges

<a id="the-battery-level-stands-still-while-the-car-charges"></a>
BMW CarData often stops streaming the state of charge mid-charge, for an hour
or more, so *Battery HV State Of Charge* stands still and then jumps. Use
**State Of Charge (Predicted on Integration side)** instead: it keeps counting
from the charging power, or from your wallbox meter. See
[state of charge while charging](Feature-State-of-Charge).

## One sensor reads unknown or looks stuck while the rest update

<a id="one-sensor-reads-unknown"></a>

Usually not a fault. Check three things:

1. **Is it calculated rather than sent by BMW?** *Real Range*, the charging-cost
   sensors and *Battery Health* need some charging history first. Real Range's
   `status` attribute says what it is waiting for. See
   [Unknown or unavailable?](Feature-Entities-and-Devices#unknown-or-unavailable).
2. **Is it the right sensor?** Several range and state-of-charge sensors look
   alike, and some only change while charging or at the end of a drive. See
   [which range entity](Feature-Entities-and-Devices#which-range-entity-to-use)
   and [which state-of-charge entity](Feature-Entities-and-Devices#which-state-of-charge-entity-to-use)
   to use.
3. **Is BMW still sending it?** [Diagnostics](Troubleshooting-Getting-Help#download-diagnostics) list every
   field with how often it arrived and when it last did. If a field keeps arriving
   but its entity doesn't follow, that's a bug — open an issue with the
   diagnostics attached.

   If a field used to arrive and stopped while others keep coming, save the
   car's Data Selection in the portal again, even if the field is still
   ticked (or run **Configure → Choose streamed data**). BMW has dropped part of
   a saved selection before, and saving it again brought the fields back
   ([D#419](https://github.com/JustChr/BavarianData/discussions/419)).

## A field the portal lists never shows up

<a id="field-never-arrives"></a>

The BMW and MINI portals list every data point for every car, including ones
your car never sends. Ticking a field in Data Selection lets BMW pass it on; it
doesn't make the car measure or report it. Some fields BMW answers only with
placeholder values, and BavarianData creates no sensor from those.

Known cases:

- **Tire diagnosis on iDrive 6 cars.** BMW's Digital Tyre Diagnosis isn't
  available on iDrive 6, so the tire-condition fields stay empty
  ([#174](https://github.com/JustChr/BavarianData/issues/174)). Since 0.9.22 no
  tire-diagnosis sensors are created for those cars.
- **Tank level on petrol MINIs** ([#100](https://github.com/JustChr/BavarianData/issues/100)).
- **Tire pressure on the MINI Cooper SE (F56)**, although its sensors are fitted
  ([#180](https://github.com/JustChr/BavarianData/discussions/180)).
- **Motion and ignition** (`vehicle.isMoving`, `engine.isIgnitionOn`,
  `engine.isActive`). No car seen so far sends them, electric or not, and BMW's
  REST data holds nothing for them either. Trips are detected from position and
  mileage instead.
- **Coolant temperature, lights and the 12 V battery on the X3 xDrive30e (G01)**
  ([D#388](https://github.com/JustChr/BavarianData/discussions/388)). Two of
  these cars have now been seen, and neither sent them.

To see which of your selected fields your car really delivers, run
[`get_coverage_report`](Services-Reference#get_coverage_report), or check the
field in the [diagnostics](Troubleshooting-Getting-Help#download-diagnostics). A field that never arrives
there can't be fixed in BavarianData. A field that arrives but whose entity
doesn't follow is a bug: open an issue with the diagnostics attached.

## A sensor shows an absurd value, or reads unknown after an update

<a id="sensor-value-looks-wrong"></a>

**Changed a unit in an entity's settings?** Versions up to 0.9.6 had a bug where
that unit was applied again on every Home Assistant restart. A tire pressure the
car reports in kPa but shown in bar was divided by 100 each time, so it drifted
towards zero — `2.5e-10 bar` after five restarts
([issue #7](https://github.com/JustChr/BavarianData/issues/7)). Readings the car
sends rarely, like tire pressure, were worst affected, because a fresh message
from the car was what reset the value. Installs using the **US customary** unit
system were affected without changing anything, since Home Assistant picks the
display unit itself there — distance, speed, temperature, pressure and volume.

Update to the latest release. From then on the value is stored in the unit the
car sends it in, and the unit you display it in makes no difference to it.

**Why it then says unknown:** a value that already drifted can't be recovered,
and the update deliberately discards it rather than keep a wrong number. The
sensor fills in the next time the car reports that reading — immediately for
most, at the end of your **next drive** for tire pressure. Recorded history
keeps the old bad values; only new readings are correct.

You can keep displaying whatever unit you prefer. **Settings → Devices &
services → Entities →** the entity **→ ⚙ → Unit of measurement** is safe again.

## "Doors lock" hasn't changed in days

<a id="doors-lock-hasnt-changed-in-days"></a>
Expected, and not a fault. BMW does **not** put `vehicle.cabin.door.lock.status`
on the stream — it only refreshes on a REST call, so it shows whatever the lock
was at the last [daily refresh](Feature-API-Quota#the-daily-refresh) and can be
days out of date.

Use **Doors overall state** (`vehicle.cabin.door.status`) instead: it is streamed
and follows every lock/unlock within seconds, with the same `Secured` / `Locked`
/ `Partially locked` / `Unlocked` values. See
[Which lock entity to use](Feature-Entities-and-Devices#which-lock-entity-to-use).

## The fuel in litres never changes

<a id="fuel-litres-never-change"></a>

BMW's side, and not a fault. Some cars (a 530e plug-in hybrid, for one) send the
fuel in litres (`vehicle.drivetrain.fuelSystem.remainingFuel`) only with their
occasional Teleservice call, while the fuel level in percent
(`vehicle.drivetrain.fuelSystem.level`) arrives with every drive. The litres can
then sit unchanged for weeks. BMW's own CarData export shows the same old value,
stamped with the last Teleservice call.

BavarianData ignores litres that are more than a day older than the fuel level,
and litres the level has since moved 5 points away from (an X5 xDrive50e sent
its litres once in the morning, then only its level). The Fuel view then shows the level and finds refuels in it. Consumption between
refuels is worked out in litres, so on such a car it stays empty.

## The car can't be controlled

<a id="the-car-cant-be-controlled"></a>
**Read-only.** CarData cannot send commands, so this integration can't lock,
precondition, or otherwise control the car. Automations act on external devices
in response to the car's data — see [Events & blueprints](Feature-Automations).

## Does BavarianData work with a BMW motorcycle?

<a id="does-bavariandata-work-with-a-bmw-motorcycle"></a>
No. BMW's CarData guide says streaming is not available for **BMW Motorrad**. A
motorcycle can still be mapped to the account and pass setup, so its device would
simply stay empty. When the integration sees a motorcycle in the vehicle's basic
data, it raises a warning under **Settings → Repairs**: **"BMW motorcycles can't
stream their data"**. There is
nothing to fix on your side; remove the entry if the account has no car.
