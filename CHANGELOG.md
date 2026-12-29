# Changelog

All notable changes to BavarianData are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
A curated changelog is kept from v0.9.0-beta.6 onward and backfilled to the last
stable release (v0.8.1); releases before that used auto-generated notes.

## [Unreleased]

## [0.9.44-beta.1] - 2026-12-29

### Fixed
- **Battery health no longer loses a sample when you unplug after a scheduled
  charge.** When the car charged briefly at plug-in and then waited for its start
  time, the wait could be counted as charging time, so the battery looked too small
  and the charge was left out. Charges already recorded count again after the update,
  nothing to do. The charge's power curve now also drops to zero during the wait, for
  new charges. Thanks to @ivanvilches1976 (#574).

## [0.9.43] - 2026-12-27

Trips can be merged, separated and deleted, charges and refuels show what they cost per unit and how the car was driven since the last one, and a batch of fixes makes charge energy and battery health more reliable. Everything from the 0.9.43 betas is included.

### Added
- **Merge and delete trips.** **Edit** on the trips card lets you tick trips. Trips
  that follow one another can become one, such as a drive split by a short stop. You
  see the result before you confirm, and you can separate them again later. Deleting
  is for good and also corrects the monthly totals, the statistics and the export.
  Trips can't be merged when the car stood for more than 2 hours or was charged or
  refueled in between. New services: `merge_trips`, `separate_trip`, `delete_trips`.
- **A charge shows its price per kWh and the driving since the last charge.** Open a
  charge on the charging view for the price without fees, the distance, the electric
  car's consumption (from 50 km), and the outside temperature and average speed from
  your recorded trips. The temperature needs *Weather along the route* turned on.
  Thanks to @BTCDACH21 (D#579).
- **You can enter what a refuel cost.** Tap a refuel in the Fuel view and type the
  amount; it shows the approximate price per liter or gallon, with the temperature
  and speed of the stretch before it. Automations can use the new
  `set_refuel_cost` service.

### Changed
- **One Export button instead of CSV and Report**, on the trips and the charging
  view. It opens a small menu with the list (CSV) and the month report. On a phone or
  tablet it opens the share sheet, so you can save, mail or print the file, when Home
  Assistant is opened over https. Everywhere else the file is downloaded as before.
- **Battery health can use a charge that a restart interrupted**, if a wallbox meter is
  set, the charge carried on afterwards and its energy matches the meter within 2 %.
  This applies to charges recorded from this version on. Thanks to
  @ivanvilches1976 (#574).

### Fixed
- **A charge keeps the energy of the minutes around a restart**, when you have a
  wallbox meter set. BMW often repeats its old battery level right after Home
  Assistant restarts, so the gap counted as nothing. Grid energy was always right.
  Charges already in your history stay as they are.
- **A charge cut off by a long Home Assistant downtime keeps its last energy.** Without
  a wallbox meter, a charge could be saved with far too little, such as 1.5 kWh
  instead of 3.7, if Home Assistant stopped right after a new battery level and
  stayed off for more than an hour.
- **The start of a charge is counted when the car reports its charging power late.**
  Some cars say they are charging long before they say how fast (22 minutes on one
  320e). With a wallbox meter, that part now belongs to the charge's energy, so
  battery health no longer reads too low. Charges stored without their start are left
  out of battery health, so your sample count can go down once. Thanks to
  @ivanvilches1976 (#574).
- **Two charges less than 30 minutes apart keep both energies** when you fetch BMW's
  charging history. They were stored as one record with only one of the two figures,
  so monthly totals came out too low. Fetching the history again repairs affected
  charges within the period you fetch. Thanks to @stepas72 (#581).
- **Battery health no longer shows a wrong size when the car reports the wrong
  charging power.** A MINI Cooper SE's charges agreed on 21.4 kWh for a 28 kWh
  battery. The number is held back when more than half of the charges behind it can't
  be right for the size BMW reports. Thanks to @cro4711 (#585).
- **The wallbox meter drives the battery estimate on cars with a small battery too.** A
  plug-in hybrid with less than about 12 kWh, such as the 225xe, never learned from
  its home charges, so the estimate stood still while it charged and jumped at the
  end. Charges already in your history count. Thanks to @MBurchard (#592).
- **A drive to a garage without reception ends where the car parked.** It could end at
  the first position after setting off again, often "Unknown", so a drive to work was
  not counted as a commute and the arrival automation ran for the wrong place or not
  at all. Trips already in your history stay as they are.
- **The charge detail no longer blames Home Assistant for every restart.** It says "Home
  Assistant or BavarianData restarted during this charge": enabling or disabling an
  entity reloads just the integration. Thanks to @ivanvilches1976 (#574).

## [0.9.43-beta.8] - 2026-12-27

### Fixed
- **A drive to a garage without reception now ends where the car parked.** When the
  car sent no position while it stood, the drive could end at the first position
  after setting off again, often "Unknown". A drive to work was then not counted
  as a commute, and the arrival automation didn't run for the right place. Trips
  already in your history stay as they are.
- **A charge cut off by a long Home Assistant downtime keeps its last energy.** If
  Home Assistant stopped within half a minute of a new battery level and stayed off
  for more than an hour, the saved charge could show far too little energy, such as
  1.5 kWh instead of 3.7. It only happened without a wallbox meter.

## [0.9.43-beta.7] - 2026-12-27

### Fixed
- **The wallbox meter now drives the battery estimate on cars with a small battery
  too.** A plug-in hybrid with less than about 12 kWh, such as the 225xe, never
  learned from its home charges, so the estimated state of charge stood still
  while it charged and jumped at the end. Charges already in your history count,
  so it works right away once three of them qualify. Thanks to @MBurchard (#592).

## [0.9.43-beta.6] - 2026-12-26

### Fixed
- **A charge no longer loses the minutes around a restart** when you have a wallbox
  meter set. BMW often repeats its old battery level right after Home Assistant
  restarts, so the energy charged in the gap was counted as nothing. It now comes
  from what the meter counted. Grid energy was always right. Charges
  already in your history stay as they are.

## [0.9.43-beta.5] - 2026-12-26

### Fixed
- **Battery health no longer shows a wrong size when the car reports the wrong
  charging power.** A MINI Cooper SE's charges agreed on 21.4 kWh for a 28 kWh
  battery, close enough to BMW's figure to be shown after ten of them. The number
  is now held back when more than half of the charges behind it can't be right for
  the battery size BMW reports. Your sample count and the trend don't change.
  Thanks to @cro4711 (#585).

## [0.9.43-beta.4] - 2026-12-24

### Added
- **A charge now shows its price per kWh and the driving since the last charge.**
  Open a charge on the charging view for the price without fees, the distance,
  the electric car's consumption (from 50 km), and the outside temperature and
  average speed from your recorded trips. Temperature needs *Weather along the
  route* turned on. Thanks to @BTCDACH21 (D#579).
- **You can enter what a refuel cost.** Tap a refuel in the Fuel view and type the
  amount; it shows the approximate price per liter or gallon, with the temperature
  and speed of the stretch before it. Automations can use the new
  `set_refuel_cost` service.

## [0.9.43-beta.3] - 2026-12-24

### Fixed
- **The start of a charge is no longer missing when the car reports its charging
  power late.** Some cars say they are charging long before they say how fast (22
  minutes on one 320e). With a wallbox meter set, what it counted until then is
  now part of the charge's energy, so battery health no longer reads too low.
  Without a meter, a charge whose first power reading came after more than 5 % of
  its length is left out of battery health. Charges already
  stored without their start are left out too, so your sample count can go down
  once. With a meter, grid energy and cost were always right. Thanks to @ivanvilches1976 (#574).

## [0.9.43-beta.2] - 2026-12-24

### Fixed
- **Two charges less than 30 minutes apart no longer lose one charge's energy**
  when you fetch BMW's charging history. They were stored as one record that kept
  only one of the two energy figures, so monthly totals came out too low. Each
  now gets its own record. If the car reported no pause and was recorded as one
  charge, that record gets the energy of both. Fetching the history again repairs
  affected charges within the period you fetch. Thanks to @stepas72 (#581).

## [0.9.43-beta.1] - 2026-12-23

### Changed
- **Battery health can use a charge that a restart interrupted**, if a wallbox
  meter is set, the charge carried on afterwards and its energy matches the meter
  within 2 %. The meter counted through the gap, so nothing in it is a guess.
  This applies to charges recorded from this version on; charges already in your
  history stay as they were judged. Without a wallbox meter nothing changes.
  Thanks to @ivanvilches1976 (#574).

### Fixed
- **The charge detail no longer blames Home Assistant for every restart**. It now
  says "Home Assistant or BavarianData restarted during this charge": enabling or
  disabling an entity makes Home Assistant reload just the integration. Thanks to
  @ivanvilches1976 (#574).

## [0.9.42] - 2026-12-22

Promotes 0.9.42-beta.1 to beta.9. The charging and trips views can show any
period, one card can switch between cars, and charging records, battery health
and values fetched over REST are more accurate.

### Added
- **Any period on the charging and trips views** (beta.2). Tap the month under the
  header for **Year**, **Last 12 months**, **All time** or **Choose dates**; the
  arrows step a month or a year. The figures, the list and the CSV follow the
  period, and a period longer than about two months charts per month. The
  **Places** tab covers the same period as the sessions, and each place
  shows the energy charged there next to its visits. The printable report stays
  a month's. `get_driving_summary` and `export_history` take `from` / `to`
  dates for the same. Thanks to @ralphster1 (D#543).
- **Switch cars on the card** (beta.3). With two or more cars, turn on **Viewers can
  switch car** in the card editor (`car_switch: true`): a car picker sits at the
  top of the card, beside the view switcher on `view: all`, and each browser
  remembers the car picked last. Not on the glance, row and garage cards.
  Thanks to @ralphster1 (D#542).

### Changed
- **The *charging stopped* and *charging complete* events come 10 seconds later
  when the car reports a charge as finished** (beta.5). That leaves time for the
  final charge level, which some cars send just after the end (#552).
- **The fault memory sensor's state is the number of stored codes** (beta.6). The
  codes are in its `items` attribute, each with the address of the control unit
  that stored it, and BMW's totals are in `dtc_count` and
  `count_ecu_with_errors`. Before, the state was BMW's raw XML, or `unknown`
  once it passed Home Assistant's 255 characters. Thanks to @alexej-j (#555).

### Fixed
- **Charging cost per 100 km counts the same kilometers as the consumption** (beta.1).
  The month's first charge paid for kilometers driven before it, yet its cost
  was added in, so a month with few charges read far too high (11.36 instead of
  4.55 EUR per 100 km in one case). It is left out, and a battery that ends the
  month emptier or fuller than it started is counted at the month's price per
  kWh. The figure needs the battery size and two charges at least 50 km apart,
  like the consumption. This covers the efficiency view, the *Charging Cost per
  100 km* sensor, the trips' estimated cost and the month report; the month's
  total is unchanged. A first charge away from home, without a cost, no longer
  withholds the figure. Thanks to @os11k (#541).
- **A charge's end level is where the charge stopped** (beta.2). If the battery's
  level dipped in the two minutes before a charge is filed, as it often does
  after a fast charge, the record and the *charging stopped* event kept the
  lower figure.
- **A finished charge keeps the level it charged to** (beta.5). On a car that sleeps
  through its charge, the final level can arrive just after the word that the
  charge has ended. An i3 94's 33 → 100 % was filed as 33 → 33 with 0.555 kWh,
  and battery health never got its sample. Thanks to @Toffer39 (#552).
- **No more false 11 kW peak when a single-phase charge pauses or ends** (beta.9). Some
  cars report three phases a moment before their voltage drops to zero, and the
  new phase count was multiplied with the old voltage and current. Charging
  power waits until all three readings belong together. Charges already
  recorded keep their peak. Thanks to @ivanvilches1976 for the detailed
  histories (#574).
- **Battery health no longer loses a good charge when you unplug** (beta.9). Unplugging
  joins everything charged since you plugged in, and one short stretch with an
  estimated energy ruled out the whole session. The measured part counts if it
  covers 25 % or more by itself. This applies to new charges (#574).
- **A charge that carries on after a pause no longer counts as caught late** (beta.9).
  If the car sent its charge level only while charging, the second part was
  compared with the level before the first part, and battery health skipped
  it (#574).
- **A car set to miles no longer shows its odometer and range 1.6× too low
  after a REST fetch** (beta.4). BMW's REST answer sends the number as text, which
  skipped the conversion to km. Thanks to @alastairmccormack (#549).
- **A number from a REST fetch is stored as a number** (beta.4). Odometers, ranges,
  levels and lifetime counters came in as text after a fetch and as numbers
  from the stream. What Home Assistant shows doesn't change.
- **Equipment and upholstery names come in your language again** (beta.7). BMW moved
  its German configurator to a data source that doesn't know the Netherlands,
  Belgium, Luxembourg, Italy, the UK, Ireland, South Africa or Australia, so
  cars sold there got German or English names. The names are searched in Home
  Assistant's language first, then English, then the car's market's, then
  German. Older models are found at a nearby build date, and a regional Home
  Assistant language (`en-GB`, `pt-BR`) is no longer refused. After updating,
  every car drawn by the configurator fetches its names once by itself. None
  of this spends CarData quota. Thanks to @matthijsln for the thorough
  investigation (#570).
- **Trips of an electric car no longer show "0 L" of fuel.** Electric cars such
  as the i3s send tank fields too, and a trip built from the car's parking
  report took them at face value. Those trips and the
  `bavariandata_vehicle_report` event carry no fuel for an electric car, and
  trips already stored lose the figure after the update. Thanks to
  @BTCDACH21 (D#473).

## [0.9.42-beta.9] - 2026-12-22

### Fixed
- **No more false 11 kW peak when a single-phase charge pauses or ends.** Some
  cars report three phases a moment before their voltage drops to zero, and the
  new phase count was multiplied with the old voltage and current. Charging
  power now waits until all three readings belong together. Charges already
  recorded keep their peak. Thanks to @ivanvilches1976 for the detailed
  histories (#574).
- **Battery health no longer loses a good charge when you unplug.** Unplugging
  joins everything charged since you plugged in, and if one short stretch had an
  estimated energy, the whole session stopped counting. The measured part now
  still counts, if it covers 25 % or more by itself. This applies to charges
  from now on (#574).
- **A charge that carries on after a pause no longer counts as caught late.**
  If the car sent its charge level only while charging, the second part of a
  charge was compared with the level before the first part, and battery health
  skipped it (#574).

## [0.9.42-beta.8] - 2026-12-22

### Fixed
- **Cars drawn by BMW's configurator get the corrected option names by
  themselves.** Beta.7's better equipment and upholstery names only reached a
  car whose picture was drawn again. After updating, every configurator
  picture now fetches its names once more in the background, with no CarData
  quota (#570).

## [0.9.42-beta.7] - 2026-12-22

### Fixed
- **Equipment and upholstery names come in your language again.** BMW moved
  its German configurator to a new data source that doesn't know the
  Netherlands, Belgium, Luxembourg, Italy, the UK, Ireland, South Africa or
  Australia, so cars sold there got German names, or English with Home
  Assistant in English. The names are now searched by language: Home
  Assistant's first, then English, then the car's market's, then German, in
  every market and both of BMW's sources that name options in it. Older
  models that a market no longer lists at their build date are found at a
  nearby date, and a regional Home Assistant language (`en-GB`, `pt-BR`) is
  no longer refused. Nothing of this spends CarData quota. Thanks to
  @matthijsln for the thorough investigation (#570).

## [0.9.42-beta.6] - 2026-12-21

### Fixed
- **The fault memory shows its trouble codes instead of `unknown`.** BMW sends
  the fault memory as XML, not as the JSON its catalogue describes, and nine
  codes already make 363 characters. That is past Home Assistant's
  255-character limit for a state, so the sensor stayed `unknown` and the codes
  went nowhere. Its state is now the number of stored codes. The codes are in
  the `items` attribute, each with the address of the control unit that stored
  it, and BMW's totals are in `dtc_count` and `count_ecu_with_errors`. Thanks
  to @alexej-j (#555).

## [0.9.42-beta.5] - 2026-12-20

### Fixed
- **A finished charge keeps the level it charged to.** A car that sleeps
  through its charge sends the update that ends it one field at a time, and its
  final charge level can come just after the word that the charge has ended.
  The charge was filed on that word alone: an i3 94's 33 → 100 % was filed as
  33 → 33 with 0.555 kWh, so battery health never got its sample. A finished
  charge now waits 10 seconds for the rest of that update before it is filed,
  and the *charging stopped* and *charging complete* events come 10 seconds
  later. A level from the same update that arrives later still raises the
  record and its energy. The events keep what they said. Thanks to @Toffer39
  (#552).

## [0.9.42-beta.4] - 2026-12-20

### Fixed
- **A car set to miles no longer shows its odometer and range 1.6× too low
  after a REST fetch.** BMW's REST answer sends the number as text
  (`"21295.0"` with the unit `miles`), which skipped the conversion to km the
  stream's readings already got. Thanks to @alastairmccormack (#549).
- **A number from a REST fetch is stored as a number.** Odometers, ranges,
  levels and lifetime counters came in as text after a fetch and as numbers
  from the stream; every field with a unit is now a number either way. What
  Home Assistant shows doesn't change. Text that is no number (BMW's `-`,
  `INVALID`) stays as it was, and so do choice and text fields.

## [0.9.42-beta.3] - 2026-12-19

### Added
- **Switch cars on the card.** With two or more cars, turn on **Viewers can
  switch car** in the card editor (`car_switch: true`): a car picker sits at the
  top of the card, beside the view switcher on `view: all`, and each browser
  remembers the car picked last. Not on the glance, row and garage cards.
  Thanks to @ralphster1 (D#542).

## [0.9.42-beta.2] - 2026-12-19

### Added
- **Any period on the charging and trips views.** Tap the month under the
  header for **Year**, **Last 12 months**, **All time** or **Choose dates**; the
  arrows step a month or a year. The figures, the list and the CSV follow the
  period, and a period longer than about two months charts per month. The
  **Places** tab now covers the same period as the sessions, and each place
  shows the energy charged there next to its visits. The printable report stays
  a month's. `get_driving_summary` and `export_history` take `from` / `to`
  dates for the same. Thanks to @ralphster1 (D#543).

### Fixed
- **A charge's end level is where the charge stopped.** A charge is filed two
  minutes after it stops, in case it starts again. If the battery's level
  dipped in those two minutes, as it often does after a fast charge, the
  record and the *charging stopped* event kept the lower figure: a fast charge
  that reached 42 % was filed as 41 %. A later reading can still raise the end
  level, since BMW's last step sometimes arrives after the stop.

## [0.9.42-beta.1] - 2026-12-19

### Fixed
- **Charging cost per 100 km counts the same kilometers as the consumption.**
  The odometer is read when a charge ends, so the month's first charge paid for
  kilometers before the ones the figure divides by, yet its cost was added in:
  in a month with few charges that read far too high (charges of 9, 2 and 4 EUR
  over 132 km showed 11.36 instead of 4.55 per 100 km). It is now left out, and,
  as for the consumption, a battery that ends the month emptier or fuller than
  it started is counted at the month's price per kWh, so a month that ran on
  one big early charge doesn't read near zero instead. The figure now needs the
  battery size and two charges at least 50 km apart, like the consumption. It
  is the figure on the efficiency view, the *Charging Cost per 100 km* sensor,
  the trips' estimated cost and the month report; the month's total is
  unchanged. A first charge away from home, without a cost, no longer
  withholds it. Thanks to @os11k (#541).

## [0.9.41] - 2026-12-19

Electric consumption can now be shown as km/kWh or mi/kWh, the device page names
the car's head unit, and a plug-in hybrid's trips stop reading liters the car
has stopped sending.

### Added
- **Electric consumption in km/kWh or mi/kWh.** *Configure → Units* has a new
  *Electric consumption* choice beside *Fuel*: *Automatic* stays kWh per 100 km
  or mi, *km/kWh* and *mi/kWh* show how far one kWh takes the car. It applies to
  the card (trips, efficiency, the overview), the month report, Assist and
  BMW's *Average electric consumption* sensor, which Home Assistant can now
  convert as an energy-per-distance sensor. Display only: every consumption is
  still recorded in kWh/100 km, so switching changes no history. Recuperation
  and the cost per distance stay per 100 km or mi. Thanks to @derekPrivate
  (D#536).

### Changed
- **The car's device page shows the head unit under Hardware** (for example
  `MGU_02_L`). It used to show BMW's body type, which reads oddly there: a
  5 Series says "Touring", an i3s "Clubman". Thanks to @BTCDACH21 (D#473).

### Fixed
- **Trips and the tank no longer read liters the car stopped updating.** An
  X5 xDrive50e sent its liters once in the morning and then only its percentage: trips, vehicle reports and the Fuel view's tank kept
  reading 42 L while the level fell 30 points. Once the level moves 5 points
  away from the last liters reading, those liters no longer count: the tank
  size under *Car details* stands in, or there is no liters figure at all.
  Thanks to @kerzebrozzer (D#530).
- **A fast charge the car names only as it ends is filed as DC.** A car that
  sent its charging method (or BMW's reason for ending) only in the same
  message as the end of the charge had it ignored: the record had no AC/DC and
  the *interrupted* event no reason.
- **A charge cut by a restart keeps its last battery level.** When the last
  level reading arrived at the same moment Home Assistant stopped, and the
  restart came too late to resume the charge, the record ended on the reading
  before it.

## [0.9.41-beta.2] - 2026-12-18

### Added
- **Electric consumption in km/kWh or mi/kWh.** *Configure → Units* has a new
  *Electric consumption* choice beside *Fuel*: *Automatic* stays kWh per 100 km
  or mi, *km/kWh* and *mi/kWh* show how far one kWh takes the car. It applies to
  the card (trips, efficiency, the overview), the month report, Assist and
  BMW's *Average electric consumption* sensor, which Home Assistant can now
  convert as an energy-per-distance sensor. Display only: every consumption is
  still recorded in kWh/100 km, so switching changes no history. Recuperation
  and the cost per distance stay per 100 km or mi. Thanks to @derekPrivate
  (D#536).

## [0.9.41-beta.1] - 2026-12-18

### Fixed
- **Trips and the tank no longer read liters the car stopped updating.** The
  same X5 xDrive50e that hid a refuel sent its liters once in the morning and
  then only its percentage: trips, vehicle reports and the Fuel view's tank kept
  reading 42 L while the level fell 30 points. Once the level moves 5 points
  away from the last liters reading, those liters no longer count: the tank
  size under *Car details* stands in, or there is no liters figure at all.
  Thanks to @kerzebrozzer (D#530).
- **A fast charge the car names only as it ends is filed as DC.** A car that
  sent its charging method (or BMW's reason for ending) only in the same
  message as the end of the charge had it ignored: the record had no AC/DC and
  the *interrupted* event no reason.
- **A charge cut by a restart keeps its last battery level.** When the last
  level reading arrived at the same moment Home Assistant stopped, and the
  restart came too late to resume the charge, the record ended on the reading
  before it.

### Changed
- **The car's device page shows the head unit under Hardware** (for example
  `MGU_02_L`). It used to show BMW's body type, which reads oddly there: a
  5 Series says "Touring", an i3s "Clubman". Thanks to @BTCDACH21 (D#473).

## [0.9.40] - 2026-12-17

A small release of fixes: the Fuel view finds refuels it used to miss, the
average electric consumption no longer shows +1000, and removing an account
cleans up after itself.

### Fixed
- **Average electric consumption no longer shows +1000.** BMW's "no value"
  marker for it comes in both signs: after 0.9.39 stopped showing −1000, the
  same iX4 sent +1000. From 500 up the sensor now stays unknown too, and an
  install that shows +1000 clears it on the next restart. Thanks again to
  @ralphster1 (#521).
- **The Fuel view no longer misses refuels.** A car that sends both liters and
  a percentage had its refuels decided by the liters alone, and some cars send
  their liters only now and then: an X5 xDrive50e's stood at 42 L all day while
  its tank went from 40 % to 100 % at the pump, and the refuel was never
  listed. Now either one rising counts, and a refuel shows only what actually
  rose (no more "+0 L"). A refuel the car first reports more than 25 km from
  the pump counts too, a fill that arrives in steps is one refuel from the
  lowest level, and liters from the tank size you entered are never compared
  with the car's own. Refuels missed before this update stay missing. Thanks to
  @kerzebrozzer for the charts that showed it (discussion #530).
- **Removing an account leaves nothing of it in `.storage`.** The count of
  requests behind the API quota sensor stayed behind; it is now deleted with
  the account's history and other files.

## [0.9.39] - 2026-12-14

This release puts every card view behind one switcher (`view: all`), adds fuel
consumption in km/l, and stops saving the history from holding Home Assistant
up on a drive. It also fixes some thirty bugs, among them a Check Control
warning that stayed on after it was dealt with, an active trip shown while
charging after the stream had been off, and −1000 as average electric
consumption on some cars.

### Added
- **Fuel consumption in km/l** (#516, thanks @matthijsln): Configure → Units → Fuel has a new choice,
  **Liters, km/l**, which shows consumption as kilometers per liter in every
  card view, the trip list and the Units screen. Automatic never picks it.
- **All views in one card** (`view: all`, thanks @ralphster1 for the idea in
  #523): a switcher at the top of the card picks which view it shows, drawn
  exactly as that view's own card. Without a list it offers the car's usual
  views; **Views in the switcher** in the card editor picks and orders your own
  (`views:` in YAML). Each browser remembers the view last picked.

### Changed
- **Saving the history no longer holds Home Assistant up while you drive**.
  Every odometer reading, tank reading and charge snapshot rewrote the whole
  history file, every charge and trip with it: with *Record route* on, about
  half a second on Home Assistant's main loop each time, again and again on a
  motorway. Those few often-changing figures now go to a small file of their
  own (`bavariandata_<entry>_history_state`); the charges and trips are written
  only when they change. Nothing to do: the history file keeps a copy, so an
  older release still finds everything.
- **The API quota page names two more costs**. Re-authorizing, and finishing
  *Choose streamed data*, each spend one request to look for a car the account
  gained; *Picture source* with BMW CarData fetches each car's picture again on
  Submit.
- **You can check that a downloaded zip is the one this project built**. Each
  release's `bavariandata.zip` now carries a signed record of the workflow and
  commit it was built from; `gh attestation verify bavariandata.zip --repo
  JustChr/BavarianData` checks it. See *Reference → Checking a download*.

### Fixed
- **A restart no longer undoes the odometer log's spike repair**. When the
  log's first reading was a wrong, far too high one, a lower true reading is
  kept aside until the next day's confirms it. Every restart noted the stored
  charges' mileage into the log again, which dropped the reading kept aside,
  so the repair started over. The charges' mileage now only starts a log that
  is still empty, as it was meant to.
- **A charge first taken to be at home loses the house's figures when BMW
  places it elsewhere**. A car that sends no position has its charges filed
  as *Home, assumed*, with the wallbox meter, the house's energy mix and the
  home tariff. When BMW's charging history later showed the charge at a public
  charger, the place changed but all three stayed. Now BMW's energy figure
  replaces the meter's, and the mix and the tariff cost are dropped, as for any
  charge away from home. A cost you entered stays.
- **A plug-in with one unpriced run says how much went unpriced**. When the
  runs of one plug-in are combined and one of them had no price (the tariff
  was unknown then), the cost was marked partial but its unpriced energy left
  that run out.
- **With the charging history off, evcc hears that a fast charge is away from
  home**. For a car that sends no position, a DC charge counts as *location
  unknown*, not home. That rule ran only while a charge was being recorded, so
  with the history off the MQTT bridge told evcc the car was charging at home.
- **Readings that arrive while a trip's address is looked up stay out of it**.
  With an address lookup on, a trip closed after the car stood still read its
  odometer and charge level only once the address had come back, so a drive
  that began in that moment counted its first kilometers and its charge level
  to the trip before.
- **Older trips no longer wait behind trips Open-Meteo can't answer for**. With
  *Weather along the route* on, older trips get their weather a few at a time.
  When the first ones got no answer, the same ones were asked first every time
  and the rest never got their turn. They are now asked again a day later, and
  each new trip takes the filling-in up again rather than the next restart.
- **Re-adding an account through the guided setup keeps your data groups**. It
  recorded only the default groups it had just switched on, so groups you had
  added under *Choose streamed data* dropped out of the integration's list,
  though BMW kept streaming them.
- **Configure offers every car on the account, also one that hasn't sent
  anything since the restart**. The screens with a car's own settings counted
  only the cars heard from since Home Assistant started, so on a two-car
  account one silent car meant no car picker and settings saved for all cars.
  The evcc setup text, the bridge's clean-up and *Picture source* counted the
  same way.
- **The car's picture is back right after a restart**. It waited for the car's
  first reading, though the picture is kept and needs nothing from the car.
- **The configurator's pictures of a removed car stay removed**. A drawing still
  under way when the car was deleted wrote its files back, and two drawings of
  one car at the same time could fail on each other's files.
- **Removing the integration removes the dashboard card's resource and the
  account's repairs**. The card stayed in the dashboards' resource list,
  pointing at a file Home Assistant no longer serves after a restart, and the
  repairs about single cars stayed under *Settings → Repairs*.
- **A number field BMW sends as text shows as unknown**. A sensor with a unit
  that got a word such as `INVALID` was refused by Home Assistant, which logged
  an error and kept the old value.
- **A long charging history counts every page against the 50 requests**.
  `fetch_charging_history` and `fetch_location_charging_settings` follow BMW's
  pages, each its own request, but counted only one, so BMW could refuse
  requests while the quota sensor still showed some left.
- **Stopping the stream no longer holds Home Assistant up for a moment**. The
  stop waited for the MQTT client's thread on Home Assistant's main loop.
- **A data container BMW keeps losing is made again once per run, not at every
  refresh**. The rule existed, but what it remembered was forgotten after each
  request, so each daily refresh could spend three more requests on it.
- **The coverage check follows a new data selection at once**. After *Choose
  streamed data* it went on expecting the old groups until Home Assistant
  restarted.
- **`get_charging_sessions` and `get_trips` take a `limit` with a decimal
  point**. A number field's `5.0` was refused as not a whole number.
- **Spritmonitor: a vehicle removed on Spritmonitor no longer holds every
  charge back**. When the Spritmonitor vehicle picked under *Configure → Share
  live data → Spritmonitor* was deleted, each charge was retried hourly for good
  and the log said Spritmonitor would take it within the hour. It now says to
  pick the vehicle again, as it already did when the vehicle was gone before the
  first charge, and the charges wait until you do.
- **Spritmonitor: a refused first charge no longer costs the next one its
  charge level**. When Spritmonitor refused the first charge sent to an empty
  logbook, the next charge went out as an ordinary entry, which Spritmonitor
  files without its charge level. The next charge now starts the logbook.
- **Sensors update on Home Assistant's main loop**. About twenty of the
  integration's own sensors (the charge estimate, time to target, the month
  totals, Real Range, the mileage allowance, the tires and others) were updated
  on a worker thread at each reading, heartbeat or midnight, reading the
  integration's state while it changed. Nothing you would have seen in
  practice; now they all update where Home Assistant expects them to.
- **A charge Home Assistant restarted through no longer bills its first half
  minute twice**. With a wallbox meter, what the meter counted during the
  restart is booked as energy of unknown price; the first moment after it was
  billed again from the car's power, about 0.06 kWh at 7 kW, in the cost and
  the energy mix.
- **The service calendar no longer fails for a car that hardly moves**. A
  service item given only as a distance is projected from your driving; at a
  pace of a kilometre in three months, a long distance landed past the year
  9999 and the calendar raised an error. Such an item gets no event, as one
  without any pace.
- **Reloading the integration stops the BMW stream before it saves**. A
  message that arrived while the trips and charges were being saved could open
  them again, with nothing left to save it.
- **A token renewal without the stream's token no longer asks you to log in
  again**. When BMW renewed the login but left out the token the data stream
  logs in with, the integration threw the new tokens away and asked you to
  authorize again. It now keeps them, the stream carries on with its token,
  and the renewal is tried again a few minutes later.
- **The statistics follow a change to an older charge**. Setting a charge's
  cost by hand (`set_charge_cost`), or an older record being completed later,
  left the long-term statistics as they were until the next new charge or trip.
  They are now rebuilt whenever what they show changes, also when the home zone
  is renamed.
- **A car in two BMW accounts triggers its automations once**. The device
  triggers ran once for each account; they now follow the first loaded account
  that has the car, and the other takes over when that one is unloaded. Assist
  lists such a car once and reads its history from that same account, and a
  service call naming the car no longer picks an account that isn't loaded.
- **A "for N minutes" trigger saved while its situation is already going on
  still fires**. An automation saved, or reloaded, while the car stood unlocked
  (or plugged in and not charging, or with a window open) waited for the
  situation to start again. It now waits out the rest of its time. A situation
  that has already lasted that long doesn't fire again.
- **Screen readers now say what the card's charts show**. The monthly bars,
  the charging power curves and the battery-health ring and trend were
  announced only as "image". Each now reads out its figures (a month's bars as
  "07 16.4, 08 17, 09 18.2 (kWh/100 km)", a power curve with its peak).
- **Reconnecting after a gap no longer starts a trip that is long over**. When
  the stream was off while the car drove (a Data Selection reset, say), the
  catch-up on reconnecting put the car where it had parked since. The trip
  detection read that jump as a drive happening right now: it showed an
  active trip for about half an hour, even while charging, then stored a trip
  with no duration. BMW's stored copy now only says where the car is parked,
  and the next drive starts from there. Thanks to @ralphster1 for the
  report (#518).
- **The card no longer shows the minimum charge level as the target**. A car
  that reports its minimum charge level but no target (an iX4 in #519) showed
  *Target 20 %* whatever was set in the car. The card now takes only the real
  target, and shows none when the car doesn't report it. Thanks to
  @ralphster1 (#519).
- **Average electric consumption no longer shows −1000**. Some cars (an iX4
  in #521) send BMW's "no value" marker, about −1000, for their average
  electric consumption. The sensor now stays unknown until the car sends a
  real value, and an install that already shows −1000 clears it on the next
  restart. Thanks to @ralphster1 for the report (#521).
- **A Check Control warning stays cleared once it is dealt with.** When the
  car has no messages left, BMW's daily answer sends the list as *null*. Since
  0.9.34 the check that keeps a REST answer from undoing the stream dropped
  that null, so a topped-up washer fluid warning stayed on the sensor and the
  card. The daily refresh after a drive clears it now. Thanks to @r1bozyme for
  the report and its cause (#525).

## [0.9.39-beta.4] - 2026-12-14

### Added
- **All views in one card** (`view: all`, thanks @ralphster1 for the idea in
  #523): a switcher at the top of the card picks which view it shows, drawn
  exactly as that view's own card. Without a list it offers the car's usual
  views; **Views in the switcher** in the card editor picks and orders your own
  (`views:` in YAML). Each browser remembers the view last picked.

## [0.9.39-beta.3] - 2026-12-14

### Fixed
- **Average electric consumption no longer shows −1000.** Some cars (an iX4
  in #521) send BMW's "no value" marker, about −1000, for their average
  electric consumption. The sensor now stays unknown until the car sends a
  real value, and an install that already shows −1000 clears it on the next
  restart. Thanks to @ralphster1 for the report (#521).

## [0.9.39-beta.2] - 2026-12-14

### Fixed
- **Reconnecting after a gap no longer starts a trip that is long over.** When
  the stream was off while the car drove (a Data Selection reset, say), the
  catch-up on reconnecting put the car where it had parked since. The trip
  detection read that jump as a drive happening right now: it showed an
  active trip for about half an hour, even while charging, then stored a trip
  with no duration. BMW's stored copy now only says where the car is parked,
  and the next drive starts from there. Thanks to @ralphster1 for the
  report (#518).
- **The card no longer shows the minimum charge level as the target.** A car
  that reports its minimum charge level but no target (an iX4 in #519) showed
  *Target 20 %* whatever was set in the car. The card now takes only the real
  target, and shows none when the car doesn't report it. Thanks to
  @ralphster1 (#519).

### Added
- **Fuel consumption in km/l** (#516, thanks @matthijsln): Configure → Units → Fuel has a new choice,
  **Liters, km/l**, which shows consumption as kilometers per liter in every
  card view, the trip list and the Units screen. Automatic never picks it.

## [0.9.39-beta.1] - 2026-12-13

### Fixed
- **A restart no longer undoes the odometer log's spike repair.** When the
  log's first reading was a wrong, far too high one, a lower true reading is
  kept aside until the next day's confirms it. Every restart noted the stored
  charges' mileage into the log again, which dropped the reading kept aside,
  so the repair started over. The charges' mileage now only starts a log that
  is still empty, as it was meant to.
- **A charge first taken to be at home loses the house's figures when BMW
  places it elsewhere.** A car that sends no position has its charges filed
  as *Home, assumed*, with the wallbox meter, the house's energy mix and the
  home tariff. When BMW's charging history later showed the charge at a public
  charger, the place changed but all three stayed. Now BMW's energy figure
  replaces the meter's, and the mix and the tariff cost are dropped, as for any
  charge away from home. A cost you entered stays.
- **A plug-in with one unpriced run says how much went unpriced.** When the
  runs of one plug-in are combined and one of them had no price (the tariff
  was unknown then), the cost was marked partial but its unpriced energy left
  that run out.
- **With the charging history off, evcc hears that a fast charge is away from
  home.** For a car that sends no position, a DC charge counts as *location
  unknown*, not home. That rule ran only while a charge was being recorded, so
  with the history off the MQTT bridge told evcc the car was charging at home.
- **Readings that arrive while a trip's address is looked up stay out of it.**
  With an address lookup on, a trip closed after the car stood still read its
  odometer and charge level only once the address had come back, so a drive
  that began in that moment counted its first kilometers and its charge level
  to the trip before.
- **Older trips no longer wait behind trips Open-Meteo can't answer for.** With
  *Weather along the route* on, older trips get their weather a few at a time.
  When the first ones got no answer, the same ones were asked first every time
  and the rest never got their turn. They are now asked again a day later, and
  each new trip takes the filling-in up again rather than the next restart.
- **Re-adding an account through the guided setup keeps your data groups.** It
  recorded only the default groups it had just switched on, so groups you had
  added under *Choose streamed data* dropped out of the integration's list,
  though BMW kept streaming them.
- **Configure offers every car on the account, also one that hasn't sent
  anything since the restart.** The screens with a car's own settings counted
  only the cars heard from since Home Assistant started, so on a two-car
  account one silent car meant no car picker and settings saved for all cars.
  The evcc setup text, the bridge's clean-up and *Picture source* counted the
  same way.
- **The car's picture is back right after a restart.** It waited for the car's
  first reading, though the picture is kept and needs nothing from the car.
- **The configurator's pictures of a removed car stay removed.** A drawing still
  under way when the car was deleted wrote its files back, and two drawings of
  one car at the same time could fail on each other's files.
- **Removing the integration removes the dashboard card's resource and the
  account's repairs.** The card stayed in the dashboards' resource list,
  pointing at a file Home Assistant no longer serves after a restart, and the
  repairs about single cars stayed under *Settings → Repairs*.
- **A number field BMW sends as text shows as unknown.** A sensor with a unit
  that got a word such as `INVALID` was refused by Home Assistant, which logged
  an error and kept the old value.
- **A long charging history counts every page against the 50 requests.**
  `fetch_charging_history` and `fetch_location_charging_settings` follow BMW's
  pages, each its own request, but counted only one, so BMW could refuse
  requests while the quota sensor still showed some left.
- **Stopping the stream no longer holds Home Assistant up for a moment.** The
  stop waited for the MQTT client's thread on Home Assistant's main loop.
- **A data container BMW keeps losing is made again once per run, not at every
  refresh.** The rule existed, but what it remembered was forgotten after each
  request, so each daily refresh could spend three more requests on it.
- **The coverage check follows a new data selection at once.** After *Choose
  streamed data* it went on expecting the old groups until Home Assistant
  restarted.
- **`get_charging_sessions` and `get_trips` take a `limit` with a decimal
  point.** A number field's `5.0` was refused as not a whole number.
- **Spritmonitor: a vehicle removed on Spritmonitor no longer holds every
  charge back.** When the Spritmonitor vehicle picked under *Configure → Share
  live data → Spritmonitor* was deleted, each charge was retried hourly for good
  and the log said Spritmonitor would take it within the hour. It now says to
  pick the vehicle again, as it already did when the vehicle was gone before the
  first charge, and the charges wait until you do.
- **Spritmonitor: a refused first charge no longer costs the next one its
  charge level.** When Spritmonitor refused the first charge sent to an empty
  logbook, the next charge went out as an ordinary entry, which Spritmonitor
  files without its charge level. The next charge now starts the logbook.
- **Sensors update on Home Assistant's main loop.** About twenty of the
  integration's own sensors (the charge estimate, time to target, the month
  totals, Real Range, the mileage allowance, the tires and others) were updated
  on a worker thread at each reading, heartbeat or midnight, reading the
  integration's state while it changed. Nothing you would have seen in
  practice; now they all update where Home Assistant expects them to.
- **A charge Home Assistant restarted through no longer bills its first half
  minute twice.** With a wallbox meter, what the meter counted during the
  restart is booked as energy of unknown price; the first moment after it was
  billed again from the car's power, about 0.06 kWh at 7 kW, in the cost and
  the energy mix.
- **The service calendar no longer fails for a car that hardly moves.** A
  service item given only as a distance is projected from your driving; at a
  pace of a kilometre in three months, a long distance landed past the year
  9999 and the calendar raised an error. Such an item gets no event, as one
  without any pace.
- **Reloading the integration stops the BMW stream before it saves.** A
  message that arrived while the trips and charges were being saved could open
  them again, with nothing left to save it.
- **A token renewal without the stream's token no longer asks you to log in
  again.** When BMW renewed the login but left out the token the data stream
  logs in with, the integration threw the new tokens away and asked you to
  authorize again. It now keeps them, the stream carries on with its token,
  and the renewal is tried again a few minutes later.
- **The statistics follow a change to an older charge.** Setting a charge's
  cost by hand (`set_charge_cost`), or an older record being completed later,
  left the long-term statistics as they were until the next new charge or trip.
  They are now rebuilt whenever what they show changes, also when the home zone
  is renamed.
- **A car in two BMW accounts triggers its automations once.** The device
  triggers ran once for each account; they now follow the first loaded account
  that has the car, and the other takes over when that one is unloaded. Assist
  lists such a car once and reads its history from that same account, and a
  service call naming the car no longer picks an account that isn't loaded.
- **A "for N minutes" trigger saved while its situation is already going on
  still fires.** An automation saved, or reloaded, while the car stood unlocked
  (or plugged in and not charging, or with a window open) waited for the
  situation to start again. It now waits out the rest of its time. A situation
  that has already lasted that long doesn't fire again.
- **Screen readers now say what the card's charts show.** The monthly bars,
  the charging power curves and the battery-health ring and trend were
  announced only as "image". Each now reads out its figures (a month's bars as
  "07 16.4, 08 17, 09 18.2 (kWh/100 km)", a power curve with its peak).

### Changed
- **Saving the history no longer holds Home Assistant up while you drive.**
  Every odometer reading, tank reading and charge snapshot rewrote the whole
  history file, every charge and trip with it: with *Record route* on, about
  half a second on Home Assistant's main loop each time, again and again on a
  motorway. Those few often-changing figures now go to a small file of their
  own (`bavariandata_<entry>_history_state`); the charges and trips are written
  only when they change. Nothing to do: the history file keeps a copy, so an
  older release still finds everything.
- **The API quota page names two more costs.** Re-authorizing, and finishing
  *Choose streamed data*, each spend one request to look for a car the account
  gained; *Picture source* with BMW CarData fetches each car's picture again on
  Submit.
- **You can check that a downloaded zip is the one this project built.** Each
  release's `bavariandata.zip` now carries a signed record of the workflow and
  commit it was built from; `gh attestation verify bavariandata.zip --repo
  JustChr/BavarianData` checks it. See *Reference → Checking a download*.

## [0.9.38] - 2026-12-11

This release adds a Spritmonitor.de charging log, makes the estimated charge
level and time to target follow a home charge much more closely, and draws the
configurator's 360° spin sharper while using far less memory in the browser.
Charges imported from BMW's history now land in the hours the car actually
charged.

### Added
- **Spritmonitor charging log.** *Configure → Share live data → Spritmonitor
  (charging log)* adds each charge to your vehicle on Spritmonitor.de seconds
  after the cable comes out: one entry per plug-in with the date, odometer,
  energy (the wallbox meter's or BMW's figure when there is one, marked as
  such, otherwise the battery-side figure), the charge level at the end, AC or
  DC, power, duration and cost. Off by default, per car, with an API token from
  Spritmonitor and the Spritmonitor vehicle picked from your account. Only
  charges that end after switching on are sent, each once; a charge that was
  only the car warming itself up is left out, and one seen only in part goes
  without its charge level, so it gets no consumption of its own. When
  Spritmonitor can't take a charge, the log says why once and the charge goes
  out on its own later; a revoked token is reported as such. Free, and no API
  quota. See
  [Spritmonitor](https://github.com/JustChr/BavarianData/wiki/Feature-Spritmonitor).
  Thanks to @FundF, the makers of Spritmonitor (#462).

### Changed
- **A car added later is not published to your MQTT broker until you say so.**
  On an account with one car, *Publish this car for evcc* and *Share this car's
  whole stream* applied to the whole account, so a second car added to your BMW
  account later went straight onto the broker, VIN in the topic. Both switches
  now belong to each car, as ABRP's already do. The cars you have keep exactly
  what they had: the switches are moved onto them once, on the first start.
- **Removing the price source removes the cost sensors.** *Charging cost (this
  month)*, *(last session)* and *per 100 km* are only made once a price source
  is set, but they stayed behind, at their last value, when it was removed.
  They now go with it, and come back when you set a price again (after a
  restart).
- **The configurator's 360° spin is sharper and much lighter on the browser.**
  It is drawn at double the resolution (1280×720) and saved as AVIF instead of
  WebP, which keeps thin colored lines such as the tail lights at full
  strength. The card decodes only the frame on screen (4 MB) instead of the
  whole spin (130 MB), which matters on a phone, and fades the car in once it
  is ready instead of jumping from the still picture to the angle you left it
  at. A car BMW draws the same with its lights on gets one spin, not two
  identical ones. Your car is redrawn once in the background after the update.
  AVIF needs Safari 16 or newer on Apple devices (2022); every other current
  browser supports it. Thanks to @matthijsln (#482, #487).
- **Preconditioning on the cable no longer counts as charging.** While the car
  says it is heating or cooling itself, the estimated charge level holds (for
  at most 45 minutes), and the charging speed and time to target show as
  unknown, so the card shows BMW's own figure. The estimate used to climb
  almost a point while BMW's own reading fell.

### Fixed
- **The estimated charge level follows BMW's readings closely during a home
  charge.** With a wallbox meter it used to drift: a reading BMW sent a second
  after the meter's count was ignored, so the estimate ran up to two points
  ahead and stopped at the target before the car did; and each repeat of the
  same whole percent set it back and dropped what the meter had counted. BMW
  rounds down, so a 65 means 65.0 to 65.99: an estimate inside that now keeps
  counting, one outside moves a quarter point into it, never past the charge
  target, and a repeat of the value BMW already sent changes nothing. Tested
  against the maintainer's last seven home charges.
- **The time to the charge target follows a change in charging power within a
  minute.** At home it is worked out from the wallbox meter's rate over five
  minutes, so after the car switched from one phase to three it kept the old
  answer for five more minutes: about 300 minutes, when 130 was right.
- **Charges imported from BMW's history land in the hours the car charged**
  (#484, thanks @frostfuzz). A price-optimised or scheduled charge plugged in
  at 15:00 that charged from midnight was spread over every hour the cable was
  in, so the Energy dashboard showed the car drawing more on some days than the
  whole house did. BMW's charging blocks now become the charge's runs: the kWh
  go into the hours it charged, the wait counts as paused, and the power curve
  drops to zero across it. Charges imported before this heal the next time
  **Fetch charging history** covers them.
- **Battery health no longer reads over 100 % when the car sends the wrong
  battery size.** Some cars report a size when new that isn't their usable one:
  an i3s 120Ah sends 36.7 kWh where BMW publishes 37.9, so a healthy pack read
  101 %. *Configure → Your car → Car details* now shows the battery size for
  every car with a battery, filled in with the car's own figure, and a size you
  enter there wins. Empty the field to go back to the car's. Thanks to
  @BTCDACH21 for the report (#472).
- **The 360° spin no longer downloads again on every dashboard switch.** The
  card signed the picture anew each time, and a new signature is a new address
  the browser had never cached. It now keeps one signature per picture for a
  day, shared by every card and kept across reloads, and swaps the picture in
  only once it has loaded. After dark the day picture no longer flashes before
  the night scene. A picture that failed to load, for example while Home
  Assistant restarted, is tried again after a minute instead of staying away
  until the page is reloaded. Thanks to @matthijsln (#470).
- **A charge that ran through a restart shows all its energy in the solar/grid
  mix.** What the wallbox counted while Home Assistant was down reached the
  charge's total and its cost (as unpriced), but not the mix, which then came
  up short. It now counts there as *unknown*, since nothing watched the house
  meanwhile.
- **Closing the sign-in request no longer silences the next one.** When BMW
  refused the login and you closed Home Assistant's *Reauthenticate* dialog
  without signing in, the integration kept waiting for that dialog. If BMW
  refused the login again, no new request appeared until Home Assistant
  restarted, and the cars stayed unavailable without saying why.
- **A data container BMW forgot is made again.** When BMW no longer knew the
  container the integration reads from (`CU-105`), every fetch failed until you
  ran *Reset data container*. The integration now makes a new one by itself.
- **First setup looks for your cars again after a lost request.** If the
  request for the account's cars got lost to the network, a BMW server error,
  BMW asking to slow down or a spent quota, the integration treated the
  account as having no cars and never asked again. It now asks again on the
  next start.
- **One damaged record no longer stops the integration from starting.** If a
  single stored trip or charge couldn't be read, the whole account failed to
  set up. That record is now left out and logged, and the rest of the history
  loads.
- **Going back to an older version no longer wipes the history a newer one
  wrote.** The older version read nothing from it, as intended, but then saved
  its own empty history over it. It now leaves the file alone, so updating
  again finds everything.
- **Weather along a trip is no longer written after the integration
  stopped.** A lookup's retry could still run after a reload or restart and
  write to the history the integration had already closed.

## [0.9.38-beta.9] - 2026-12-11

### Changed
- **The configurator spin takes far less memory in the browser.** The card
  now decodes only the frame on screen (4 MB) instead of holding the whole
  spin decoded (130 MB), and shows it about as quickly; on a phone that
  matters. Home Assistant draws the spin one frame at a time and keeps its 36
  frames in one file, which takes a little less memory than the sprite sheets
  did. The car no longer shows the still picture first and then jumps to the
  angle you left it at: it fades in once it is ready. Your car is redrawn once
  in the background after the update. Thanks to @matthijsln.

### Fixed
- **Charges imported from BMW's history land in the hours the car charged**
  (#484, thanks @frostfuzz). A price-optimised or scheduled charge plugged in
  at 15:00 that charged from midnight was spread over every hour the cable was
  in, so the Energy dashboard showed the car drawing more on some days than the
  whole house did. BMW's charging blocks now become the charge's runs: the kWh
  go into the hours it charged, the wait counts as paused, and the power curve
  drops to zero across it. Charges imported before this heal the next time
  **Fetch charging history** covers them.

## [0.9.38-beta.8] - 2026-12-11

### Fixed
- **A new reading from BMW corrects the estimate only where it disagrees.** BMW
  rounds down, so a 65 means 65.0 to 65.99: an estimate inside that keeps
  counting, and one outside moves a quarter point into it (65.75 from above,
  65.25 from below), never past the charge target. A repeat of the value BMW
  already sent changes nothing, even one sent long after it stopped being true.
  Tested against the maintainer's last seven home charges, this predicted BMW's
  next reading better than taking each reading as it comes.
- **Preconditioning on the cable no longer counts as charging.** While the car
  says it is heating or cooling itself, the wallbox meter's energy goes into
  that, not the battery: the estimated charge level holds (for at most 45
  minutes). It used to climb almost a point while BMW's own reading fell.

## [0.9.38-beta.7] - 2026-12-10

### Fixed
- **The time to the charge target follows a change in charging power within a
  minute.** At home it is worked out from the wallbox meter's rate over five
  minutes, so after the car switched from one phase to three it kept the old
  answer for five more minutes: about 300 minutes, when 130 was right. A step
  in the charging power now starts the measurement again, and one minute at the
  new power is enough.
- **The estimated charge level no longer falls back each time BMW repeats the
  same percentage.** BMW sends the charge level in whole percent and repeats it
  with most messages. Each repeat set the estimate back to that whole number
  (64.17 to 64.0, again and again) and dropped what the wallbox meter had
  counted, so it ran behind. An estimate that already agrees with the reading
  (64.0 to 64.99 for a 64) now keeps counting; a reading it disagrees with
  still wins.
- **A car BMW draws the same with its lights on really gets one spin now.**
  0.9.38-beta.5 meant to leave out the identical lights-on spin, but compared
  the first frames byte for byte, and BMW stamps every picture with the moment
  it drew it, so they never matched. The frames' pixels are compared instead.
  Thanks to @matthijsln (#482).

## [0.9.38-beta.6] - 2026-12-10

### Fixed
- **The configurator picture comes back by itself after a restart.** A
  picture that failed to load once, for example while Home Assistant
  restarted, stayed away until the page was reloaded, so a dashboard on a
  wall tablet lost its spin for good. It is now tried again after a minute.
- **A charge reaches Spritmonitor when it is over, even if the car went
  straight back on the cable.** Plugged back in while the last part of a
  charge was still being closed, the charge counted as part of the new
  plug-in and waited for the next unplug, which could be days later.
- **A Spritmonitor token you revoked is reported as the token.** For a charge
  with a cost, the log blamed Spritmonitor's currency list and tried again
  every hour. It now says the token was refused, once, and checks again
  every six hours, as it already did when an entry was refused.
- **The first charge in an empty Spritmonitor logbook waits until
  Spritmonitor can say the logbook is empty.** Sent without that answer, it
  went in as an ordinary entry, which Spritmonitor files as invalid and
  without its charge level.
- **A car you remove stays out of the Spritmonitor list.** Removing a car or
  the integration in the second after a charge was sent could write that
  car's list of sent charges back.
- **A data container BMW still serves is no longer rebuilt.** On an account
  with two cars, BMW refusing one car (CU-105) was taken as a lost container:
  it was deleted and made again on every fetch, spending requests.
- **A throttled first lookup no longer leaves the account without cars.**
  When BMW answered the very first car lookup with "too many requests" (HTTP
  429), the setup counted it as an account with no cars and never asked
  again. It now asks again at the next start, as after a server error.
- A failed sign-in started from *Configure* no longer makes a sign-in Home
  Assistant opened by itself go unnoticed.

## [0.9.38-beta.5] - 2026-12-10

### Changed
- **The configurator picture is sharp on high-density screens.** The 360°
  spin is now double the resolution (1280×720), and saved as AVIF instead of
  WebP, which keeps thin colored lines such as the tail lights at full
  strength. Drawing it takes about as much memory as before: the spin is kept
  in four sheets of nine frames, each the size the whole spin used to be. A car
  BMW draws the same with its lights on no longer gets a second, identical
  spin. Your car is redrawn once in the background after the update.  
  AVIF needs Safari 16 or newer on Apple devices (2022); every other current
  browser supports it. Thanks to @matthijsln.

## [0.9.38-beta.4] - 2026-12-09

### Fixed
- **The charge estimate follows the car's own level again while the wallbox
  meter drives it.** BMW often sends one moment as two messages, a second
  apart; the second one's level then looked older than what the meter had
  already counted and was ignored. Every reading of a home charge could go
  that way, so the estimate drifted up to two points ahead of the car and
  stopped at the charge target before the car got there. A reading is now
  taken unless it is clearly old (more than 10 seconds behind the meter), as a
  re-sent value after a reconnect is.
- **A finished charge reaches Spritmonitor seconds after the unplug, not up
  to an hour later.** Unplugging only prompted the send when the plug-in had
  charged in more than one go; a plain single charge waited for the hourly
  retry. Thanks to @FundF for tracing it with us.
- **A charge unplugged in the minute its last top-up stopped goes to
  Spritmonitor whole.** The plug-in was closed at the unplug, before that last
  part had been added to the charge, so a look in between could file the
  charge without it, and the rest never followed.
- **A charge that waits to go to Spritmonitor now says why in the log.** When
  Spritmonitor didn't answer, answered with an error, or its list of
  currencies couldn't be read, the charge waited for the hourly retry without
  a word. The log now says so once per outage, with the reason; it goes out
  on its own once Spritmonitor answers. With debug logging on, each look also
  says which charges are due, or why the newest ones aren't (cable still in,
  already sent, before Spritmonitor was switched on, no odometer). Thanks to
  @FundF for the idea.

## [0.9.38-beta.3] - 2026-12-09

### Fixed
- **Battery health no longer reads over 100 % when the car sends the wrong
  battery size.** Some cars report a size when new that isn't their usable
  one: an i3s 120Ah sends 36.7 kWh where BMW publishes 37.9, so a healthy pack
  read 101 %. *Configure → Your car → Car details* now shows the battery size
  for every car with a battery, filled in with the car's own figure, and a size
  you enter there wins. Empty the field to go back to the car's. Thanks to
  @BTCDACH21 for the report (#472).
- **The 360° spin no longer downloads again on every dashboard switch.** The
  card signed the picture anew each time, and a new signature is a new address
  the browser had never cached. It now keeps one signature per picture for a
  day, shared by every card and kept across reloads, and swaps the picture in
  only once it has loaded. After dark the day picture no longer flashes before
  the night scene: the dark backdrop waits on its own. Thanks to
  @matthijsln (#470).

## [0.9.38-beta.2] - 2026-12-08

### Added
- **Spritmonitor charging log.** *Configure → Share live data → Spritmonitor
  (charging log)* adds each charge to your vehicle on Spritmonitor.de once the
  cable is out: one entry per plug-in with the date, odometer, energy (the
  wallbox meter's or BMW's figure when there is one, marked as such, otherwise
  the battery-side figure), the charge level at the end, AC or DC, power,
  duration and cost. Off by default, per car, with an API token from
  Spritmonitor and the Spritmonitor vehicle picked from your account. Only
  charges that end after switching on are sent, each once; a charge that was
  only the car warming itself up is left out, and one seen only in part goes
  without its charge level, so it gets no consumption of its own. Free, and no
  API quota. See
  [Spritmonitor](https://github.com/JustChr/BavarianData/wiki/Feature-Spritmonitor).
  Thanks to @FundF, the makers of Spritmonitor (#462).

## [0.9.38-beta.1] - 2026-12-08

### Changed
- **A car added later is not published to your MQTT broker until you say so:**
  on an account with one car, *Publish this car for evcc* and *Share this car's
  whole stream* applied to the whole account, so a second car added to your BMW
  account later went straight onto the broker, VIN in the topic. Both switches
  now belong to each car, as ABRP's already do. The cars you have keep exactly
  what they had: the switches are moved onto them once, on the first start.
- **Removing the price source removes the cost sensors:** *Charging cost (this
  month)*, *(last session)* and *per 100 km* are only made once a price source
  is set, but they stayed behind, at their last value, when it was removed.
  They now go with it, and come back when you set a price again (after a
  restart).

### Fixed
- **A charge that ran through a restart shows all its energy in the solar/grid
  mix:** what the wallbox counted while Home Assistant was down reached the
  charge's total and its cost (as unpriced), but not the mix, which then came
  up short. It now counts there as *unknown*, since nothing watched the house
  meanwhile.
- **Closing the sign-in request no longer silences the next one:** when BMW
  refused the login and you closed Home Assistant's *Reauthenticate* dialog
  without signing in, the integration kept waiting for that dialog. If BMW
  refused the login again, no new request appeared until Home Assistant
  restarted, and the cars stayed unavailable without saying why.
- **A data container BMW forgot is made again:** when BMW no longer knew the
  container the integration reads from (`CU-105`), every fetch failed until you
  ran *Reset data container*. The integration now makes a new one by itself,
  once per fetch.
- **First setup looks for your cars again after a lost request:** if the
  request for the account's cars got lost to the network, a BMW server error
  or a spent quota, the integration treated the account as having no cars and
  never asked again. It now asks again on the next start.
- **One damaged record no longer stops the integration from starting:** if a
  single stored trip or charge couldn't be read, the whole account failed to
  set up. That record is now left out and logged, and the rest of the history
  loads.
- **Going back to an older version no longer wipes the history a newer one
  wrote:** the older version read nothing from it, as intended, but then
  saved its own empty history over it. It now leaves the file alone, so
  updating again finds everything.
- **Weather along a trip is no longer written after the integration
  stopped:** a lookup's retry could still run after a reload or restart and
  write to the history the integration had already closed.

## [0.9.37] - 2026-12-08

Needs Home Assistant 2026.10 or newer. Mostly fixes: restarts no longer undo or
split what the car reported, the wallbox meter works for cars that never report
their charging power, fewer requests spent, and four privacy fixes. Also
new: your car's picture as its marker on the map, and Hungarian.

### Added
- **Diagnostics count how each car's trips are timed:** how many are stored
  with a duration, in 0 seconds, or with none, how many carry their odometer,
  and whether the car tells its drives in one go when it parks. Counts only,
  never a time or a place. It answers from the file whether the *Trips that
  can't be real* repair judges a car's trips at all (#426).
- **Your car's picture on Home Assistant's map:** the car's location tracker
  now shows the vehicle image as its map marker instead of the round initials.
  The picture's address is signed so the map can load it, renewed every few
  days, and kept out of the recorder. With the vehicle image turned off, the
  marker stays as it was.
- **Hungarian:** the setup screens, options, services, repair notices, the
  integration's own entities and states, the month report, the service
  calendar and the dashboard card are now in Hungarian. BMW doesn't publish its
  field catalogue in Hungarian, so the names of BMW's own fields stay English.
  Thanks to @adkulik (#450, #451).

### Fixed
- **Last trip time shows a date:** it showed a bare number such as
  1796296721, the seconds BMW sends. It is now a timestamp that Home Assistant
  shows as a date and time, and automations can compare it with other
  times. The value saved before the update comes back as a date
  too (D#433). For integrations and templates that read it: the state of
  `<VIN>_vehicle.trip.segment.end.time` changes from `1796296721` to
  `2026-12-03T11:18:41+00:00`, with device class `timestamp`.
- **Charging profile is translated:** it showed BMW's raw `IMMEDIATE_CHARGING`
  in every language. It now reads *Immediate charging* (*Sofortladen*, …) or
  *Delayed charging*, and the automation editor offers both as states. For
  integrations and templates that read it: the state of
  `<VIN>_vehicle.drivetrain.electricEngine.charging.profile.mode` changes from
  `IMMEDIATE_CHARGING` to `immediate_charging` (and `delayed_charging`), with
  device class `enum`.
- **Lifetime counters no longer show BMW's `-5`:** on a car without a plug-in
  hybrid drivetrain, BMW can send the hybrid's lifetime fuel and distance
  counters as `-5`, which showed as a reading and made Home Assistant log a
  warning for each one. A negative lifetime counter is now treated as no
  reading: the sensor stays unknown, and a stored `-5` is not restored after a
  restart. A counter at 0 still counts.
- **A charge's record keeps the target it ended at:** when you changed the
  charge target while the car was charging, the stored charge kept the target
  from when it started (for example 100 % after you lowered it to 80 %), while
  the notifications already said 80 %. The record now keeps the last target the
  car sent. A plug-in with several charging runs keeps its last run's target.
- **A car BMW has no picture for no longer uses up requests:** each time the
  card or the map showed such a car, the integration asked BMW for the picture
  again, and every ask counted against the 50 requests a day. Now it asks once,
  and again after six hours at the earliest; several views at the same time
  share one request. *Fetch vehicle image* still asks BMW straight away.
- **A restart no longer undoes what the car just reported:** when Home
  Assistant starts, BMW's first message can arrive before the entities have put
  back what they showed before the restart. Those older values used to win:
  a charge that began while Home Assistant was down could read as "not
  charging" again, stop counting energy, and announce its start a second time;
  the battery level and mileage could step back for a while. What the car
  reports after the restart now stands.
- **A wrong date from the car can no longer delete your history:** the history
  drops trips and charges older than its retention window, but it counted that
  window back from the newest record instead of from today. One record dated
  years ahead (a car whose clock went wrong) deleted every trip or charge before
  it. The window now counts back from today, and a trip from a car that reports
  only when parked is never dated later than now.
- **The wallbox meter works for cars that don't report their charging power:**
  some cars (an i3s, a MINI) say they are charging but never how fast, and the
  meter only counted while the car reported power. For those cars a charge got
  no cost and no solar/grid mix; another car charging on the same wallbox
  wasn't noticed; and after a restart, a charge that had already ended could
  be taken as still running, so the next charge was never recorded. Cars that
  do report power lost the meter's last step, about 9 % of the cost.
- **A charge cut off by a long restart is no longer billed for what came
  after:** when Home Assistant was down for a long time, a charge that had been
  running was billed for everything the wallbox counted while it was down,
  including other charges (7 kWh filed as 46.9 kWh). It now ends where it was
  last seen charging.
- **Energy counted while Home Assistant was down isn't priced at the wrong
  tariff:** when a charge carried on through a restart, what the wallbox
  counted in the meantime was billed at the price that applied after the
  restart. Nobody knows what it cost, so it now counts as unpriced, and the
  charge's cost is marked partial. A charge that stopped just as Home Assistant
  stopped is no longer taken as still running after the restart.
- **A wallbox meter that misreads once no longer creates a phantom charge:**
  one low reading followed by the right one again (some go-e chargers do this)
  was recorded as a charge without the car's word, for the whole difference
  (14 kWh in one case). A dip now waits for the next reading, as it already did
  during a charge.
- **A restart just after you arrived no longer joins your next drive onto
  the last one:** when Home Assistant restarted within a few minutes of an
  arrival, the next errand (there and back home) was stored as one trip with
  the drive before it. Once the car is seen parked after the restart, the next
  drive is a trip of its own.
- **The first drive after a restart counts from where the car was parked:**
  on cars that send their data in bursts while driving (such as the i4), that
  drive started counting at the first burst and lost its first few kilometres
  and its starting charge.
- **A wild position right after a restart is no longer a trip:** the check
  that throws out impossible GPS jumps (0.9.35) now also covers the first
  position after a restart.
- **The charging cost per 100 km sensor comes back after a restart:** it was
  left behind in the entity registry, without a value.
- **Doors, windows, trunk and locks agree after a restart:** the assistant
  tools and the device triggers read their state from before the restart, as
  the entities in Home Assistant already did. Before, the assistant could say
  nothing was open while Home Assistant showed the trunk open.
- **Fetching by hand no longer postpones the daily refresh:** each
  *Fetch telematic data* call (by hand or from an automation) moved the
  daily refresh a day on, so an automation calling it every day meant the
  tire diagnosis, and every car the call didn't name, were never refreshed.
- **A daily refresh that never reached BMW is tried again:** with the network
  down it was still counted as done for the day. It now tries again after an
  hour, twice at most.
- **A lost network while renewing the BMW token no longer stops the other
  cars:** the error ended the refresh for every car after the first, and a
  service call showed it untranslated.
- **Charging history: a date it can't read no longer spends a request:**
  *Fetch charging history* now refuses a date it can't read, or a start after
  the end, before it asks BMW. Before, BMW refused the request and it still
  counted against the 50 a day.
- **A renewed BMW token no longer undoes what was saved meanwhile:** a new data
  container stored while the token was being renewed was forgotten and made
  again, costing more requests. *Reset data container* had the same flaw with
  the tokens.
- **ABRP: a refused token is no longer sent every 30 seconds:** after ABRP
  refuses a car's token, that car is tried again once an hour, or at once
  when you change its ABRP settings.
- **Privacy: *Leave out the position* now also holds back where the last trip
  ended:** the shared stream on your MQTT broker still published that position.
  If you share the stream with the position left out, switch *Leave out the
  position* off and on once to remove the trip-end topics already on your
  broker.
- **Privacy: the connection status sensor no longer shows your account's IDs:**
  the BMW account ID (GCID), the client ID and the stream topic were attributes
  anyone with access to Home Assistant could read, and the recorder kept them.
  Diagnostics already hid them.
- **Privacy: a car BMW sends no model for is no longer named by its VIN** in
  diagnostics, repair notices and service messages.
- **Privacy: BMW's answers to the *Fetch* services are logged only with
  debug logging on**, and without the full VIN.
- **The MQTT bridge stays on when you close its evcc screen with X:** it was
  switched on at once but saved only when that screen was submitted, so the
  next restart switched it off again.
- **A cleared price no longer blocks the charging costs screen:** after the
  price was cleared, every later save was refused because the old price came
  back into the form.
- **Power meters can be removed under Energy sources:** a cleared PV, grid
  or home battery meter was kept and went on being read.
- **Setup: a Client ID that failed no longer carries its account over to the
  next one:** after BMW refused the code for one Client ID, signing in with
  another could merge the new account into the first one's entry. Every
  sign-in now also refuses a Client ID of another BMW account.
- **No more negative months in the statistics:** the monthly charging energy,
  charging cost and distance sensors, and the last charge's cost, now tell
  Home Assistant when they start again (on the 1st, or with each charge).
  Before, the fall back to zero could show up as a negative value in the
  Energy dashboard and long-term statistics.
- **A trip's comfort energy is no longer a lifetime counter:** BMW's
  per-trip energy for heating and cooling was set up as an ever-growing total,
  so every new trip looked like a meter reset. Home Assistant may offer to
  fix its old statistics once.
- **Charge targets are no longer shown as battery levels:** the charge target
  and its limits lost the battery device class, so they no longer show a
  battery icon or appear where a charge level is asked for.
- **An ended lease stops counting:** after a lease's end date the mileage
  figures kept adding what the car drove afterwards, so a year later it
  showed thousands of km "over" a lease that had already ended.
- **One wrong first odometer reading no longer blocks the mileage log:** a
  reading far too high (one taken in the wrong unit) as the very first one
  held every true reading out. Once the next day's reading follows on from
  the one before, the wrong one is dropped.
- **A failed tire diagnosis keeps the last good one:** when BMW answered with
  an error instead of the diagnosis, the tire sensors went unknown until the
  next day.
- **Assist: lease prices per mile are right:** the price and refund per
  kilometer were divided instead of multiplied when converted to miles, and
  rounded away. A trip's consumption beside a distance in miles is now named
  per 100 miles.
- **Trip and charge exports can't carry spreadsheet formulas:** a place name
  starting with `=`, `+`, `-` or `@` is written so Excel shows it as text.
- **A charge that ends after a pause is closed at once:** when BMW said
  *charging ended* after a pause or *not charging*, the charge waited out its
  timer, was filed with the pause as its reason and announced a pause that was
  the end.
- **A late charge reading no longer takes the estimate back:** with the
  wallbox meter driving the charge estimate, a reading taken an hour earlier
  that arrived late pulled the estimate back by everything the meter had
  counted since.
- **A stream that never delivers is now reported even with the daily refresh
  running:** BMW's daily REST answer counted as a stream message, so the
  *no data* repair never came for a stream that was never switched on in the
  portal. Diagnostics now count REST answers apart from the stream's.
- **The iX3 (G08) charge target no longer jumps to 100 %:** that car streams
  its real target together with its charging data on events, and a 100 every
  few minutes without it. Once the real value has come back after a 100 twice,
  the integration ignores the 100; other cars are not affected. Thanks to
  @harty911 for the analysis and the captures
  ([#431](https://github.com/JustChr/BavarianData/discussions/431)).

## [0.9.37-beta.5] - 2026-12-05

### Fixed
- **A restart just after you arrived no longer joins your next drive onto
  the last one:** when Home Assistant restarted within a few minutes of an
  arrival, the next errand (there and back home) was stored as one trip with
  the drive before it. Once the car is seen parked after the restart, the next
  drive is a trip of its own.
- **The first drive after a restart counts from where the car was parked:**
  on cars that send their data in bursts while driving (such as the i4), that
  drive started counting at the first burst and lost its first few kilometres
  and its starting charge.
- **A wild position right after a restart is no longer a trip:** the check
  that throws out impossible GPS jumps (0.9.35) now also covers the first
  position after a restart.
- **The charging cost per 100 km sensor comes back after a restart:** it was
  left behind in the entity registry, without a value.
- **Doors, windows, trunk and locks agree after a restart:** the assistant
  tools and the device triggers read their state from before the restart, as
  the entities in Home Assistant already did. Before, the assistant could say
  nothing was open while Home Assistant showed the trunk open.
- **Fetching by hand no longer postpones the daily refresh:** each
  *Fetch telematic data* call (by hand or from an automation) moved the
  daily refresh a day on, so an automation calling it every day meant the
  tire diagnosis, and every car the call didn't name, were never refreshed.
- **A daily refresh that never reached BMW is tried again:** with the network
  down it was still counted as done for the day. It now tries again after an
  hour, twice at most.
- **A lost network while renewing the BMW token no longer stops the other
  cars:** the error ended the refresh for every car after the first, and a
  service call showed it untranslated.
- **Charging history: a date it can't read no longer spends a request:**
  *Fetch charging history* now refuses a date it can't read, or a start after
  the end, before it asks BMW. Before, BMW refused the request and it still
  counted against the 50 a day.
- **A renewed BMW token no longer undoes what was saved meanwhile:** a new data
  container stored while the token was being renewed was forgotten and made
  again, costing more requests. *Reset data container* had the same flaw with
  the tokens.
- **ABRP: a refused token is no longer sent every 30 seconds:** after ABRP
  refuses a car's token, that car is tried again once an hour, or at once
  when you change its ABRP settings.
- **Privacy: *Leave out the position* now also holds back where the last trip
  ended:** the shared stream on your MQTT broker still published that position.
  If you share the stream with the position left out, switch *Leave out the
  position* off and on once to remove the trip-end topics already on your
  broker.
- **Privacy: the connection status sensor no longer shows your account's IDs:**
  the BMW account ID (GCID), the client ID and the stream topic were attributes
  anyone with access to Home Assistant could read, and the recorder kept them.
  Diagnostics already hid them.
- **Privacy: a car BMW sends no model for is no longer named by its VIN** in
  diagnostics, repair notices and service messages.
- **Privacy: BMW's answers to the *Fetch* services are logged only with
  debug logging on**, and without the full VIN.
- **The MQTT bridge stays on when you close its evcc screen with X:** it was
  switched on at once but saved only when that screen was submitted, so the
  next restart switched it off again.
- **A cleared price no longer blocks the charging costs screen:** after the
  price was cleared, every later save was refused because the old price came
  back into the form.
- **Power meters can be removed under Energy sources:** a cleared PV, grid
  or home battery meter was kept and went on being read.
- **Setup: a Client ID that failed no longer carries its account over to the
  next one:** after BMW refused the code for one Client ID, signing in with
  another could merge the new account into the first one's entry. Every
  sign-in now also refuses a Client ID of another BMW account.
- **No more negative months in the statistics:** the monthly charging energy,
  charging cost and distance sensors, and the last charge's cost, now tell
  Home Assistant when they start again (on the 1st, or with each charge).
  Before, the fall back to zero could show up as a negative value in the
  Energy dashboard and long-term statistics.
- **A trip's comfort energy is no longer a lifetime counter:** BMW's
  per-trip energy for heating and cooling was set up as an ever-growing total,
  so every new trip looked like a meter reset. Home Assistant may offer to
  fix its old statistics once.
- **Charge targets are no longer shown as battery levels:** the charge target
  and its limits lost the battery device class, so they no longer show a
  battery icon or appear where a charge level is asked for.
- **An ended lease stops counting:** after a lease's end date the mileage
  figures kept adding what the car drove afterwards, so a year later it
  showed thousands of km "over" a lease that had already ended.
- **One wrong first odometer reading no longer blocks the mileage log:** a
  reading far too high (one taken in the wrong unit) as the very first one
  held every true reading out. Once the next day's reading follows on from
  the one before, the wrong one is dropped.
- **A failed tire diagnosis keeps the last good one:** when BMW answered with
  an error instead of the diagnosis, the tire sensors went unknown until the
  next day.
- **Assist: lease prices per mile are right:** the price and refund per
  kilometer were divided instead of multiplied when converted to miles, and
  rounded away. A trip's consumption beside a distance in miles is now named
  per 100 miles.
- **Trip and charge exports can't carry spreadsheet formulas:** a place name
  starting with `=`, `+`, `-` or `@` is written so Excel shows it as text.
- **A charge that ends after a pause is closed at once:** when BMW said
  *charging ended* after a pause or *not charging*, the charge waited out its
  timer, was filed with the pause as its reason and announced a pause that was
  the end.
- **A late charge reading no longer takes the estimate back:** with the
  wallbox meter driving the charge estimate, a reading taken an hour earlier
  that arrived late pulled the estimate back by everything the meter had
  counted since.
- **A stream that never delivers is now reported even with the daily refresh
  running:** BMW's daily REST answer counted as a stream message, so the
  *no data* repair never came for a stream that was never switched on in the
  portal. Diagnostics now count REST answers apart from the stream's.
- **Hungarian setup wording:** the setup screens now ask you to *subscribe*
  your CarData client to both services ("iratkozzon fel"), not to pay for them.
  Thanks to @adkulik (#451).

## [0.9.37-beta.4] - 2026-12-05

### Added
- **Hungarian:** the setup screens, options, services, repair notices, the
  integration's own entities and states, the month report, the service
  calendar and the dashboard card are now in Hungarian. BMW doesn't publish its
  field catalogue in Hungarian, so the names of BMW's own fields stay English.
  Thanks to @adkulik (#450).

### Fixed
- **A charge's record keeps the target it ended at:** when you changed the
  charge target while the car was charging, the stored charge kept the target
  from when it started (for example 100 % after you lowered it to 80 %), while
  the notifications already said 80 %. The record now keeps the last target the
  car sent. A plug-in with several charging runs keeps its last run's target.
- **A car BMW has no picture for no longer uses up requests:** each time the
  card or the map showed such a car, the integration asked BMW for the picture
  again, and every ask counted against the 50 requests a day. Now it asks once,
  and again after six hours at the earliest; several views at the same time
  share one request. *Fetch vehicle image* still asks BMW straight away.
- **A restart no longer undoes what the car just reported:** when Home
  Assistant starts, BMW's first message can arrive before the entities have put
  back what they showed before the restart. Those older values used to win:
  a charge that began while Home Assistant was down could read as "not
  charging" again, stop counting energy, and announce its start a second time;
  the battery level and mileage could step back for a while. What the car
  reports after the restart now stands.
- **A wrong date from the car can no longer delete your history:** the history
  drops trips and charges older than its retention window, but it counted that
  window back from the newest record instead of from today. One record dated
  years ahead (a car whose clock went wrong) deleted every trip or charge before
  it. The window now counts back from today, and a trip from a car that reports
  only when parked is never dated later than now.
- **The wallbox meter works for cars that don't report their charging power:**
  some cars (an i3s, a MINI) say they are charging but never how fast, and the
  meter only counted while the car reported power. For those cars a charge got
  no cost and no solar/grid mix; another car charging on the same wallbox
  wasn't noticed; and after a restart, a charge that had already ended could
  be taken as still running, so the next charge was never recorded. Cars that
  do report power lost the meter's last step, about 9 % of the cost.
- **A charge cut off by a long restart is no longer billed for what came
  after:** when Home Assistant was down for a long time, a charge that had been
  running was billed for everything the wallbox counted while it was down,
  including other charges (7 kWh filed as 46.9 kWh). It now ends where it was
  last seen charging.
- **Energy counted while Home Assistant was down isn't priced at the wrong
  tariff:** when a charge carried on through a restart, what the wallbox
  counted in the meantime was billed at the price that applied after the
  restart. Nobody knows what it cost, so it now counts as unpriced, and the
  charge's cost is marked partial. A charge that stopped just as Home Assistant
  stopped is no longer taken as still running after the restart.
- **A wallbox meter that misreads once no longer creates a phantom charge:**
  one low reading followed by the right one again (some go-e chargers do this)
  was recorded as a charge without the car's word, for the whole difference
  (14 kWh in one case). A dip now waits for the next reading, as it already did
  during a charge.

## [0.9.37-beta.3] - 2026-12-04

### Added
- **Your car's picture on Home Assistant's map:** the car's location tracker
  now shows the vehicle image as its map marker instead of the round initials.
  The picture's address is signed so the map can load it, renewed every few
  days, and kept out of the recorder. With the vehicle image turned off, the
  marker stays as it was.

### Fixed
- **Lifetime counters no longer show BMW's `-5`:** on a car without a plug-in
  hybrid drivetrain, BMW can send the hybrid's lifetime fuel and distance
  counters as `-5`, which showed as a reading and made Home Assistant log a
  warning for each one. A negative lifetime counter is now treated as no
  reading: the sensor stays unknown, and a stored `-5` is not restored after a
  restart. A counter at 0 still counts.

## [0.9.37-beta.2] - 2026-12-04

### Fixed
- **Charging profile is translated:** it showed BMW's raw `IMMEDIATE_CHARGING`
  in every language. It now reads *Immediate charging* (*Sofortladen*, …) or
  *Delayed charging*, and the automation editor offers both as states. For
  integrations and templates that read it: the state of
  `<VIN>_vehicle.drivetrain.electricEngine.charging.profile.mode` changes from
  `IMMEDIATE_CHARGING` to `immediate_charging` (and `delayed_charging`), with
  device class `enum`.

## [0.9.37-beta.1] - 2026-12-04

### Added
- **Diagnostics count how each car's trips are timed:** how many are stored
  with a duration, in 0 seconds, or with none, how many carry their odometer,
  and whether the car tells its drives in one go when it parks. Counts only,
  never a time or a place. It answers from the file whether the *Trips that
  can't be real* repair judges a car's trips at all (#426).

### Fixed
- **Last trip time shows a date:** it showed a bare number such as
  1796296721, the seconds BMW sends. It is now a timestamp that Home Assistant
  shows as a date and time, and automations can compare it with other
  times. The value saved before the update comes back as a date
  too (D#433). For integrations and templates that read it: the state of
  `<VIN>_vehicle.trip.segment.end.time` changes from `1796296721` to
  `2026-12-03T11:18:41+00:00`, with device class `timestamp`.

## [0.9.36] - 2026-12-03

Needs Home Assistant 2026.10 or newer. Fixes 0.9.35's *Trips that can't be
real* repair, which could offer real trips for removal. Also: fuel per trip for
cars with an engine, preconditioning left out of the real range, and fast
charges without a position no longer filed as home.

### Added
- **Fuel per trip for petrol, diesel and plug-in hybrid cars.** Each trip now
  records the tank as the car set off and as it parked, and the trip list shows
  the litres used and the consumption in l/100 km (or mpg) beside each trip that
  used 2 litres or more; shorter ones would only show the tank's reading step.
  Where BMW's litres don't follow the fill level, set your tank size under
  Configure → Your car → Car details. Thanks to @therealprof
  ([#427](https://github.com/JustChr/BavarianData/discussions/427)).
  [Fuel per trip](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#fuel-per-trip)
- **Preconditioning the car never announced is recorded.** Some cars warm
  up on the cable without ever saying they charge, for example when you start
  preconditioning from the app, so that energy was missing from the charge.
  With a wallbox meter set, BavarianData now watches the meter while the cable
  is in at home and no charge is running: what it counts becomes a run of its
  own, with its time, cost and energy mix, labelled preconditioning when the
  battery level didn't rise. A warm-up that runs straight into a charge keeps
  its energy too. When you unplug it joins the plug-in's session. No charging
  events go out for it. Thanks to @Kars-de-Jong
  ([#369](https://github.com/JustChr/BavarianData/issues/369)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#preconditioning-on-the-cable)

### Changed
- **Real range no longer drops when the car preconditions on the cable.**
  Warming or cooling the car while plugged in used to count as energy driven,
  so a daily warm-up made consumption read several kWh/100 km high and the
  real range 15–20 % low. The battery-side consumption and the real range now
  leave preconditioning out, since that energy never came out of the battery.
  The cost and the grid-side consumption keep it, since you paid for it, and
  the month's figures in the card say how much of the charged energy was
  preconditioning.
  [Efficiency](https://github.com/JustChr/BavarianData/wiki/Feature-Efficiency-and-Range#which-side-of-the-charger)
- **A fast charge from a car that sends no position is no longer filed as
  home.** Without a position a charge is taken to be at home, so a DC charge
  on the road got the house's energy mix and home tariff. It now reads
  *Location unknown* and gets neither; enter what you paid yourself. A charge
  counts as DC when the car says so, when its power peaked above 22 kW, or when
  it charged faster than any BMW does on AC over at least 10 minutes and 5 %.
  AC charges without a position stay *Home · assumed*. Thanks to
  @57gkznw55k-beep ([D#180](https://github.com/JustChr/BavarianData/discussions/180)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#where-the-energy-came-from)

### Fixed
- **Real trips are no longer offered as "Trips that can't be real".** On a car
  that tells each drive in one go when it parks, every trip is stored with no
  duration, and the repair added in 0.9.35 offered all of them for removal,
  ticked. A trip whose odometer moved its distance is never offered now, and
  neither are the 0-minute trips of such a car. If you see the repair listing
  trips you drove, untick them or leave it: once updated it goes away by itself.
  Thanks to @therealprof ([#426](https://github.com/JustChr/BavarianData/issues/426)).
- **A car that names a DC charge only in its charging method is seen charging
  DC.** BMW's charging method can say `DC_…`, which was read as nothing; a
  MINI Cooper SE, which streams no DC socket state, had every fast charge
  taken for AC unless its power gave it away.

## [0.9.36-beta.4] - 2026-12-03

### Added
- **Fuel per trip for petrol, diesel and plug-in hybrid cars.** Each trip now
  records the tank as the car set off and as it parked, and the trip list shows
  the litres used and the consumption in l/100 km (or mpg) beside each trip that
  used 2 litres or more; shorter ones would only show the tank's reading step.
  Where BMW's litres don't follow the fill level, set your tank size under
  Configure → Your car → Car details. Thanks to @therealprof
  ([#427](https://github.com/JustChr/BavarianData/discussions/427)).
  [Fuel per trip](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#fuel-per-trip)

## [0.9.36-beta.3] - 2026-12-03

### Fixed
- **Real trips are no longer offered as "Trips that can't be real".** On a car
  that tells each drive in one go when it parks, every trip is stored with no
  duration, and the repair added in 0.9.35 offered all of them for removal,
  ticked. A trip whose odometer moved its distance is never offered now, and
  neither are the 0-minute trips of such a car. If you see the repair listing
  trips you drove, untick them or leave it: once updated it goes away by itself.
  Thanks to @therealprof ([#426](https://github.com/JustChr/BavarianData/issues/426)).

## [0.9.36-beta.2] - 2026-12-03

### Fixed
- **A warm-up that runs straight into a charge keeps its energy.** When
  preconditioning from the app was still drawing as the car started charging,
  and your wallbox meter reports often, the whole warm-up was dropped from the
  plug-in. It is now kept as a run of its own.
- **A short charge at home is no longer taken for a fast charge.** On a car
  without GPS, a run of a few minutes in which the battery level ticked up 1 %
  could look faster than any AC charge and was filed as *Location unknown*,
  without its meter reading and split from the rest of the plug-in. Only a
  charge of at least 10 minutes and 5 % is judged by its speed now.

## [0.9.36-beta.1] - 2026-12-02

### Added
- **Preconditioning the car never announced is recorded.** Some cars warm
  up on the cable without ever saying they charge, for example when you start
  preconditioning from the app, so that energy was missing from the charge.
  With a wallbox meter set, BavarianData now watches the meter while the cable
  is in at home and no charge is running: what it counts becomes a run of its
  own, with its time, cost and energy mix, labelled preconditioning when the
  battery level didn't rise. When you unplug it joins the plug-in's session.
  No charging events go out for it. Thanks to @Kars-de-Jong
  ([#369](https://github.com/JustChr/BavarianData/issues/369)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#preconditioning-on-the-cable)

### Changed
- **Real range no longer drops when the car preconditions on the cable.**
  Warming or cooling the car while plugged in used to count as energy driven,
  so a daily warm-up made consumption read several kWh/100 km high and the
  real range 15–20 % low. The battery-side consumption and the real range now
  leave preconditioning out, since that energy never came out of the battery.
  The cost and the grid-side consumption keep it, since you paid for it, and
  the month's figures in the card say how much of the charged energy was
  preconditioning.
  [Efficiency](https://github.com/JustChr/BavarianData/wiki/Feature-Efficiency-and-Range#which-side-of-the-charger)
- **A fast charge from a car that sends no position is no longer filed as
  home.** Without a position a charge is taken to be at home, so a DC charge
  on the road got the house's energy mix and home tariff. It now reads
  *Location unknown* and gets neither; enter what you paid yourself. A charge
  counts as DC when the car says so, when its power peaked above 22 kW, or when
  it charged faster than any BMW does on AC. AC charges without a position stay
  *Home · assumed*. Thanks to @57gkznw55k-beep
  ([D#180](https://github.com/JustChr/BavarianData/discussions/180)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#where-the-energy-came-from)

### Fixed
- **A car that names a DC charge only in its charging method is seen charging
  DC.** BMW's charging method can say `DC_…`, which was read as nothing; a
  MINI Cooper SE, which streams no DC socket state, had every fast charge
  taken for AC unless its power gave it away.

## [0.9.35] - 2026-12-02

Needs Home Assistant 2026.10 or newer. One plug-in is one charge, as BMW records
it; the odometer at both ends of every trip; your own home zone; a Car details
screen for what BMW doesn't send; and a stray position no longer makes a trip.

### Added
- **The odometer at both ends of every trip** (#367, thanks @ckkm08). Each trip
  keeps the odometer when the car set off and when it stopped, what a mileage
  log asks for. It appears in the trip CSV (two new last columns), in the
  monthly HTML report's trip journal, in `get_trips` and in the
  `bavariandata_trip_ended` event, so an automation can write its own log.
  Trips recorded before this version have no readings.
- **Pick your own home zone.** Configure → Trips now starts with **Home zone**:
  Home Assistant's Home unless you choose another zone, for a Home Assistant that
  runs somewhere else. Commutes, charging at home (the wallbox meter, the home
  tariff, the energy mix) and the card's charging badges follow it, and inside it
  the car's location reads *Home*. One zone for the whole account. Thanks to
  @tailscale1 ([#382](https://github.com/JustChr/BavarianData/discussions/382)).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#trips)
- **Car details: what BMW doesn't send about your car.** Configure → *Vehicle
  image* is now **Your car**, with a **Car details** screen per car. *Battery
  size when new* is for a car that sends 0 for it: Battery health then has a
  figure to compare against. *Tank size* is for a car with an engine: while
  BMW's liters are out of date (a 530e sends them only with its Teleservice
  call), the fuel level times the tank size stands in, so the Fuel view finds
  refuels and shows the consumption between them. Thanks to @Kars-de-Jong
  ([#381](https://github.com/JustChr/BavarianData/discussions/381)) and
  @Rob801801 ([#240](https://github.com/JustChr/BavarianData/discussions/240)).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#car-details)
- **A dynamic feed-in price for your own solar.** Configure → *Solar & energy
  sources* asks where the **Value of own solar** comes from: the import price,
  a fixed value, or a **price entity** read while the car charges, for a
  contract whose feed-in price moves. Your current setting carries over. Thanks
  to @Kars-de-Jong ([#400](https://github.com/JustChr/BavarianData/discussions/400)).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#solar--energy-sources)
- **The card shows a car warming itself up.** While the parked car heats, cools
  or airs itself before you leave, a badge on the picture says so and when it
  ends (*Heating · until 07:43*), however it was started.
- **Directions to the car.** The card's *Location* tile has an arrow that opens
  directions to the car in your phone's map app. Thanks to @tailscale1
  ([#397](https://github.com/JustChr/BavarianData/discussions/397)).
  [Dashboard card](https://github.com/JustChr/BavarianData/wiki/The-Dashboard-Card#choosing-the-tiles)
- **Time and parking fees on an entered cost.** Next to the amount you paid for
  a charge, the card takes **of which fees**: a public charger's time or parking
  fee. The amount stays the total; the charge's details and the export's new
  last column `cost_fees` show the fees apart. `bavariandata.set_charge_cost`
  takes them as `fees`. Thanks to @tailscale1
  ([#398](https://github.com/JustChr/BavarianData/discussions/398)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#entering-what-a-charge-cost)
- **The daily refresh asks BMW for every field of your data groups**, in the
  same single request: a field your car never streams, the fuel in the tank
  among them, now gets BMW's value. A field your car does send stays the
  stream's; one that arrives for the first time gets its entity like any other
  (diagnostic ones disabled). The container is replaced once after the update
  (about three requests). Thanks to @Orion-Omega
  ([#388](https://github.com/JustChr/BavarianData/discussions/388)) and
  @xUniverse (#385).
- **Remove trips that can't be real.** A stray position used to make trips (see
  Fixed). When your history holds any, *Settings → Repairs* shows *Trips that
  can't be real* with a list of them: Submit removes the ticked ones from the
  trip list, the statistics and the export. Only trips of 10 km or more that
  would have needed over 250 km/h on average are listed.
  [Trips](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#a-position-far-away)

### Changed
- **One plug-in is one charge.** BMW records everything from plug-in to unplug
  as one charge: the short charge right after plugging in, the wait for a start
  time, the night's charge and preconditioning before you leave. BavarianData
  now does the same when you pull the cable (or at the next drive, if the unplug
  never arrives), and when BMW's charging history comes in. The meter's figures,
  the energy, the cost and the energy mix are added up, the gaps count as paused
  time, and BMW's *preconditioned* flag belongs to the whole charge. Live, each
  run is still announced as it happens, so *charging finished* arrives when the
  charge ends; the session keeps its runs, so the Energy dashboard puts the
  energy in the hours it flowed, and battery health leaves the warm-up out.
  Earlier charges stay as they were recorded. Thanks to @Kars-de-Jong
  ([#369](https://github.com/JustChr/BavarianData/issues/369)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#one-plug-in-one-session)
- **Preconditioning on the cable is labelled as such.** Some cars report
  *charging* while they only heat or cool themselves for a departure time, with
  the battery full. Such a run keeps its energy and cost, but the card marks it
  *preconditioning*, its record and the end events carry
  `preconditioning_only: true`, and the *Notify when charging completes*
  blueprint sends nothing for it. Thanks to @Kars-de-Jong
  ([#369](https://github.com/JustChr/BavarianData/issues/369)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#preconditioning-on-the-cable)
- **A charge that waits for its start time is one session.** With a start time
  set in the car, plugging in often charges for a minute, then the car reports
  *paused* until the start. That minute used to be filed as its own session.
  Now, while the car says *paused* and the cable is in (up to a day), it is one
  session, a restart in the wait included. The wait doesn't count as charging
  time (duration, average power, station figures, the meter's model, Assist's
  answers). *Charging resumed* fires when it carries on. Thanks to
  @Kars-de-Jong ([#369](https://github.com/JustChr/BavarianData/issues/369)).
- **No tank sensors on an electric car.** Some electric cars stream a fuel
  system all the same (an iX3, an i4, a MINI Cooper SE), which made sensors such
  as *Remaining fuel* that never mean anything. A car whose BMW data says it is
  electric no longer gets them, and existing ones are removed at startup. Thanks
  to @tailscale1 ([#395](https://github.com/JustChr/BavarianData/discussions/395)).
- **For integrations that read ours:** on a car whose basic data says `BEV`,
  every entity with a `unique_id` of `<VIN>_vehicle.drivetrain.fuelSystem.*` or
  `<VIN>_vehicle.drivetrain.internalCombustionEngine.*` is removed. With a home
  zone other than `zone.home`, the car's `device_tracker` reports `home` inside
  that zone, and the connection sensor carries a `home_zone` attribute. The
  trip CSV has two new last columns (the odometer at start and end) and the
  charging CSV one (`cost_fees`); `bavariandata_trip_ended` carries the odometer
  readings, and charging end events `preconditioning_only`.

### Fixed
- **A stray position no longer makes a trip.** When BMW sent one position far
  from where a parked car stood and the next one back home, the two jumps were
  logged as a 0-minute trip of twice that distance. A move faster than any car
  drives now neither starts nor extends a trip. Thanks to @FrankBesseling
  ([#407](https://github.com/JustChr/BavarianData/issues/407)).
- **A Home Assistant restart during a drive no longer splits the trip in two.**
  The drive carries on from its original start and is saved as one trip with
  the full distance; weather along the trip covers the part before the restart.
- **A charge the car slept through is no longer filed far too small.** Some
  cars, MINIs especially, send one power reading when they start charging and
  nothing more; on a MINI Cooper SE that reading also used a wrong phase count,
  so a 28 → 100 % charge was filed at 9.5 kWh where the battery took about 20.
  A charge is now never filed below what its rise in charge level proves, and
  the wallbox meter's count is let through where it used to be refused. Thanks
  to @tailscale1 ([#395](https://github.com/JustChr/BavarianData/discussions/395))
  and @FrankBesseling ([#371](https://github.com/JustChr/BavarianData/discussions/371)).
- **A REST answer no longer ends or stalls a running charge.** After a restart
  or the daily refresh during a charge, BMW's stored copy could be older than
  what the car had streamed: an old *not charging* ended the charge, and an
  empty power reading stopped its energy counting. An older or empty REST answer
  now changes nothing.
- **ABRP no longer gets a charge level the car stopped updating while it
  drives.** Some cars send no new level from setting off until they park (an
  iX3 sent 91 % over 243 km and arrived with 12 %), and ABRP took that as
  measured. Once the car has driven 10 km since its last reading, the level is
  left out until a new one arrives; range, odometer, speed and position keep
  going. Thanks to @harty911, who wrote it
  ([#411](https://github.com/JustChr/BavarianData/pull/411)).
- **A plug-in hybrid's low fuel consumption is shown.** The Fuel view left out
  any stretch between two refuels below 2 l/100 km, which on a petrol or diesel
  car means a missed refuel but on a hybrid driven mostly on electricity is
  real. Thanks to @Rob801801
  ([#240](https://github.com/JustChr/BavarianData/discussions/240)).
- **Battery health no longer fails to load with two charges that disagree**; it
  stays at *Learning* until more charges settle it. Thanks to @Orion-Omega
  ([#388](https://github.com/JustChr/BavarianData/discussions/388)).
- **A charge no longer says it all came from the grid when solar helped.** The
  charge detail labeled the wallbox meter's count *From grid*, though it counts
  everything at the wall; it now reads *At the plug*. Thanks to @FrankBesseling
  (#371).
- **Charging costs won't let a price go unused.** A price filled in while
  *Price source* stayed on *None* saved without a word, and every charge had no
  cost; Configure → Charging costs now says so. Thanks to @FrankBesseling (#371).
- **A blueprint you delete stays deleted**, through updates too; the ones you
  keep still get each update. Thanks to @mucki12 (#380).
- **Setup no longer waits five minutes when the activator can't report back.**
  The BavarianData setup page has a box to paste the portal's result into, and
  that result is readable on every browser (some showed it white on white), with
  a close button. Thanks to @derekPrivate
  ([D#370](https://github.com/JustChr/BavarianData/discussions/370)).
- **The card's text is written the same way in every view**: chart labels no
  longer stretch or squeeze, scales and figures sit above or below the chart in
  the card's own font, and percentages read *51%* everywhere, the month report
  included.
- **Dutch: the battery's usable energy has a Dutch name** instead of BMW's
  Norwegian one. Thanks to @FrankBesseling (#371).

## [0.9.35-beta.6] - 2026-12-02

### Fixed
- **ABRP no longer gets a charge level the car stopped updating while it drives.**
  Some cars report no new level from setting off until they park, so ABRP was
  told the level the car left with for the whole drive (an iX3, for example, sent
  91 % over 243 km and arrived with 12 %). ABRP takes what it is sent as measured,
  so that steered its own model and could teach it a wrong consumption. Now, once
  the car has driven 10 km since its last reading, the level is left out until
  the car reports a new one, and ABRP plans on its own meanwhile. Range,
  odometer, speed and position keep going. Cars that report their level while
  driving, and short trips, are unchanged. Thanks to @harty911, who wrote it
  ([#411](https://github.com/JustChr/BavarianData/pull/411)).
- **A plug-in folded into one charge keeps its energy mix.** When one of its
  runs had no mix (the house's meters read nothing usable while it ran, for
  example the solar reading dropping out), the whole charge lost its solar,
  battery and grid split. That run's energy now counts as unknown and the
  other runs keep their split, the same as a gap inside a single charge.
  Charges already folded without a mix stay as they were recorded.

## [0.9.35-beta.5] - 2026-11-30

### Fixed
- **A wild position no longer makes a trip.** When BMW sent one position far
  from where a parked car stood and the next one back home, the two jumps were
  logged as a 0-minute trip of twice that distance. A move faster than any car
  drives now neither starts nor extends a trip. Thanks to @FrankBesseling
  ([#407](https://github.com/JustChr/BavarianData/issues/407)).
  [Trips](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#a-position-far-away)

### Added
- **Remove trips that can't be real.** Trips recorded before the fix above may
  still be in your history. When there are any, *Settings → Repairs* shows
  *Trips that can't be real* with a list of them, all ticked: Submit removes the
  ticked ones from the trip list, the statistics and the export, and a trip you
  untick is kept and not offered again. Only trips of 10 km or more that would
  have needed over 250 km/h on average are listed.
  [Trips](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#a-position-far-away)

## [0.9.35-beta.4] - 2026-11-29

### Fixed
- **A plug-in hybrid's low fuel consumption is shown.** The Fuel view left out
  any stretch between two refuels that came out below 2 l/100 km. On a petrol or
  diesel car that means a missed refuel, but a plug-in hybrid driven mostly on
  electricity really gets there, so on a hybrid every stretch that used fuel now
  counts. Thanks to @Rob801801
  ([#240](https://github.com/JustChr/BavarianData/discussions/240)).
  [Fuel view](https://github.com/JustChr/BavarianData/wiki/The-Dashboard-Card#fuel-view-fuel)

## [0.9.35-beta.3] - 2026-11-29

### Changed
- **One plug-in is one charge, as soon as you unplug.** BMW records everything
  from plug-in to unplug as one charge: the short charge right after plugging
  in, the wait for a start time, the night's charge and preconditioning before
  you leave. Until now BavarianData only did the same once BMW's charging history
  was fetched. Now the runs become one session when you pull the cable, or at the
  next drive if the unplug never arrives. The meter's figures, the energy, the
  cost and the energy mix are added up, and the gaps count as paused time. Live,
  each run is still announced as it happens, so *charging finished* arrives when
  the charge ends. The session keeps its runs, so the Energy dashboard puts the
  energy in the hours it flowed. Thanks to @Kars-de-Jong
  ([#369](https://github.com/JustChr/BavarianData/issues/369)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#one-plug-in-one-session)

### Fixed
- **Battery health and the meter's SoC estimate leave preconditioning out.** A
  charge that BMW's history (or now the unplug) joined with the warm-up before
  a drive counted the warm-up's energy as charging, so the battery read about
  2 % larger than it is. ([#369](https://github.com/JustChr/BavarianData/issues/369))

## [0.9.35-beta.2] - 2026-11-29

### Added
- **Pick your own home zone.** Configure → Trips now starts with **Home zone**:
  Home Assistant's Home unless you choose another zone, for a Home Assistant that
  runs somewhere else. Commutes, charging at home (the wallbox meter, the home
  tariff, the energy mix) and the card's charging badges follow it, and inside it
  the car's location reads *Home*. One zone for the whole account; it applies
  from the next trip, charge and position on. Thanks to @tailscale1
  ([#382](https://github.com/JustChr/BavarianData/discussions/382)).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#trips)
- **Car details: what BMW doesn't send about your car.** Configure → *Vehicle
  image* is now **Your car**, with a new **Car details** screen per car. *Battery
  size when new* is for a car that sends 0 for it: Battery health then has a
  figure to compare against, until the car sends its own. *Tank size* is for a
  car with an engine: while BMW's liters are out of date (a 530e sends them only
  with its Teleservice call), the fuel level times the tank size stands in, so
  the Fuel view finds refuels in liters and shows the consumption between them.
  Thanks to @Kars-de-Jong
  ([#381](https://github.com/JustChr/BavarianData/discussions/381)) and
  @Rob801801 ([#240](https://github.com/JustChr/BavarianData/discussions/240)).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#car-details)

- **A dynamic feed-in price for your own solar.** Configure → *Solar & energy
  sources* now asks where the **Value of own solar** comes from: the import price
  (as before when left empty), a fixed value (as before when set), or a **price
  entity**, read while the car charges, for a contract whose feed-in price moves
  like the import price does. Your current setting carries over. Thanks to
  @Kars-de-Jong ([#400](https://github.com/JustChr/BavarianData/discussions/400)).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#solar--energy-sources)
- **Directions to the car.** The card's *Location* tile has an arrow in its
  corner that opens directions to the car in your phone's map app (Apple Maps
  on Apple devices, Google Maps elsewhere). A tap on the tile itself still opens
  the tracker with its map. Thanks to @tailscale1
  ([#397](https://github.com/JustChr/BavarianData/discussions/397)).
  [Dashboard card](https://github.com/JustChr/BavarianData/wiki/The-Dashboard-Card#choosing-the-tiles)

- **Time and parking fees on an entered cost.** Next to the amount you paid for
  a charge, the card now takes **of which fees**: the part that was a public
  charger's time or parking fee. The amount stays the total; the charge's details
  and the export's new last column `cost_fees` show the fees apart from the
  energy. `bavariandata.set_charge_cost` takes them as `fees`. Thanks to
  @tailscale1 ([#398](https://github.com/JustChr/BavarianData/discussions/398)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#entering-what-a-charge-cost)

### Changed
- **BMW's history makes one charge of one plug-in.** BMW records a plug-in as
  one charge: the short charge right after plugging in, the wait for a start
  time, the charge itself and preconditioning before leaving. With a wallbox
  meter, BavarianData kept those as separate records even after BMW's history
  arrived, and BMW's *preconditioned* flag landed on whichever came first. Now
  they become one record like BMW's, with the meter's figures, the energy, the
  cost and the energy mix added up and the gaps counted as paused time. Live,
  each run is still recorded and announced as it happens. Thanks to
  @Kars-de-Jong ([#369](https://github.com/JustChr/BavarianData/issues/369)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost)
- **No tank sensors on an electric car.** Some electric cars stream a fuel
  system all the same (an iX3, an i4, a MINI Cooper SE), which made sensors such
  as *Remaining fuel* that never mean anything. A car whose BMW data says it is
  electric no longer gets them, and the ones earlier releases made are removed
  at startup. Thanks to @tailscale1
  ([#395](https://github.com/JustChr/BavarianData/discussions/395)).
- **For integrations that read ours:** on a car whose basic data says `BEV`,
  every entity with a `unique_id` of `<VIN>_vehicle.drivetrain.fuelSystem.*` or
  `<VIN>_vehicle.drivetrain.internalCombustionEngine.*` is removed. With a home
  zone other than `zone.home`, the car's `device_tracker` reports `home` inside
  that zone and HA's own Home by its name, and the connection sensor carries a
  `home_zone` attribute. The charging CSV export has a new last column,
  `cost_fees`.

### Fixed
- **Battery health no longer fails to load with two charges that disagree.**
  With only two qualifying charges far apart (one of them implausibly small),
  neither was kept and the sensor stopped with an error at startup. It now stays
  at *Learning* until more charges settle it. Thanks to @Orion-Omega
  ([#388](https://github.com/JustChr/BavarianData/discussions/388)).
- **A charge the car slept through is no longer filed far too small.** Some
  cars, MINIs especially, send one power reading when they start charging and
  nothing more until the end; on a MINI Cooper SE that reading also used a
  wrong phase count, so a 28 → 100 % charge was filed at 9.5 kWh where the
  battery took about 20. A charge is now never filed below what its rise in
  charge level proves. The same check lets the wallbox meter's count through
  where it used to be refused against the stale figure. The part added this
  way gets no energy mix, with a tariff the cost is marked partial, and battery
  health doesn't learn from such a charge. Thanks
  to @tailscale1 ([#395](https://github.com/JustChr/BavarianData/discussions/395))
  and @FrankBesseling ([#371](https://github.com/JustChr/BavarianData/discussions/371)).

## [0.9.35-beta.1] - 2026-11-29

### Changed
- **Preconditioning on the cable is labelled as such.** Some cars report
  *charging* while they only heat or cool themselves for a departure time, with
  the battery already full. Such a run used to look like a separate charge. It
  is still recorded with its energy and cost, but the card now marks it
  *preconditioning*, its record and the end events carry
  `preconditioning_only: true`, and the *Notify when charging completes*
  blueprint sends nothing for it. A charge that also heats, with the battery
  gaining, stays a normal charge. Thanks to @Kars-de-Jong
  ([#369](https://github.com/JustChr/BavarianData/issues/369)).
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#preconditioning-on-the-cable)

## [0.9.34-beta.9] - 2026-11-29

### Fixed
- **Doors, lids and other on/off fields no longer get a broken second sensor.**
  On beta.8 the wider daily refresh read them in BMW's REST wording ("CLOSED",
  "true") and made a text sensor next to each binary sensor. After a restart
  those sensors failed to load ("Error adding entity" in the log). REST answers
  now take the stream's form, and the extra sensors are removed at startup;
  the binary sensors and their history are untouched.

## [0.9.34-beta.8] - 2026-11-29

### Added
- **The daily refresh asks BMW for every field of your data groups.** It used to
  fetch only what the stream can't carry, so a field your car never streams
  stayed empty even when BMW held a value. Now the same single request also asks
  for every field of the data groups you chose; one your car does send stays
  the stream's. A field that arrives this way for the first time gets its
  entity like any other (diagnostic ones disabled); no existing entity, name or
  ID changes. The container is replaced once after the update (about three
  requests). Thanks to @Orion-Omega (D#388).

### Fixed
- **A REST answer no longer ends or stalls a running charge.** When Home
  Assistant restarted, or the daily refresh ran, during a charge, BMW's stored
  copy could be older than what the car had just streamed: an old *not charging*
  ended the charge, and an empty power reading stopped its energy from counting.
  A REST answer older than the stream's now changes nothing, and an empty one
  clears nothing.
- **The fuel in the tank shows up on cars that don't stream it.** BavarianData
  read the tank (litres and percent) only from the stream, so a car that never
  streams it, or where it isn't ticked in Data Selection, got no *Tank level*.
  The daily refresh now asks for it too, in the same request, so it costs no
  extra quota. Thanks to @xUniverse (#385).
- **Charging costs won't let a price go unused.** Filling in a price sensor or
  a fixed price while *Price source* stayed on *None* saved without a word, and
  every charge was then recorded with no cost. Configure → Charging costs now
  says so and asks you to set the price source, or clear the price. Thanks to
  @FrankBesseling (#371).

## [0.9.34-beta.7] - 2026-11-28

### Fixed
- **A charge no longer says it all came from the grid when solar helped.** The
  card's charge detail labeled the wallbox meter's count *From grid*, though it
  counts everything at the wall, solar included, so a 9.4 kWh charge with 5.9 kWh
  of solar read *From grid 9.4 kWh* next to *PV 5.9 · Grid 3.5*. The line is now
  *At the plug*; the figures are unchanged. Thanks to @FrankBesseling (#371).
- **A blueprint you delete stays deleted.** BavarianData put a bundled
  blueprint back on the next start after you deleted it. Now it is gone for
  good, through updates too; the ones you keep still get each update, and a
  blueprint new in a release is still installed. Thanks to @mucki12 (#380).
- **Dutch: the battery's usable energy has a Dutch name.** BMW's Dutch
  catalogue names this sensor in Norwegian (*Brukbar energi fra
  høyspenningsbatteri*); it now reads *Bruikbare energie uit hoogspanningsaccu
  (volledig geladen, voorspeld)*. Thanks to @FrankBesseling for spotting it
  (#371).

## [0.9.34-beta.6] - 2026-11-26

### Fixed
- **A Home Assistant restart during a drive no longer splits the trip in two.**
  The part before the restart was saved as a trip of its own and the rest
  started a new one. Now the drive carries on from its original start and is
  saved as one trip when you arrive, with the full distance. If the car had
  already stopped or the driver's door had opened before the restart, the next
  drive stays a trip of its own. With weather along trips on, the weather covers
  the part before the restart too: from the recorded route, or without route
  recording from the zone the drive started in.

## [0.9.34-beta.5] - 2026-11-26

### Added
- **The card shows a car warming itself up.** While the parked car heats, cools
  or airs itself before you leave, a badge on the picture says so and when it
  ends (*Heating · until 07:43*). It reads the car's own preconditioning status,
  so it is there whether you started it in the app, by timer or in the car. It
  never shows during a drive, and it goes once the car says it is done or the
  remaining time has run out.

### Fixed
- **Assist knows how long a charge actually ran.** Its charging answers now
  carry the charging time, without the wait for a start time set in the car.
  Asked about a charge plugged in at 18:00 and set to start at 01:00, an agent
  could read start and end and say it charged for eleven hours; it now gets
  the four it did (#369).
- **The month report writes percentages like the card**: *37%* for the solar
  share and each trip type's share, as its charge column and the card already
  did.

## [0.9.34-beta.4] - 2026-11-25

### Fixed
- **The activation result on the BMW portal is readable everywhere** (Discussion
  #370, thanks @derekPrivate). When Home Assistant can't be reached from the
  portal, the blue box shows a code to copy. On some browsers (seen on a Mac) the
  portal's own styles made that code white on white; the field now sets its own
  dark text on a light background. The box also has a close button (×), so it no
  longer stays on the page until the tab is closed.

## [0.9.34-beta.3] - 2026-11-24

### Fixed
- **The card's text is written the same way in every view.** Chart labels no
  longer come out stretched or squeezed (battery health, charging, mileage): every
  scale, month and figure is now plain text in the card's own font, set above or
  below the chart rather than inside it, so a line never runs through a label.
  On the efficiency charts the dashed reference line passes behind the figures
  instead of through them, and the *kWh/100 km* caption sits at the chart's edge.
  Percentages read *51%* everywhere (some views wrote *51 %*). The Car view gives
  the battery health its unit (*76.3 kWh*), the battery health card's *Based on*
  sits in a tile like the other figures, *Where it came from* shows its kWh unit
  beside the heading like *Per day*, and *Unattributed* is capitalized like the
  other sources.

## [0.9.34-beta.2] - 2026-11-24

### Fixed
- **A charge that waits for its start time is one session** (#369, thanks
  @Kars-de-Jong). With a start time set in the car, plugging in at 18:20 often
  charges for a minute, then the car reports *paused* until 01:00. After five
  minutes that minute was filed as its own session and the night's charge as a
  second one. Now, while the car says *paused* and the cable is in (up to a day),
  both are one session, a restart in the wait included. The wait doesn't count as
  charging time: the duration, the average power, the station figures and the
  wallbox meter's model leave it out. *Charging resumed* fires when it carries on.
  Sessions already split stay as they are.
- **Setup no longer waits five minutes when the activator can't report back**
  (D#370, thanks @derekPrivate). On an https Home Assistant the dialog waits for
  the *Activate BMW data* bookmark to report from the BMW portal; when the
  browser or the network stopped that report, the portal box showed a Copy
  button while the dialog kept waiting. The BavarianData setup page now has a box
  for that result: paste it, press *Send to Home Assistant*, and setup carries
  on. The waiting screen says so, in all ten languages.

## [0.9.34-beta.1] - 2026-11-24

### Added
- **The odometer at both ends of every trip** (#367, thanks @ckkm08). Each trip now
  keeps the odometer when the car set off and when it stopped, what a mileage log
  asks for. It appears in the trip CSV (two new last columns), in the monthly
  HTML report's trip journal, in `get_trips` and in the `bavariandata_trip_ended`
  event, so an automation can write its own log. Trips recorded before this
  version have no readings: one odometer reading a day can't tell where a trip
  inside that day began.

## [0.9.33] - 2026-11-22

Needs Home Assistant 2026.10 or newer. Lighter on Home Assistant, a battery health
figure that matches BMW's own, a tracker that stores only real moves, and a
stream another program holds is picked up within minutes.

### Changed
- **BavarianData now needs Home Assistant 2026.10 or newer** (it was 2026.3).
  Home Assistant changed how voice assistants talk to an integration's tools
  in 2026.10, and the old way stops working in 2027.10 and 2027.11. Supporting
  both would have meant carrying the old way along until then. On an older
  Home Assistant, HACS keeps the version you have; update Home Assistant to
  get this one.
- **Lighter on Home Assistant.** Each reading from the car now goes straight to
  the entities that show it. Until now every reading woke every BavarianData
  entity of every car, and Home Assistant handed each of those calls to a
  background thread, hundreds per update; most of them only checked that the
  reading wasn't theirs. What the entities show is unchanged.
- **Battery health no longer counts the car's own power use as stored.** While
  it charges, the car draws about 0.3 kW for itself (cooling, electronics), and
  battery health counted that as energy in the pack. A slow charge carries far
  more of it than a fast one: a 13-hour solar charge at 2.6 kW read as an
  88 kWh battery on a car whose 11 kW charges said 76–81. Now 0.3 kW is taken
  off for every hour power flowed, and the capacity adds up every qualifying
  charge's energy over every one's gain in charge instead of taking the median
  of the per-charge figures, so a wide charge counts for more than a narrow one.
  On the maintainer's i5 the figure moves from 80.1 to 76.3 kWh, against BMW's
  own 76, and the capacity trend's highest point drops from 88 to 83 kWh. The
  *real range* that uses this capacity moves with it.

### Added
- **A busy month's trips and charges can come a page at a time.** The trips
  and charging views list every entry of the month in one column, so a month
  with 30 trips pushed the rest of the dashboard far down. Set **Trips or
  charges per page** in the card editor (`page_size` in YAML) and the list holds
  about that many, whole days together, with a `‹ 15 Nov – 21 Nov ›` pager
  under it; the month in review still covers the whole month. Without the
  setting nothing changes. Thanks to @kerzebrozzer for the idea (#356).

### Fixed
- **A stream another program holds is picked up within minutes, and the repair
  says what is going on.** BMW keeps an account's one stream for the program
  that has it and refuses every other with *not authorized* (rc=5), the same
  answer a wrong login gets (measured on the maintainer's account with a
  second client). When another program, such as evcc's own CarData vehicle,
  got in during Home Assistant's reconnect, BavarianData waited for its next
  token renewal, about 45 minutes, before trying again, and after half an hour
  showed a repair that suggested renewing tokens, which can't help. Now a
  refusal that a freshly renewed token gets as well counts as the stream being
  held elsewhere: BavarianData tries again every 5 minutes, and the repair is
  **Another program holds the BMW stream**, pointing to the MQTT bridge. The
  wiki's *One stream per account* sections are corrected too: a second program
  doesn't kick the first off; the holder keeps the stream.
- **A battery size of 0 kWh is shown as unknown.** Some cars, an i5 eDrive40
  among them, send the battery's as-new size (`batterySizeMax`) as 0, BMW's
  stand-in for no reading, so the *Battery HV Max size* sensor showed 0.0 kWh.
  It now shows *unknown* (state `0.0` → `unknown`), after a restart too, like
  the trip-end battery charge that BMW sends the same way. Battery health
  already ignored the 0, so its percentage of the as-new pack stays blank on
  such a car.
- **The car's tracker writes a position once, not four times.** Home Assistant
  stores every update of a tracker that isn't polled, even when nothing
  changed, and BMW repeats the car's position several times a minute while
  it is awake. On the maintainer's i5, 94 % of the tracker's history rows were
  copies of the one before. Now only a new position is written.
- **The tracker doesn't jump to a point the car never was.** BMW sends a
  position's latitude and longitude as two messages, and the tracker showed
  each as it landed: for a moment the new longitude stood with the old
  latitude. On the map that's a corner in the route, and near the edge of a
  zone it could flip the car to *away* and back, which a person entity or an
  automation would act on. The tracker now waits for both halves (two minutes
  at most) before it moves.
- **No more warnings about the assistant's tools in the log.** Home Assistant
  2026.10 and later wrote warnings for BavarianData's six tools for voice
  assistants: the tools didn't say which integration they come from, and they
  answered in the old format. Both would stop working in Home Assistant 2027.10
  and 2027.11. Every tool now names its integration and answers in the new
  format. Thanks @Ernst-JanKromhout (#363).

## [0.9.33-beta.4] - 2026-11-22

### Fixed
- **The car's tracker writes a position once, not four times.** Home Assistant
  stores every update of a tracker that isn't polled, even when nothing
  changed, and BMW repeats the car's position several times a minute while
  it is awake. On the maintainer's i5, 94 % of the tracker's history rows were
  copies of the one before. Now only a new position is written.
- **The tracker no longer jumps to a point the car never was.** BMW sends a
  position's latitude and longitude as two messages, and the tracker showed
  each as it landed: for a moment the new longitude stood with the old
  latitude. On the map that's a corner in the route, and near the edge of a
  zone it could flip the car to *away* and back, which a person entity or an
  automation would act on. The tracker now waits for both halves (two minutes
  at most) before it moves.

## [0.9.33-beta.3] - 2026-11-21

### Added
- **A busy month's trips and charges can come a page at a time.** The trips
  and charging views list every entry of the month in one column, so a month
  with 30 trips pushed the rest of the dashboard far down. Set **Trips or
  charges per page** in the card editor (`page_size` in YAML) and the list holds
  about that many, whole days together, with a `‹ 15 Nov – 21 Nov ›` pager
  under it; the month in review still covers the whole month. Without the
  setting nothing changes. Thanks to @kerzebrozzer for the idea (#356).

## [0.9.33-beta.2] - 2026-11-21

### Changed
- **Battery health no longer counts the car's own power use as stored.** While
  it charges, the car draws about 0.3 kW for itself (cooling, electronics), and
  battery health counted that as energy in the pack. A slow charge carries far
  more of it than a fast one: a 13-hour solar charge at 2.6 kW read as an
  88 kWh battery on a car whose 11 kW charges said 76–81. Now 0.3 kW is taken
  off for every hour power flowed, and the capacity adds up every qualifying
  charge's energy over every one's gain in charge instead of taking the median
  of the per-charge figures, so a wide charge counts for more than a narrow one.
  On the maintainer's i5 the figure moves from 80.1 to 76.3 kWh, against BMW's
  own 76, and the capacity trend's highest point drops from 88 to 83 kWh. The
  *real range* that uses this capacity moves with it.

### Fixed
- **A battery size of 0 kWh is shown as unknown.** Some cars, an i5 eDrive40
  among them, send the battery's as-new size (`batterySizeMax`) as 0, BMW's
  stand-in for no reading, so the *Battery HV Max size* sensor showed 0.0 kWh. It
  now shows *unknown*, after a restart too, like the trip-end battery charge
  that BMW sends the same way. Battery health already ignored the 0, so its
  percentage of the as-new pack stays blank on such a car.

## [0.9.33-beta.1] - 2026-11-21

### Changed
- **Lighter on Home Assistant.** Each reading from the car now goes straight to
  the entities that show it. Until now every reading woke every BavarianData
  entity of every car, and Home Assistant handed each of those calls to a
  background thread, hundreds per update; most of them only checked that the
  reading wasn't theirs. What the entities show is unchanged.

### Fixed
- **A stream another program holds is picked up within minutes, and the repair
  says what is going on.** BMW keeps an account's one stream for the program
  that has it and refuses every other with *not authorized* (rc=5), the same
  answer a wrong login gets (measured on the maintainer's account with a
  second client). When another program, such as evcc's own CarData vehicle,
  got in during Home Assistant's reconnect, BavarianData waited for its next
  token renewal, about 45 minutes, before trying again, and after half an hour
  showed a repair that suggested renewing tokens, which can't help. Now a
  refusal that a freshly renewed token gets as well counts as the stream being
  held elsewhere: BavarianData tries again every 5 minutes, and the repair is
  **Another program holds the BMW stream**, pointing to the MQTT bridge.
- The wiki's *One stream per account* sections said a second program kicks the
  first off. It doesn't: the holder keeps the stream, and the two take turns
  only when one of them reconnects.

## [0.9.32] - 2026-11-19

One fix: with a wallbox meter linked, the state-of-charge estimate no longer falls back mid-charge after a restart or a reconnect.

### Fixed
- **The state-of-charge estimate keeps what the wallbox counted when BMW
  repeats an old reading.** After a reconnect or a restart, BMW sends the
  car's last values again, still stamped with the time they were measured.
  The estimate took that hour-old percentage as the charge *now* and fell
  back to it, losing everything the wallbox meter (or the charging power)
  had counted since: on the maintainer's i5, from 43.5 back to 41 % mid-charge.
  A reading no newer than the one the estimate already stands on is now
  ignored; every genuinely new one still replaces it.

## [0.9.31] - 2026-11-19

Promotes 0.9.31-beta.1 to beta.3. Diagnostics now show whether fetching works, and the trips view gives each trip type its share of the month. Plus fixes for charged energy on a late batch, BMW containers left behind by a re-add, the outside temperature after a restart, and a trip distance that could take the whole mileage.

### Added
- **Diagnostics show whether fetching works.** The download now says how BMW
  answered REST requests since the last restart: how many worked, how many
  failed, and the last failure's request, HTTP status and BMW's `CU-` code
  (never its path, which holds the VIN). Until now a refused fetch was only a
  log line, so a car whose stream ran while BMW refused every fetch looked fine
  in the file ([#296](https://github.com/JustChr/BavarianData/issues/296)).
  [Troubleshooting](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#download-diagnostics)
- **`CU-403` from Ukraine or Russia.** BMW blocks its API for requests from
  there, whatever country the account belongs to; the stream still works. The
  troubleshooting page now says so. Thanks @strybushnyi for getting BMW's answer
  ([#296](https://github.com/JustChr/BavarianData/issues/296)).
- **Each trip type's share of the month.** The trips view and the month
  report show business, commute and private with their share of the month's
  distance next to the kilometres, e.g. *Private 600 km 60%*. Thanks
  @naitsimp ([#341](https://github.com/JustChr/BavarianData/discussions/341)).

### Changed
- **One entity has BMW's own English name.** `vehicle.trip.segment.end.travelledDistance`
  was called *Trip Last trip distance*; it is now *Trip Mileage after last
  drive*, which is what BMW documents it as. Its `unique_id` and
  `translation_key` are unchanged, and so is the entity ID of an existing
  install. For integrations that find entities by their English name.

### Fixed
- **Charged energy can't run past the battery any more.** When a car's batch
  arrived late, the session opened on Home Assistant's clock and threw away
  its own state of charge, because that reading carried BMW's earlier time.
  Without it nothing held the total back: one power reading counted on through
  fifteen silent hours and filed 36 kWh for a 10.9 kWh pack, in the session,
  the total and the month. A reading is now checked against BMW's time on the
  status that opened the charge, and a session that has no reading of its own
  can never count more than fills the battery from where it started. Thanks
  @dvasiloiu for the precise report
  ([#332](https://github.com/JustChr/BavarianData/issues/332)).
- **Adding the integration again doesn't leave a BMW container behind.**
  Removing BavarianData never deleted the container it reads your car's data
  through, so each remove and re-add left one more on your BMW account. BMW
  refuses new containers at about ten, and then fetching fails. Setting up now
  deletes BavarianData's leftover containers first, which also tidies accounts
  that already collected some. A container BMW is already deleting is left
  alone.
- **Real Range keeps the day's outside temperature through a restart.** With
  weather along trips on, the temperature where the car is parked went missing
  for about three minutes after every restart, until it was looked up again.
  It is now kept with the history, so it stays and is not asked for twice.
- **A trip can't take the car's whole mileage as its distance.** When the
  odometer doesn't move on a short hop, a trip falls back to BMW's "segment
  end" distance field. BMW documents that field as the odometer reading after
  the drive, not the drive's length, so a car that sends it could have logged
  a few minutes' drive as tens of thousands of kilometres. A reading is now
  turned into the distance since the trip began, and a value the drive was too
  short to cover is ignored. Thanks @Rob801801
  ([#342](https://github.com/JustChr/BavarianData/issues/342)).

## [0.9.31-beta.3] - 2026-11-14

### Fixed
- **Resetting the container no longer reports failures for containers BMW is
  already deleting.** BMW keeps listing a container for a while after it has
  accepted its deletion, and answers a second delete with `CU-122`. That
  counted as a failed request in diagnostics and logged a warning for each.
  Such a container is now left alone.
- **Real Range keeps the day's outside temperature through a restart.** With
  weather along trips on, the temperature where the car is parked went missing
  for about three minutes after every restart, until it was looked up again.
  It is now kept with the history, so it stays and is not asked for twice.

## [0.9.31-beta.2] - 2026-11-14

### Fixed
- **Adding the integration again no longer leaves a BMW container behind.**
  Removing BavarianData never deleted the container it reads your car's data
  through, so each remove and re-add left one more on your BMW account. BMW
  refuses new containers at about ten, and then fetching fails. Setting up now
  deletes BavarianData's leftover containers first, which also tidies accounts
  that already collected some.

## [0.9.31-beta.1] - 2026-11-13

### Added
- **Diagnostics show whether fetching works.** The download now says how BMW
  answered REST requests since the last restart: how many worked, how many
  failed, and the last failure's request, HTTP status and BMW's `CU-` code
  (never its path, which holds the VIN). Until now a refused fetch was only a
  log line, so a car whose stream ran while BMW refused every fetch looked fine
  in the file ([#296](https://github.com/JustChr/BavarianData/issues/296)). The
  troubleshooting page also explains `CU-403`.
  [Troubleshooting](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#download-diagnostics)
- **`CU-403` from Ukraine or Russia.** BMW blocks its API for requests from
  there, whatever country the account belongs to; the stream still works. The
  troubleshooting page now says so. Thanks @strybushnyi for getting BMW's answer
  ([#296](https://github.com/JustChr/BavarianData/issues/296)).

### Fixed
- **Charged energy no longer runs past the battery.** When a car's batch
  arrived late, the session opened on Home Assistant's clock and threw away
  its own state of charge, because that reading carried BMW's earlier time.
  Without it nothing held the total back: one power reading counted on through
  fifteen silent hours and filed 36 kWh for a 10.9 kWh pack, in the session,
  the total and the month. A reading is now checked against BMW's time on the
  status that opened the charge, and a session that has no reading of its own
  can never count more than fills the battery from where it started. Thanks
  @dvasiloiu for the precise report
  ([#332](https://github.com/JustChr/BavarianData/issues/332)).

## [0.9.30] - 2026-11-11

Promotes 0.9.30-beta.1 to beta.6. Type in what a charge really cost, see what a lease's extra or unused km will cost at the return, and tell a fresh plug-in from one older than a restart. Plus fixes to the card's home charges and charge totals, the session sensor and the notifying blueprints.

### Added
- **Enter what a charge cost.** Tap a charge on the card's charging view and
  type the total from the receipt into **Paid**, in your own number format
  ("9,87" or "9.87"). Useful for a public charger, which otherwise has no cost
  unless BMW billed it, or when BMW's or the tariff's figure doesn't match what
  you paid. The amount counts in the month's total, the cost sensors and the
  export; the figure it replaced is kept, and **Remove** brings it back.
  Automations can do the same with the new `set_charge_cost` action, and
  `get_charging_sessions` now returns each charge's `id`. Thanks @Kars-de-Jong
  for the idea ([#324](https://github.com/JustChr/BavarianData/discussions/324)).
  [Charging history & cost](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#entering-what-a-charge-cost)
- **What a lease's extra or unused km cost at the return.** Under Configure →
  Mileage allowance → Lease or financing, a new section *Extra and unused
  distance* takes the contract's price per extra km and its refund per unused
  km, in cents as the contract prints them (`ct/km`; `p/mi` for pounds, and so
  on), plus a tolerance; all optional. If the contract splits a rate into parts
  such as mileage and maintenance, enter the sum. The card's Mileage view then
  says what the projected km over would cost at the return, the refund for the
  km under, or that you're within the tolerance; the allowance sensor carries
  it as `projected_lease_cost`. Thanks @kerzebrozzer for the idea
  ([#325](https://github.com/JustChr/BavarianData/discussions/325)).
  [Mileage & allowance](https://github.com/JustChr/BavarianData/wiki/Feature-Mileage#what-it-costs-at-the-return)
- **The Charging Cable sensor says when the car measured it.** New attributes:
  `timestamp` (BMW's time for the plug state), `source` (which of the car's
  plug readings decided it) and `from_before_restart` (true while the state is
  the one from before a Home Assistant restart and the car hasn't confirmed it
  yet). An integration or automation that acts on a plug-in can now tell a new
  plug-in from one older than its own last look, such as a car driven off
  while Home Assistant was down. Thanks @memphi2 (#317).
  [Entities](https://github.com/JustChr/BavarianData/wiki/Feature-Entities-and-Devices)

### Fixed
- **Home charges count as home on the card when the home zone has its own
  name.** Home Assistant names the home zone after your location ("Thuis",
  "Zuhause"), and the card's Sessions view only recognized the word "Home". Its
  month summary counted every home charge as away ("15 sessions, 14 away"),
  left them out of *Where it came from* and showed their badge as an away zone.
  The price and the Places tab were already right. Thanks @Kars-de-Jong (#320).
- **A charge split by a restart adds up on the card.** When Home Assistant
  restarts during a charge (saving a Configure screen does too), the energy
  taken in the meantime counts in the charge's total but has no source or
  price. The card dropped it from *Where it came from* and from the charge's
  own breakdown, so they added up to less than was charged. It now counts as
  unattributed, and the charge's detail says Home Assistant restarted during
  it. Thanks @Kars-de-Jong (#320).
  [The card](https://github.com/JustChr/BavarianData/wiki/The-Dashboard-Card)
- **A finished charge leaves no progress on the session sensor.** *Charged
  Energy (Session)* shows a running charge's start SoC, cost so far and solar
  share. When the car reported its charging power as 0 just before reporting
  the charge finished, those figures stayed on the sensor after the charge
  ended, until the next one began. The end of a charge now clears them
  whatever order the car's last readings arrive in.
- **One message per phone from the notifying blueprints.** *Notify when
  charging completes* and *Stop charging at target %* sent every message twice
  to a phone that was picked under *Phones* and also still typed under *Older
  setting*. That happens to an automation moved to the picker that kept its
  typed phone. Each phone now gets one message. The update brings the fixed
  blueprints; one imported by its link needs importing again.

## [0.9.30-beta.6] - 2026-11-11

### Changed
- **A lease's prices for extra and unused km are entered in cents.** Contracts
  print them that way ("20.06 ct/km"), and the field in euros only took three
  decimals, so 20.06 ct could not be entered exactly. The field now reads
  `ct/km` (`p/mi` for pounds, and so on), and its help says to enter the sum
  when the contract splits a rate into parts such as mileage and maintenance.
  Prices saved with beta.4 carry over as they were
  ([#325](https://github.com/JustChr/BavarianData/discussions/325), thanks
  @kerzebrozzer).

## [0.9.30-beta.5] - 2026-11-11

### Fixed
- **The Paid field takes a decimal comma.** The amount paid for a charge was
  shown and typed with a point, and a browser set to English refused "9,87".
  The field now writes the amount in your number format, like every other cost
  on the card, and takes a comma or a point
  ([#324](https://github.com/JustChr/BavarianData/discussions/324)).

## [0.9.30-beta.4] - 2026-11-11

### Added
- **Enter what a charge cost.** Tap a charge on the card's charging view and type
  the total from the receipt into **Paid**: useful for a public charger, which
  otherwise has no cost unless BMW billed it, or when BMW's or the tariff's figure
  doesn't match what you paid. The amount counts in the month's total, the cost
  sensors and the export; the figure it replaced is kept, and **Remove** brings
  it back. Automations can do the same with the new `set_charge_cost` action,
  and `get_charging_sessions` now returns each charge's `id`. Thanks
  @Kars-de-Jong for the idea (#324).
  [Charging history & cost](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#entering-what-a-charge-cost)
- **What a lease's extra or unused km cost at the return.** Under Configure →
  Mileage allowance → Lease or financing, a new section *Extra and unused
  distance* takes the contract's price per extra km, its refund per unused km
  and a tolerance (all optional). The card's Mileage view then says what the
  projected km over would cost at the return, the refund for the km under, or
  that you're within the tolerance; the allowance sensor carries it as
  `projected_lease_cost`. Thanks @kerzebrozzer for the idea (#325).
  [Mileage & allowance](https://github.com/JustChr/BavarianData/wiki/Feature-Mileage#what-it-costs-at-the-return)

## [0.9.30-beta.3] - 2026-11-10

### Changed
- **The Charging Cable sensor's `restored` attribute is now `from_before_restart`.**
  Home Assistant uses `restored` itself, to mark an entity its integration no
  longer provides. So after every restart, until the cable next went in or out,
  Home Assistant said the sensor was no longer provided and offered to delete
  it, and its history never kept the flag. Same meaning, new name: an
  automation or integration that reads it needs the new name. Thanks @memphi2 (#317).
  [Entities](https://github.com/JustChr/BavarianData/wiki/Feature-Entities-and-Devices)

### Fixed
- **A charge split by a restart adds up again on the card.** When Home Assistant
  restarts during a charge (saving a Configure screen does too), the energy
  taken in the meantime counts in the charge's total but has no source or price.
  The card dropped it from *Where it came from* and from the charge's own
  breakdown, so they added up to less than was charged. It now counts as
  unattributed, and the charge's detail says Home Assistant restarted during
  it. Thanks @Kars-de-Jong (#320).
  [The card](https://github.com/JustChr/BavarianData/wiki/The-Dashboard-Card)

## [0.9.30-beta.2] - 2026-11-10

### Fixed
- **Home charges count as home on the card when the home zone has its own name.**
  Home Assistant names the home zone after your location ("Thuis", "Zuhause"),
  and the card's Sessions view only recognized the word "Home". Its month
  summary counted every home charge as away ("15 sessions, 14 away"), left them
  out of *Where it came from* and showed their badge as an away zone. The price
  and the Places tab were already right. Thanks @Kars-de-Jong (#320).

## [0.9.30-beta.1] - 2026-11-10

### Added
- **The Charging Cable sensor says when the car measured it.** New attributes:
  `timestamp` (BMW's time for the plug state), `source` (which of the car's
  plug readings decided it) and `restored` (true while the state is the one from
  before a Home Assistant restart and the car hasn't confirmed it yet). An
  integration or automation that acts on a plug-in can now tell a new plug-in
  from one that is older than its own last look, such as a car driven off while
  Home Assistant was down. Thanks @memphi2 (#317).
  [Entities](https://github.com/JustChr/BavarianData/wiki/Feature-Entities-and-Devices)

### Fixed
- **A finished charge no longer leaves its progress on the session sensor.**
  *Charged Energy (Session)* shows a running charge's start SoC, cost so far
  and solar share. When the car reported its charging power as 0 just before
  reporting the charge finished, those figures stayed on the sensor after the
  charge ended, until the next one began. The end of a charge now clears them
  whatever order the car's last readings arrive in.
- **One message per phone from the notifying blueprints.** *Notify when
  charging completes* and *Stop charging at target %* sent every message
  twice to a phone that was picked under *Phones* and also still typed under
  *Older setting*. That happens to an automation moved to the picker that
  kept its typed phone. Each phone now gets one message. The update brings
  the fixed blueprints; one imported by its link needs importing again.

## [0.9.29] - 2026-11-09

Promotes 0.9.29-beta.1. One fix: a Home Assistant restart in the middle of a charge no longer splits it in two when the charge stops for a moment just after the restart.

### Fixed
- **A restart no longer splits a charge when it stops for a moment.** After
  a Home Assistant restart, the first stop the car reported ended a running
  charge on the spot. A wallbox that pauses for a few seconds while Home
  Assistant starts thus turned one charge into two sessions, the second one
  counting from zero. A stop after a restart now waits two minutes, as one seen
  while Home Assistant runs does; if charging comes back, it is the same
  session. A car that calls the charge finished still ends it at once.
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#restarting-while-the-car-is-charging)

## [0.9.29-beta.1] - 2026-11-09

### Fixed
- **A restart no longer splits a charge when it stops for a moment.** After
  a Home Assistant restart, the first stop the car reported ended a running
  charge on the spot. A wallbox that pauses for a few seconds while Home
  Assistant starts thus turned one charge into two sessions, the second one
  counting from zero. A stop after a restart now waits two minutes, as one seen
  while Home Assistant runs does; if charging comes back, it is the same
  session. A car that calls the charge finished still ends it at once.
  [Charging history](https://github.com/JustChr/BavarianData/wiki/Feature-Charging-History-and-Cost#restarting-while-the-car-is-charging)

## [0.9.28] - 2026-11-09

Promotes 0.9.28-beta.1 to beta.5. The dashboard card is redesigned (card 2.0.0): a line that says what the car is doing, a bar instead of the ring, tiles that follow the moment, a hub that opens every view, small cards and a garage, and a view of the car itself. Every BMW status reads in your language, a new Charging Cable sensor suits other integrations, and the lock-screen card keeps updating without using up your phone's notifications.

### Added
- **A card for the car itself: `view: car`.** The car's own top-down drawing
  with whatever is open lit up and each tire's state on its wheel, the four
  pressures at its corners (tap one for its size, tread, season and how long
  it has left), and a line each for the doors and lock, Check Control, the
  service items, the 12 V battery, battery health and your lease or yearly
  mileage limit. A banner on top says the most pressing thing, or that all is
  good. The tires, closures, health and mileage cards stay as they are.
- **The overview as a hub: `hub: true`.** Turn on *Rooms under the overview*
  in the card editor and the overview lists Charging, Trips, Efficiency and
  Car under its tiles (Fuel instead of Charging and Efficiency on a petrol or
  diesel car, and after Charging on a plug-in hybrid), each with what it would
  say first: this month's kWh and cost, this month's kilometers and trips, the
  real range and consumption, and whether all is well with the car or what
  isn't. While the car charges or drives, that row says so. A tap opens the
  room in the same card, with an arrow at its top back to the overview. Off by
  default, so every card stays as it is.
- **Small cards and a garage.** `view: glance` is a tile half a dashboard
  section wide: the car's picture, its charge (or tank) and range, a thin bar,
  the top line, and the lock and plug as small icons. `view: row` is the same
  in one line, for a phone's first screen. `view: garage` lists every car of
  every account in one card, one row each. A tap opens the car's charge, or,
  with *Open on tap* (`navigation_path:`), another dashboard, such as one
  holding the hub. Every view tells a sections dashboard how wide it likes to
  be, so none can be shrunk narrower than it reads.
- **A Charging Cable sensor for every car with a charging port.** It is Home
  Assistant's standard plug sensor: *Plugged in* or *Unplugged*, the same in
  every language, so other integrations and automations that look for one
  find it. It follows the car's charging-port status by the same rule as the
  evcc bridge, and reads unknown while the port reports `invalid`. The card's
  plug tile shows it. For integrations: `unique_id` `<VIN>_charging_cable`,
  `translation_key` `charging_cable`, device class `plug`. Thanks to
  @henrikekblad (SpotNav#2).
- **What a charge has cost and drawn so far.** While the car charges, the
  *Charged Energy (Session)* sensor also carries the charge it began at
  (`soc_start`), its cost so far at your tariff (`cost_so_far`, `currency`,
  `cost_partial`) and the share from your solar (`solar_percent`). At home
  only, as with a finished charge's cost; empty, never 0, when it can't be
  told. The values go when the charge ends. The dashboard card shows them
  while the car charges.
- **The car's picture on the charging-complete message.** *Notify when
  charging completes* has a new setting, *Car picture*: on, the message
  carries the picture of the car that stopped charging, small beside the text
  and whole when you press and hold it. Off by default, so existing
  automations send what they sent before. The lock-screen card can't carry a
  picture: the Companion app's Live Activity takes only an icon.
  [Automations](https://github.com/JustChr/BavarianData/wiki/Feature-Automations#starter-blueprints)
- **The diagnostics download says whether BMW granted the REST API.** It
  lists the permissions BMW gave your client: their names, never a token. A
  client without *CarData API* still streams, but BMW refuses every fetch,
  the car's picture and *Discover vehicles* with HTTP 403. Until now nothing
  in the download told those two apart. Thanks to @strybushnyi (#296).
  [Download diagnostics](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#download-diagnostics)

### Changed
- **The card's overview says what the car is doing.** Under the photo, one
  line in words: *Ready to go*, *Charging · done at 05:40*, *On the road*,
  *Waiting to charge*, *Charge soon* or, in red, *Something's open*, with the
  facts behind it underneath (where, since when, what is open: *Door open ·
  2 windows open*). Tap it for the entity behind it, such as the minutes left
  of a charge. An open door outranks a charge, so one left open overnight on
  the drive is never hidden behind *done at*. The words replace the badges
  that sat on the photo; the drawing of what is open stays there. While the
  car charges, the *Time to full* tile reads *Done at 05:40* (with the weekday
  when that isn't today) instead of the minutes left, which are a tap away.
- **A bar instead of the ring.** The charge (or the tank) is a bar with the
  target as a tick: while charging, what this charge added is striped; on a
  drive, what it used shows faintly. The range sits beside it, with what the
  car really does the way you drive. A plug-in hybrid shows its tank as a
  second line under the battery.
- **Tiles that follow the car.** Without your own `tiles:`, the overview shows
  the four that fit the moment: lock, plug, tires and location when parked;
  power, energy added, solar share and cost while charging; distance, time and
  charge used on a drive; what is open when something is. Your own `tiles:`
  stay as they are, in every situation. Labels across the card are no longer
  in capitals.
- **Charging history, every month in figures.** Each month, not only the
  current one, opens with what was charged, what it cost (with the price per
  kWh, *at least* when a charge at home wasn't priced in full) and how many
  charges, how many of them away; a bar of where the energy came from (sun,
  house battery, grid, away) and the kWh of each day. Each charge shows its
  from → to as a small bar and its cost under the kWh; an open one draws its
  average power as a dashed line. The charge in progress sits on top while it
  runs, with what it added and cost so far.
- **Trips by day, and the map as a tab.** The trips view lists each day under
  its own heading with the day's distance; a trip shows its type as a colored
  dot, its time, duration and the weather on the way, and its consumption
  beside the distance, green when it took less than the month's average and
  amber when more. Tap a type under the month's split to list only those
  trips. A *List | Map* switch opens the trip map inside the same card
  (`view: map` still shows it alone). The change against last month is no
  longer colored as if fewer kilometers were bad news.
- **Efficiency: your range against the car's.** Under the real range, bars
  set it against the car's own estimate and, once trips have their weather,
  against what the same charge would go at 15–25 °C. The chart by outside
  temperature draws mild weather as a dashed line to read each band against,
  and marks today's band: with *Weather along the route* on, the integration
  asks Open-Meteo once a day for the temperature where each car is parked
  (to about 1 km; at home for a car that never sent a position) and keeps only
  the date and the temperatures, as the *Real Range* sensor's
  `outside_temp_c` and `outside_temp_date`. The footnote says why this
  consumption reads higher than single trips': it counts everything between
  two charges, parked hours and preconditioning included.
- **The card loads only your language.** Its texts are one file per language,
  and a browser loads English plus the language Home Assistant is set to,
  about 150 KB less than before. Until your language has arrived, the card
  shows English for a moment.
- **Tapping the lock-screen card opens Home Assistant, or your car's
  dashboard.** Until now a tap on the *Charging on the lock screen* card opened
  the car's device page under Settings. It opens Home Assistant's start page,
  and the new *Open on tap* setting in the blueprint takes a dashboard of your
  own, such as `/dashboard-car`. A whole address pasted from the browser works
  too.
  [Automations](https://github.com/JustChr/BavarianData/wiki/Feature-Automations#starter-blueprints)
- **State values other integrations and automations may read** (#300). An
  automation that compares against one of the old values needs the new one:
  - *Battery Health* while learning: `Learning (3/10)` → `learning_3`
    (`learning_0` … `learning_10`); it still displays as *Learning (3/10)*.
  - *Tire Condition*: `GOOD` → `good`, `DATA_OK` → `data_ok` (lowercase, like
    every other enum state).
  - *Phase number* gains the options `1-phases`, `2-phases`, `3-phases`, and
    the departure-time display `no_display_departure_time`. The values the car
    sends are unchanged.
- **For integrations that read our entities:** no entity is renamed or
  re-keyed. Beside the state values above, there is the new *Charging Cable*
  sensor, and *Charged Energy (Session)* and *Real Range* gain the attributes
  above.

### Fixed
- **Every BMW status shows in your language.** 202 states of 40 sensors
  (charging end reason, cable lock, charging mode, preconditioning,
  bidirectional charging and more) showed in English on a German, French or
  any other non-English install, and many read awkwardly in English too
  ("Dont display"). All of them have proper labels in all ten languages, and
  no state shows a raw value any more: *3-PHASES* reads *3 phases*, an iX's
  *NO_DISPLAY_DEPARTURE_TIME* has a label, the tire traffic light (*green*)
  and *Tire Condition* (*DATA_OK*) are translated, and *Battery Health*'s
  *Learning (n/10)* is shown in your language. The German labels were written
  and checked by @stepas72, a native speaker (#300).
- **The lock-screen card keeps updating on an iPhone.** When the charging
  power jumped right after the start, *Charging on the lock screen* sent the
  card several times within a minute. Before the iPhone had told Home
  Assistant where the card's updates go, each of those sends started a new
  card, and the one on the screen could stop updating for the rest of the
  charge, with no countdown. After each refresh, only a stop or a pause is
  sent within the next 3 minutes, and a new charge first ends any card left
  over from an earlier one.
- **The lock-screen card no longer uses up your phone's notifications.** A
  phone gets at most 500 notifications a day from Home Assistant, and every
  refresh of the card counts. A long charge with a swinging wallbox could go
  past that, and the phone then got message after message saying the limit
  was reached. The card refreshes every 5 minutes instead of every 2 (if you
  kept the default) and never within 3 minutes of the last refresh, so even a
  whole day of charging stays under 500.
- **Setup no longer waits forever when you click an old bookmark.** Every
  setup makes a new **Activate BMW data** button. One kept from an earlier
  try reported to an address Home Assistant had already closed, but the
  portal still said "Home Assistant will continue automatically" while the
  setup dialog kept waiting. The bookmark tells you it is from an earlier
  setup and asks you to drag the new one, and the setup steps say to replace
  an older bookmark instead of "once". Thanks to @cloudbr34k84 (#293).
- **One failed address lookup no longer makes the next trip from the same
  place "Unknown" too.** With *Resolve addresses* on, a lookup at
  OpenStreetMap that timed out or found the server busy was remembered as
  "no address" for that spot until Home Assistant restarted. So the trip
  that ended there and the next one starting there both read Unknown. Such
  a lookup is tried once more a few seconds later, and only a real answer
  is remembered. Thanks to @mihabo1 (#294).
  [Trips](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#privacy-by-default)
- **The configurator's other pictures no longer vanish for a minute after a
  redraw.** Submitting *Configure → Vehicle image* (or picking an upholstery)
  redraws the plain 360° spin first and the rest behind it. Until then the
  card lost the interior, lights-on and night spins, the top view and the
  equipment names for about a minute. They stay until the new ones are ready.

## [0.9.28-beta.5] - 2026-11-09

### Added
- **What a charge has cost and drawn so far.** While the car charges, the
  *Charged Energy (Session)* sensor now also carries the charge it began at
  (`soc_start`), its cost so far at your tariff (`cost_so_far`, `currency`,
  `cost_partial`) and the share from your solar (`solar_percent`). At home
  only, as with a finished charge's cost; empty, never 0, when it can't be
  told. The dashboard card uses them while the car charges.

- **A card for the car itself: `view: car`.** The car's own top-down drawing
  with whatever is open lit up and each tire's state on its wheel, the four
  pressures at its corners (tap one for its size, tread, season and how long
  it has left), and a line each for the doors and lock, Check Control, the
  service items, the 12 V battery, battery health and your lease or yearly
  mileage limit. A banner on top says the most pressing thing, or that all is
  good. The tires, closures, health and mileage cards stay as they are.

- **The overview as a hub: `hub: true`.** Turn on *Rooms under the overview*
  in the card editor and the overview lists Charging, Trips, Efficiency and
  Car under its tiles (Fuel instead of Charging and Efficiency on a petrol or
  diesel car, and after Charging on a plug-in hybrid), each with what it would
  say first: this month's kWh and cost, this month's kilometers and trips, the
  real range and consumption, and
  whether all is well with the car or what isn't. While the car charges or
  drives, that row says so. A tap opens the room in the same card, with an
  arrow at its top back to the overview. Off by default, so every card stays
  as it is.

- **Small cards and a garage.** `view: glance` is a tile half a dashboard
  section wide: the car's picture, its charge (or tank) and range, a thin bar,
  the top line, and the lock and plug as small icons. `view: row` is the same
  in one line, for a phone's first screen. `view: garage` lists every car of
  every account in one card, one row each. A tap opens the car's charge, or,
  with *Open on tap* (`navigation_path:`), another dashboard, such as one
  holding the hub. Every view now tells a sections dashboard how wide it
  likes to be, so none can be shrunk narrower than it reads.

### Changed
- **The card's overview says what the car is doing.** Under the photo, one
  line in words: *Ready to go*, *Charging · done at 05:40*, *On the road*,
  *Waiting to charge*, *Charge soon* or, in red, *Something's open*, with the
  facts behind it underneath (where, since when, what is open: *Door open ·
  2 windows open*). Tap it for the entity behind it, such as the minutes left
  of a charge. An open door outranks
  a charge, so one left open overnight on the drive is never hidden behind
  *done at*. The words replace the badges that sat on the photo; the drawing
  of what is open stays there (card 2.0.0).
- **A bar instead of the ring.** The charge (or the tank) is a bar with the
  target as a tick: while charging, what this charge added is striped; on a
  drive, what it used shows faintly. The range sits beside it, with what the
  car really does the way you drive. A plug-in hybrid shows its tank as a
  second line under the battery.
- **Tiles that follow the car.** Without your own `tiles:`, the overview shows
  the four that fit the moment: lock, plug, tires and location when parked;
  power, energy added, solar share and cost while charging; distance, time and
  charge used on a drive; what is open when something is. Your own `tiles:`
  stay as they are, in every situation. Labels are no longer in capitals.
- **Charging history, every month in figures.** Each month, not only the
  current one, opens with what was charged, what it cost (with the price per
  kWh, *at least* when a charge at home wasn't priced in full) and how many
  charges, how many of them away; a bar of where the energy came from (sun, house battery,
  grid, away) and the kWh of each day. Each charge shows its from → to as a
  small bar and its cost under the kWh; an open one draws its average power
  as a dashed line. The charge in progress sits on top while it runs, with
  what it added and cost so far.
- **Trips by day, and the map as a tab.** The trips view lists each day under
  its own heading with the day's distance; a trip shows its type as a colored
  dot, its time, duration and the weather on the way, and its consumption
  beside the distance, green when it took less than the month's average and
  amber when more. Tap a type under the month's split to list only those
  trips. A *List | Map* switch opens the trip map inside the same card
  (`view: map` still shows it alone). Labels across the card are no longer in
  capitals, and the change against last month is no longer colored as if
  fewer kilometers were bad news.
- **Efficiency: your range against the car's.** Under the real range, bars
  set it against the car's own estimate and, once trips have their weather,
  against what the same charge would go at 15–25 °C. The chart by outside
  temperature draws mild weather as a dashed line to read each band against,
  and marks today's band: with *Weather along the route* on, the integration
  asks Open-Meteo once a day for the temperature where each car is parked
  (to about 1 km; at home for a car that never sent a position) and keeps only
  the date and the temperatures, as the *Real Range* sensor's
  `outside_temp_c` and `outside_temp_date`.
  The footnote says why this consumption reads higher than single trips': it
  counts everything between two charges, parked hours and preconditioning
  included.
- **The card shows when a charge will be done.** While the car charges, the
  overview's *Time to full* tile now reads *Done at 05:40* (with the weekday
  when that isn't today) instead of the minutes left, which are a tap away.
- **The card loads only your language.** Its texts are now one file per
  language, and a browser loads English plus the language Home Assistant is
  set to, about 150 KB less than before. Until your language has arrived, the
  card shows English for a moment.
- **For integrations that read our entities:** nothing is renamed or re-keyed;
  *Charged Energy (Session)* and *Real Range* only gain the attributes above.

## [0.9.28-beta.4] - 2026-11-08

### Added
- **A Charging Cable sensor for every car with a charging port.** It is Home
  Assistant's standard plug sensor: *Plugged in* or *Unplugged*, the same in
  every language, so other integrations and automations that look for one
  find it. It follows the car's charging-port status by the same rule as the
  evcc bridge, and reads unknown while the port reports `invalid`. The card's
  plug tile now shows it. For integrations: `unique_id` `<VIN>_charging_cable`,
  `translation_key` `charging_cable`, device class `plug`. Thanks to
  @henrikekblad (SpotNav#2).

### Fixed
- **Setup no longer waits forever when you click an old bookmark.** Every
  setup makes a new **Activate BMW data** button. One kept from an earlier
  try reported to an address Home Assistant had already closed, but the
  portal still said "Home Assistant will continue automatically" while the
  setup dialog kept waiting. The bookmark now tells you it is from an earlier
  setup and asks you to drag the new one, and the setup steps say to replace
  an older bookmark instead of "once". Thanks to @cloudbr34k84 (#293).
- **The lock-screen card keeps updating on an iPhone.** When the charging
  power jumped right after the start, *Charging on the lock screen* sent the
  card several times within a minute. Before the iPhone had told Home
  Assistant where the card's updates go, each of those sends started a new
  card, and the one on the screen could stop updating for the rest of the
  charge, with no countdown. Now, after each refresh, only a stop or a pause
  is sent within the next 3 minutes, and a new charge first ends any card left
  over from an earlier one.
- **The lock-screen card no longer uses up your phone's notifications.** A
  phone gets at most 500 notifications a day from Home Assistant, and every
  refresh of the card counts. A long charge with a swinging wallbox could go
  past that, and the phone then got message after message saying the limit
  was reached. The card now refreshes every 5 minutes instead of every 2 (if
  you kept the default) and never within 3 minutes of the last refresh, so
  even a whole day of charging stays under 500.

## [0.9.28-beta.3] - 2026-11-08

### Fixed
- **Every BMW status now shows in your language.** 202 states of 40 sensors
  (charging end reason, cable lock, charging mode, preconditioning, bidirectional
  charging and more) showed in English on a German, French or any other
  non-English install, and many read awkwardly in English too ("Dont display").
  All of them now have proper labels in all ten languages. The German ones were
  written and checked by @stepas72, a native speaker (#300).
- **The phase count, the departure-time display and the tyre sensors no longer
  show raw values.** *3-PHASES* reads *3 phases*, an iX's
  *NO_DISPLAY_DEPARTURE_TIME* has a label, the tyre traffic light (*green*) and
  *Tire Condition* (*DATA_OK*) are translated, and *Battery Health*'s
  *Learning (n/10)* is shown in your language. Thanks to @stepas72 (#300).

### Changed
- **State values other integrations and automations may read** (#300):
  - *Battery Health* while learning: `Learning (3/10)` → `learning_3`
    (`learning_0` … `learning_10`); it still displays as *Learning (3/10)*.
  - *Tire Condition*: `GOOD` → `good`, `DATA_OK` → `data_ok` (lowercase, like
    every other enum state).
  - *Phase number* gains the options `1-phases`, `2-phases`, `3-phases`, and
    the departure-time display `no_display_departure_time`. The values the car
    sends are unchanged.

## [0.9.28-beta.2] - 2026-11-07

### Added
- **The diagnostics download says whether BMW granted the REST API.** It now
  lists the permissions BMW gave your client: their names, never a token. A
  client without *CarData API* still streams, but BMW refuses every fetch,
  the car's picture and *Discover vehicles* with HTTP 403. Until now nothing
  in the download told those two apart. Thanks to @strybushnyi (#296).
  [Download diagnostics](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#download-diagnostics)

### Fixed
- **One failed address lookup no longer makes the next trip from the same
  place "Unknown" too.** With *Resolve addresses* on, a lookup at
  OpenStreetMap that timed out or found the server busy was remembered as
  "no address" for that spot until Home Assistant restarted. So the trip
  that ended there and the next one starting there both read Unknown. Such
  a lookup is now tried once more a few seconds later, and only a real answer
  is remembered. Thanks to @mihabo1 (#294).
  [Trips](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#privacy-by-default)

## [0.9.28-beta.1] - 2026-11-06

### Changed
- **Tapping the lock-screen card opens Home Assistant, or your car's
  dashboard.** Until now a tap on the *Charging on the lock screen* card opened
  the car's device page under Settings. It now opens Home Assistant's start
  page, and the new *Open on tap* setting in the blueprint takes a dashboard of
  your own, such as `/dashboard-car`. A whole address pasted from the browser
  works too.
  [Automations](https://github.com/JustChr/BavarianData/wiki/Feature-Automations#starter-blueprints)

### Fixed
- **The configurator's other pictures no longer vanish for a minute after a
  redraw.** Submitting *Configure → Vehicle image* (or picking an upholstery)
  redraws the plain 360° spin first and the rest behind it. Until then the card
  lost the interior, lights-on and night spins, the top view and the equipment
  names for about a minute. They now stay until the new ones are ready.

## [0.9.27] - 2026-11-06

Promotes 0.9.27-beta.1 to beta.5. Trips can now record the weather along the way, and the Efficiency view shows how much more your car uses in the cold. The configurator picture can show your car's real upholstery, and charges in a carport zone count as home.

After updating, reload Home Assistant in your browser once: a tab left open across the update can show *Configure* screens with empty lines ([Troubleshooting](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#configure-empty-after-update)).

### Added
- **Weather along the route: how much more the car uses in the cold.** CarData
  sends no outside temperature, so the integration can now look it up. Turn on
  *Configure → Trips → Weather along the route* (off by default, one switch for
  all cars). During a drive the integration keeps a waypoint every 5 minutes or
  5 km. After the trip it asks Open-Meteo (free, no key, no BMW quota) for the
  15-minute weather at each one, corrected for the ground height there. Each trip
  then stores its temperature, rain and wind along the way, never the
  coordinates. Trips stored before are filled in too. The *Efficiency* card view
  gains a chart of consumption per 5 °C band, each bar with its own figure, and
  once there are 100 km of trips on both sides it says how much more the car
  uses below 5 °C than at 15–25 °C. A trip's detail shows its outside
  temperature, and `get_efficiency`, `get_trips` and the CSV export carry the
  figures. What leaves your house is each trip's route, to about 1 km, sent to
  Open-Meteo once.
  [Trips](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#weather-along-the-route-opt-in)
- **The configurator picture can show your car's real upholstery.** BMW's
  data doesn't say what a car's seats are covered in, so the 360° interior
  always showed BMW's default, black on most cars. With *Configure → Vehicle
  image* set to BMW's configurator, the screen now opens a menu with
  **Upholstery**: pick the car, then its upholstery from the list BMW's
  configurator has for that model, under BMW's own names in the language of the
  market that sold the car. Submit redraws that car; the card's interior then
  shows it, and the Equipment view lists it with the paint and wheels. Left at
  *BMW's default*, the picture stays as it was. Thanks to @caribbeann, who
  worked out how to ask BMW's configurator for it (#286).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#vehicle-image)

### Changed
- **BavarianData is listed under Cars & EVs and EV charging in Home
  Assistant's new Marketplace.** Home Assistant 2026.11 replaced HACS with the
  built-in Marketplace (*Settings → Marketplace*); BavarianData now names its
  categories, so it turns up when you browse them, not only by search. Nothing
  changes for an existing install: the Marketplace takes it over from HACS by
  itself, with its update entity and settings.
- **The manual describes the Marketplace.** *Install* walks through
  *Settings → Marketplace*, the pre-release switch and adding it from its
  GitHub link, and keeps the HACS steps for Home Assistant 2026.3 to 2026.10.
  The manual's menu now groups the features into Charging, Driving, Automate &
  connect and Your account; Troubleshooting opens with an index of its
  sections; the Trips, Map, Efficiency and Vehicle image screens have their
  pictures; and notes about problems old versions had are gone.
- **The dashboard card comes in several files now.** Its code is split into one
  file per group of views, which the card loads from beside itself. Nothing
  looks or works differently. A reverse proxy has to forward everything under
  `/bavariandata/`, as before; if the card stays missing, the
  [Troubleshooting page](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#custom-element-doesnt-exist-app)
  says how to check.
- **The Efficiency view's monthly chart shows each bar's figure.** *Consumption
  by month* labelled only the top of the scale, which read like the first bar's
  value. Each bar now has its own kWh/100 km above it, and the corner names the
  unit.

### Fixed
- **The BMW configurator picture shows older cars in their real paint, with
  their equipment (#277, thanks @jowi1968).** Some cars, such as a 2021 X3,
  name their paint and factory options differently in BMW's basic data. The
  configurator was then sent neither, drew the car in BMW's default blue and
  listed no equipment. Both spellings are read now, and the paint code and
  equipment codes in the car's basic vehicle info show for these cars too.
  Choose *Configure → Vehicle image* and save once to draw the car again.
- **The dashboard card no longer floods the log while an account reloads
  (#277, thanks @jowi1968).** Saving a *Configure* screen reloads the account
  for a moment. A card view that asked for its history right then (charging,
  places, trips, map, efficiency, fuel or mileage) asked again at once after
  each refusal, and the log filled with "No loaded BavarianData account"
  errors, 172 in one second. A view that couldn't load now tries again after
  30 seconds.
- **A charge in a carport or driveway zone counts as home.** Home
  Assistant files a car under the smallest zone it is in, so a zone drawn at the
  house made every charge there look like one away from home: no wallbox meter,
  no solar/grid split and no home tariff. A charge inside your Home zone and
  within 150 m of its center is now home, whichever smaller zone it is in; trips
  ending there show Home too. Zone triggers still name the smaller zone, and a
  zone further out in a Home zone widened for presence stays a place of its own.
  Charges already recorded keep what they had.
- **A slow answer from BMW no longer stops the daily refresh.** A request that
  ran out of time skipped the remaining cars and ended the daily refresh until
  Home Assistant restarted. It now fails like any other refused request, that
  car tries again the next day, and the refresh carries on.
- **One wrong odometer reading can no longer hold up the mileage figures.** A
  reading no car could have driven to, such as a value in the wrong unit, kept
  every true reading after it out of the daily log until the car caught up,
  which could take months. The next reading that follows on from the day before
  it now takes its place.

## [0.9.27-beta.5] - 2026-11-06

### Added
- **The configurator picture can show your car's real upholstery.** BMW's
  data doesn't say what a car's seats are covered in, so the 360° interior
  always showed BMW's default, black on most cars. With *Configure → Vehicle
  image* set to BMW's configurator, the screen now opens a menu with
  **Upholstery**: pick the car, then its upholstery from the list BMW's
  configurator has for that model, under BMW's own names in the language of the
  market that sold the car. Submit redraws that car; the card's interior then
  shows it, and the Equipment view lists it with the paint and wheels. Left at
  *BMW's default*, the picture stays as it was. Thanks to @caribbeann, who
  worked out how to ask BMW's configurator for it (#286).
  [Settings](https://github.com/JustChr/BavarianData/wiki/Settings-Reference#vehicle-image)

### Fixed

- **A charge in a carport or driveway zone counts as home again.** Home
  Assistant files a car under the smallest zone it is in, so a zone drawn at the
  house made every charge there look like one away from home: no wallbox meter,
  no solar/grid split and no home tariff. A charge inside your Home zone and
  within 150 m of its center is now home, whichever smaller zone it is in; trips
  ending there show Home too. Zone triggers still name the smaller zone, and a
  zone further out in a Home zone widened for presence stays a place of its own.
  Charges already recorded keep what they had.
- **A slow answer from BMW no longer stops the daily refresh.** A request that
  ran out of time skipped the remaining cars and ended the daily refresh until
  Home Assistant restarted. It now fails like any other refused request, that
  car tries again the next day, and the refresh carries on.
- **One wrong odometer reading can no longer hold up the mileage figures.** A
  reading no car could have driven to, such as a value in the wrong unit, kept
  every true reading after it out of the daily log until the car caught up,
  which could take months. The next reading that follows on from the day before
  it now takes its place.

## [0.9.27-beta.4] - 2026-11-05

### Changed
- **The Efficiency view's bar charts show each bar's figure.** *Consumption by
  month* and *Consumption by outside temperature* labelled only the top of the
  scale, which read like the first bar's value. Each bar now has its own
  kWh/100 km above it, and the corner names the unit. A temperature band with too
  few kilometres behind it still shows a stub without a figure.

## [0.9.27-beta.3] - 2026-11-05

### Fixed
- **Weather along the route never filled in older trips.** Two minutes after
  the switch went on (or after a restart), the look-up for trips stored before
  stopped at once, and Home Assistant logged a warning that BavarianData "calls
  hass.async_create_task from a thread other than the event loop". A failed
  look-up's one retry would have stopped the same way. Both now run as they
  should. A trip's own look-up right after the drive was not affected.

## [0.9.27-beta.2] - 2026-11-05

### Added
- **Weather along the route: how much more the car uses in the cold.** CarData
  sends no outside temperature, so the integration can now look it up. Turn on
  *Configure → Trips → Weather along the route* (off by default, one switch for
  all cars). During a drive the integration keeps a waypoint every 5 minutes or
  5 km. After the trip it asks Open-Meteo (free, no key, no BMW quota) for the
  15-minute weather at each one, corrected for the ground height there. Each trip
  then stores its temperature, rain and wind along the way, never the
  coordinates. Trips stored before are filled in too. The *Efficiency* card view
  gains a chart of consumption per 5 °C band, and once there are enough trips on
  both sides it says how much more the car uses below 5 °C than at 15–25 °C. A
  trip's detail shows its outside temperature, and `get_efficiency`, `get_trips`
  and the CSV export carry the figures. What leaves your house is each trip's
  route, to about 1 km, sent to Open-Meteo once.
  [Trips](https://github.com/JustChr/BavarianData/wiki/Feature-Trips#weather-along-the-route-opt-in)

### Changed
- **The dashboard card comes in several files now.** Its code is split into one
  file per group of views, which the card loads from beside itself. Nothing
  looks or works differently. A reverse proxy has to forward everything under
  `/bavariandata/`, as before; if the card stays missing, the
  [Troubleshooting page](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#custom-element-doesnt-exist-app)
  says how to check.

## [0.9.27-beta.1] - 2026-11-05

### Fixed
- **The BMW configurator picture shows older cars in their real paint, with
  their equipment (#277, thanks @jowi1968).** Some cars, such as a 2021 X3,
  name their paint and factory options differently in BMW's basic data. The
  configurator was then sent neither, drew the car in BMW's default blue and
  listed no equipment. Both spellings are read now, and the paint code and
  equipment codes in the car's basic vehicle info show for these cars too.
  Choose *Configure → Vehicle image* and save once to draw the car again.
- **The dashboard card no longer floods the log while an account reloads
  (#277, thanks @jowi1968).** Saving a *Configure* screen reloads the account
  for a moment. A card view that asked for its history right then (charging,
  places, trips, map, efficiency, fuel or mileage) asked again at once after
  each refusal, and the log filled with "No loaded BavarianData account"
  errors, 172 in one second. A view that couldn't load now tries again after
  30 seconds.

### Changed
- **BavarianData is listed under Cars & EVs and EV charging in Home
  Assistant's new Marketplace.** Home Assistant 2026.11 replaced HACS with the
  built-in Marketplace (*Settings → Marketplace*); BavarianData now names its
  categories, so it turns up when you browse them, not only by search. Nothing
  changes for an existing install: the Marketplace takes it over from HACS by
  itself, with its update entity and settings.
- **The manual describes the Marketplace.** *Install* walks through
  *Settings → Marketplace*, the pre-release switch and adding it from its
  GitHub link, and keeps the HACS steps for Home Assistant 2026.3 to 2026.10.
  The manual's menu now groups the features into Charging, Driving, Automate &
  connect and Your account; Troubleshooting opens with an index of its
  sections; the Trips and Map card views have their pictures; and notes about
  problems old versions had are gone.

## [0.9.26] - 2026-11-04

Promotes 0.9.26-beta.1. Your BMW's live battery can now go to ABRP (A Better Routeplanner), so a route plan starts from the real charge level, with a free ABRP account and no API quota.

### Added
- **ABRP (A Better Routeplanner) live data.** *Configure → Share live data →
  ABRP* sends the car's charge level, charging (and whether from a DC charger),
  charging power, parked or driving, odometer and range to ABRP, so a route
  plan starts from the real battery. It runs off BMW's stream, so it costs no
  API quota, and it works with a free ABRP account (one saved car). Off by
  default, per car, with the car token from the ABRP app (the car's *Live data*
  → *Custom connection* → *Copy token*); switching on checks the token right
  away. The position goes only with a second switch, also off by default. A
  value the car hasn't reported is left out, never sent as zero, and the last
  known values are repeated every 30 seconds so ABRP doesn't drop the car.
  Releases carry BavarianData's own ABRP key; an own key can be entered if that
  one ever stops working. New manual page:
  [ABRP live data](https://justchr.github.io/BavarianData/docs/abrp/).

### Changed
- **The MQTT bridge moved one level down**, to *Configure → Share live data →
  MQTT bridge (evcc & more)*, next to ABRP. Its settings are unchanged.

## [0.9.26-beta.1] - 2026-11-04

### Added
- **ABRP (A Better Routeplanner) live data.** *Configure → Share live data →
  ABRP* sends the car's charge level, charging (and whether from a DC charger),
  charging power, parked or driving, odometer and range to ABRP, so a route
  plan starts from the real battery. It runs off BMW's stream, so it costs no
  API quota, and it works with a free ABRP account (one saved car). Off by
  default, per car, with the car token from the ABRP app (the car's live data,
  *Generic*); switching on checks the token right away. The position goes only
  with a second switch, also off by default. A value the car hasn't reported is
  left out, never sent as zero, and the last known values are repeated every
  30 seconds so ABRP doesn't drop the car. Releases carry BavarianData's own
  ABRP key; an own key can be entered if that one ever stops working.

### Changed
- **The MQTT bridge moved one level down**, to *Configure → Share live data →
  MQTT bridge (evcc & more)*, next to ABRP. Its settings are unchanged.

## [0.9.25] - 2026-11-03

Promotes 0.9.25-beta.1 to 0.9.25-beta.7. A charge now shows on your phone's lock screen, the blueprints install and update themselves, and a car's whole stream can be shared with other apps over MQTT. A finished charge is announced at once, the API quota resets at 00:00 UTC as BMW's does, and the daily refresh is back to 2 requests per car.

### Added
- **Blueprint: Charging on the lock screen** (0.9.25-beta.3). While the car
  charges, your phone's lock screen shows a Live Activity (iPhone, also in the
  Dynamic Island) or a Live Update (Android): the battery as a bar up to the
  target, the level, target and charging power in the corner
  (`75 → 80 % · 10.2 kW`), and a countdown to the target that the phone runs
  by itself. It refreshes every few minutes and at once when the power changes
  by a tenth or more. BMW often sends the car's charging power late (on a test
  charge 4.1 kW for over 40 minutes while the wallbox delivered 10.1 kW), so
  the optional *Wallbox power* setting shows your wallbox's figure while the car
  is at home. A stop short of the target stops the countdown and shows ⏸ until
  the car carries on or the charge ends. At the end the card shows ✓ and the
  level reached (or both levels, short of the target), the energy, the cost
  with a tariff set and how long it took (`✓ 80 % · +15.9 kWh · 4.07 EUR · 1 h
  52 min`), then clears itself. After a restart it picks up a charge that is
  still running. It uses symbols instead of words, so it reads the same in
  every language. Needs the Companion app: iOS 17.2 with Home Assistant 2026.7
  or later, or Android 16.
- **The blueprints come with the integration** (0.9.25-beta.3). All nine are
  installed under Settings → Automations & scenes → Blueprints, with no import
  by URL, and each update brings their latest version: automations made from
  them pick it up at once. Copies imported by URL before are kept up to date
  too; Home Assistant keeps those in a folder of their own, so each shows up
  twice, and once no automation uses the older copy you can delete it. A
  blueprint you changed by hand is left alone.
- **Share a car's whole stream with other apps** (0.9.25-beta.3). BMW allows
  one stream per account, so a MagicMirror module, a Garmin widget or your own
  script couldn't read it next to Home Assistant. **Configure → MQTT bridge
  (evcc & more)** now has **Share this car's whole stream**: every value BMW
  streams goes on Home Assistant's MQTT broker, each message as BMW sent it on
  `bavariandata/VIN/stream` and the latest value of each field on its own
  retained topic under it. Off by default and set per car. The position and
  the navigation destination are left out unless you turn **Leave out the
  position** off. Switching it off removes what it published. No API cost.

### Changed
- **The service items are back in the one telematics container**
  (0.9.25-beta.1). From 16 Oct 2026 BMW refused Condition Based Service for
  about a week, and with it every container that held it, so since v0.9.20 they
  had a container of their own. BMW has answered them every day since 23 Oct,
  so the daily refresh is back to **2 requests per car** (the container and the
  tire diagnosis), and **Fetch telematics data** to one. On its first fetch
  after the update, an install replaces its container once (about three
  requests) and deletes the service items' container at BMW.
- **The evcc / wallbox bridge is now the MQTT bridge (evcc & more)**
  (0.9.25-beta.3), with the stream sharing above beside the evcc switch, now
  labeled *Publish this car for evcc*. The evcc configuration screen only
  follows when evcc is on for the car.
- **A finished charge is announced at once** (0.9.25-beta.3). When the car
  reports the charge as ended, *Charging completed* and the other end events
  now fire right away; with the cable still in they used to wait 5 minutes for
  a possible resume. A stop short of the target is a pause first: after 2
  minutes the new **Charging paused** trigger fires, and **Charging resumed**
  if it carries on. The charging history still keeps such a charge as one
  session, and only after 5 minutes stopped does it end as *stopped before the
  target*. Both are new device triggers and events
  (`bavariandata_charging_paused` / `bavariandata_charging_resumed`).
- **Pick your phones from a list** (0.9.25-beta.3). *Notify when charging
  completes* and *Stop charging at target %* now take the phones as devices of
  the Companion app (several at once) instead of a typed notification service.
  A service typed in before moves under *Older setting* and keeps working.
- **The blueprints' car picker lists only cars** (0.9.25-beta.3). *Notify when
  charging completes* and *Car left open at night* also offered the account's
  own *BMW CarData* device, which has no car behind it.

### Fixed
- **The API quota now resets when BMW's does: at 00:00 UTC** (0.9.25-beta.2).
  BMW confirmed that its 50 requests a day are counted per calendar day (UTC)
  and do not roll over 24 hours after each request. The integration counted a
  rolling 24 hours, so after a busy day it could hold back requests BMW would
  still have answered. **API Quota Remaining**, its `next_reset` attribute and
  the quota repair now follow BMW's day.
- **Blueprint *Stop charging at target %* loads again** (0.9.25-beta.3).
  Current Home Assistant refuses its `max_exceptions` line, so an automation
  made from it was invalid and never switched the charger off. The integration
  now installs the fixed version itself; an automation made from it works again
  after the update.
- ***Notify when charging completes* says "80%"** (0.9.25-beta.6), not "80.0%".

## [0.9.25-beta.7] - 2026-11-03

### Fixed
- **The lock-screen card shows up again when a charge starts.** Since beta.6
  the card checks on every round whether the charge has ended, and on the
  first round it could still read the last charge's *charging ended*: the
  start comes a moment before the charging status says so. It then stopped
  before sending anything. The first round no longer checks.
- **The lock-screen card stops counting down when the car stops.** A car that
  stops short of its target with the cable still in gets five minutes to carry
  on before the charge counts as over, and all that time the card kept counting
  down as if it were still charging. It now stops the countdown at once and
  shows ⏸; if the car carries on, the countdown comes back.

## [0.9.25-beta.6] - 2026-11-03

### Changed
- **A clearer lock-screen card.** *Charging on the lock screen* shows the
  battery as a bar up to the target, so a charge no longer starts on an empty
  bar, and the corner names the target next to the level and the power
  (`75 → 80 % · 10.2 kW`), where the countdown used to hide it. Without a
  countdown, the line under the car's name shows the target and the energy so
  far (`→ 80 % · +6.3 kWh`) rather than repeating the corner. The finished card says how long the charge took, and
  uses symbols instead of English words (`✓ 80 % · +15.9 kWh · 4.07 EUR · 1 h
  52 min`, or `61 % / 80 %` short of the target), so it reads the same in every
  language.

### Fixed
- **Blueprints imported by URL get the updates too.** Home Assistant keeps a
  blueprint imported by URL in a folder of its own, not in the one the
  integration installs to since beta.3, so each imported blueprint showed up
  twice and the imported copy was never updated. Both copies are now kept up to
  date (one changed by hand is still left alone). Once no automation uses the
  older copy, you can delete it.
- **The lock-screen card shows the result when a charge ends.** Since beta.4 a
  charge's end often came while the card was busy following the power, which
  falls to 0 in the same moment, so the card never got the result and kept
  showing the charge. The result now has a run of its own. Its duration comes
  from the charge's own start, so it also shows after a restart, and at the
  target the corner reads `80 %` rather than `80 → 80 %`.
- ***Notify when charging completes* says "80%"**, not "80.0%".

## [0.9.25-beta.5] - 2026-11-03

### Added
- **The lock-screen card can show your wallbox's power.** BMW often sends the
  car's charging power late: on a test charge it said 4.1 kW for over 40 minutes
  while the wallbox delivered 10.1 kW. *Charging on the lock screen* has a new
  optional setting, *Wallbox power*: pick your wallbox's power sensor, and while
  the car is at home and the wallbox draws power, the card shows that figure and
  refreshes as soon as it changes by a tenth or more.

## [0.9.25-beta.4] - 2026-11-03

### Changed
- **The lock-screen card follows the charging power at once.** *Charging on the
  lock screen* still refreshes every few minutes (*Update every*), and now also
  as soon as the charging power changes by a tenth or more, for example when a
  wallbox raises or lowers the current, or the car pauses. The integration
  updates the blueprint itself.

## [0.9.25-beta.3] - 2026-11-03

### Added
- **Blueprint: Charging on the lock screen.** While the car charges, your
  phone's lock screen shows a Live Activity (iPhone) or Live Update (Android): a
  bar from where the charge started to the target, the battery level, the
  charging power and a countdown to the target. When the charge ends it shows
  the energy (and the cost, with a tariff set), then clears itself. Needs the
  Companion app: iOS 17.2 with Home Assistant 2026.7 or later, or Android 16.
- **The blueprints come with the integration.** All nine are installed under
  Settings → Automations & scenes → Blueprints, with no import by URL, and each
  update brings their latest version: automations made from them pick it up at
  once. Copies imported by URL before are updated in place. A blueprint you
  changed by hand is left alone.
- **Share a car's whole stream with other apps.** BMW allows one stream per
  account, so a MagicMirror module, a Garmin widget or your own script couldn't
  read it next to Home Assistant. **Configure → MQTT bridge (evcc & more)** now
  has **Share this car's whole stream**: every value BMW streams goes on Home
  Assistant's MQTT broker, each message as BMW sent it on
  `bavariandata/VIN/stream` and the latest value of each field on its own
  retained topic under it. Off by default and set per car. The position and
  the navigation destination are left out unless you turn **Leave out the
  position** off. Switching it off removes what it published. No API cost.

### Changed
- **The evcc / wallbox bridge is now the MQTT bridge (evcc & more)**, with the
  stream sharing above beside the evcc switch, now labeled *Publish this car for
  evcc*. The evcc configuration screen only follows when evcc is on for the car.
- **A finished charge is announced at once.** When the car reports the charge
  as ended, *Charging completed* and the other end events now fire right
  away; with the cable still in they used to wait 5 minutes for a possible
  resume. A stop short of the target is a pause first: after 2 minutes the new
  **Charging paused** trigger fires, and **Charging resumed** if it carries on.
  The charging history still keeps such a charge as one session, and only after
  5 minutes stopped does it end as *stopped before the target*. Both are new
  device triggers and events (`bavariandata_charging_paused` /
  `bavariandata_charging_resumed`).
- **Pick your phones from a list.** *Notify when charging completes* and *Stop
  charging at target %* now take the phones as devices of the Companion app
  (several at once) instead of a typed notification service. A service typed
  in before moves under *Older setting* and keeps working.
- **The blueprints' car picker lists only cars.** *Notify when charging
  completes* and *Car left open at night* also offered the account's own
  *BMW CarData* device, which has no car behind it.

### Fixed
- **Blueprint *Stop charging at target %* loads again.** Current Home Assistant
  refuses its `max_exceptions` line, so an automation made from it was invalid
  and never switched the charger off. The integration now installs the fixed
  version itself; an automation made from it works again after the update.

## [0.9.25-beta.2] - 2026-11-02

### Fixed
- **The API quota now resets when BMW's does: at 00:00 UTC.** BMW confirmed
  that its 50 requests a day are counted per calendar day (UTC) and do not roll
  over 24 hours after each request. The integration counted a rolling 24 hours,
  so after a busy day it could hold back requests BMW would still have answered.
  **API Quota Remaining**, its `next_reset` attribute and the quota repair now
  follow BMW's day.

## [0.9.25-beta.1] - 2026-11-02

### Changed
- **The service items are back in the one telematics container.** From 16 Oct
  2026 BMW refused Condition Based Service for about a week, and with it every
  container that held it, so since v0.9.20 they had a container of their own.
  BMW has answered them every day since 23 Oct, so the daily refresh is back to
  **2 requests per car** (the container and the tire diagnosis), and
  **Fetch telematics data** to one. On its first fetch after the update, an
  install replaces its container once (about three requests) and deletes the
  service items' container at BMW.

## [0.9.24] - 2026-11-01

Promotes 0.9.24-beta.1 to 0.9.24-beta.4. A second phone can draw the route of an end-of-trip car, and the card's texts load from a file of their own. A wallbox meter that jumps back no longer bills a charge twice, refuels show up when a car's litres stop updating, the Tires view compares pressures in one unit, and the Trips and Charging views keep the last day of the month.

### Added
- **A second phone for the route of an end-of-trip car** (0.9.24-beta.1) (#231). **Configure → Trips → Route
  from a phone** takes a second phone and its in-car sensor, for a partner who drives
  the same car. If both phones rode along, the first one draws the route; the second
  one's is used when the first stayed home or ended elsewhere. Leave it empty and
  nothing changes. Thanks to Alex for the idea.

### Changed
- **The dashboard card keeps its texts in a file of its own** (0.9.24-beta.3) (card 1.16.0).
  `bavariandata-card-translations.js` sits beside the card, and the card loads it
  under the same version as itself, so a browser never mixes a new card with old
  texts. Nothing changes on your dashboard. If the card ever shows names like
  `no_vehicle_title` instead of words, see the Troubleshooting page.

### Fixed
- **The Tires view called a wheel "Low" when its sensors were shown in different units** (0.9.24-beta.2)
  (#235). BMW always sends kPa, but Home Assistant's display unit is a setting per sensor,
  so a wheel could read 2.3 bar against a target of 240 kPa and come out at -99 %. The
  card now converts bar, kPa and psi to one unit before comparing, and gives no verdict
  for a unit it does not know. Thanks to Rob801801 for the report.
- **The card's Trips and Charging views left out the last day of every month** (0.9.24-beta.3) (#238).
  A bare date such as `to: 2026-10-31` was read as midnight at the start of the 31st,
  so `get_trips`, `get_charging_sessions` and `get_charging_places` asked for a month
  without its last day. A bare date now covers the whole day, and it is a day in Home
  Assistant's time zone, not in UTC, so the first and last hours of a month no longer
  fall into the month next to it. A bare `to` for `fetch_charging_history` also runs
  to the end of its day now. Thanks to stepas72 for tracking it down.
- **A wallbox meter that jumps back for a moment no longer inflates a charge's cost
  and energy mix** (0.9.24-beta.4) (#197). Some integrations briefly report an old meter reading and
  then the real one again. That dip was read as a meter reset: the climb back was
  billed a second time, and the charge lost its measured `grid_kwh`. A reading that
  goes backwards now counts nothing until the next one shows what it was. If the
  meter comes back, the dip is ignored. If it keeps counting from the lower value,
  it was a real reset and counting starts again from there. The same rule applies
  to the charge estimate driven by the meter. Thanks to erwinweiss1955 for finding
  the cause.
- **A fuel litres reading that stopped updating no longer hides refuels** (0.9.24-beta.4) (#240).
  Some cars send the litres only with their occasional service call, so the reading
  can sit unchanged for weeks while the fuel level moves every drive. Refuels were
  looked for in the frozen litres and never found, and the Fuel view showed the old
  figure as the tank. Litres more than a day older than the fuel level are now left
  out: the Fuel view shows the level and finds refuels in it, until the litres
  update again.

## [0.9.24-beta.4] - 2026-11-01

### Fixed
- **A wallbox meter that jumps back for a moment no longer inflates a charge's cost
  and energy mix** (#197). Some integrations briefly report an old meter reading and
  then the real one again. That dip was read as a meter reset: the climb back was
  billed a second time, and the charge lost its measured `grid_kwh`. A reading that
  goes backwards now counts nothing until the next one shows what it was. If the
  meter comes back, the dip is ignored. If it keeps counting from the lower value,
  it was a real reset and counting starts again from there. The same rule applies
  to the charge estimate driven by the meter. Thanks to erwinweiss1955 for finding
  the cause.
- **A fuel litres reading that stopped updating no longer hides refuels** (#240).
  Some cars send the litres only with their occasional service call, so the reading
  can sit unchanged for weeks while the fuel level moves every drive. Refuels were
  looked for in the frozen litres and never found, and the Fuel view showed the old
  figure as the tank. Litres more than a day older than the fuel level are now left
  out: the Fuel view shows the level and finds refuels in it, until the litres
  update again.

## [0.9.24-beta.3] - 2026-11-01

### Changed
- **The dashboard card keeps its texts in a file of its own** (card 1.16.0).
  `bavariandata-card-translations.js` sits beside the card, and the card loads it
  under the same version as itself, so a browser never mixes a new card with old
  texts. Nothing changes on your dashboard. If the card ever shows names like
  `no_vehicle_title` instead of words, see the Troubleshooting page.

### Fixed
- **The card's Trips and Charging views left out the last day of every month** (#238).
  A bare date such as `to: 2026-10-31` was read as midnight at the start of the 31st,
  so `get_trips`, `get_charging_sessions` and `get_charging_places` asked for a month
  without its last day. A bare date now covers the whole day, and it is a day in Home
  Assistant's time zone, not in UTC, so the first and last hours of a month no longer
  fall into the month next to it. A bare `to` for `fetch_charging_history` also runs
  to the end of its day now. Thanks to stepas72 for tracking it down.

## [0.9.24-beta.2] - 2026-10-29

### Fixed
- **The Tires view called a wheel "Low" when its sensors were shown in different units**
  (#235). BMW always sends kPa, but Home Assistant's display unit is a setting per sensor,
  so a wheel could read 2.3 bar against a target of 240 kPa and come out at -99 %. The
  card now converts bar, kPa and psi to one unit before comparing, and gives no verdict
  for a unit it does not know. Thanks to Rob801801 for the report.

## [0.9.24-beta.1] - 2026-10-27

### Added
- **A second phone for the route of an end-of-trip car** (#231). **Configure → Trips → Route
  from a phone** takes a second phone and its in-car sensor, for a partner who drives
  the same car. If both phones rode along, the first one draws the route; the second
  one's is used when the first stayed home or ended elsewhere. Leave it empty and
  nothing changes. Thanks to Alex for the idea.

## [0.9.23] - 2026-10-26

Promotes 0.9.23-beta.1 to 0.9.23-beta.5. Pick your own tiles on the card's overview, read errors in your own language, and change the Client ID with Reconfigure. A car shows unavailable while BMW refuses the login, Assist tells a plug-in hybrid's fuel range from its electric range, and a charge that pauses or runs through a restart stays one session.

### Added
- **Choose the tiles on the card's overview** (0.9.23-beta.3). The grid below the ring can now
  show what you want, in the order you want: pick **Tiles** in the card editor,
  from ready-made tiles (tires, location, lock, distance this month, 12 V
  battery, odometer, tank, and the charging ones) or any entity of the car. In
  YAML it's `tiles:`, and a tile there can carry its own `name` and `icon`.
  Leave it empty and nothing changes. Thanks to mrVragec for the idea (#185).

### Changed
- **Entity icons come from Home Assistant's icon files** (0.9.23-beta.2). The
  integration's own sensors (charging energy and costs, battery health, real
  range, distance this month, tires, the account's quota and diagnostics
  sensors among them) no longer set an `icon` attribute; Home Assistant shows
  the same icon as before, and you can still change it per entity. Only a
  template or automation that reads `attributes.icon` of one of them notices.
- **Errors speak your language** (0.9.23-beta.2). When an action is refused (no car picked on
  a two-car account, a month that isn't `YYYY-MM`, no quota left, BMW not
  answering) or an account can't start, Home Assistant now shows the reason in
  any of the ten languages BavarianData ships, not only in English. The log
  stays English.
- **A car shows `unavailable` while BMW refuses the login** (0.9.23-beta.2). Until you sign in
  again, no data can arrive, so the car's entities no longer show their last
  values as if nothing were wrong, and the dashboard card says on every view
  that BMW refused the sign-in. A stream that drops or a car that stays quiet
  for hours is not affected: the entities keep the car's last report, as
  before. The account's diagnostic sensors stay available, and the connection
  sensor gets a `login_refused` attribute for automations. The log says once
  when BMW starts refusing and once when it accepts the login again.
- **Change the Client ID with Reconfigure** (0.9.23-beta.2). Home Assistant's *Reconfigure*
  entry on the integration now takes a new Client ID and signs in to BMW with
  it; the account keeps its cars, history and settings, and a Client ID of
  another BMW account is refused without changing anything. *Configure →
  Connection → Re-authorize with BMW* no longer asks for a Client ID: it signs
  in again with the one you have.
- **A petrol or diesel car's overview has more to show** (0.9.23-beta.3). Its grid used to
  hold the odometer at most; it now adds tires, location and distance this
  month, each only where the car has data for it. So does a car whose
  drivetrain the card can't tell. Electric cars and plug-in hybrids keep the
  grid they had.
- **A BMW server error reads "HTTP 502 (Bad Gateway)"** (0.9.23-beta.5) in the log and in a
  failed fetch, instead of the server's whole HTML page.

### Fixed
- **Assist tells a plug-in hybrid's fuel range from its electric range** (0.9.23-beta.1) (#203).
  Asked for the fuel range of a 530e, an AI agent answered with the 70 km of
  electric range instead of the 972 km in the tank: the car status only had one
  range, and it was the battery's. A plug-in hybrid now answers with electric,
  fuel and total range and its fuel level; a petrol or diesel car with its fuel
  range. The range check counts the tank too, and says whether the battery alone
  does the drive. The fuel range is the car's total range less its electric
  range; BMW sends no fuel range of its own. Battery cars answer as before.
- **The range check leads with the range you have left** (0.9.23-beta.1) (#203). Asked whether
  a 900 km drive fits, an agent answered "yes, with a reserve of 20 km" when
  142 km would be left: it took the safety margin the drive must stay above for
  the range left after it. The margin is now named as one, and the agent is told
  to give the range left.
- **A charge that pauses by itself stays one session** (0.9.23-beta.1) (#180). Some cars stop
  charging for a few minutes mid-charge and carry on by themselves; a MINI
  Cooper SE on a portable charger paused for 2:39 and 2:03 and was recorded as
  three charges. While the cable stays in, a stopped charge now waits five
  minutes for a resume instead of two; pulling the cable ends it at once, and a
  car that doesn't report its plug keeps the two minutes. A session now ends
  when charging stopped, not when the wait ran out; the end-of-charge events
  still fire after the wait.
- **Distance this month shows whole kilometers** (0.9.23-beta.4) (or miles). It read
  "1,460.00 km". A precision you set yourself on that entity stays.
- **A charge running through a Home Assistant restart is no longer cut short
  when the car stays quiet** (0.9.23-beta.5). Some cars, such as the i3, send nothing for
  a quarter of an hour after a restart. The charge was then filed as ended
  at the restart, and the rest of it never got a session. With a wallbox
  meter bound, a meter that keeps counting now shows the charge is still
  running, so it continues as one session. Thanks to erwinweiss1955 (#197).
- **The card keeps telling a car from the debug device on Home Assistant
  2027.10.** That release drops the device field the card read to recognize
  the debug device, so the card editor could have offered it as a car. The
  card now reads the device's owner under all three names Home Assistant uses.

### Documentation
- **A stream that stays connected but silent after a BMW outage:** (0.9.23-beta.5) check the
  car's Data Selection in the portal. The October outage deleted it for some
  cars, and saving it again brings the stream back. Thanks to SalimSwift (#209).

## [0.9.23-beta.5] - 2026-10-26

### Fixed
- **A charge running through a Home Assistant restart is no longer cut short
  when the car stays quiet.** Some cars, such as the i3, send nothing for
  a quarter of an hour after a restart. The charge was then filed as ended
  at the restart, and the rest of it never got a session. With a wallbox
  meter bound, a meter that keeps counting now shows the charge is still
  running, so it continues as one session. Thanks to erwinweiss1955 (#197).

### Changed
- **A BMW server error reads "HTTP 502 (Bad Gateway)"** in the log and in a
  failed fetch, instead of the server's whole HTML page.

### Documentation
- **A stream that stays connected but silent after a BMW outage:** check the
  car's Data Selection in the portal. The October outage deleted it for some
  cars, and saving it again brings the stream back. Thanks to SalimSwift (#209).

## [0.9.23-beta.4] - 2026-10-25

### Fixed
- **Distance this month shows whole kilometers** (or miles). It read
  "1,460.00 km". A precision you set yourself on that entity stays.
- **The tires tile no longer looks like a warning.** Its icon was an alert
  sign even with every tire fine; the color alone says whether to check them.

## [0.9.23-beta.3] - 2026-10-25

### Added
- **Choose the tiles on the card's overview.** The grid below the ring can now
  show what you want, in the order you want: pick **Tiles** in the card editor,
  from ready-made tiles (tires, location, lock, distance this month, 12 V
  battery, odometer, tank, and the charging ones) or any entity of the car. In
  YAML it's `tiles:`, and a tile there can carry its own `name` and `icon`.
  Leave it empty and nothing changes. Thanks to mrVragec for the idea (#185).

### Changed
- **A petrol or diesel car's overview has more to show.** Its grid used to
  hold the odometer at most; it now adds tires, location and distance this
  month, each only where the car has data for it. So does a car whose
  drivetrain the card can't tell. Electric cars and plug-in hybrids keep the
  grid they had.

## [0.9.23-beta.2] - 2026-10-25

Most of the integration was rebuilt inside in this beta: each car's state in
one place, charging and trips in their own modules, the setup and Configure
screens split up. A recording of every reading, event and sensor value across
hundreds of test days comes out identical before and after, for one car and
for two. Nothing should look different apart from the changes listed below,
so if anything else does, please open an issue.

### Changed
- **Entity icons come from Home Assistant's icon files.** The
  integration's own sensors (charging energy and costs, battery health, real
  range, distance this month, tires, the account's quota and diagnostics
  sensors among them) no longer set an `icon` attribute; Home Assistant shows
  the same icon as before, and you can still change it per entity. Only a
  template or automation that reads `attributes.icon` of one of them notices.
- **Errors speak your language.** When an action is refused (no car picked on
  a two-car account, a month that isn't `YYYY-MM`, no quota left, BMW not
  answering) or an account can't start, Home Assistant now shows the reason in
  any of the ten languages BavarianData ships, not only in English. The log
  stays English.
- **A car shows `unavailable` while BMW refuses the login.** Until you sign in
  again, no data can arrive, so the car's entities no longer show their last
  values as if nothing were wrong, and the dashboard card says on every view
  that BMW refused the sign-in. A stream that drops or a car that stays quiet
  for hours is not affected: the entities keep the car's last report, as
  before. The account's diagnostic sensors stay available, and the connection
  sensor gets a `login_refused` attribute for automations. The log says once
  when BMW starts refusing and once when it accepts the login again.
- **Change the Client ID with Reconfigure.** Home Assistant's *Reconfigure*
  entry on the integration now takes a new Client ID and signs in to BMW with
  it; the account keeps its cars, history and settings, and a Client ID of
  another BMW account is refused without changing anything. *Configure →
  Connection → Re-authorize with BMW* no longer asks for a Client ID: it signs
  in again with the one you have.

## [0.9.23-beta.1] - 2026-10-23

### Fixed
- **Assist tells a plug-in hybrid's fuel range from its electric range** (#203).
  Asked for the fuel range of a 530e, an AI agent answered with the 70 km of
  electric range instead of the 972 km in the tank: the car status only had one
  range, and it was the battery's. A plug-in hybrid now answers with electric,
  fuel and total range and its fuel level; a petrol or diesel car with its fuel
  range. The range check counts the tank too, and says whether the battery alone
  does the drive. The fuel range is the car's total range less its electric
  range; BMW sends no fuel range of its own. Battery cars answer as before.
- **The range check leads with the range you have left** (#203). Asked whether
  a 900 km drive fits, an agent answered "yes, with a reserve of 20 km" when
  142 km would be left: it took the safety margin the drive must stay above for
  the range left after it. The margin is now named as one, and the agent is told
  to give the range left.
- **A charge that pauses by itself stays one session** (#180). Some cars stop
  charging for a few minutes mid-charge and carry on by themselves; a MINI
  Cooper SE on a portable charger paused for 2:39 and 2:03 and was recorded as
  three charges. While the cable stays in, a stopped charge now waits five
  minutes for a resume instead of two; pulling the cable ends it at once, and a
  car that doesn't report its plug keeps the two minutes. A session now ends
  when charging stopped, not when the wait ran out; the end-of-charge events
  still fire after the wait.

## [0.9.22] - 2026-10-22

Promotes 0.9.21-beta.1 to 0.9.22-beta.6. Two cars on one account work properly, petrol, diesel and plug-in hybrid cars get a Fuel view, Assist's AI agents can answer questions about the car, and one Units screen sets km or miles for everything. With a wallbox meter, home charges, their solar split and their cost now match what the meter counted, and trips match the odometer.

### Added
- **Every BavarianData event names the car** (0.9.21-beta.1). The charging, zone, situation and
  vehicle-report events (and device triggers) carry `vehicle`, the car's name as
  BMW reports it, so a notification can say which car without a lookup.
- **`charging_stopped` says whether the charge reached its target** (0.9.21-beta.1)
  (`complete`), and a charge that reached it while Home Assistant was restarting
  now fires `charging_complete` too. The blueprint below reads that field, so it
  and your own automations agree on what "complete" means.
- **A sold car can be deleted** (0.9.21-beta.1). Its device now has **Delete** (Settings →
  Devices & services → Devices → the car → ⋮). Deleting it removes everything
  BavarianData kept for that car: charging and trip history, odometer log, tire
  diagnosis, long-term statistics, pictures, its own settings and any retained
  evcc topics. The other cars are untouched.
- **A repair tells you when BMW no longer lists a car for your account** (0.9.21-beta.1), found
  by *Discover vehicles*, so its frozen entities don't go unexplained.
- **A Fuel view for petrol, diesel and plug-in hybrid cars** (0.9.21-beta.3) (`view: fuel`).
  It shows the tank now, the average consumption over the last 12 months, the
  distance and fuel since the last refuel, and every refuel with the
  consumption over the stretch it closed. There is no pump receipt to read, so
  a refuel is recognised by the tank itself: a rise of at least 5 L while the
  car stands still. The tank is only accurate to a few liters, so figures need
  at least 150 km between refuels, and the average over several is the one to
  trust. On a petrol or diesel car the Charging and Efficiency views now show
  it instead of "Nothing to show for this car". The log starts with this
  update, so the first figure needs two refuels. New service
  `bavariandata.get_fuel_history`; no API quota.
- **BMW's own lifetime consumption, where the car sends it** (0.9.21-beta.3). Cars
  type-approved in the EU since about 2021 keep counters of fuel burnt and grid
  energy charged, split by whether the engine ran. A plug-in hybrid's
  Efficiency view now shows its electric consumption with the engine off, the
  share driven electrically and its fuel per 100 km from them, instead of only
  explaining why the charging history can't give one. The Fuel view shows the
  lifetime l/100 km too. `get_efficiency` returns them as `bmw_lifetime`.
- **Six new automation triggers** (0.9.21-beta.5). Pick them under **Device** in the
  automation editor. Each is listed only if your car sends what it needs.
  - **Trip ended (anywhere):** fires for every recorded drive, not only for one
    that ends in a zone, with the drive's distance, duration, energy and where
    it went.
  - **Parked with a window open:** a window or the sunroof stands open, or
    partly open, after the drive is over, for as long as you choose (10
    minutes unless you change it).
  - **Preconditioning started / finished:** the car starts or stops heating or
    cooling itself, with BMW's reason if it could not run (low battery, for
    example).
  - **Alarm went off:** the anti-theft alarm starts sounding. Tested against
    recorded data only, as no car with this integration has set its alarm off
    yet.
  - **New Check Control message:** a warning appears that the car did not show
    before, with its text. These warnings come with the data fetched from BMW,
    never on the live stream, so a new one shows up at the next fetch.
- **The same moments as events** (0.9.21-beta.5), for YAML and Node-RED: `bavariandata_trip_ended`,
  `bavariandata_preconditioning`, `bavariandata_alarm`,
  `bavariandata_check_control`, and `parked_window_open` in
  `bavariandata_situation`. A restart, BMW's cached answers and a replayed old
  value start none of them.
- **New blueprint: car left open at night** (0.9.21-beta.7). At bedtime it checks that the car
  is locked and its doors, windows, sunroof, tailgate and hood are shut, and
  tells you what isn't. Import `car_left_open.yaml` from the blueprints folder;
  see *Automations → Starter blueprints* in the wiki.
- **Charging places** (0.9.21-beta.7). The card's charging view has a new **Places** tab: every
  place the car has charged at, with its visits, AC or DC, the average power you
  actually got and the typical stop. Tap a place for its best visit, minutes per
  10 %, preconditioned vs. not, and the power curves of its latest visits. Built
  from your recorded charges, so it costs no API quota; the new
  `get_charging_places` service returns the same for automations.
- **Remember charging locations** (0.9.21-beta.7) (*Configure → Charging costs & history*, off by
  default) keeps where each charge happened, so the Places tab can show a map.
  Turning it off deletes every stored coordinate. DC charging and BMW's operator
  names haven't been seen on real car data yet; diagnostics from your car help.
- **Ask your AI assistant about the car, with no setup** (0.9.21-beta.8). BavarianData now
  offers its own tools to Assist's AI conversation agents (and Home
  Assistant's MCP server): car status (battery, charging, range, zone, what's
  open), a range check for a drive, charging history, the driving month,
  mileage and lease, and efficiency. Tick **BavarianData** under *Control Home
  Assistant* in your agent's settings. No API quota; the VIN, the car's
  position and trip ids never reach the AI. The three copy-paste scripts the
  wiki used to describe are no longer needed.
- **Configure → Units: kilometers or miles, once, for everything** (0.9.22-beta.1) (#183,
  thanks @jeswick23).
  One account-wide screen picks the distance unit, how fuel is shown (liters
  and l/100 km, liters and imperial mpg, or US gallons and US mpg), and the
  temperature and tire-pressure units. Each starts on **Automatic**, which is
  what you had before: for distance, the unit your odometer sensor is shown in,
  then the car's own setting, then Home Assistant's unit system. A choice
  applies to every card view, the settings screens, the service calendar, the
  month report and Assist, and sets the display unit of the car's sensors in
  Home Assistant too. Back on Automatic, a unit you picked on a sensor yourself
  stays. Everything recorded stays metric (trips, sessions, the odometer log and
  each sensor's native unit), so switching never touches your history; CSV
  exports, service responses and attributes stay metric as well.

### Changed
- **With two cars, a service that acts on one car asks which** (0.9.21-beta.1). Calling, say,
  `get_mileage_report` or `fetch_tyre_diagnosis` without naming a car used to
  answer for whichever car had streamed first since the restart. It now stops
  with an error that lists your cars. Every such service has a new **Vehicle**
  picker, and picking a car also picks its account; `vin` and `entry_id` still
  work. Services that read every car (`fetch_telematic_data`,
  `get_charging_sessions`, `get_trips`, `get_coverage_report`,
  `import_statistics`) still read them all. With one car nothing changes.
- **A service call that can't run now fails instead of looking done** (0.9.21-beta.1). An
  unknown VIN, two accounts and no car named, no quota left, no valid token or
  a request BMW refused used to write a line to the log while the automation carried on as if it had
  worked (the `get_*` services answered with an empty list). The automation now
  stops with that message.
- **Each account is named after its cars** (0.9.21-beta.1). The integration entry was titled
  *BavarianData: Connect Home Assistant to BMW CarData (ab12cd34)*, and eight
  characters of the client ID were all that told two accounts apart. It now
  takes its cars' names (*i5 eDrive40, iX1 xDrive30*) once BMW reports them, and
  follows when a car is added. An entry you renamed keeps your name.
- **The account's device is called *BMW CarData*** (0.9.21-beta.2). It was *CarData
  Debug Device*. The integration entry keeps its cars' names, which is what
  tells two accounts apart. Entity IDs don't change.
- **No "☀ 0% solar" tag on a night charge** (0.9.21-beta.3). A charge with no solar in it
  carries no tag on the card; expanding it still shows where the energy came
  from.
- **The month report says what its solar share is a share of** (0.9.21-beta.3). "From own solar
  76 %" sat beside the month's 197 kWh but was a share of only the 99 kWh whose
  source was measured (charges from before the house sensors were set up have
  none). The tile now reads *75 of 99 kWh measured* under the percentage.
- **The month report writes numbers the way your language does** (0.9.21-beta.3). It printed
  energy to three decimals with a dot in every language, so a German report
  said *297.752 kWh*, which reads as almost three hundred thousand. Figures now
  have one decimal (money two) and a decimal comma outside English. The CSV
  files keep the dot, so scripts and spreadsheets read them as before.
- **Petrol and diesel cars no longer get BMW's battery fields as entities** (0.9.21-beta.3).
  BMW streams some of them to cars with no high-voltage battery: the battery
  level at each trip's end and the share of electric driving (a G42 M240i), the
  EV charge target (an F87 M2), the charging port. They never mean anything
  there; existing ones are removed on the first start after updating.
- **BMW's basic data now names the drivetrain** (0.9.21-beta.3). It says `CONV` for a combustion
  car and `PHEV` for a plug-in hybrid, and both now count, not only `BEV`. A
  petrol MINI that streams no fuel data at all (thanks @BeastleeUK, #100) now
  gets the combustion layout, its range in the ring, and the battery views tell
  it why they are empty.

### Fixed
- **Removing the integration also deletes its cars' pictures** (0.9.21-beta.1). They are kept
  in a store all accounts share, which nothing ever cleaned up.
- **Two cars charging on one wallbox meter no longer each bill all of it** (0.9.21-beta.1). The
  state-of-charge estimate already refused a meter two charging cars share, but
  each session still took the meter's whole advance as its energy and cost, so
  the kWh were counted twice. While both charge at home on the same meter, each
  session now uses its own battery-side figure, as it would without a meter.
  This now also covers a car of a second account (a BMW and a MINI on one
  wallbox), and a car charging elsewhere no longer blocks the meter for the one
  at home. One wallbox for several cars stays the normal case: the meter counts
  for whichever car is charging. A car that was charging when Home Assistant
  restarted holds the meter for at most 15 minutes if it doesn't confirm,
  instead of until it next reports, which a car done charging may not do for
  hours.
- **Blueprint *Notify when charging completes*: one message, the car named, a
  car filter** (0.9.21-beta.1). With *Only when target reached* off, a charge that reached its
  target sent two messages. Now it sends one, the title names the car (*i5
  eDrive40: charging complete*), and a new **Cars** input limits it to the cars
  you pick. Re-import the blueprint to get the fix.
- **Quota and stream repairs say which account they mean** (0.9.21-beta.1). With two accounts
  the *API quota exhausted*, *stream not authorized* and *no stream data*
  repairs looked identical; their title now names the account.
- **One reauthorization notice, not two** (0.9.21-beta.1). Next to Home Assistant's own notice,
  BavarianData posted a second one in English that named no account. Home
  Assistant's notice and its reauthorize card (which shows the account's name)
  remain.
- **Configure → Fetch from BMW now fetches every car** (0.9.21-beta.1). The tire diagnosis,
  charging history, location-based charging settings and BMW's own vehicle
  picture were fetched for one car only on an account with two. They now ask
  for each car (one request per car), and a refusal, such as the day's quota
  being used up, shows on the screen instead of an unknown error.
- **The log no longer shows your full VIN when a BMW request fails** (0.9.21-beta.1). The
  message masked it, but the request address quoted after it still carried it,
  and since BMW refuses the service items (16 October) that warning appears
  once a day for every car. If you attached a log to an issue, check it for
  your VIN.
- **The fetch services accept only a car of your account** (0.9.21-beta.1). A mistyped VIN
  was sent to BMW anyway and spent one of the day's 50 requests; it now stops
  with an error before asking BMW.
- **Blueprint *Car arriving home soon* works with Proximity** (0.9.21-beta.1). Home Assistant's
  Proximity sensor reports in metres, so a threshold of 5 meant 5 m and the
  blueprint fired only on the doorstep, if at all. A distance in metres (or
  feet) is now converted, and the threshold is in km (or mi) as the blueprint
  says. Re-import the blueprint to get the fix.
- **Setup and Configure screens name the right button in five languages** (0.9.21-beta.1). The
  text said to press a button Home Assistant doesn't show: German *Absenden*
  (the button reads **OK**), Dutch *Verzenden* (**Verzend**), Portuguese
  *Submeter* (**Enviar**) and Swedish *Skicka* (**Bekräfta**). Dutch and Czech
  hints pointing to the Configure menu now use Home Assistant's own word for it
  (**Configureer**, **Nastavit**).
- **The account's four sensors have names of their own** (0.9.21-beta.2). They showed only as
  the device's name, since well before v0.9.20. They are now *Stream connection
  status*, *Last message received*, *Last telematics API call* and *API quota
  remaining*, in your language. Entity IDs don't change.
- **The lifetime fuel counters keep long-term statistics** (0.9.21-beta.3). They were classed
  as fuel *in a tank*, a class Home Assistant only allows as a measurement, so
  it refused their counting-up state class and logged a warning on every start.
  They are now consumed volumes. The tank's own reading falls back to liters
  when the car sends no unit, and a spelled-out *liters* is understood.
- **"Last Telematics API Call" no longer jumps back after a restart** (0.9.21-beta.4). It
  showed the time of the last daily refresh, so a catch-up fetch after a start
  or a stream outage vanished from it with the next restart. It now shows the
  latest call of either kind. Nothing was fetched twice; only the sensor was
  wrong.
- **The live stream comes back after BMW refuses a quick reconnect** (0.9.21-beta.4). BMW
  sometimes refuses a reconnect made within seconds of a disconnect. The retry
  that should have followed failed instead, so the stream could stay down
  until the next login renewal, up to about 45 minutes, with no data in
  between.
- **No more deprecation warnings from Home Assistant 2026.10 in the log** (0.9.21-beta.5). A
  service call that named a car looked its device up in a way Home Assistant
  now reports (it would stop working in 2027.8 and 2027.10), and a car whose
  basic data carried a number where text belongs would have been reported too.
  Older Home Assistant versions keep working as before.
- **No more tire sensors stuck on "unknown" for cars without tire data** (0.9.21-beta.6). Some
  cars, such as older models with no tire service record, get an answer from
  BMW that holds nothing but placeholder values. BavarianData no longer creates
  the overall tire condition and four wheel sensors from that, and removes the
  ones it already created on the next tire diagnosis or restart (#174).
- **A short stop no longer counts as driving time** (0.9.21-beta.9). When the driver door opened
  right as the car arrived, it was too soon to end the trip, and on a car whose
  position stream goes quiet once parked nothing else ended it either — until
  the driver got back in, and that moment became the trip's end. A three-minute
  stop on the i5 was recorded as three more minutes of driving. The door is now
  remembered as the arrival unless the car moves on, and it confirms the stop,
  so the trip also closes on time instead of being held for up to half an hour.
- **The diagnostics download no longer names the entities you picked in the
  settings** (0.9.21-beta.9). The price sensor and the wallbox meter were already reduced to
  "a sensor is set"; the PV, grid and house-battery sensors, the work zone and
  the phone used for trips were written out in full, and a phone's name is
  usually its owner's. They are now redacted the same way.
- **Trips and Efficiency now follow your distance unit** (0.9.22-beta.1). On a UK install with
  the odometer in miles, they still showed km and kWh/100 km beside a Mileage
  view in miles. Consumption is now kWh/100 mi there, as in My BMW, and the
  month report follows too. A petrol car in miles shows imperial mpg instead
  of l/100 km.
- **A car that sleeps while charging gets its whole charge recorded** (0.9.22-beta.2) (#180).
  Some cars, a MINI Cooper SE among them, report the state of charge only at
  the start of a charge and again with its end. Each such charge was filed at
  about 2 % of the pack (0.6 kWh for a 15 kWh night), with almost nothing in the
  solar, home-battery and grid split. The charge now counts in full, and the
  split and cost follow when each part was charged, so a night charge is still
  grid if the car wakes after sunrise. Charges already stored keep their old
  figure.
- **With a wallbox meter, a home charge is recorded as the meter counted it** (0.9.22-beta.3).
  When the car sent no new state of charge while charging, the charge was held
  to about 2 % of the pack until the end: on the maintainer's i5, 12 of 42
  metered charges were stored short, one at 1.54 kWh where the wallbox counted
  3.82. The other way round, a power cut that stopped the wallbox while the car
  was out of reach was still counted at the car's last reported power. Now the
  charge is never more than the meter counted, and no longer held to the state
  of charge while the meter is counting. A meter that counts nothing, or far
  less than the state of charge proves, is ignored. Charges already stored keep
  their figure.
- **With a wallbox meter, a home charge's solar/battery/grid split and its cost
  add up to what the meter counted** (0.9.22-beta.4). Three gaps closed, all found on the
  maintainer's i5:
  - The split and the cost came up about 3.5 % short whenever the car reported
    more power than the wallbox measured (the i5 reads ~4 % high): 18.92 of
    19.60 kWh on one charge.
  - A step where the meter hadn't moved was billed at the car's last reported
    power instead of as nothing. Through a power cut that stopped the wallbox,
    that billed energy that was never delivered; with a meter that updates
    once a minute or less often, the same energy could be billed twice.
  - The meter's last advance before the end of a charge wasn't billed, up to
    a whole update interval of a slow meter, and every step lost a little to
    rounding (0.3 % of a session).
- **Trips on cars that report every few minutes are whole again (#183, thanks
  @jeswick23 for the trip capture)** (0.9.22-beta.5). Some
  cars, such as the i4, send their position, odometer and state of charge
  together about every three minutes while driving, not every few seconds like
  the i5. Two things went wrong on those cars:
  - A trip started counting from the first update that showed the car moving,
    already a few kilometers into the drive. One 15 km drive was stored as
    12 km (7.5 mi against the My BMW app's 9.4), and its starting charge one
    percent low. A trip now starts from the odometer and charge of the parked
    car.
  - On arrival, the driver's door arrives a second before the car's final
    position. The door closed the trip, and that position then opened a second
    trip, so one 14 km drive was stored as 12 km and 2 km. Now an open door
    waits a few seconds for the rest of the update before it ends the trip.
- **Trips no longer come up a kilometer or two short of the odometer** (0.9.22-beta.5). On the
  maintainer's i5 the trips of two weeks added up to 44 km less than the
  odometer moved (of about 835 km). Most of it should be the fix above: an i5
  that takes a minute to send its first position on the move had the start
  counted from there. Some arrived late: the i5 has sent the last kilometer of a
  drive 52 s after the door opened on arrival, when the trip was already
  stored. A kilometer or a lower charge that arrives within five minutes of the
  end, with the car still standing, now goes to the trip it belongs to.
- **A short trip no longer takes the previous trip's distance** (0.9.22-beta.5). When a hop
  too short to move the odometer was stored, the distance BMW sends at the end
  of a trip was used even if it was still the last trip's, so a 0.8 km hop
  could be stored as 25 km. BMW's trip figures now count only when sent since
  the trip began.

  Trips already stored keep their figures.
- **Home charges billed short by earlier versions now say their cost is partial
  (#197, thanks @erwinweiss1955 for the analysis)** (0.9.22-beta.6). With a wallbox meter, a
  car that reports more charging power than its charge level rises by had most
  of its charge left out of the solar/grid split and the cost: one i4 charge
  showed 3.81 € for 43 kWh, about 9.90 € short. The fix above covers new
  charges; stored ones keep their figures, since the price of the missing
  kilowatt-hours was never recorded, but they are now marked as a partial price
  with the missing energy, in the charging list and in the month's total.
- **Night charges get their solar/grid split** (0.9.22). Many inverters go
  offline at dusk, so the PV power sensor reads "unknown" all night. Every
  charge then had no split at all, and the month's solar share counted only
  daytime charges: 31.6 % on one i5 where the real figure was about 14 %.
  When the sun is down (`sun.sun`), a missing PV reading now counts as 0 W.
  By day a missing reading still leaves the split unknown. Charges already
  stored stay as they are.

## [0.9.22-beta.6] - 2026-10-22

### Fixed
- **Home charges billed short before beta.4 now say their cost is partial
  (#197, thanks @erwinweiss1955 for the analysis).** With a wallbox meter, a
  car that reports more charging power than its charge level rises by had most
  of its charge left out of the solar/grid split and the cost: one i4 charge
  showed 3.81 € for 43 kWh, about 9.90 € short. Beta.4 fixed new charges; the
  ones stored before keep their figures, since the price of the missing
  kilowatt-hours was never recorded, but they are now marked as a partial price
  with the missing energy, in the charging list and in the month's total.

## [0.9.22-beta.5] - 2026-10-21

### Fixed
- **Trips on cars that report every few minutes are whole again (#183, thanks
  @jeswick23 for the trip capture).** Some
  cars, such as the i4, send their position, odometer and state of charge
  together about every three minutes while driving, not every few seconds like
  the i5. Two things went wrong on those cars:
  - A trip started counting from the first update that showed the car moving,
    already a few kilometers into the drive. One 15 km drive was stored as
    12 km (7.5 mi against the My BMW app's 9.4), and its starting charge one
    percent low. A trip now starts from the odometer and charge of the parked
    car.
  - On arrival, the driver's door arrives a second before the car's final
    position. The door closed the trip, and that position then opened a second
    trip, so one 14 km drive was stored as 12 km and 2 km. Now an open door
    waits a few seconds for the rest of the update before it ends the trip.
- **Trips no longer come up a kilometer or two short of the odometer.** On the
  maintainer's i5 the trips of two weeks added up to 44 km less than the
  odometer moved (of about 835 km). Most of it should be the fix above: an i5
  that takes a minute to send its first position on the move had the start
  counted from there. Some arrived late: the i5 has sent the last kilometer of a
  drive 52 s after the door opened on arrival, when the trip was already
  stored. A kilometer or a lower charge that arrives within five minutes of the
  end, with the car still standing, now goes to the trip it belongs to.
- **A short trip no longer takes the previous trip's distance.** When a hop
  too short to move the odometer was stored, the distance BMW sends at the end
  of a trip was used even if it was still the last trip's, so a 0.8 km hop
  could be stored as 25 km. BMW's trip figures now count only when sent since
  the trip began.

  Trips already stored keep their figures.

## [0.9.22-beta.4] - 2026-10-21

### Fixed
- **With a wallbox meter, a home charge's solar/battery/grid split and its cost
  add up to what the meter counted.** Three gaps closed, all found on the
  maintainer's i5:
  - The split and the cost came up about 3.5 % short whenever the car reported
    more power than the wallbox measured (the i5 reads ~4 % high): 18.92 of
    19.60 kWh on one charge.
  - A step where the meter hadn't moved was billed at the car's last reported
    power instead of as nothing. Through a power cut that stopped the wallbox,
    that billed energy that was never delivered; with a meter that updates
    once a minute or less often, the same energy could be billed twice.
  - The meter's last advance before the end of a charge wasn't billed, up to
    a whole update interval of a slow meter, and every step lost a little to
    rounding (0.3 % of a session).

## [0.9.22-beta.3] - 2026-10-21

### Fixed
- **With a wallbox meter, a home charge is recorded as the meter counted it.**
  When the car sent no new state of charge while charging, the charge was held
  to about 2 % of the pack until the end: on the maintainer's i5, 12 of 42
  metered charges were stored short, one at 1.54 kWh where the wallbox counted
  3.82. The other way round, a power cut that stopped the wallbox while the car
  was out of reach was still counted at the car's last reported power. Now the
  charge is never more than the meter counted, and no longer held to the state
  of charge while the meter is counting. A meter that counts nothing, or far
  less than the state of charge proves, is ignored. Charges already stored keep
  their figure.

## [0.9.22-beta.2] - 2026-10-21

### Fixed
- **Miles no longer turn the car's altitude into miles.** With Configure → Units
  on Miles, the GPS altitude sensor switched too and read 0.11 mi instead of
  178 m. Only road distances and speeds follow the choice now, and an altitude
  already switched goes back to meters by itself.
- **A car that sleeps while charging gets its whole charge recorded** (#180).
  Some cars, a MINI Cooper SE among them, report the state of charge only at
  the start of a charge and again with its end. Each such charge was filed at
  about 2 % of the pack (0.6 kWh for a 15 kWh night), with almost nothing in the
  solar, home-battery and grid split. The charge now counts in full, and the
  split and cost follow when each part was charged, so a night charge is still
  grid if the car wakes after sunrise. Charges already stored keep their old
  figure.

## [0.9.22-beta.1] - 2026-10-20

### Added
- **Configure → Units: kilometers or miles, once, for everything** (#183,
  thanks @jeswick23).
  One account-wide screen picks the distance unit, how fuel is shown (liters
  and l/100 km, liters and imperial mpg, or US gallons and US mpg), and the
  temperature and tire-pressure units. Each starts on **Automatic**, which is
  what you had before: for distance, the unit your odometer sensor is shown in,
  then the car's own setting, then Home Assistant's unit system. A choice
  applies to every card view, the settings screens, the service calendar, the
  month report and Assist, and sets the display unit of the car's sensors in
  Home Assistant too. Back on Automatic, a unit you picked on a sensor yourself
  stays. Everything recorded stays metric (trips, sessions, the odometer log and
  each sensor's native unit), so switching never touches your history; CSV
  exports, service responses and attributes stay metric as well.

### Fixed
- **Trips and Efficiency now follow your distance unit.** On a UK install with
  the odometer in miles, they still showed km and kWh/100 km beside a Mileage
  view in miles. Consumption is now kWh/100 mi there, as in My BMW, and the
  month report follows too. A petrol car in miles shows imperial mpg instead
  of l/100 km.

## [0.9.21-beta.9] - 2026-10-20

### Fixed
- **A short stop no longer counts as driving time.** When the driver door opened
  right as the car arrived, it was too soon to end the trip, and on a car whose
  position stream goes quiet once parked nothing else ended it either — until
  the driver got back in, and that moment became the trip's end. A three-minute
  stop on the i5 was recorded as three more minutes of driving. The door is now
  remembered as the arrival unless the car moves on, and it confirms the stop,
  so the trip also closes on time instead of being held for up to half an hour.
- **The *Record route* help no longer calls itself the only setting that saves
  coordinates.** Since *Remember charging locations*, it isn't.
- **The diagnostics download no longer names the entities you picked in the
  settings.** The price sensor and the wallbox meter were already reduced to
  "a sensor is set"; the PV, grid and house-battery sensors, the work zone and
  the phone used for trips were written out in full, and a phone's name is
  usually its owner's. They are now redacted the same way.

## [0.9.21-beta.8] - 2026-10-19

### Added
- **Ask your AI assistant about the car, with no setup.** BavarianData now
  offers its own tools to Assist's AI conversation agents (and Home
  Assistant's MCP server): car status (battery, charging, range, zone, what's
  open), a range check for a drive, charging history, the driving month,
  mileage and lease, and efficiency. Tick **BavarianData** under *Control Home
  Assistant* in your agent's settings. No API quota; the VIN, the car's
  position and trip ids never reach the AI. The three copy-paste scripts the
  wiki used to describe are no longer needed.

## [0.9.21-beta.7] - 2026-10-19

### Added
- **New blueprint: car left open at night.** At bedtime it checks that the car
  is locked and its doors, windows, sunroof, tailgate and hood are shut, and
  tells you what isn't. Import `car_left_open.yaml` from the blueprints folder;
  see *Automations → Starter blueprints* in the wiki.
- **Charging places.** The card's charging view has a new **Places** tab: every
  place the car has charged at, with its visits, AC or DC, the average power you
  actually got and the typical stop. Tap a place for its best visit, minutes per
  10 %, preconditioned vs. not, and the power curves of its latest visits. Built
  from your recorded charges, so it costs no API quota; the new
  `get_charging_places` service returns the same for automations.
- **Remember charging locations** (*Configure → Charging costs & history*, off by
  default) keeps where each charge happened, so the Places tab can show a map.
  Turning it off deletes every stored coordinate. DC charging and BMW's operator
  names haven't been seen on real car data yet; diagnostics from your car help.

## [0.9.21-beta.6] - 2026-10-19

### Fixed
- **No more tire sensors stuck on "unknown" for cars without tire data.** Some
  cars, such as older models with no tire service record, get an answer from
  BMW that holds nothing but placeholder values. BavarianData no longer creates
  the overall tire condition and four wheel sensors from that, and removes the
  ones it already created on the next tire diagnosis or restart (#174).

## [0.9.21-beta.5] - 2026-10-18

### Added
- **Six new automation triggers.** Pick them under **Device** in the
  automation editor. Each is listed only if your car sends what it needs.
  - **Trip ended (anywhere):** fires for every recorded drive, not only for one
    that ends in a zone, with the drive's distance, duration, energy and where
    it went.
  - **Parked with a window open:** a window or the sunroof stands open, or
    partly open, after the drive is over, for as long as you choose (10
    minutes unless you change it).
  - **Preconditioning started / finished:** the car starts or stops heating or
    cooling itself, with BMW's reason if it could not run (low battery, for
    example).
  - **Alarm went off:** the anti-theft alarm starts sounding. Tested against
    recorded data only, as no car with this integration has set its alarm off
    yet.
  - **New Check Control message:** a warning appears that the car did not show
    before, with its text. These warnings come with the data fetched from BMW,
    never on the live stream, so a new one shows up at the next fetch.
- The same moments as events for YAML and Node-RED: `bavariandata_trip_ended`,
  `bavariandata_preconditioning`, `bavariandata_alarm`,
  `bavariandata_check_control`, and `parked_window_open` in
  `bavariandata_situation`. A restart, BMW's cached answers and a replayed old
  value start none of them.

### Fixed
- **No more deprecation warnings from Home Assistant 2026.10 in the log.** A
  service call that named a car looked its device up in a way Home Assistant
  now reports (it would stop working in 2027.8 and 2027.10), and a car whose
  basic data carried a number where text belongs would have been reported too.
  Older Home Assistant versions keep working as before.

## [0.9.21-beta.4] - 2026-10-18

### Fixed
- **"Last Telematics API Call" no longer jumps back after a restart.** It
  showed the time of the last daily refresh, so a catch-up fetch after a start
  or a stream outage vanished from it with the next restart. It now shows the
  latest call of either kind. Nothing was fetched twice; only the sensor was
  wrong.
- **The live stream comes back after BMW refuses a quick reconnect.** BMW
  sometimes refuses a reconnect made within seconds of a disconnect. The retry
  that should have followed failed instead, so the stream could stay down
  until the next login renewal, up to about 45 minutes, with no data in
  between.

## [0.9.21-beta.3] - 2026-10-18

### Added
- **A Fuel view for petrol, diesel and plug-in hybrid cars** (`view: fuel`).
  It shows the tank now, the average consumption over the last 12 months, the
  distance and fuel since the last refuel, and every refuel with the
  consumption over the stretch it closed. There is no pump receipt to read, so
  a refuel is recognised by the tank itself: a rise of at least 5 L while the
  car stands still. The tank is only accurate to a few liters, so figures need
  at least 150 km between refuels, and the average over several is the one to
  trust. On a petrol or diesel car the Charging and Efficiency views now show
  it instead of "Nothing to show for this car". The log starts with this
  update, so the first figure needs two refuels. New service
  `bavariandata.get_fuel_history`; no API quota.
- **BMW's own lifetime consumption, where the car sends it.** Cars
  type-approved in the EU since about 2021 keep counters of fuel burnt and grid
  energy charged, split by whether the engine ran. A plug-in hybrid's
  Efficiency view now shows its electric consumption with the engine off, the
  share driven electrically and its fuel per 100 km from them, instead of only
  explaining why the charging history can't give one. The Fuel view shows the
  lifetime l/100 km too. `get_efficiency` returns them as `bmw_lifetime`.

### Changed
- **No "☀ 0% solar" tag on a night charge.** A charge with no solar in it
  carries no tag on the card; expanding it still shows where the energy came
  from.
- **The month report says what its solar share is a share of.** "From own solar
  76 %" sat beside the month's 197 kWh but was a share of only the 99 kWh whose
  source was measured (charges from before the house sensors were set up have
  none). The tile now reads *75 of 99 kWh measured* under the percentage.
- **The month report writes numbers the way your language does.** It printed
  energy to three decimals with a dot in every language, so a German report
  said *297.752 kWh*, which reads as almost three hundred thousand. Figures now
  have one decimal (money two) and a decimal comma outside English. The CSV
  files keep the dot, so scripts and spreadsheets read them as before.
- **Petrol and diesel cars no longer get BMW's battery fields as entities.**
  BMW streams some of them to cars with no high-voltage battery: the battery
  level at each trip's end and the share of electric driving (a G42 M240i), the
  EV charge target (an F87 M2), the charging port. They never mean anything
  there; existing ones are removed on the first start after updating.
- **BMW's basic data now names the drivetrain.** It says `CONV` for a combustion
  car and `PHEV` for a plug-in hybrid, and both now count, not only `BEV`. A
  petrol MINI that streams no fuel data at all (thanks @BeastleeUK, #100) now
  gets the combustion layout, its range in the ring, and the battery views tell
  it why they are empty.

### Fixed
- **The lifetime fuel counters keep long-term statistics.** They were classed
  as fuel *in a tank*, a class Home Assistant only allows as a measurement, so
  it refused their counting-up state class and logged a warning on every start.
  They are now consumed volumes. The tank's own reading falls back to liters
  when the car sends no unit, and a spelled-out *liters* is understood.
- **No charging bolt on a car the card knows isn't electric.** Without a
  picture, the overview of a car that sent neither battery nor fuel data showed
  the electric car icon, under a layout that exists to say the car can't charge.
  It shows a plain car now.

## [0.9.21-beta.2] - 2026-10-18

### Changed
- **The account's device is called *BMW CarData*.** In beta.1 it took the
  cars' names (*i5 eDrive40 (CarData account)*) and read like a second car. The
  integration entry keeps its cars' names, which is what tells two accounts
  apart.

### Fixed
- **The account's four sensors have names of their own.** They showed only as
  the device's name, since well before v0.9.20. They are now *Stream connection
  status*, *Last message received*, *Last telematics API call* and *API quota
  remaining*, in your language. Entity IDs don't change.

## [0.9.21-beta.1] - 2026-10-18

### Added
- **Every BavarianData event names the car.** The charging, zone, situation and
  vehicle-report events (and device triggers) carry `vehicle`, the car's name as
  BMW reports it, so a notification can say which car without a lookup.

- **`charging_stopped` says whether the charge reached its target**
  (`complete`), and a charge that reached it while Home Assistant was restarting
  now fires `charging_complete` too. The blueprint below reads that field, so it
  and your own automations agree on what "complete" means.

- **A sold car can be deleted.** Its device now has **Delete** (Settings →
  Devices & services → Devices → the car → ⋮). Deleting it removes everything
  BavarianData kept for that car: charging and trip history, odometer log, tire
  diagnosis, long-term statistics, pictures, its own settings and any retained
  evcc topics. The other cars are untouched.
- **A repair tells you when BMW no longer lists a car for your account**, found
  by *Discover vehicles*, so its frozen entities don't go unexplained.

### Changed
- **With two cars, a service that acts on one car asks which.** Calling, say,
  `get_mileage_report` or `fetch_tyre_diagnosis` without naming a car used to
  answer for whichever car had streamed first since the restart. It now stops
  with an error that lists your cars. Every such service has a new **Vehicle**
  picker, and picking a car also picks its account; `vin` and `entry_id` still
  work. Services that read every car (`fetch_telematic_data`,
  `get_charging_sessions`, `get_trips`, `get_coverage_report`,
  `import_statistics`) still read them all. With one car nothing changes.
- **A service call that can't run now fails instead of looking done.** An
  unknown VIN, two accounts and no car named, no quota left, no valid token or
  a request BMW refused used to write a line to the log while the automation carried on as if it had
  worked (the `get_*` services answered with an empty list). The automation now
  stops with that message.
- **Each account is named after its cars.** The integration entry was titled
  *BavarianData: Connect Home Assistant to BMW CarData (ab12cd34)*, and eight
  characters of the client ID were all that told two accounts apart. It now
  takes its cars' names (*i5 eDrive40, iX1 xDrive30*) once BMW reports them, and
  follows when a car is added. An entry you renamed keeps your name.
- **The account's diagnostics device is named after the account.** Every
  account had one called *CarData Debug Device*; it is now *i5 eDrive40
  (CarData account)*, in your language. Entity IDs don't change.

### Fixed
- **Removing the integration also deletes its cars' pictures.** They are kept
  in a store all accounts share, which nothing ever cleaned up.
- **Two cars charging on one wallbox meter no longer each bill all of it.** The
  state-of-charge estimate already refused a meter two charging cars share, but
  each session still took the meter's whole advance as its energy and cost, so
  the kWh were counted twice. While both charge at home on the same meter, each
  session now uses its own battery-side figure, as it would without a meter.
  This now also covers a car of a second account (a BMW and a MINI on one
  wallbox), and a car charging elsewhere no longer blocks the meter for the one
  at home. One wallbox for several cars stays the normal case: the meter counts
  for whichever car is charging. A car that was charging when Home Assistant
  restarted holds the meter for at most 15 minutes if it doesn't confirm,
  instead of until it next reports, which a car done charging may not do for
  hours.
- **Blueprint *Notify when charging completes*: one message, the car named, a
  car filter.** With *Only when target reached* off, a charge that reached its
  target sent two messages. Now it sends one, the title names the car (*i5
  eDrive40: charging complete*), and a new **Cars** input limits it to the cars
  you pick. Re-import the blueprint to get the fix.
- **Quota and stream repairs say which account they mean.** With two accounts
  the *API quota exhausted*, *stream not authorized* and *no stream data*
  repairs looked identical; their title now names the account.
- **One reauthorization notice, not two.** Next to Home Assistant's own notice,
  BavarianData posted a second one in English that named no account. Home
  Assistant's notice and its reauthorize card (which shows the account's name)
  remain.
- **Configure → Fetch from BMW now fetches every car.** The tire diagnosis,
  charging history, location-based charging settings and BMW's own vehicle
  picture were fetched for one car only on an account with two. They now ask
  for each car (one request per car), and a refusal, such as the day's quota
  being used up, shows on the screen instead of an unknown error.
- **The log no longer shows your full VIN when a BMW request fails.** The
  message masked it, but the request address quoted after it still carried it,
  and since BMW refuses the service items (16 October) that warning appears
  once a day for every car. If you attached a log to an issue, check it for
  your VIN.
- **The fetch services accept only a car of your account.** A mistyped VIN
  was sent to BMW anyway and spent one of the day's 50 requests; it now stops
  with an error before asking BMW.
- **Blueprint *Car arriving home soon* works with Proximity.** Home Assistant's
  Proximity sensor reports in metres, so a threshold of 5 meant 5 m and the
  blueprint fired only on the doorstep, if at all. A distance in metres (or
  feet) is now converted, and the threshold is in km (or mi) as the blueprint
  says. Re-import the blueprint to get the fix.
- **Setup and Configure screens name the right button in five languages.** The
  text said to press a button Home Assistant doesn't show: German *Absenden*
  (the button reads **OK**), Dutch *Verzenden* (**Verzend**), Portuguese
  *Submeter* (**Enviar**) and Swedish *Skicka* (**Bekräfta**). Dutch and Czech
  hints pointing to the Configure menu now use Home Assistant's own word for it
  (**Configureer**, **Nastavit**).

## [0.9.20] - 2026-10-16

Promotes 0.9.20-beta.1 to beta.7. The daily refresh works again for every car after BMW began refusing the service-items field on 16 October, plus option pictures in the Equipment view, new blueprints and a smart-charging guide.

### Added
- **The Equipment view shows a picture of each option** (beta.1). With the BMW
  configurator picture source, the paint, wheels and roof get a color swatch
  and the rest of the equipment a small photo, wherever BMW has one (about four
  in five options on a MINI Countryman, 56 of 65 on a BMW i5). They are fetched with the other
  configurator pictures: when you press **Submit** under Configure → Vehicle
  image, and once when a car is first added. Nothing fetches them on its own, so
  press **Submit** once after updating to get them. Prefer the plain list? Turn
  off **Show option pictures** in the card editor (`pictures: false`). Checked
  on a MINI Countryman and a BMW i5.
  Thanks @BeastleeUK (#120).
- **Smart charging with EV Smart Charging or Predbat** (beta.3). A new manual page
  says which BavarianData entities to give a charge planner: the predicted
  state of charge (it keeps counting when BMW goes quiet mid-charge), the
  target and the cable. The planner switches your wallbox; the car is never
  commanded.
- **Blueprint: mirror the charging cable into a switch** (beta.3). Turns a switch on
  when the cable goes in at home and off when it comes out, for EV Smart
  Charging's *EV connected* switch or any planner that needs it.
- **Blueprint: car arriving home soon** (beta.3). Runs your actions once per drive
  when the car gets closer to home than you set, by Waze or Google Maps travel
  time or by Home Assistant's own Proximity distance. It can't know where
  you're going, so pick the zones your drives home start from (Work, for
  example) to skip drives that only pass nearby.
- **Blueprint: rain coming, a window is open** (beta.3). Checks your weather forecast
  while a window, the sunroof or the tailgate window stays open, and warns
  before the rain.
- **Blueprint: frost tonight, the car isn't plugged in** (beta.3). An evening reminder
  to plug in when the night drops to your frost limit.
- **Blueprint: one tire losing pressure** (beta.3). Compares the tires on each axle and
  warns when one stays clearly below its partner, usually well before the
  car's own warning.
- **Ask Assist about your car** (beta.3). Three ready-made scripts let an AI
  conversation agent answer questions about your driving, charging and
  mileage from BavarianData's history, at no API quota and without the VIN.

### Changed
- **The configurator picture at night is lighter, and a MINI keeps its
  color** (beta.3). After sunset the car now stands in a dark room with a pool of light
  under it, in place of BMW's near-black studio with its rings of floor light.
  A MINI is now fetched the way MINI's own configurator shows it at night, lit
  from the front, so a blue car stays blue rather than turning into a dark
  grey shape (#100, thanks @BeastleeUK). Each car's pictures are fetched again
  once in the background after updating; it costs no API quota.
- **A shorter Configure menu** (beta.6). It lists the settings, plus two submenus for
  the one-off tools: **Fetch from BMW now** (Discover vehicles and the five
  fetches, each of which uses BMW's daily requests) and **Connection**
  (re-authorize, refresh tokens, reset the telemetry container, debug logging).
  Nothing else about those screens changed.

### Fixed
- **A UK install's mileage allowance is entered in miles** (beta.3). Configure →
  Mileage allowance and the service calendar followed Home Assistant's unit
  system alone, so on a metric install (as the UK keeps for °C and litres) an
  allowance typed in miles was saved as km and the car showed as far over
  plan. They now use the car's own unit, the same rule as the card: the unit
  its odometer sensor is shown in, else the car's display setting, else the
  unit system. If you entered an allowance in miles on a metric install, open
  the screen once and enter it again (#126, thanks @BeastleeUK for the
  report and the fix).
- **The *Stop charging at target %* blueprint sends its notification** (beta.3). The
  optional notify service was never passed through, so the message after the
  charger switched off didn't arrive. Re-import the blueprint to get the fix.
- **Configurator picture for cars whose options come in a different order** (beta.4).
  BMW's configurator refuses a car's factory options unless they are sorted,
  and some cars (an F40 1 Series, for one) report theirs unsorted, so the
  configurator said it had no picture of them. They're now sorted, and the log
  now shows BMW's own reason when it refuses a request (#130, thanks
  @georgewalley).
- **One car the configurator can't draw no longer blocks the others** (beta.4). On
  Configure → Vehicle image, the configurator is saved when at least one car
  can be drawn. Any car it can't draw keeps its official picture, and a closing
  message names it. A car without any picture gets its official one, which
  costs one request. The same goes for a car added later (#130).
- **Equipment names for cars missing from their own market's data** (beta.5). BMW's
  name data for the UK has no F40 118i, so the Equipment view showed only codes.
  Now, when the car's market and Germany have no names, the other markets that
  use the same language are asked too: Malta, Cyprus and South Africa list that
  car in English (#130, thanks @georgewalley).
- **Failed BMW requests now say why** (beta.5). A refused REST call logged only
  `HTTP 400`, because BMW's error code sat under a key we didn't read. The log
  now shows BMW's error code and message, with the VIN masked (#130).
- **A car whose first data request failed now gets its name and model** (beta.6). Setup
  asked BMW for a car's basic data (name, model, drivetrain, steering side,
  picture) only if its first telematics fetch had worked. When BMW refused that
  fetch, the car stayed a bare VIN, and nothing asked again. Now setup always
  asks, and every start asks once more for any car still without it (one
  request per such car).
- **Fetching data no longer drops the live stream** (beta.6). Every REST request renewed
  the login first, and each renewal makes the stream reconnect, which leaves it
  deaf for about ten seconds. A manual fetch, or the catch-up after a restart
  (once per car), cost one such gap each. Requests now use the current login,
  which the regular 45-minute renewal keeps fresh.
- **Container requests count against the daily quota** (beta.6). Setting up or replacing
  the telematics container took requests BMW counts but the integration didn't,
  so the quota sensor showed more requests left than BMW allowed.
- **BMW's pixelated stand-in is no longer taken for the car's picture** (beta.6). For
  some model keys it has no car for, BMW's configurator answers with a blocky
  grey SUV that turns like a real one. It's now recognised from the first
  frame, so the car keeps its official picture instead (#132).
- **Closing the setup or Configure dialog mid-way now cleans up after itself** (beta.6).
  Home Assistant never ran the flow's teardown, so a dialog closed while it
  waited for the in-browser activator left its one-time link registered and
  logged a "coroutine was never awaited" warning (seen in #142's log).
- **The daily refresh works again, for every car** (beta.7). Since 16 October BMW
  refuses the service items (Condition Based Service) with a bare "Bad
  request", and because a refusal of one field fails the whole request, every
  car lost door locks, charge level and everything else BMW doesn't stream.
  Testing BMW's API field by field showed that field alone is the cause, on
  combustion and electric cars alike. The service items now come from a
  container of their own, fetched in the same refresh. While BMW refuses them,
  only they stay stale, and the log says so once a day as a warning. The
  refresh now costs **3 requests per car a day** instead of 2 (#130, #142;
  thanks @georgewalley for the first narrowing-down and @jla1710 for the
  report).

### Removed
- **The "New Extrapolation Testing sensor"** (beta.6). An experiment from the project
  this integration grew out of: a second state-of-charge estimate that took the
  car's average auxiliary power off the charging power. It was never documented
  and is superseded by *State of charge (predicted by the integration)*. It is
  removed from existing installs on the first start; if an automation or
  dashboard used it, switch to the predicted state of charge.

## [0.9.20-beta.6] - 2026-10-16

### Changed
- **A shorter Configure menu.** It lists the settings, plus two submenus for
  the one-off tools: **Fetch from BMW now** (Discover vehicles and the five
  fetches, each of which uses BMW's daily requests) and **Connection**
  (re-authorize, refresh tokens, reset the telemetry container, debug logging).
  Nothing else about those screens changed.

### Removed
- **The "New Extrapolation Testing sensor".** An experiment from the project
  this integration grew out of: a second state-of-charge estimate that took the
  car's average auxiliary power off the charging power. It was never documented
  and is superseded by *State of charge (predicted by the integration)*. It is
  removed from existing installs on the first start; if an automation or
  dashboard used it, switch to the predicted state of charge.

### Fixed
- **One field BMW refuses no longer costs a car its whole daily refresh.**
  Since 16 October BMW refuses the daily data request for some cars, combustion
  and electric, with a bare "Bad request" (CU-400), because of one or two fields
  in it, so
  service items, door locks and everything else BMW doesn't stream stopped
  updating. Such a car is now fetched again at once with only the fields BMW
  can't stream, and stays that way. Cars known to have no high-voltage battery
  use that smaller set from the start. **Reset telemetry container** gives a
  refused car another try with the full set (#135, #142; thanks @georgewalley
  for narrowing it down and @jla1710 for the report).
- **A car whose first data request failed now gets its name and model.** Setup
  asked BMW for a car's basic data (name, model, drivetrain, steering side,
  picture) only if its first telematics fetch had worked. When BMW refused that
  fetch, the car stayed a bare VIN, and nothing asked again. Now setup always
  asks, and every start asks once more for any car still without it (one
  request per such car).
- **Fetching data no longer drops the live stream.** Every REST request renewed
  the login first, and each renewal makes the stream reconnect, which leaves it
  deaf for about ten seconds. A manual fetch, or the catch-up after a restart
  (once per car), cost one such gap each. Requests now use the current login,
  which the regular 45-minute renewal keeps fresh.
- **Container requests count against the daily quota.** Setting up or replacing
  the telematics container took requests BMW counts but the integration didn't,
  so the quota sensor showed more requests left than BMW allowed.
- **BMW's pixelated stand-in is no longer taken for the car's picture.** For
  some model keys it has no car for, BMW's configurator answers with a blocky
  grey SUV that turns like a real one. It's now recognised from the first
  frame, so the car keeps its official picture instead (#132).
- **Closing the setup or Configure dialog mid-way now cleans up after itself.**
  Home Assistant never ran the flow's teardown, so a dialog closed while it
  waited for the in-browser activator left its one-time link registered and
  logged a "coroutine was never awaited" warning (seen in #142's log).

## [0.9.20-beta.5] - 2026-10-16

### Fixed
- **Equipment names for cars missing from their own market's data.** BMW's
  name data for the UK has no F40 118i, so the Equipment view showed only codes.
  Now, when the car's market and Germany have no names, the other markets that
  use the same language are asked too: Malta, Cyprus and South Africa list that
  car in English (#130, thanks @georgewalley).
- **Failed BMW requests now say why.** A refused REST call logged only
  `HTTP 400`, because BMW's error code sat under a key we didn't read. The log
  now shows BMW's error code and message, with the VIN masked (#130).

## [0.9.20-beta.4] - 2026-10-16

### Fixed
- **Configurator picture for cars whose options come in a different order.**
  BMW's configurator refuses a car's factory options unless they are sorted,
  and some cars (an F40 1 Series, for one) report theirs unsorted, so the
  configurator said it had no picture of them. They're now sorted, and the log
  now shows BMW's own reason when it refuses a request (#130, thanks
  @georgewalley).
- **One car the configurator can't draw no longer blocks the others.** On
  Configure → Vehicle image, the configurator is saved when at least one car
  can be drawn. Any car it can't draw keeps its official picture, and a closing
  message names it. A car without any picture gets its official one, which
  costs one request. The same goes for a car added later (#130).

## [0.9.20-beta.3] - 2026-10-16

### Added
- **Smart charging with EV Smart Charging or Predbat.** A new manual page
  says which BavarianData entities to give a charge planner: the predicted
  state of charge (it keeps counting when BMW goes quiet mid-charge), the
  target and the cable. The planner switches your wallbox; the car is never
  commanded.
- **Blueprint: mirror the charging cable into a switch.** Turns a switch on
  when the cable goes in at home and off when it comes out, for EV Smart
  Charging's *EV connected* switch or any planner that needs it.
- **Blueprint: car arriving home soon.** Runs your actions once per drive
  when the car gets closer to home than you set, by Waze or Google Maps travel
  time or by Home Assistant's own Proximity distance. It can't know where
  you're going, so pick the zones your drives home start from (Work, for
  example) to skip drives that only pass nearby.
- **Blueprint: rain coming, a window is open.** Checks your weather forecast
  while a window, the sunroof or the tailgate window stays open, and warns
  before the rain.
- **Blueprint: frost tonight, the car isn't plugged in.** An evening reminder
  to plug in when the night drops to your frost limit.
- **Blueprint: one tire losing pressure.** Compares the tires on each axle and
  warns when one stays clearly below its partner, usually well before the
  car's own warning.
- **Ask Assist about your car.** Three ready-made scripts let an AI
  conversation agent answer questions about your driving, charging and
  mileage from BavarianData's history, at no API quota and without the VIN.

### Changed
- **The configurator picture at night is lighter, and a MINI keeps its
  color.** After sunset the car now stands in a dark room with a pool of light
  under it, in place of BMW's near-black studio with its rings of floor light.
  A MINI is now fetched the way MINI's own configurator shows it at night, lit
  from the front, so a blue car stays blue rather than turning into a dark
  grey shape (#100, thanks @BeastleeUK). Each car's pictures are fetched again
  once in the background after updating; it costs no API quota.

### Fixed
- **A UK install's mileage allowance is entered in miles.** Configure →
  Mileage allowance and the service calendar followed Home Assistant's unit
  system alone, so on a metric install (as the UK keeps for °C and litres) an
  allowance typed in miles was saved as km and the car showed as far over
  plan. They now use the car's own unit, the same rule as the card: the unit
  its odometer sensor is shown in, else the car's display setting, else the
  unit system. If you entered an allowance in miles on a metric install, open
  the screen once and enter it again (#126, thanks @BeastleeUK for the
  report and the fix).
- **The *Stop charging at target %* blueprint sends its notification.** The
  optional notify service was never passed through, so the message after the
  charger switched off didn't arrive. Re-import the blueprint to get the fix.

## [0.9.20-beta.2] - 2026-10-15

### Fixed
- **BMW cars get their paint, wheel and trim swatches in the Equipment view.**
  BMW's configurator names those pictures differently for BMW than for MINI,
  so a BMW showed an empty tile for them. Press **Submit** under Configure →
  Vehicle image once to fetch them.

## [0.9.20-beta.1] - 2026-10-15

### Added
- **The Equipment view shows a picture of each option.** With the BMW
  configurator picture source, the paint, wheels and roof get a color swatch
  and the rest of the equipment a small photo, wherever BMW has one (about four
  in five options on a MINI Countryman, 56 of 65 on a BMW i5). They are fetched with the other
  configurator pictures: when you press **Submit** under Configure → Vehicle
  image, and once when a car is first added. Nothing fetches them on its own, so
  press **Submit** once after updating to get them. Prefer the plain list? Turn
  off **Show option pictures** in the card editor (`pictures: false`). Checked
  on a MINI Countryman and a BMW i5.
  Thanks @BeastleeUK (#120).

## [0.9.19] - 2026-10-15

Promotes 0.9.18-beta.1 to 0.9.19-beta.4. BMW's configurator can now draw your exact car: a 360° view that follows day, night and the lights, the interior and the factory equipment by name. New are a service calendar, a mileage view with lease or yearly allowance, per-car trip and wallbox settings, a phone-drawn route for cars that report only when parked, and a home-only charging series for the Energy dashboard. One breaking change: BMW's basic data now lives on the vehicle image and device tracker only.

### Breaking
- **BMW's basic data is on two entities, not all of them** (0.9.19-beta.1) (thanks
  @BeastleeUK, #100). `vehicle_basic_data` and `vehicle_basic_data_raw` (model,
  drivetrain, steering side, option codes, …) were attached to every
  BavarianData entity, a few hundred copies of the same thing in each state
  update. They now live on the car's **vehicle image** and **device tracker**
  only, and the image keeps them out of the recorder's history. If a template
  reads them from a sensor, point it at the image or the tracker instead.

### Added
- **A route for cars that report only when parked, from a phone that rides
  along** (0.9.18-beta.3) (discussion #54). With **Trip detection** on **End-of-trip reports** and
  **Record route** on, **Configure → Trips** now asks for a **Phone** (its
  `device_tracker` from the Home Assistant app) and, optionally, a sensor that says
  the **Phone is in the car** (Android Auto, Bluetooth, CarPlay). The phone's
  positions draw the trip on the map; distance, duration and charge still come
  from the car. A phone that doesn't end up where the car parked was not in it,
  and its positions are dropped. The in-car sensor turning on marks the trip's
  start, so no automation is needed for it.
- **A home-only charging series for the Energy dashboard:** (0.9.18-beta.5)
  `bavariandata:charging_energy_home_<vin>` (*charging energy at home*). Home
  Assistant treats an individual device as part of what your house used, so a
  fast charge on the highway does not belong there. Switch your Energy
  dashboard's individual device to this series. The existing series and
  **Charged Energy (Total)** still count every charge.
- **The diagnostics download describes how your car reports** (0.9.18-beta.6). Per car, since the
  last restart: whether the charge level streams or only comes with a fetch,
  whether the car reports while driving or once after parking, how often it
  sends, which fields repeat unchanged, and which arrive stamped days old. Only
  counts and gaps, no values or positions. Cars differ in all of this, and one
  download now answers what used to take several questions.
- **A MINI Countryman is drawn as one** (0.9.18-beta.7). The tires and closures views drew a BMW
  sedan for every car. A Countryman now gets its own top-down drawing: boxier,
  with a clamshell hood, roof rails and the two-panel glass roof. Doors still
  swing open, glass still lights up and tires still take their color. The card
  picks it from the model name in BMW's vehicle data. **Car shape** in the card
  editor (`shape:` in YAML) forces either drawing. Other models, including the
  other MINIs, keep the sedan for now. Thanks to @BeastleeUK for the drawing it
  is based on (#100).
- **Your exact car, all the way round** (0.9.18-beta.8). Configure → **Vehicle image** (until now
  *Fetch vehicle image*) can take the car's picture from BMW's online
  configurator instead of BMW CarData. The configurator draws your car from the
  model, paint and factory options in its basic vehicle info, so the wheels,
  trim packages and paint are yours. The card's overview shows it as a 360°
  view you turn by dragging, and the top-down car in the tires and closures
  views takes on its real paint color. It spends none of your 50 daily requests,
  but it is BMW's configurator service, not part of CarData, so BMW can change
  or block it at any time. That's why it is off by default, and the official
  picture comes back whenever the configurator has none. It covers BMW and MINI
  cars, including models no longer sold.
- **The configurator picture now follows the car** (0.9.18-beta.9). With Configure → **Vehicle
  image** set to BMW's configurator, the overview's 360° view switches to BMW's
  night scene after sunset at home, and shows the car with its lights on while
  it reports them on. Badges under the name say when a door, the trunk or the
  hood is open, windows are open, the car is unlocked or it is charging; while
  something is open, the top-down drawing appears in the corner with the open
  part lit up.
- **Look inside** (0.9.18-beta.9). A seat button on the overview switches to a 360° panorama of
  the interior, turned by dragging. It shows BMW's default trim: BMW's vehicle
  data doesn't say which upholstery a car has. The card remembers the angle
  you left the 360° view at, and whether you were looking inside or out, per
  browser.
- **Your car's equipment, by name** (0.9.18-beta.9) (`view: equipment`). The card lists the
  factory options the car was built with, from its paint and wheels to the
  sound system and driving assistants, named by BMW's configurator in the
  language BMW's market for the car offers. Technical codes are folded away.
- **A real top view for MINIs** (0.9.18-beta.9). BMW draws MINIs from above, so the tires view
  shows that photo instead of the drawing. There is no such view for BMW models.
- **A service calendar for each car** (0.9.19-beta.2). The service items your car tracks (brake
  fluid, vehicle check, statutory inspection, …) as all-day events in Home
  Assistant's calendar, on the 1st of the month BMW says they're due. An item
  with only a distance left is placed by your own average km a day over the
  last 90 days, and says it's an estimate. It's disabled by default (enable
  *Service Calendar* on the car's device) and costs no quota.
- **How far you drive, and a mileage allowance** (0.9.19-beta.2). A new **Mileage** view on the
  card shows this month, this year, your pace and the last twelve months, read
  off the car's own odometer, for every drivetrain and at no quota. Under
  Configure → **Mileage allowance** each car can get a **lease** (start, end,
  allowance per year, odometer at handover) or a **yearly limit** that renews
  every year, like your insurance's annual mileage. The view then shows whether
  you're under or over plan, the distance a day left and where your pace lands.
  A lease's hand-back day goes into the service calendar. There's also a
  *Mileage Allowance Balance* sensor (disabled by default) and a
  `get_mileage_report` service. When recording began mid-year, *This year*
  shows an estimate ("≈ 9,640 km") with the recorded distance underneath.

### Changed
- **Trip settings are now per car** (0.9.18-beta.1). With more than one car on the account,
  **Configure → Trips** first asks which vehicle, and each car keeps its own work
  zone, default type, commute stop tolerance, trip detection and route recording.
  A company car and a private one can be filed differently, and an older car that
  reports only once parked no longer forces every car on the account into
  **End-of-trip reports** (discussion #56). **Resolve addresses** and
  **Trip-capture diagnostics** stay shared, in a collapsed **All vehicles** section.
  Single-car accounts see the same form as before, with a much shorter
  description, and your current settings carry over unchanged.
- **The wallbox meter, charging losses and evcc publishing are now per car too** (0.9.18-beta.2).
  With more than one car on the account, **Configure → Charging costs & history**
  and **Configure → evcc / wallbox bridge** first ask which vehicle. Each car can
  have its own wallbox meter, so two cars charging at once at two wallboxes each
  follow their own meter; two cars sharing one meter still leave it to neither.
  A car charged elsewhere can stay off the MQTT broker, and switching one car off
  removes its topics. The price and the bridge's topic settings stay shared.
  Both screens have much shorter descriptions; the details moved under the
  fields they belong to. Single-car accounts keep their settings unchanged.
- **evcc bridge: away from home, the car's `status` reads `ErrNotAvailable`
  while it is plugged in** (0.9.18-beta.5). evcc uses a vehicle's status only to guess which car
  just plugged into a wallbox, and a car charging at a public charger could be
  taken for a guest's car at yours. `ErrNotAvailable` is evcc's own "no value",
  so it leaves the car out quietly. `plugged`, `charging` and the `state`
  document keep the real values; `state` adds `"away": true`.
- **A failed basic-data request is now logged as a warning** (0.9.18-beta.6). Without basic data
  a car has no model name, drivetrain or steering side, and the log said nothing
  unless debug logging was on.

### Fixed
- **Clearing the work zone under Configure → Trips now clears it** (0.9.18-beta.1). The old zone
  came back after the next restart.
- **Clearing the wallbox energy sensor under Configure → Charging costs now
  clears it** (0.9.18-beta.2). The old meter stayed bound.
- **Right-hand-drive cars show their doors and windows on the correct side** (0.9.18-beta.4).
  BMW reports the side doors and windows by seat (driver, passenger), and the
  **Security & closures** view always drew the driver's side on the left. On a
  UK car, opening the driver's door showed the left door open. The view now reads
  the steering side from BMW's basic data. If that is missing or wrong, set
  **Steering wheel** in the card editor (`steering: left` or `right`). The basic
  data is already stored, so this needs no new request to BMW. Thanks to
  @karpilin for the fix (#95).
- **Door and window names no longer say "left" and "right" for the driver's and
  passenger's side** (0.9.18-beta.4). BMW's German, French, Italian, Spanish, Polish, Portuguese,
  Czech and Swedish names put the driver's door at the front left. They now say
  driver or passenger side, as the English names already did, e.g. *Status der
  Tür Fahrerseite vorn*. Only the displayed names change; entity IDs stay the
  same.
- **Charges away from home no longer get your house's energy mix or your home
  tariff** (0.9.18-beta.5). The solar share and the cost were sampled from your PV, house battery
  and grid sensors and your tariff wherever the car charged. A DC fast charge
  could show energy "from the house battery", and a public charge was billed at
  your home price. Now a charge the car places outside your Home zone records no
  mix and no tariff cost, like the wallbox meter already did. Its energy still
  counts. Importing BMW's charging history no longer applies a fixed tariff to
  such charges either. Stored charges are repaired when Home Assistant starts.
  Thanks to @erwinweiss1955 for the detailed report (#97).
- **Charging cost per 100 km is no longer too low when you also charge in
  public** (0.9.18-beta.5). Only charges at home have a cost now, but the distance counts every
  kilometer. The figure is shown only when every charge in the month has a cost,
  and the month's cost is marked `partial` when it leaves a charge out.
- **A petrol car no longer shows a flat battery at the end of each trip** (0.9.18-beta.6). BMW
  sends *Battery charge level at end of trip* as 0 to some cars that have no
  high-voltage battery. As a battery sensor at 0 %, that set off low-battery
  alerts. A zero there is never a real reading (no car with that battery ends a
  trip at 0 %), so it is now ignored. A sensor that already shows 0 becomes
  unknown. Thanks to @BeastleeUK (#100).
- **The tires view shows remaining tire life in miles where you use miles** (0.9.18-beta.6). It
  always said km. It now follows your odometer's unit, so an install that keeps
  the metric system but shows distances in miles gets miles too. Thanks to
  @BeastleeUK (#100).
- **A partly open side window now says "Partially open", not "Tilted".** The
  closures list used the sunroof's word for it. The sunroof is still "Tilted".
  Thanks @BeastleeUK (#100).
- **An open window on an open door now swings out with the door.** The
  closures drawing left the window's glow in the gap where the closed door
  would be. Thanks @BeastleeUK (#100).

## [0.9.19-beta.4] - 2026-10-14

### Changed
- **The Mileage view estimates this year when recording began mid-year.**
  Instead of only the distance since BavarianData started recording, the
  *This year* tile shows "≈ 9,640 km": the recorded part plus the days before
  it at your pace, with the recorded distance underneath.

### Fixed
- **A lease ending on its anniversary counts whole years.** 16 Oct 2025 to
  16 Oct 2029 at 30,000 km a year showed 120,081 km instead of 120,000: an end
  date entered as the hand-back day now counts the same as the day before it.

## [0.9.19-beta.3] - 2026-10-14

### Fixed
- **A lease's allowance counts whole months.** A 36-month lease at 15,000 km a
  year showed 44,969 km instead of 45,000.
- **The mileage figures include the odometer from before a restart.** Until the
  car next reported, *this month* and the allowance ran short of the car's
  reading.
- **A new lease form starts with dates that fit together:** today, and the day
  before the third anniversary. Both fields used to show today.

## [0.9.19-beta.2] - 2026-10-14

### Added
- **A service calendar for each car.** The service items your car tracks (brake
  fluid, vehicle check, statutory inspection, …) as all-day events in Home
  Assistant's calendar, on the 1st of the month BMW says they're due. An item
  with only a distance left is placed by your own average km a day over the
  last 90 days, and says it's an estimate. It's disabled by default (enable
  *Service Calendar* on the car's device) and costs no quota.
- **How far you drive, and a mileage allowance.** A new **Mileage** view on the
  card shows this month, this year, your pace and the last twelve months, read
  off the car's own odometer, for every drivetrain and at no quota. Under
  Configure → **Mileage allowance** each car can get a **lease** (start, end,
  allowance per year, odometer at handover) or a **yearly limit** that renews
  every year, like your insurance's annual mileage. The view then shows whether
  you're under or over plan, the distance a day left and where your pace lands.
  A lease's hand-back day goes into the service calendar. There's also a
  *Mileage Allowance Balance* sensor (disabled by default) and a
  `get_mileage_report` service.

## [0.9.19-beta.1] - 2026-10-14

### Changed
- **The card remembers how you left the car.** The angle you turned the 360°
  picture to, whether you were looking inside or out, and where you were looking
  inside now survive a reload. It's kept in your browser, so each device keeps
  its own.
- **BMW's basic data is on two entities, not all of them** (thanks
  @BeastleeUK, #100). `vehicle_basic_data` and `vehicle_basic_data_raw` (model,
  drivetrain, steering side, option codes, …) were attached to every
  BavarianData entity, a few hundred copies of the same thing in each state
  update. They now live on the car's **vehicle image** and **device tracker**
  only, and the image keeps them out of the recorder's history. If a template
  reads them from a sensor, point it at the image or the tracker instead.

### Fixed
- The interior panorama no longer claims to show BMW's default trim.

## [0.9.18-beta.9] - 2026-10-14

### Added
- **The configurator picture now follows the car.** With Configure → **Vehicle
  image** set to BMW's configurator, the overview's 360° view switches to BMW's
  night scene after sunset at home, and shows the car with its lights on while
  it reports them on. Badges under the name say when a door, the trunk or the
  hood is open, windows are open, the car is unlocked or it is charging; while
  something is open, the top-down drawing appears in the corner with the open
  part lit up.
- **Look inside.** A seat button on the overview switches to a 360° panorama of
  the interior, turned by dragging. It shows BMW's default trim: BMW's vehicle
  data doesn't say which upholstery a car has.
- **Your car's equipment, by name** (`view: equipment`). The card lists the
  factory options the car was built with, from its paint and wheels to the
  sound system and driving assistants, named by BMW's configurator in the
  language BMW's market for the car offers. Technical codes are folded away.
- **A real top view for MINIs.** BMW draws MINIs from above, so the tires view
  shows that photo instead of the drawing. There is no such view for BMW models.
- These come with the same setting and cost no requests. Choosing the
  configurator now waits only for the 360° view; the rest follows in the
  background within about a minute. Cars drawn by beta.8 get it once on their
  own after the update.

## [0.9.18-beta.8] - 2026-10-14

### Added
- **Your exact car, all the way round.** Configure → **Vehicle image** (until now
  *Fetch vehicle image*) can take the car's picture from BMW's online
  configurator instead of BMW CarData. The configurator draws your car from the
  model, paint and factory options in its basic vehicle info, so the wheels,
  trim packages and paint are yours. The card's overview shows it as a 360°
  view you turn by dragging, and the top-down car in the tires and closures
  views takes on its real paint color. It spends none of your 50 daily requests,
  but it is BMW's configurator service, not part of CarData, so BMW can change
  or block it at any time. That's why it is off by default, and the official
  picture comes back whenever the configurator has none. It covers BMW and MINI
  cars, including models no longer sold.

## [0.9.18-beta.7] - 2026-10-14

### Added
- **A MINI Countryman is drawn as one.** The tires and closures views drew a BMW
  sedan for every car. A Countryman now gets its own top-down drawing: boxier,
  with a clamshell hood, roof rails and the two-panel glass roof. Doors still
  swing open, glass still lights up and tires still take their color. The card
  picks it from the model name in BMW's vehicle data. **Car shape** in the card
  editor (`shape:` in YAML) forces either drawing. Other models, including the
  other MINIs, keep the sedan for now. Thanks to @BeastleeUK for the drawing it
  is based on (#100).

## [0.9.18-beta.6] - 2026-10-13

### Fixed
- **A petrol car no longer shows a flat battery at the end of each trip.** BMW
  sends *Battery charge level at end of trip* as 0 to some cars that have no
  high-voltage battery. As a battery sensor at 0 %, that set off low-battery
  alerts. A zero there is never a real reading (no car with that battery ends a
  trip at 0 %), so it is now ignored. A sensor that already shows 0 becomes
  unknown. Thanks to @BeastleeUK (#100).
- **The tires view shows remaining tire life in miles where you use miles.** It
  always said km. It now follows your odometer's unit, so an install that keeps
  the metric system but shows distances in miles gets miles too. Thanks to
  @BeastleeUK (#100).

### Added
- **The diagnostics download describes how your car reports.** Per car, since the
  last restart: whether the charge level streams or only comes with a fetch,
  whether the car reports while driving or once after parking, how often it
  sends, which fields repeat unchanged, and which arrive stamped days old. Only
  counts and gaps, no values or positions. Cars differ in all of this, and one
  download now answers what used to take several questions.

### Changed
- **A failed basic-data request is now logged as a warning.** Without basic data
  a car has no model name, drivetrain or steering side, and the log said nothing
  unless debug logging was on.

## [0.9.18-beta.5] - 2026-10-12

### Fixed
- **Charges away from home no longer get your house's energy mix or your home
  tariff.** The solar share and the cost were sampled from your PV, house battery
  and grid sensors and your tariff wherever the car charged. A DC fast charge
  could show energy "from the house battery", and a public charge was billed at
  your home price. Now a charge the car places outside your Home zone records no
  mix and no tariff cost, like the wallbox meter already did. Its energy still
  counts. Importing BMW's charging history no longer applies a fixed tariff to
  such charges either. Stored charges are repaired when Home Assistant starts.
  Thanks to @erwinweiss1955 for the detailed report (#97).
- **Charging cost per 100 km is no longer too low when you also charge in
  public.** Only charges at home have a cost now, but the distance counts every
  kilometer. The figure is shown only when every charge in the month has a cost,
  and the month's cost is marked `partial` when it leaves a charge out.

### Added
- **A home-only charging series for the Energy dashboard:**
  `bavariandata:charging_energy_home_<vin>` (*charging energy at home*). Home
  Assistant treats an individual device as part of what your house used, so a
  fast charge on the highway does not belong there. Switch your Energy
  dashboard's individual device to this series. The existing series and
  **Charged Energy (Total)** still count every charge.

### Changed
- **evcc bridge: away from home, the car's `status` reads `ErrNotAvailable`
  while it is plugged in.** evcc uses a vehicle's status only to guess which car
  just plugged into a wallbox, and a car charging at a public charger could be
  taken for a guest's car at yours. `ErrNotAvailable` is evcc's own "no value",
  so it leaves the car out quietly. `plugged`, `charging` and the `state`
  document keep the real values; `state` adds `"away": true`.

## [0.9.18-beta.4] - 2026-10-12

### Fixed
- **Right-hand-drive cars show their doors and windows on the correct side.**
  BMW reports the side doors and windows by seat (driver, passenger), and the
  **Security & closures** view always drew the driver's side on the left. On a
  UK car, opening the driver's door showed the left door open. The view now reads
  the steering side from BMW's basic data. If that is missing or wrong, set
  **Steering wheel** in the card editor (`steering: left` or `right`). The basic
  data is already stored, so this needs no new request to BMW. Thanks to
  @karpilin for the fix (#95).
- **Door and window names no longer say "left" and "right" for the driver's and
  passenger's side.** BMW's German, French, Italian, Spanish, Polish, Portuguese,
  Czech and Swedish names put the driver's door at the front left. They now say
  driver or passenger side, as the English names already did, e.g. *Status der
  Tür Fahrerseite vorn*. Only the displayed names change; entity IDs stay the
  same.

## [0.9.18-beta.3] - 2026-10-12

### Added
- **A route for cars that report only when parked, from a phone that rides
  along** (discussion #54). With **Trip detection** on **End-of-trip reports** and
  **Record route** on, **Configure → Trips** now asks for a **Phone** (its
  `device_tracker` from the Home Assistant app) and, optionally, a sensor that says
  the **Phone is in the car** (Android Auto, Bluetooth, CarPlay). The phone's
  positions draw the trip on the map; distance, duration and charge still come
  from the car. A phone that doesn't end up where the car parked was not in it,
  and its positions are dropped. The in-car sensor turning on marks the trip's
  start, so no automation is needed for it.

### Changed
- **The vehicle question's help is accurate now:** the next screen starts with
  that car's own settings, and the ones shared by every car follow under **All
  vehicles**. It used to say every setting on the next screen was the car's own.

## [0.9.18-beta.2] - 2026-10-11

### Changed
- **The wallbox meter, charging losses and evcc publishing are now per car too.**
  With more than one car on the account, **Configure → Charging costs & history**
  and **Configure → evcc / wallbox bridge** first ask which vehicle. Each car can
  have its own wallbox meter, so two cars charging at once at two wallboxes each
  follow their own meter; two cars sharing one meter still leave it to neither.
  A car charged elsewhere can stay off the MQTT broker, and switching one car off
  removes its topics. The price and the bridge's topic settings stay shared.
  Both screens have much shorter descriptions; the details moved under the
  fields they belong to. Single-car accounts keep their settings unchanged.
- **The vehicle question under Configure → Trips now says *Next*,** not *Submit*:
  nothing is saved until you submit the car's own settings.

### Fixed
- **Clearing the wallbox energy sensor under Configure → Charging costs now
  clears it.** The old meter stayed bound.

## [0.9.18-beta.1] - 2026-10-11

### Changed
- **Trip settings are now per car.** With more than one car on the account,
  **Configure → Trips** first asks which vehicle, and each car keeps its own work
  zone, default type, commute stop tolerance, trip detection and route recording.
  A company car and a private one can be filed differently, and an older car that
  reports only once parked no longer forces every car on the account into
  **End-of-trip reports** (discussion #56). **Resolve addresses** and
  **Trip-capture diagnostics** stay shared, in a collapsed **All vehicles** section.
  Single-car accounts see the same form as before, with a much shorter
  description, and your current settings carry over unchanged.

### Fixed
- **Clearing the work zone under Configure → Trips now clears it.** The old zone
  came back after the next restart.

## [0.9.17] - 2026-10-11

Promotes 0.9.17-beta.1 to beta.5. Older cars that report only once parked get a trip journal and a logbook event. At home, your wallbox meter now drives the state-of-charge estimate and a new time-to-target prediction. The card draws a new car, and its maps work again on Home Assistant 2026.10.

### Added
- **An event for logbooks: `bavariandata_vehicle_report`** (beta.1). It fires once when the
  car reports a new odometer reading and the reading has held for 5 minutes, with
  the distance since the last report, fuel, range, charge and position. Made for
  older cars that send everything in one burst when parked; a repeated reading or
  the catch-up after a restart never fires it, and a reading the car could not
  have driven since the last report is set aside rather than announced. The first
  reading after updating only sets the starting point. Suggested by @ursubey
  (discussion #56).
- **A *Last Vehicle Report* sensor, disabled by default** (beta.1): when the car last reported
  its odometer, by the car's own clock, for a car whose report arrives late after
  parking without reception (#56).
- **Your wallbox meter now drives the state-of-charge estimate while the car
  charges at home** (beta.2). Between BMW's readings the estimate used to climb at the
  rate of BMW's last charging power, which can be hours old, so on a
  solar-following or interrupted charge it drifted. With a wallbox energy sensor
  bound (**Configure → Charging costs & history**), the estimate now moves by
  exactly what the meter counted, including what it counted while Home Assistant
  was restarting. How the meter's kWh turn into battery percent is worked out
  from your last ten home charges as an efficiency plus the car's own overhead
  while charging (about 0.3 kW on an i5). That overhead is why solar-surplus
  charging is less efficient than 11 kW, and the model gets both right. It starts
  once three home charges qualify. Replayed against ten days of a real i5's
  charges, it halved the estimate's error during long silences on solar charges
  and removed its habit of running about half a point high. Nothing new to set
  up, and nothing to reset. It stands aside, and BMW's power takes over again
  without a jump, whenever it can't be sure which car it's counting: away from
  home, with the car reporting its cable out, while a second car on the same
  entry is charging, or when the meter is unavailable or jumps. The estimate
  sensor's `estimate_source` attribute says which one is in charge. The
  charging-rate sensor follows the meter too, so it shows the rate the estimate
  really climbs at, and nothing while a solar charge is paused.
- **A time to the charge target you can trust, at home** (beta.2). The new *Predicted
  time to charge target* sensor works it out from the wallbox meter: what's left
  to the target divided by the rate the meter measures. On an i5 charging at
  11 kW to 80 % it was 1–3 minutes off, where BMW's own *time to full* ran 7–26
  minutes long and moved only every 40 minutes or so. It needs a wallbox meter
  bound and only gives a figure at home: on a DC fast charge, BMW knows how the
  charge slows as the battery fills and a straight line doesn't, so BMW's figure
  stays the one to use there. The dashboard card's *time to full* tile uses the
  new figure when there is one and BMW's otherwise, and it no longer shows
  "0 min" outside a charge.
- **A trip journal for older cars that report only once parked** (beta.3, beta.4)
  (discussion #56). Cars with iDrive 6 and older send odometer, fuel and position
  in one burst when a drive ends, and nothing while driving, so their trip journal
  stayed empty. Set **Configure → Trips → Trip detection** to **End-of-trip
  reports**: every vehicle report then becomes one trip, from where the car stood
  at the previous report to where it stands now, with the odometer distance, the
  fuel used and, on electric cars and plug-in hybrids, the charge the car set off
  with. The live detection is off in this mode, so cars that stream while driving
  are not affected unless you switch it on.
- **New action `bavariandata.mark_trip_start`** (beta.3). The car's report says when a
  drive ended, never when it began. Call this action when you set off, for
  example from an automation that runs when your phone connects to the car's
  Bluetooth, and the trip gets its real start time and duration. Without it, the
  trip is stored at its arrival with no duration rather than a made-up one.

### Changed
- **A new car on the dashboard card** (beta.2). The tire and *Security & closures* views
  draw a more detailed top-down BMW. Each tire glows in its own status color. In
  the closures view an open door swings out on its hinge, mirror and all, open
  glass glows amber, an open hood or trunk glows red, and the padlock sits on
  the roof. The car is the same light silver in light and dark themes.

### Fixed
- **The card's maps show their routes and destinations again on Home Assistant
  2026.10** (beta.5). Home Assistant 2026.10 redrew its maps, and the card's overlays
  stopped appearing on them: the route of an expanded trip and the clustered
  destinations on the trip map. Both now draw on the new maps and on the old
  ones, so earlier Home Assistant versions keep working.
- **Fetching BMW's charging history no longer overwrites what your wallbox
  measured** (beta.2). Merging BMW's record into a home charge replaced the meter's grid
  energy with BMW's figure, and the cost billed from the meter with a price on
  BMW's kWh. The meter's figure is the exact one, so it now stays, along with its
  cost; BMW's own billed cost still wins. Each charge now records whose figure it
  is, so merged charges keep teaching the state-of-charge estimate. Charges merged
  before this update can't be told apart, so they sit out.
- **BMW's time to full and charging power no longer stay stuck after a charge**
  (beta.2, beta.3). BMW stops sending them when a charge ends instead of sending
  zero, so a car that had reached its target could show "1 h" to go and 10.56 kW
  for good. Once the charge has stayed ended for two minutes, *time to full*,
  *remaining time* and *charging power* are set to 0. A charge that only blinks
  off and straight back on is left alone, because BMW might not send those values
  again. Leftovers from a charge that ended while Home Assistant was down, or
  before you updated, clear the next time the car reports that it isn't charging.

## [0.9.17-beta.5] - 2026-10-11

### Fixed
- **The card's maps show their routes and destinations again on Home Assistant
  2026.10.** Home Assistant 2026.10 redrew its maps, and the card's overlays
  stopped appearing on them: the route of an expanded trip and the clustered
  destinations on the trip map. Both now draw on the new maps and on the old
  ones, so earlier Home Assistant versions keep working.

## [0.9.17-beta.4] - 2026-10-11

### Fixed
- **Trips from end-of-trip reports now start with the right charge on electric
  cars and plug-in hybrids.** Beta 3 took the battery level from the car's
  previous report. If the car had charged since, a drive from 90 % down to 82 %
  was stored as 60 → 82 %, with no energy. The trip now starts at the charge
  the car actually had when it set off. On a plug-in hybrid whose report carries
  no battery reading, the trip's end charge stays empty rather than repeating
  the start.

## [0.9.17-beta.3] - 2026-10-11

### Added
- **A trip journal for older cars that report only once parked** (discussion
  #56). Cars with iDrive 6 and older send odometer, fuel and position in one burst
  when a drive ends, and nothing while driving, so their trip journal stayed
  empty. Set **Configure → Trips → Trip detection** to **End-of-trip reports**:
  every vehicle report then becomes one trip, from where the car stood at the
  previous report to where it stands now, with the odometer distance and the fuel
  used. The live detection is off in this mode, so cars that stream while driving
  are not affected unless you switch it on.
- **New action `bavariandata.mark_trip_start`.** The car's report says when a
  drive ended, never when it began. Call this action when you set off, for
  example from an automation that runs when your phone connects to the car's
  Bluetooth, and the trip gets its real start time and duration. Without it, the
  trip is stored at its arrival with no duration rather than a made-up one.

### Fixed
- **Leftover charging figures from a charge that ended unseen now clear too.**
  Beta 2 zeroes BMW's *time to full*, *remaining time* and *charging power* when
  it sees a charge end. A charge that ended while Home Assistant was down, or
  before you updated, kept its last values, because Home Assistant restored them
  at startup. They now clear the next time the car reports that it isn't
  charging.

## [0.9.17-beta.2] - 2026-10-10

### Added
- **Your wallbox meter now drives the state-of-charge estimate while the car
  charges at home.** Between BMW's readings the estimate used to climb at the
  rate of BMW's last charging power, which can be hours old, so on a
  solar-following or interrupted charge it drifted. With a wallbox energy sensor
  bound (**Configure → Charging costs & history**), the estimate now moves by
  exactly what the meter counted, including what it counted while Home Assistant
  was restarting. How the meter's kWh turn into battery percent is worked out
  from your last ten home charges as an efficiency plus the car's own overhead
  while charging (about 0.3 kW on an i5). That overhead is why solar-surplus
  charging is less efficient than 11 kW, and the model gets both right. It starts
  once three home charges qualify. Replayed against ten days of a real i5's
  charges, it halved the estimate's error during long silences on solar charges
  and removed its habit of running about half a point high. Nothing new to set
  up, and nothing to reset. It stands aside, and BMW's power takes over again
  without a jump, whenever it can't be sure which car it's counting: away from
  home, with the car reporting its cable out, while a second car on the same
  entry is charging, or when the meter is unavailable or jumps. The estimate
  sensor's `estimate_source` attribute says which one is in charge. The
  charging-rate sensor follows the meter too, so it shows the rate the estimate
  really climbs at, and nothing while a solar charge is paused.
- **A time to the charge target you can trust, at home.** The new *Predicted
  time to charge target* sensor works it out from the wallbox meter: what's left
  to the target divided by the rate the meter measures. On an i5 charging at
  11 kW to 80 % it was 1–3 minutes off, where BMW's own *time to full* ran 7–26
  minutes long and moved only every 40 minutes or so. It needs a wallbox meter
  bound and only gives a figure at home: on a DC fast charge, BMW knows how the
  charge slows as the battery fills and a straight line doesn't, so BMW's figure
  stays the one to use there. The dashboard card's *time to full* tile uses the
  new figure when there is one and BMW's otherwise, and it no longer shows
  "0 min" outside a charge.

### Changed
- **A new car on the dashboard card.** The tire and *Security & closures* views
  draw a more detailed top-down BMW. Each tire glows in its own status color. In
  the closures view an open door swings out on its hinge, mirror and all, open
  glass glows amber, an open hood or trunk glows red, and the padlock sits on
  the roof. The car is the same light silver in light and dark themes.

### Fixed
- **Fetching BMW's charging history no longer overwrites what your wallbox
  measured.** Merging BMW's record into a home charge replaced the meter's grid
  energy with BMW's figure, and the cost billed from the meter with a price on
  BMW's kWh. The meter's figure is the exact one, so it now stays, along with its
  cost; BMW's own billed cost still wins. The charge also keeps teaching the
  state-of-charge estimate, which used to skip every merged charge because it
  couldn't tell whose figure it held. Each charge now records whose figure it is.
  Charges merged before this update can't be told apart, so they still sit out.
- **BMW's time to full and charging power no longer stay stuck after a charge.**
  BMW stops sending them when a charge ends instead of sending zero, so a car
  that had reached its target could show "1 h" to go and 10.56 kW for good. Once
  the charge has stayed ended for two minutes, *time to full*, *remaining time*
  and *charging power* are set to 0. A charge that only blinks off and straight
  back on is left alone, because BMW might not send those values again.
- **A wrong odometer reading can no longer silence `bavariandata_vehicle_report`
  for good.** A reading the car could not have driven since the last report — one
  off by a unit, say, landing thousands of kilometers ahead — was announced as one
  huge trip, and every true reading after it was then ignored as the odometer
  running backwards, until history was deleted. Such a reading is now set aside;
  if the next one follows on from it, the earlier reading was the wrong one and
  reports carry on from there. One drive may go unannounced; none is made up.

## [0.9.17-beta.1] - 2026-10-10

### Added
- **An event for logbooks: `bavariandata_vehicle_report`.** It fires once when the
  car reports a new odometer reading and the reading has held for 5 minutes, with
  the distance since the last report, fuel, range, charge and position. Made for
  older cars that send everything in one burst when parked; a repeated reading or
  the catch-up after a restart never fires it. The first reading after updating only
  sets the starting point. Suggested by @ursubey (discussion #56).
- **A *Last Vehicle Report* sensor, disabled by default:** when the car last reported
  its odometer, by the car's own clock, for a car whose report arrives late after
  parking without reception (#56).

## [0.9.16] - 2026-10-10

Your car's position is now available as plain sensors for add-ons that can't read a device tracker, and three setup and range fixes.

### Added
- **The car's position as plain sensors, opt-in.** Each car now has *GPS
  latitude* and *GPS longitude* sensors for add-ons whose entity picker only
  offers `sensor.*` and cannot read a device tracker's attributes (found through
  DriveLoom, discussion #54, thanks to @lemuba). They are created **disabled**: every fix goes to
  the recorder as a state, and the device tracker already covers the map and
  zones. Enable them under the car's disabled entities. Nothing changes for
  anyone who doesn't. Heading stays on the tracker.

### Fixed
- **A range that BMW sends in miles showed the miles as kilometres.** A UK iX1 streams
  *EV range estimate during charging* in miles while the other ranges stay in
  kilometres; the number is now converted on arrival, so every distance is kilometres
  and Home Assistant converts it for display as usual (#62).
- **The setup link opened the Home Assistant dashboard.** On an install reached by a local address
  (`http://…:8123`) a left click on *BavarianData activation page* in the setup and
  Configure dialogs landed on the dashboard instead of the page with the *Activate BMW data*
  button; only Ctrl/Cmd-click worked. The link now opens in a new tab. Thanks to
  @Speedy1991 for the diagnosis (#61).
- **The "Authorization didn't finish" screen pointed to a README section that no
  longer exists.** It now names the right place: *Troubleshooting & FAQ →
  "Authorization didn't finish"* in the manual, which is in English and German.

## [0.9.16-beta.2] - 2026-10-06

### Fixed
- **The new GPS latitude/longitude sensors were never created** (beta.1). They
  were only made when a position first arrived, and the device tracker restores
  the last position at startup, so a position never counted as new. They are now
  created, disabled, as soon as the car sends anything, so they can be enabled.

## [0.9.16-beta.1] - 2026-10-06

### Added
- **The car's position as plain sensors, opt-in.** Each car now has *GPS
  latitude* and *GPS longitude* sensors for add-ons whose entity picker only
  offers `sensor.*` and cannot read a device tracker's attributes (found through
  DriveLoom, discussion #54, thanks to @lemuba). They are created **disabled**: every fix goes to
  the recorder as a state, and the device tracker already covers the map and
  zones. Enable them under the car's disabled entities. Nothing changes for
  anyone who doesn't. Heading stays on the tracker.

## [0.9.15] - 2026-10-04

Two small fixes for the card and for the i4: a car whose name contains "Sport" no longer loses its charging status, and a BMW i4 is no longer mistaken for a plug-in hybrid.

### Fixed
- **The card showed "Not charging" on a car whose name contains "port"** (such
  as an iX3 "M Sport", issue #51). The card's automatic sensor picks skip
  entities that mention words like "port" (the charging port), and it matched
  them against the vehicle's name too, so "Sport" hid the charging status.
  The vehicle's name is now ignored when picking sensors.
- **A BMW i4 was treated as a plug-in hybrid** (issue #53). The i4 eDrive35
  streams a fuel-tank level even though BMW's own vehicle data calls it a
  battery-electric car, and the integration took the tank as proof of a hybrid:
  the card showed a 0 % tank and no total range, and the Efficiency & range
  view refused to work out a consumption. BMW's `BEV` now outranks a stray fuel
  field, in the card and in the integration's own consumption and range logic.

## [0.9.15-beta.2] - 2026-10-04

### Fixed
- **A BMW i4 was treated as a plug-in hybrid** (issue #53). The i4 eDrive35
  streams a fuel-tank level even though BMW's own vehicle data calls it a
  battery-electric car, and the integration took the tank as proof of a hybrid:
  the card showed a 0 % tank and no total range, and the Efficiency & range
  view refused to work out a consumption. BMW's `BEV` now outranks a stray fuel
  field, in the card and in the integration's own consumption and range logic.

## [0.9.15-beta.1] - 2026-10-01

### Fixed
- **The card showed "Not charging" on a car whose name contains "port"** (such
  as an iX3 "M Sport", issue #51). The card's automatic sensor picks skip
  entities that mention words like "port" (the charging port), and it matched
  them against the vehicle's name too, so "Sport" hid the charging status.
  The vehicle's name is now ignored when picking sensors.

## [0.9.14] - 2026-10-01

Ten languages, a website, a fix for Check Control warnings that never cleared, and an easier way to add a second car without losing history.

### Added
- **Eight more languages: French, Italian, Spanish, Dutch, Polish, Portuguese,
  Czech and Swedish**. Everything is translated — entity names, the setup and
  options screens, services, repair notices, device triggers, the printable
  month report and the dashboard card. The names of BMW's fields are BMW's own,
  taken from the catalogue BMW publishes in each language, so they match the
  wording in the BMW portal. Portuguese is European Portuguese. The export
  service's `language` field accepts the new codes. Entity IDs do not change.
- **A website: [justchr.github.io/BavarianData](https://justchr.github.io/BavarianData/)**,
  in English and German. It runs the real dashboard card on a demo car you can
  click through, carries the full manual, and has a searchable page for every
  descriptor BMW CarData can send. The wiki stays the source; the website
  renders it, because GitHub keeps wikis out of search engines.
- **Coming from bimmer_connected**: a manual page for everyone whose *BMW
  Connected Drive* integration went `unavailable` when BMW blocked it on
  29 September 2025 — what replaces it, what you lose (remote commands), and
  which BavarianData entity stands in for each old one.

### Changed
- **The card's *Vehicle events* view shows only current Check Control
  messages**. Messages the car no longer reports fold away under **Earlier
  messages**, with the day each was last reported and the day it stopped. The
  sensor keeps the last ten in a new `resolved` attribute.
- **Updated to BMW's latest data catalogue**. The *State of health (SOCE)*
  sensor now keeps long-term statistics, so its trend shows in the history
  graphs. In German, *Energieinhalt der Hochvoltbatterie* is now called what
  BMW calls it: *Nutzbare Energie aus Hochvoltbatterie (vollgeladen,
  prognostiziert)*. The entity ID does not change.
- The integration's **Documentation** link in Home Assistant now opens the
  manual on the website.
- **Discover vehicles now adds the cars it finds**. It used to fetch BMW's list
  of mapped cars and only write their count to the log, so a car this entry had
  never seen stayed invisible. A primary car that is new to the entry now becomes
  a device (one request against the day's quota, once per car). Streaming still
  has to be switched on for it in the portal, under **Configure → Choose
  streamed data**. ([#44](https://github.com/JustChr/BavarianData/issues/44))
- **A second car no longer needs "the dance"**. Finishing **Configure → Choose
  streamed data**, or re-authorizing the account, now looks for cars the entry
  has not met (one request, only when one is found), and a car found that way
  gets its entities from one telematics fetch instead of staying an empty
  device until it next streams. Before, a parked car stayed invisible until it
  happened to send something, or until **Discover vehicles** and **Fetch
  telematics** were pressed by hand.
  ([#44](https://github.com/JustChr/BavarianData/issues/44))

### Fixed
- **A Check Control warning stayed on after it was dealt with**. Topping up the
  washer fluid did not clear "washer fluid level is low": once the car has no
  messages, BMW reports the list as *null* rather than as an empty list, and the integration read that as "no news" and kept the old warning for
  good. It now reads it as "no messages", so the sensor drops to 0 at the next
  daily refresh after a drive.
- **The card could show a stopped charge as charging**. BMW's catalogue now
  lists two more charging states, *interrupted* and *disrupted*. Both would
  have shown a green ring and *Time to full* on the card. They now read as
  stopped, and have names in every language.
- **A refused login could leave two connections to BMW open**. When BMW
  refused the stream's login and the token was renewed at once, a busy system
  could lose track of the new connection and open another one: two streams on
  one account, which BMW does not allow and which makes the connections drop
  each other. The refused connection is now shut down before anything else
  reacts to the refusal.
- **Adding the same BMW account again no longer wipes its history**. Running
  *Add device* with a Client ID that is already set up (for example to pick up a
  second car) used to delete the existing entry first, and with it every stored
  trip and charge. The existing entry is now re-authorized in place, keeping its
  history. ([#44](https://github.com/JustChr/BavarianData/issues/44))

## [0.9.14-beta.5] - 2026-09-29

### Changed

- **A second car no longer needs "the dance".** Finishing **Configure → Choose
  streamed data**, or re-authorizing the account, now looks for cars the entry
  has not met (one request, only when one is found), and a car found that way
  gets its entities from one telematics fetch instead of staying an empty
  device until it next streams. Before, a parked car stayed invisible until it
  happened to send something, or until **Discover vehicles** and **Fetch
  telematics** were pressed by hand.
  ([#44](https://github.com/JustChr/BavarianData/issues/44))

## [0.9.14-beta.4] - 2026-09-29

### Changed

- **Discover vehicles now adds the cars it finds.** It used to fetch BMW's list
  of mapped cars and only write their count to the log, so a car this entry had
  never seen stayed invisible. A primary car that is new to the entry now becomes
  a device (one request against the day's quota, once per car). Streaming still
  has to be switched on for it in the portal, under **Configure → Choose
  streamed data**. ([#44](https://github.com/JustChr/BavarianData/issues/44))

### Fixed

- **Adding the same BMW account again no longer wipes its history.** Running
  *Add device* with a Client ID that is already set up (for example to pick up a
  second car) used to delete the existing entry first, and with it every stored
  trip and charge. The existing entry is now re-authorized in place, keeping its
  history. ([#44](https://github.com/JustChr/BavarianData/issues/44))

## [0.9.14-beta.3] - 2026-09-28

### Added

- **A website: [justchr.github.io/BavarianData](https://justchr.github.io/BavarianData/)**,
  in English and German. It runs the real dashboard card on a demo car you can
  click through, carries the full manual, and has a searchable page for every
  descriptor BMW CarData can send. The wiki stays the source; the website
  renders it, because GitHub keeps wikis out of search engines.
- **Coming from bimmer_connected**: a manual page for everyone whose *BMW
  Connected Drive* integration went `unavailable` when BMW blocked it on
  29 September 2025 — what replaces it, what you lose (remote commands), and
  which BavarianData entity stands in for each old one.

### Changed

- The integration's **Documentation** link in Home Assistant now opens the
  manual on the website.

## [0.9.14-beta.2] - 2026-09-27

### Added

- **Eight more languages: French, Italian, Spanish, Dutch, Polish, Portuguese,
  Czech and Swedish.** Everything is translated — entity names, the setup and
  options screens, services, repair notices, device triggers, the printable
  month report and the dashboard card. The names of BMW's fields are BMW's own,
  taken from the catalogue BMW publishes in each language, so they match the
  wording in the BMW portal. Portuguese is European Portuguese. The export
  service's `language` field accepts the new codes. Entity IDs do not change.

### Changed

- **Updated to BMW's latest data catalogue.** The *State of health (SOCE)*
  sensor now keeps long-term statistics, so its trend shows in the history
  graphs. In German, *Energieinhalt der Hochvoltbatterie* is now called what
  BMW calls it: *Nutzbare Energie aus Hochvoltbatterie (vollgeladen,
  prognostiziert)*. The entity ID does not change.

### Fixed

- **The card could show a stopped charge as charging.** BMW's catalogue now
  lists two more charging states, *interrupted* and *disrupted*. Both would
  have shown a green ring and *Time to full* on the card. They now read as
  stopped, and have names in every language.
- **A refused login could leave two connections to BMW open.** When BMW
  refused the stream's login and the token was renewed at once, a busy system
  could lose track of the new connection and open another one: two streams on
  one account, which BMW does not allow and which makes the connections drop
  each other. The refused connection is now shut down before anything else
  reacts to the refusal.

## [0.9.14-beta.1] - 2026-09-27

### Fixed

- **A Check Control warning stayed on after it was dealt with.** Topping up the
  washer fluid did not clear "washer fluid level is low": once the car has no
  messages, BMW reports the list as *null* rather than as an empty list, and the integration read that as "no news" and kept the old warning for
  good. It now reads it as "no messages", so the sensor drops to 0 at the next
  daily refresh after a drive.

### Changed

- **The card's *Vehicle events* view shows only current Check Control
  messages.** Messages the car no longer reports fold away under **Earlier
  messages**, with the day each was last reported and the day it stopped. The
  sensor keeps the last ten in a new `resolved` attribute.

## [0.9.13] - 2026-09-27

Promotes 0.9.13-beta.1 to beta.6. Two new features: **device triggers** for
automations, and the integration **catching up with BMW** after a restart or
an outage. Also the first round of fixes for **plug-in hybrids**, from the
diagnostics of an X3 30e, and a stream that now recovers from network
outages on its own.

### Added
- **Device triggers for automations** (beta.6). Create an automation, choose
  *Device*, pick your car, and choose what should happen: **arrived at a
  zone**, **left a zone**, **parked and left unlocked** (for 10 minutes, or how
  long you choose), **plugged in but not charging** (15 minutes by default),
  **charging started**, **charging completed**, and **charging stopped before
  the target with the cable still in**. No YAML, no entity names. Only the
  triggers your car can fire are listed. They are built to fire once and never
  falsely: nothing fires from a restart or from a value Home Assistant
  restored, the car unlocking to let you in doesn't count, a car that is done
  charging isn't "not charging", and unplugging early isn't an interruption.
  Arrival fires when the drive ends, not when the car crosses the zone edge.
  Every trigger hands its details to the automation as `trigger.data`
  (distance, SoC, zone, BMW's reason for the stop…). The same moments are fired
  as events for YAML and Node-RED: `bavariandata_zone_arrived`,
  `bavariandata_zone_left`, `bavariandata_charging_interrupted` and
  `bavariandata_situation`.
- **Catch up with BMW after a restart or an outage** (beta.1, beta.2). The live
  stream only carries what changes while Home Assistant is listening, so
  whatever the car reported in the meantime (a charge that ended, the doors
  being locked, a drive) never arrived, and a car charging at steady power can
  stay silent for hours afterwards. Two minutes after a start, and when the
  connection to BMW comes back after five minutes or more, the integration now
  asks BMW once per car for its current state. BMW's servers return the last
  value each car sent, so this catches up without waking the car. It costs one
  of the 50 daily requests per car, is skipped when BMW was asked within the
  last hour (so restarting repeatedly costs nothing more), and always leaves 10
  requests for your own service calls. On by default; switch it off under
  **Configure → Automatic data refresh** (*Catch up after a restart or an
  outage*).
- **A charge running during a restart is settled by that answer instead of
  guessed at** (beta.1). It used to wait for the car, and after 15 minutes of
  silence it was filed as ended by the restart while the car charged on; a
  charge that really had ended was only noticed whenever the car next sent
  anything. Now a running charge carries on as the same session, and a
  finished one is recorded as ended.

### Fixed
- **The stream now recovers on its own after a network outage** (beta.2). A DNS
  outage once left the streams of two BMW accounts disconnected for nine hours,
  until Home Assistant was restarted, although the network was back after two.
  A failed reconnect was never tried again, and a token refresh that failed on
  the network quietly ended token renewal for good. Both now keep retrying (the
  stream backs off from 10 seconds to 2 minutes, with a random spread), recovery
  can no longer open a second connection for the same account, and an outage
  logs one warning and one line when it ends instead of an error for every
  attempt. Found, fixed and tested by
  [@netbasebe](https://github.com/netbasebe) (TomDS). Thank you.
- **A BMW hiccup no longer asks you to re-authorize** (beta.2). A server error
  from BMW's login service during a reconnect was taken for a rejected login.
  It is now retried. A login BMW really no longer accepts still asks you once,
  and no longer fills the log with an error every few minutes until you do.
- **The tank level in % lost its long-term statistics in 0.9.10** (beta.3,
  #25). Home Assistant raised the repair "The entity no longer has a state
  class". It is back, and the repair clears by itself after updating. **Do not
  delete the statistics**: recording resumes on your existing history. Thanks
  @JohannBlais for the precise diagnosis.
- **Percentages without a device class now keep long-term statistics too**
  (beta.3): seat and steering-wheel heating, door and sunroof positions,
  preconditioning progress, the 48 V battery's health and the eco-driving
  shares, 24 sensors in all. Home Assistant starts recording them now, which
  adds a little to its database.
- **Plug-in hybrids were shown a real range far beyond what the battery
  reaches** (beta.4, #25). Consumption is measured by dividing the energy
  charged by the distance on the odometer, but a hybrid's odometer also counts
  the kilometers the engine drove, so the real range read high by the share
  driven on fuel: roughly double for a car driven half on fuel. A hybrid now
  gets no measured consumption, real range, consumption trend or charging cost
  per 100 km, and the efficiency view says why. The **Real Range** and
  **Charging Cost per 100 km** sensors a hybrid was given are removed at the
  next restart. Battery health, the charging history and its costs are
  unaffected.
- **Plug-in hybrid trips showed an unchanged battery charge** (beta.5, #25).
  The X3 30e never streams its state of charge, so every trip read like
  "38 → 38 %". A hybrid's trip now records an end charge only when one arrived
  during the drive; otherwise the card shows no charge line for it. Battery
  cars are unchanged. Trips already stored keep their figures.
- **The card kept saying "charging" after a charge had finished** (beta.4).
  BMW reports a charge that stopped at its target as `chargingended` (also
  `chargingpaused`, `chargingerror`), and the card read anything beginning with
  "charging" as active.
- **The card's Plug tile could show the wrong sensor** (beta.4, beta.5). On a
  car without the "plugged in" sensor, a lock state could win the tile, and on
  a German install the tile could be missing. The card now looks the plug state
  up by what it is, and its icon follows whether a cable is in rather than
  whether the car is charging.
- **The card's ring showed BMW's last reading while the car charged** (beta.3).
  That reading stands still whenever BMW goes quiet mid-charge, so the ring
  could sit on 38 % while the car had reached 47 %. It now shows the
  integration's estimate, which keeps climbing while the car charges (card
  1.15.3 with the fixes above).
- **A drive after a restart started one position late, and not at Home**
  (beta.3). The restored position was not used, so the trip began a report
  later and a drive out of your Home zone was not recognised as starting at
  Home, which commute detection needs.
- **On a fresh install, every position was plotted from mismatched halves**
  (beta.3): zig-zag tracks and inflated distances until the next restart.
- **An impossible state-of-charge reading no longer moves the estimate**
  (beta.3). A value below 0 % or above 100 % became the estimate's anchor and a
  charging session's start or end.
- **The charging-started event could miss the charge target and the state of
  charge** (beta.3) when they arrived in the same message as the charging
  status. Automations using `target_soc` on `bavariandata_charging_started` now
  get it.

## [0.9.13-beta.6] - 2026-09-27

### Added
- **Device triggers for automations.** Create an automation, choose *Device*,
  pick your car, and choose what should happen: **arrived at a zone**, **left
  a zone**, **parked and left unlocked** (for 10 minutes, or how long you
  choose), **plugged in but not charging** (15 minutes by default), **charging
  started**, **charging completed**, and **charging stopped before the target
  with the cable still in**. No YAML, no entity names. Only the triggers your
  car can fire are listed. They are built to fire once and never falsely:
  nothing fires from a restart or from a value Home Assistant restored, the car
  unlocking to let you in doesn't count, a car that is done charging isn't
  "not charging", and unplugging early isn't an interruption. Arrival fires
  when the drive ends, not when the car crosses the zone edge. Every trigger
  hands its details to the automation (distance, SoC, zone, BMW's reason for
  the stop…). The same moments are fired as events for YAML and Node-RED:
  `bavariandata_zone_arrived`, `bavariandata_zone_left`,
  `bavariandata_charging_interrupted` and `bavariandata_situation`.

## [0.9.13-beta.5] - 2026-09-27

### Fixed
- **Plug-in hybrid trips showed an unchanged battery charge.** The X3 30e
  never streams its state of charge; it arrives only when fetched over the
  REST API. So the reading from before a drive was still the latest at its
  end, and every trip read like "38 → 38 %". A hybrid's trip now records an
  end charge only when one arrived after it started; otherwise the end is left
  blank and the card shows no charge line for it. Battery cars are unchanged:
  they stream their charge whenever it changes, so a short hop that shows
  "47 → 47 %" really didn't use a whole percent. Trips already stored keep
  their figures (#25).
- **The card's Plug tile still showed a lock state on the X3.** Its
  post-charge lock state arrives as a plain on/off value, which makes it a
  binary sensor, and any binary sensor with "plug" in its name won the tile,
  reading "Off" beside a connected cable. Only a genuine "plugged in" sensor
  is taken now; otherwise the charging port's plug state (card 1.15.3).

## [0.9.13-beta.4] - 2026-09-26

### Fixed
- **Plug-in hybrids were shown a real range far beyond what the battery
  reaches.** Consumption is measured by dividing the energy charged by the
  distance on the odometer — but a hybrid's odometer also counts the
  kilometers the engine drove, so the figure read low by the share driven on
  fuel, and the real range high by the same factor: roughly double for a car
  driven half on fuel. A hybrid now gets no measured consumption, real range,
  consumption trend or charging cost per 100 km; the efficiency view says why.
  The **Real Range** and **Charging Cost per 100 km** sensors a hybrid was
  given are removed at the next restart. Battery health, the charging history
  and its costs are unaffected. Found in the diagnostics of the first plug-in
  hybrid we've seen, an X3 30e (#25).
- **The card kept saying "charging" after a charge had finished.** BMW reports
  a charge that stopped at its target as `chargingended` (also `chargingpaused`,
  `chargingerror`). The card read anything beginning with "charging" as active,
  so a finished car sat under a green ring with a lightning bolt and "Time to
  full". Cars whose charges are ended by a wallbox controller never showed it,
  which is why it went unnoticed.
- **The card's Plug tile could show the wrong sensor.** On a car without the
  "plugged in" binary sensor, three sensors have "plug" in their English name,
  two of them lock states, and whichever Home Assistant listed first won: the
  X3 showed its post-charge lock state. On a German install none of them
  matched, so the tile was missing. The card now looks the plug state up by
  what it is, and its icon follows whether a cable is in rather than whether
  the car is charging (card 1.15.2).

## [0.9.13-beta.3] - 2026-09-26

### Fixed
- **The tank level in % lost its long-term statistics in 0.9.10** (#25).
  Taking away its battery device class, so the card's ring could no longer
  show the tank as a battery, also took away its state class, and Home
  Assistant raised the repair "The entity no longer has a state class". It is
  back. **If you see that repair, do not delete the statistics** — ignore it,
  or leave it until it clears; recording resumes on your existing history. Thanks
  @JohannBlais for the precise diagnosis.
- **Percentages without a device class now keep long-term statistics too** —
  seat and steering-wheel heating, door and sunroof positions, preconditioning
  progress, the 48 V battery's health and the eco-driving shares, 24 sensors in
  all. They were always meant to be measurements but never got the state
  class, for the same reason as the tank level. Home Assistant starts recording
  them now, which adds a little to its database.
- **The card's ring showed BMW's last reading while the car charged.** It
  preferred the measured state of charge, which stands still whenever BMW goes
  quiet mid-charge, so the ring could sit on 38 % while the car had reached
  47 %. It now shows the integration's estimate, which is the same number while
  the car is parked and keeps climbing while it charges (card 1.15.1).
- **An impossible state-of-charge reading no longer moves the estimate.** A
  value below 0 % or above 100 % — a sentinel or a corrupt message — became the
  estimate's anchor and a session's start or end. BMW's raw sensor still shows
  what was sent. Found by the new coordinator test harness.
- **A drive after a restart started one position late, and not at Home.** The
  last known position was restored but not used, so the first position report
  of the next drive only served as a starting point: the trip began a report
  later, somewhere down the road, and lost that first stretch. A drive out of
  your Home zone was therefore not recognised as starting at Home, which is what
  commute detection needs. It now starts where the car stood.
- **On a fresh install, every position was plotted from mismatched halves.** BMW
  sends a position as latitude and longitude one second apart; the very first
  latitude was dropped before it was counted, and from then on every position
  paired a new latitude with the previous longitude — zig-zag tracks and inflated
  distances until the next restart.
- **The charging-started event could miss the charge target and the state of
  charge.** When they arrived in the same message as the charging status, the
  event had already fired without them. Automations using `target_soc` on
  `bavariandata_charging_started` now get it.

## [0.9.13-beta.2] - 2026-09-26

### Fixed
- **The stream now recovers on its own after a network outage.** A DNS outage
  once left the streams of two BMW accounts disconnected for nine hours — until
  Home Assistant was restarted — although the network was back after two. Two
  gaps did that: a failed reconnect was logged but never tried again, and a
  token refresh that failed on the network rather than on the login quietly
  ended token renewal for good. Both now keep retrying: the stream backs off
  from 10 seconds to 2 minutes, with a random spread so every installation does
  not hammer BMW at the same moment, and a token refresh is retried within
  minutes instead of waiting for the next regular one. Recovery can no longer
  open a second connection for the same account (BMW allows one, and two keep
  pushing each other off), and an outage now logs one warning and one line when
  it ends instead of an error for every attempt. Found, fixed and tested by
  [@netbasebe](https://github.com/netbasebe) (TomDS) — thank you.
- **A BMW hiccup no longer asks you to re-authorize.** When BMW's login service
  answered with a server error while the stream was being reconnected, that was
  taken for a rejected login and a *Re-authorize* prompt appeared for a login
  that was fine. It is now retried. A login BMW really no longer accepts still
  asks you once — and no longer fills the log with an error every few minutes
  until you do.

### Changed
- **Automatic data refresh also runs after an outage.** Whatever the cars
  reported while the connection to BMW was down never arrives on its own, just
  as after a restart. When the connection comes back after five minutes or
  more, the integration catches up the same way, under the same rules — one
  request per car, skipped when BMW was asked within the last hour, never into
  the last 10 requests of the day. The setting is renamed *Catch up after a
  restart or an outage*, and a change to it now takes effect immediately.

## [0.9.13-beta.1] - 2026-09-26

### Added
- **Catch up with BMW after every start.** The live stream only carries what
  changes while Home Assistant is listening, so whatever the car reported while
  it was down — a charge that ended, the doors being locked, a drive — never
  arrived, and a car charging at steady power can stay silent for hours
  afterwards. Two minutes after a start, the integration now asks BMW once per
  car for its current state; BMW's servers return the last value each car sent,
  so this catches up without waking the car. It costs one of the 50 daily
  requests per car, is skipped when BMW was asked within the last hour — so
  restarting repeatedly costs nothing more — and always leaves 10 requests for
  your own service calls. On by default; switch it off under the new
  **Configure → Automatic data refresh**.
- **A charge running during a restart is settled by that answer instead of
  guessed at.** It used to wait for the car, and after 15 minutes of silence it
  was filed as ended by the restart while the car charged on (a real charge on
  26 September was split this way); a charge that really had ended was only
  noticed whenever the car next sent anything. Now a running charge carries on
  as the same session, and a finished one is recorded as ended — checked even
  when the rest of the catch-up is skipped as recent, provided the last request
  is over half an hour old.

## [0.9.12] - 2026-09-26

Promotes 0.9.12-beta.1 unchanged, plus one fix for the charging display: the
estimated state of charge no longer freezes when Home Assistant restarts in the
middle of a charge.

### Added
- **British English.** Setting Home Assistant's language to *English (UK)* now
  gives British entity names and card labels — *Tyre pressure (front left)*,
  *Tyre Condition*, *Check tyres*, *Authorisation* — while plain *English* stays
  US. Entity IDs are untouched in both: they come from the descriptor BMW sends
  (`sensor.…_tire_pressure_front_left`), so automations, templates and
  dashboards keep working whichever you pick. Thanks to
  [@thebertster](https://github.com/thebertster) for spotting it and for
  [#24](https://github.com/JustChr/BavarianData/pull/24).

### Fixed
- **The estimated state of charge froze after a restart mid-charge.** BMW can
  stay silent for hours while a car charges, which is what the integration's
  own estimate is for — it climbs at the rate the charging power implies. After
  a Home Assistant restart it stopped climbing and sat at its last value until
  the car next woke up: on the maintainer's i5 it showed 39 % for two hours
  while the car reached 47 %. The restored charging status came back in a
  different letter case and was read as "not charging". The estimate now keeps
  climbing across a restart, but only while the charge that was running is
  still the one on record, and never from before that charge began. Session
  recording, energy counting and what a charge controller is told still wait
  for the car's own word, as before.
- **English was a mixture of US and British spellings.** *Tire pressure (front
  left)* sat next to *Tyre Condition*; the charging state read *Initialising*
  and the distance unit *Kilometres*; the Configure menu offered *Fetch tyre
  diagnosis* while the card's cluster was *Tire data*. BMW is the origin — its
  descriptor paths are US (`…wheel.left.tire.pressure`) while the English titles
  in the same catalogue export say "tyre", so both arrived together and four of
  our own files picked sides independently. English is now consistently US
  throughout, with British English as a proper language rather than a spelling
  that leaked through.
- Five tyre entities and two enum labels are renamed by the above. **Only the
  display names change** — no entity ID, service name or option key moves, so
  nothing needs adjusting. A German install is unaffected.

## [0.9.12-beta.1] - 2026-09-20

### Added
- **British English.** Setting Home Assistant's language to *English (UK)* now
  gives British entity names and card labels — *Tyre pressure (front left)*,
  *Tyre Condition*, *Check tyres*, *Authorisation* — while plain *English* stays
  US. Entity IDs are untouched in both: they come from the descriptor BMW sends
  (`sensor.…_tire_pressure_front_left`), so automations, templates and
  dashboards keep working whichever you pick. Thanks to
  [@thebertster](https://github.com/thebertster) for spotting it and for
  [#24](https://github.com/JustChr/BavarianData/pull/24).

### Fixed
- **English was a mixture of US and British spellings.** *Tire pressure (front
  left)* sat next to *Tyre Condition*; the charging state read *Initialising*
  and the distance unit *Kilometres*; the Configure menu offered *Fetch tyre
  diagnosis* while the card's cluster was *Tire data*. BMW is the origin — its
  descriptor paths are US (`…wheel.left.tire.pressure`) while the English titles
  in the same catalogue export say "tyre", so both arrived together and four of
  our own files picked sides independently. English is now consistently US
  throughout, with British English as a proper language rather than a spelling
  that leaked through.
- Five tyre entities and two enum labels are renamed by the above. **Only the
  display names change** — no entity ID, service name or option key moves, so
  nothing needs adjusting. A German install is unaffected.

## [0.9.11] - 2026-09-20

Promotes the five 0.9.11 betas unchanged: everything below has already been
running in the betas. The theme is **installs that aren't one electric BMW in
one account** — two cars, two accounts, a MINI, a car that runs on petrol —
each of which quietly got something wrong, and several of which got nothing at
all.

### Fixed
- **MINI owners could not select their streamed data at all.** The in-browser
  activator (and the portal call behind "Choose Streamed Data") had BMW's own
  brand baked into every API path, so on a MINI portal every request came back
  `404` and nothing was ever selected — the setup appeared to work and then
  streamed nothing. The segment is now read from the portal's own address:
  `mini`/`mymini` on a MINI site, `bmw`/`mybmw` otherwise. The regression
  arrived in 0.9.10-beta.1, which unified manual and guided setup onto this one
  activator; the console snippet manual setup handed out before that ticked the
  portal's own checkboxes and never called an API at all, which is why a MINI
  set up before 13 September worked and the same car could not be reconfigured
  afterwards. The 0.9.1-beta.6 release notes claimed both brands share the BMW
  path; they do not, and that claim was written with no MINI to test it against.
  Measured both ways — `www.bmw.co.uk` answers `401` for
  `/utilities/bmw/api/cd/applications` and `404` for the `mini` spelling, and a
  MINI portal does the reverse. Thanks to @thebertster, who diagnosed it down to
  the four paths (#23, 0.9.11-beta.5).
- **Guided setup could never finish on a split-horizon network.** The activator
  was told one address to report its result to — whichever Home Assistant
  prefers, usually the external one — so a browser on the same LAN as Home
  Assistant, where that external name does not resolve, silently failed to
  report and the setup sat waiting. It is now handed every https address the
  instance answers on and tries them in turn, stopping at the first that
  replies. The clipboard fallback is unchanged, and an http instance still goes
  straight to the paste screen (#23, 0.9.11-beta.5).
- **A petrol car with no fuel data was shown an electric dashboard.** The card
  decided a car was electric unless it proved otherwise, and a MINI Cooper C
  streams neither a high-voltage battery nor any fuel-system or engine field —
  so it got a charge ring, a "Not charging" row and charging tiles it could
  never fill. Worse, the ring was fed by the *trip-end* state of charge, a
  battery-class percentage that only moves when a drive finishes: a petrol car
  displayed a battery level. Such a car now gets a bare overview — remaining
  range in the ring, odometer beside it, nothing electric — and the trip-end
  value can no longer win the state-of-charge ring on any car. A car that has
  simply not said anything yet still keeps the electric layout, and
  `drivetrain:` in the card's YAML still overrides all of it (0.9.11-beta.5).
- **With two accounts set up, the card's Charging, Trips, Map and Efficiency
  views stayed empty.** Those views read their data from services rather than
  from entity states, and a service call that does not say which account it
  means is refused as soon as a second one exists — so a household running a BMW
  and a MINI account side by side got blank views and a log filling with
  *"multiple entries configured; specify entry_id"*. The card now reads the
  account off the vehicle's own device and names it on every call it makes.
  Found, diagnosed and fixed by @thebertster
  ([#11](https://github.com/JustChr/BavarianData/pull/11), 0.9.11-beta.1).
- **With more than one car on an account, only one of them got its daily REST
  refresh.** Everything BMW cannot stream — Condition Based Servicing, service
  demands, charging level, door-lock status, the tyre diagnosis — reaches Home
  Assistant only through that refresh, and it covered a single vehicle: whichever
  car happened to send the first message after a restart. Every other car kept
  the values it had at setup, indefinitely, while its stream ran normally and
  hid the gap — one reporter's i3s sat eight days behind its i4 on exactly those
  fields. The refresh now walks every vehicle on the account, one request per
  car, and so does a `fetch_telematic_data` call made without a `vin`. Reported
  with the diagnostics that made it findable by @erwinweiss1955
  ([#13](https://github.com/JustChr/BavarianData/issues/13), 0.9.11-beta.2).
- **With two accounts set up, fetching basic vehicle data filed the car under
  the wrong account.** The services are registered once, by whichever entry
  loads first, and this one handler kept writing to *that* entry instead of the
  one the call named: a second account's car had its model and software version
  stored on the first account's entry, and its device attached there too. Worse
  once the first account was removed while the other stayed — the handler still
  pointed at the deleted entry, so fetching basic data failed outright for the
  account that was still there (0.9.11-beta.4).
- **A car added to the account after setup stayed a bare VIN.** Its entities
  appeared on their own, because it rides the same stream, but everything that
  names a car — model, series, software version, the device name on the
  dashboard — comes from a REST call that ran only during first-time setup.
  Nothing ever revisited it, so a second BMW bought a year in was still listed
  by its VIN. It is now fetched the first time that car is seen on the stream:
  one request against that day's quota, once, and never retried in a loop for a
  car BMW answers nothing for (0.9.11-beta.4).
- **A car added later was declared incomplete on day one.** The coverage
  self-test gives a new install a week before it reports a cluster as silent,
  but that clock belonged to the config entry — that is, to the day the *first*
  car was set up. A car added two years in was past its grace window the moment
  it arrived and was shown a Repairs warning for clusters it had not had a
  chance to stream yet. Each vehicle now has its own clock (0.9.11-beta.4).
- **Removing the integration could leave a car's evcc topics retained on the
  broker.** The cleanup walked the stored basic-data record, which a car added
  after setup need never have appeared in — so a charge controller could go on
  reading a state of charge frozen at the moment of removal, which is precisely
  what that cleanup exists to prevent. It now covers every car the entry ever
  had, down to one that only ever streamed (0.9.11-beta.4).
- **Calling a service by hand with two accounts no longer needs the entry id.**
  A `vin` already identifies the account, so an automation, script or Developer
  Tools call that passes one is now resolved from it instead of being refused.
  Naming `entry_id` explicitly still wins, and nothing changes for the single
  account install (0.9.11-beta.1).

### Changed
- **A cluster your car doesn't have stops being reported as a gap.** The
  coverage self-test compares your cluster selection against what has actually
  arrived, and it had only one exemption: the electric clusters on a petrol car.
  Everything else stayed "overdue" forever — an older i3, which streams no tyre
  pressure at all, was told 178 of 224 fields were missing and shown a Repairs
  warning it could never clear. Now, when a single cluster is still silent after
  30 days while every other selected cluster has delivered, the selection has
  demonstrably saved and the car is simply missing those fields: the cluster is
  marked not applicable, its fields stop counting as overdue, and the warning
  clears itself. Two or more silent clusters still warn however long they stay
  silent — that is the signature of a Data Selection that did not save, which is
  what the self-test exists to catch (0.9.11-beta.3).
- **The daily refresh now costs 2 requests per vehicle instead of 2 per
  account** — 2 a day for one car, 4 for two, out of BMW's 50. That is the price
  of the multi-car fix above; a one-car install is unaffected. Calling
  `fetch_telematic_data` with a `vin` still spends exactly one request
  (0.9.11-beta.2).
- **Debug logging is no longer decided by whichever account loaded last.** The
  switch is per config entry but the log level is one logger's, so with two
  accounts the last entry to set up — or to have any option saved — silently
  overruled the other, turning verbose logging off on the account being
  diagnosed. Logging now stays verbose while **any** entry has it enabled. It
  still spans both accounts while it is on; the options screen says so
  (0.9.11-beta.4).
- **A second config entry for an account you already set up is now refused.**
  Generating a second Client ID in the BMW portal for the same account passed
  the duplicate check and then broke both entries: BMW allows one stream
  connection per account, so the two evicted each other in a loop, their
  VIN-keyed entities collided, and each claimed the full 50-request quota that
  BMW counts once per account. Setup now stops with an explanation. Two
  *different* accounts side by side are unaffected — that is supported, and now
  documented (0.9.11-beta.4).
- **Diagnostics now name the car's drivetrain** (`model_name`, `drive_train`,
  `propulsion_type`, straight from BMW's basic data). They decide which overview
  the card draws and which electric-only entities exist, so without them a
  wrong layout could not be diagnosed from a dump at all. They are model facts,
  not identifiers (0.9.11-beta.5).
- **Diagnostics carry an `account_fingerprint`** — a short, one-way digest of
  the account id, which stays redacted. BMW allows one concurrent stream per
  account, so "are these two config entries the same account?" is the first
  question when two of them misbehave together; until now redaction made it
  unanswerable. The digest cannot be reversed and only ever matches another
  dump of the same account (0.9.11-beta.5).

### Documentation
- New Wiki page **Multiple cars & accounts** (EN + DE): what one entry covers,
  adding a car later, quota with several cars, and how to name the car you mean
  in the card, in services, in automations and in the evcc bridge. Plus two new
  FAQ entries and the shared-log-level note in the settings reference
  (0.9.11-beta.4).

## [0.9.11-beta.5] - 2026-09-20

### Fixed
- **MINI owners could not select their streamed data at all.** The in-browser
  activator (and the portal call behind "Choose Streamed Data") had BMW's own
  brand baked into every API path, so on a MINI portal every request came back
  `404` and nothing was ever selected — the setup appeared to work and then
  streamed nothing. The segment is now read from the portal's own address:
  `mini`/`mymini` on a MINI site, `bmw`/`mybmw` otherwise. The 0.9.1-beta.6
  release notes claimed both brands shared the BMW path; they do not, and that
  claim was written with no MINI to test it against. Measured both ways —
  `www.bmw.co.uk` answers `401` for `/utilities/bmw/api/cd/applications` and
  `404` for the `mini` spelling, and a MINI portal does the reverse. Thanks to
  @thebertster, who diagnosed it down to the four paths (#23).
- **Guided setup could never finish on a split-horizon network.** The activator
  was told one address to report its result to — whichever Home Assistant
  prefers, usually the external one — so a browser on the same LAN as Home
  Assistant, where that external name does not resolve, silently failed to
  report and the setup sat waiting. It is now handed every https address the
  instance answers on and tries them in turn, stopping at the first that
  replies. The clipboard fallback is unchanged, and an http instance still goes
  straight to the paste screen (#23).
- **A petrol car with no fuel data was shown an electric dashboard.** The card
  decided a car was electric unless it proved otherwise, and a MINI Cooper C
  streams neither a high-voltage battery nor any fuel-system or engine field —
  so it got a charge ring, a "Not charging" row and charging tiles it could
  never fill. Worse, the ring was fed by the *trip-end* state of charge, a
  battery-class percentage that only moves when a drive finishes: a petrol car
  displayed a battery level. Such a car now gets a bare overview — remaining
  range in the ring, odometer beside it, nothing electric — and the trip-end
  value can no longer win the state-of-charge ring on any car. A car that has
  simply not said anything yet still keeps the electric layout, and
  `drivetrain:` in the card's YAML still overrides all of it.

### Changed
- **Diagnostics now name the car's drivetrain** (`model_name`, `drive_train`,
  `propulsion_type`, straight from BMW's basic data). They decide which overview
  the card draws and which electric-only entities exist, so without them a
  wrong layout could not be diagnosed from a dump at all. They are model facts,
  not identifiers.
- **Diagnostics carry an `account_fingerprint`** — a short, one-way digest of
  the account id, which stays redacted. BMW allows one concurrent stream per
  account, so "are these two config entries the same account?" is the first
  question when two of them misbehave together; until now redaction made it
  unanswerable. The digest cannot be reversed and only ever matches another
  dump of the same account.

## [0.9.11-beta.4] - 2026-09-20

An audit of everything the integration still assumed about "one car in one
account", after the two multi-car fixes of the previous betas. Six findings,
all fixed here. Nothing changes for a single-car install.

### Fixed
- **With two accounts set up, fetching basic vehicle data filed the car under
  the wrong account.** The services are registered once, by whichever entry
  loads first, and this one handler kept writing to *that* entry instead of the
  one the call named: a second account's car had its model and software version
  stored on the first account's entry, and its device attached there too. Worse
  once the first account was removed while the other stayed — the handler still
  pointed at the deleted entry, so fetching basic data failed outright for the
  account that was still there.
- **A car added to the account after setup stayed a bare VIN.** Its entities
  appeared on their own, because it rides the same stream, but everything that
  names a car — model, series, software version, the device name on the
  dashboard — comes from a REST call that ran only during first-time setup.
  Nothing ever revisited it, so a second BMW bought a year in was still listed
  by its VIN. It is now fetched the first time that car is seen on the stream:
  one request against that day's quota, once, and never retried in a loop for a
  car BMW answers nothing for.
- **A car added later was declared incomplete on day one.** The coverage
  self-test gives a new install a week before it reports a cluster as silent,
  but that clock belonged to the config entry — that is, to the day the *first*
  car was set up. A car added two years in was past its grace window the moment
  it arrived and was shown a Repairs warning for clusters it had not had a
  chance to stream yet. Each vehicle now has its own clock.
- **Removing the integration could leave a car's evcc topics retained on the
  broker.** The cleanup walked the stored basic-data record, which a car added
  after setup need never have appeared in — so a charge controller could go on
  reading a state of charge frozen at the moment of removal, which is precisely
  what that cleanup exists to prevent. It now covers every car the entry ever
  had, down to one that only ever streamed.

### Changed
- **Debug logging is no longer decided by whichever account loaded last.** The
  switch is per config entry but the log level is one logger's, so with two
  accounts the last entry to set up — or to have any option saved — silently
  overruled the other, turning verbose logging off on the account being
  diagnosed. Logging now stays verbose while **any** entry has it enabled. It
  still spans both accounts while it is on; the options screen says so.
- **A second config entry for an account you already set up is now refused.**
  Generating a second Client ID in the BMW portal for the same account passed
  the duplicate check and then broke both entries: BMW allows one stream
  connection per account, so the two evicted each other in a loop, their
  VIN-keyed entities collided, and each claimed the full 50-request quota that
  BMW counts once per account. Setup now stops with an explanation. Two
  *different* accounts side by side are unaffected — that is supported, and now
  documented.

### Documentation
- New Wiki page **Multiple cars & accounts** (EN + DE): what one entry covers,
  adding a car later, quota with several cars, and how to name the car you mean
  in the card, in services, in automations and in the evcc bridge. Plus two new
  FAQ entries and the shared-log-level note in the settings reference.

## [0.9.11-beta.3] - 2026-09-20

### Changed
- **A cluster your car doesn't have stops being reported as a gap.** The
  coverage self-test compares your cluster selection against what has actually
  arrived, and it had only one exemption: the electric clusters on a petrol car.
  Everything else stayed "overdue" forever — an older i3, which streams no tyre
  pressure at all, was told 178 of 224 fields were missing and shown a Repairs
  warning it could never clear. Now, when a single cluster is still silent after
  30 days while every other selected cluster has delivered, the selection has
  demonstrably saved and the car is simply missing those fields: the cluster is
  marked not applicable, its fields stop counting as overdue, and the warning
  clears itself. Two or more silent clusters still warn however long they stay
  silent — that is the signature of a Data Selection that did not save, which is
  what the self-test exists to catch.

## [0.9.11-beta.2] - 2026-09-20

### Fixed
- **With more than one car on an account, only one of them got its daily REST
  refresh.** Everything BMW cannot stream — Condition Based Servicing, service
  demands, charging level, door-lock status, the tyre diagnosis — reaches Home
  Assistant only through that refresh, and it covered a single vehicle: whichever
  car happened to send the first message after a restart. Every other car kept
  the values it had at setup, indefinitely, while its stream ran normally and
  hid the gap — one reporter's i3s sat eight days behind its i4 on exactly those
  fields. The refresh now walks every vehicle on the account, one request per
  car, and so does a `fetch_telematic_data` call made without a `vin`. Reported
  with the diagnostics that made it findable by @erwinweiss1955
  ([#13](https://github.com/JustChr/BavarianData/issues/13)).

### Changed
- **The daily refresh now costs 2 requests per vehicle instead of 2 per
  account** — 2 a day for one car, 4 for two, out of BMW's 50. That is the price
  of the fix above; a one-car install is unaffected. Calling
  `fetch_telematic_data` with a `vin` still spends exactly one request.

## [0.9.11-beta.1] - 2026-09-18

### Fixed
- **With two accounts set up, the card's Charging, Trips, Map and Efficiency
  views stayed empty.** Those views read their data from services rather than
  from entity states, and a service call that does not say which account it
  means is refused as soon as a second one exists — so a household running a BMW
  and a MINI account side by side got blank views and a log filling with
  *"multiple entries configured; specify entry_id"*. The card now reads the
  account off the vehicle's own device and names it on every call it makes.
  Found, diagnosed and fixed by @thebertster
  ([#11](https://github.com/JustChr/BavarianData/pull/11)).
- **Calling a service by hand with two accounts no longer needs the entry id.**
  A `vin` already identifies the account, so an automation, script or Developer
  Tools call that passes one is now resolved from it instead of being refused.
  Naming `entry_id` explicitly still wins, and nothing changes for the single
  account install.

## [0.9.10] - 2026-09-16

The first stable release since 0.9.8, promoting twelve betas (0.9.9-beta.1
through 0.9.10-beta.3) unchanged: everything below has already been running in
the betas. The theme is **energy you can account for** — what a charge really
cost, where it came from, how far it actually gets you — plus a long batch of
fixes for cars that aren't electric, which until now got an integration built
for one that is.

### Breaking
- **Petrol and diesel cars lose their electric-car sensors.** The
  state-of-charge estimate and the charged-energy and charging-cost sensors were
  created for every car, so a combustion car had up to ten of them stuck at
  *unknown*. They are now created only once the car sends high-voltage battery
  data, and on a car that has sent fuel data and never any battery data the
  existing ones are **removed on the first start after updating**. If you built
  an automation or dashboard card on one of them it will break — but it was
  reading *unknown* anyway. Their old history may still show under **Developer
  tools → Statistics**, where it can be deleted (0.9.10-beta.1).

### Added
- **How far the car really goes — measured, not predicted.** A new **Real
  Range** sensor divides the usable battery capacity by the consumption your own
  charging history recorded, scaled to the charge in the car right now. It picks
  the shortest window that can answer — 30 days, then 90, then a year, then
  everything on file — and publishes which one it used beside the number,
  because 17.5 kWh/100 km means different things over a month and over a year.
  Battery-side and grid-side figures are never mixed: feeding it a grid figure
  would have the car driving on the charging losses (0.9.9-beta.1).
- **A new `view: efficiency` card view** — the real range, how it compares with
  the car's own estimate, the measured consumption with its window and its side
  of the charger, the measured charging loss, the usable capacity, your cost per
  100 km with the month's solar share, and consumption by calendar month, which
  is where the seasonal story shows up (0.9.9-beta.1).
- **Where each charge's energy came from: PV, house battery, or the grid.**
  Point **Configure → Solar & energy sources** at your PV and grid power sensors
  and every session records the split, plus the share that came off your own
  roof. The card tags the session row **☀ 62 % solar**; the month's share rides
  on the existing *Charging energy this month* sensor. Energy is attributed **as
  it is delivered**, so a charge that starts in sunshine and ends after dark is
  split rather than filed under whichever came last — and a session that could
  attribute nothing records no mix at all, because "we couldn't tell" must not
  look like "no sun". Set **Value of own solar per kWh** and cost becomes what a
  charge really cost you (0.9.9-beta.1).
- **Measured grid energy and cost, from your own wallbox meter.** The *wallbox
  energy sensor* setting has been offered since 0.9.0, and until now nothing read
  it. Bind your wallbox's cumulative energy total and each session records a
  measured `grid_kwh` beside the battery-side figure, which the monthly totals,
  the long-term statistics and the CSV export all prefer. Cost is billed from the
  meter's advance **as the charge proceeds**, so a dynamic tariff prices each
  kilowatt-hour at the rate in force when it arrived. A reading that cannot be
  right is refused rather than believed — a meter that went backwards, one
  reporting less than the pack absorbed, or one reporting nearly twice it, which
  is what binding the *house* import meter looks like (0.9.9-beta.5). The meter
  is read only for charges in your **Home** zone (0.9.9-beta.8).
- **evcc / wallbox bridge — hand your charge controller the state of charge, at
  no API cost.** **Configure → evcc / wallbox bridge** republishes what we
  already know onto your own MQTT broker, and the screen after it hands you the
  evcc `custom` vehicle configuration with your VIN, prefix and pack size filled
  in. Published under `PREFIX/VIN/`: `soc`, `status` (evcc's A/B/C), `range`,
  `odometer`, `limitSoc`, `chargePower`, `plugged`, `charging`, `updated`, and
  `state` as one JSON document. It publishes through Home Assistant's own MQTT
  integration, so there is no host, port or password to enter. Off by default.
  Because a charge controller *acts* on what we publish: anything the car doesn't
  report is **not published** rather than sent as a zero, everything is re-sent
  every five minutes so a parked car's level stays current, and switching the
  bridge off **removes what it published** (0.9.9-beta.5). `get_evcc_config`
  returns the same configuration at any time. No quota.
- **The card's Overview fits the car's drivetrain.** A petrol or diesel car got a
  "Charge" ring and a charge *Target* tile, because BMW streams an EV charge
  target even to a petrol M2. The card now works the drivetrain out from what the
  car streams: combustion gets its tank in the ring and no charging tiles, a
  plug-in hybrid keeps the charge ring and adds tank and total range, an electric
  car looks exactly as before. Override it with **Drivetrain** in the card editor
  (0.9.9-beta.8). The charging, battery-health and efficiency views now say there
  is nothing to show for a fuel-only car instead of sitting empty, which looks
  like a fault (0.9.10-beta.1).
- **Check Control messages appear in the card's *Vehicle events* view.** With
  "washer fluid level is low" on the car's display the view still said there were
  no events — Check Control messages are filed under usage-based data, not under
  BMW's *Vehicle events* cluster. Tap a message for the mileage it was last shown
  at, how long ago the car sent it, and BMW's message code (0.9.10-beta.3).
- **The fuel in the tank now has long-term statistics.** It had no device class,
  so Home Assistant kept no history for it. It is now a volume sensor in whatever
  unit the car sends, shown as a whole number (0.9.10-beta.1).
- **A BMW motorcycle gets a notice under Settings → Repairs.** BMW lists Motorrad
  bikes in CarData but streams no data for them, so setup went through and the
  device then sat empty with no explanation (0.9.10-beta.1).
- **`get_efficiency`** returns the whole profile plus the month trend, for
  templates and automations. Local store only, no quota (0.9.9-beta.1).

### Changed
- **Manual setup switches the stream on the same way guided setup does.** After
  you pick your clusters it runs the one-click **Activate BMW data** bookmarklet
  instead of handing you a console snippet to paste into the portal. Guided
  setup, manual setup and **Configure → Choose streamed data** now use the same
  screens. Already ticked the fields in the portal yourself? Leave the result box
  empty and press **Submit** (0.9.10-beta.1).
- **Plug-in hybrid trips no longer show a kWh/100 km figure.** A trip's energy is
  the drop in battery charge, but a hybrid may have driven part of the distance
  on fuel, so dividing the two read far too low. The trip keeps its energy; the
  rate is left blank and stays out of the monthly average (0.9.10-beta.1).

### Fixed
- **A restart no longer loses the charge that was running.** An in-progress
  session lived only in memory, and Home Assistant does not unload config entries
  on shutdown, so any restart, update or options reload mid-charge deleted it.
  The session is now snapshotted as it charges and picked up again on the way
  back in: still charging and it carries on as the same record; already over and
  it is filed ending at the last sample actually watched, flagged `interrupted`
  so nothing treats it as a clean measurement. This was not cosmetic — measured
  on a live instance, two restarts that landed mid-charge cost about **22 kWh in
  a single week**, and every total built on the ledger read low by exactly that
  much (0.9.9-beta.1). A drive in progress at a restart is now captured too.
- **The car's measured state of charge was hidden on every install from before
  v0.9.6.** That release enabled the *HV battery state of charge* entity by
  default, but Home Assistant decides an entity's enabled state only once, when
  it is first registered — so every existing install kept it disabled and nothing
  ever revisited it. No recorded data was affected, but the measured figure was
  invisible next to the estimate. The integration now re-enables any entity **it**
  disabled whose default has since been turned on; entities you disabled yourself
  are never touched. Expect one extra reload about 30 seconds after the first
  start on this version (0.9.9-beta.8).
- **A charge away from home could be booked with another car's energy from your
  wallbox.** The meter was read for every charge wherever the car was plugged in,
  so a charge at work while someone else used your wallbox would have taken that
  meter's advance as this car's measured grid energy and cost (0.9.9-beta.8).
- **The "stream data has never arrived" repair appeared on every car.** BMW
  publishes one catalogue for its whole fleet, so no car sends every field — the
  maintainer's i5 was warned about 154 "missing" fields on a perfectly healthy
  stream. The warning now appears only when a selected cluster has sent nothing
  at all for 7 days, which is what a Data Selection that didn't save looks like.
  An existing warning clears itself on the next check (0.9.9-beta.8).
- **The main card showed the wrong range**, and the state-of-charge ring could
  show the fuel tank or the 12 V battery. Three entities answer to "electric
  range" and which one won came down to registration order — the usual winner was
  BMW's *estimate during charging*, which read **128 km on a car sitting at 86 %
  with a real 379**. The card now names the figures it wants and rejects the
  impostors (0.9.9-beta.3, 0.9.9-beta.8). The charge ring no longer reads "—"
  when the measured entity has not reported yet (0.9.9-beta.9).
- **Condition Based Service and Check Control messages now really show their
  data.** BMW sends both as a list, as text, and Home Assistant cannot store a
  state that long — so it logged an error on every start and showed *unknown*.
  The state is now the **number of entries**, so "a Check Control message
  appeared" works in an automation, and the full list is in the **`items`**
  attribute. Installs that already stored the rejected text fix themselves on the
  first start after updating (0.9.9-beta.9, really fixed in 0.9.10-beta.1).
- **Distances are whole kilometres again** — Home Assistant stamps two decimals
  on any sensor whose unit it can convert, so the card's headline read
  "379.00 km" (0.9.9-beta.4). Tyre pressures likewise show "260 kPa" rather than
  "260,00 kPa"; a display precision you set yourself is kept (0.9.10-beta.1).
- **The card wrote its own figures with a decimal point on a German dashboard.**
  Consumption, charged energy, capacity, trip distances and costs that the card
  works out itself read "19.8" right next to Home Assistant's "110,10 kWh". They
  now follow your profile's language and *Number format* setting (0.9.10-beta.1).
- **The Real Range sensor no longer freezes at what it knew when Home Assistant
  started.** The two figures it is measured against arrive as ordinary stream
  messages, and a restart delivers them with no stream message at all
  (0.9.9-beta.2, 0.9.9-beta.3).
- **The evcc bridge published no plug state for a BMW i5.** It read only two of
  the descriptors cars use to report "is a cable in", neither of which an i5
  streams. The source was checked against ten days of recorder history — and 27
  trips — before trusting a charge controller to act on it (0.9.9-beta.7).
- **A genuine wallbox reading could have been refused on a small charge.** The
  cross-check vetoed a meter delta below 90 % of our battery-side figure, but
  against a real wallbox over twelve sessions the meter read a median **0.989**
  of ours — below it, which the grid cannot do, so it is *our* figure running a
  little high. It now allows for our own error in absolute terms (0.9.9-beta.7).
- **The monthly driving-distance and cost-per-100 km sensors now appear on cars
  that report `travelledDistance`** — the i5 streams that spelling of the
  odometer and neither of the two the sensors were gated on (0.9.9-beta.1).
- **The car's own remaining range is a properly classified sensor.** BMW ships
  `kombiRemainingElectricRange` with an empty unit, so it arrived with no unit,
  no device class and no statistics (0.9.9-beta.4).
- **Fetching BMW's charging history repairs charges recorded before v0.9.6.**
  Until v0.9.6 the state of charge never reached the stream, so those charges
  were stored flat — "38 → 38 %" and about 1.4 kWh. The import now takes BMW's
  start and end level where BMW recorded a rise of at least 2 percentage points
  for a charge stored as flat. The battery-side kWh and the solar share came from
  the same wrong figure, so they are removed rather than kept. **To repair:** run
  **Fetch charging history** once with **From** set before your first affected
  charge — without it, only the last 30 days are fetched. Thanks to @karpilin for
  asking ([#6](https://github.com/JustChr/BavarianData/issues/6))
  (0.9.10-beta.2).
- **The card editor no longer offers the *CarData Debug Device*.** It was listed
  next to your cars and even preselected when adding the card, although it holds
  only diagnostics and the card had nothing to show for it (0.9.10-beta.3).
- **The bridge's settings screen failed Home Assistant's own validation**, which
  fails validation for the whole integration rather than for the one string. Now
  guarded by a test that runs in CI (0.9.9-beta.6).

### Documentation
- New wiki page **evcc & wallbox bridge**, covering both directions, the full
  topic table, when a wallbox reading is refused, and the troubleshooting path
  for "nothing appears on the broker". `docs/clean-install.md` gains a section on
  retained MQTT messages, the one thing this integration leaves behind that lives
  on someone else's machine (0.9.9-beta.5).
- **The manual is now complete in German**, page for page with the English one
  (0.9.10-beta.1).

## [0.9.10-beta.3] - 2026-09-14

### Fixed
- **The card's *Vehicle events* view now shows Check Control messages.** With
  "washer fluid level is low" on the car's display, the view still said there
  were no events: it listed only BMW's *Vehicle events* cluster, which holds two
  teleservice timestamps, while Check Control messages are filed under usage-based
  data. The view now leads with each message, as BMW sends it (in English), says
  so when there are none, and keeps the teleservice timestamps below. Tap a
  message for its details: the mileage at which the car last showed it, how long
  ago the car sent it, and BMW's message code.
- **The card editor no longer offers the *CarData Debug Device*.** It was listed
  next to your cars, and when adding the card it was even preselected, although
  it holds only diagnostics and the card had nothing to show. The vehicle picker
  now lists cars only, and a card already set to the debug device shows the first
  car instead.

## [0.9.10-beta.2] - 2026-09-14

### Fixed
- **Fetching BMW's charging history now repairs charges recorded before
  v0.9.6.** Until v0.9.6 the state of charge never reached the stream, so those
  charges were stored with a frozen, flat level such as "38 → 38 %" and only about
  1.4 kWh. The import used to fill in empty fields only, so it added BMW's
  measured kWh and left the flat level in place. Now, when BMW recorded a rise of
  at least 2 percentage points for a charge stored as flat, the import takes
  BMW's start and end level. The battery-side kWh and the solar share came from
  the same wrong figure, so they are removed rather than kept. Cost is worked out
  again on a fixed price; with a live price entity it can't be rebuilt, so it is
  kept and marked *partial*. Charges where BMW's own level is flat too are left
  alone. **To repair:** run **Fetch charging history** once with **From** set
  before your first affected charge — without it, only the last 30 days are
  fetched. Real range and the measured charging loss need the battery-side kWh
  of every charge they cover, so they show nothing rather than a wrong figure
  until the repaired charges are older than 30 days. Thanks to @karpilin for
  asking (#6).

## [0.9.10-beta.1] - 2026-09-13

### Added
- **The card's charging, battery-health and efficiency views explain themselves
  on a petrol or diesel car.** They used to sit empty, which looks like a fault.
  They now say there is nothing to show for a car that runs on fuel alone, and
  point to the card editor's **Drivetrain** setting in case the car does plug in.
  Card **1.13.0**.
- **The fuel in the tank now has long-term statistics.** It had no device class,
  so Home Assistant kept no history for it. It is now a volume sensor in whatever
  unit the car sends — litres, or gallons on a car that reports them — shown as a
  whole number, since BMW calls the reading accurate to about 6 litres.
- **A BMW motorcycle gets a notice under Settings → Repairs.** BMW lists BMW
  Motorrad bikes in CarData but streams no data for them, so setup went through
  and the device then stayed empty with no explanation.

### Changed
- **Manual setup switches the stream on the same way guided setup does.** After
  you pick your clusters, it now runs the one-click **Activate BMW data**
  bookmarklet instead of handing you a console snippet to paste into the portal's
  Data Selection page. Guided setup, manual setup and **Configure → Choose
  streamed data** now all use the same screens. If you already ticked the fields
  in the portal yourself, leave the result box empty and press **Submit**.
- **Plug-in hybrid trips no longer show a kWh/100 km figure.** A trip's energy is
  the drop in battery charge, but a hybrid may have driven part of the distance on
  fuel, so dividing the two read far too low. The trip keeps its energy; the rate
  is left blank and stays out of the monthly average.

### Fixed
- **Petrol and diesel cars no longer get electric-car sensors.** The
  state-of-charge estimate, charged energy and charging energy and cost sensors
  were created for every car, so a petrol or diesel car had up to ten of them
  stuck at *unknown*. They now appear only once the car sends high-voltage battery
  data. On a car that has sent fuel data and never any battery data, the existing
  ones are removed on the first start after updating; their old history may then
  show under **Developer tools → Statistics**, where it can be deleted.
- **Condition Based Service and Check Control messages now really show their
  data.** Beta.9 said it fixed this, but it didn't: it expected BMW to send a
  list, and BMW sends the list as text. Home Assistant kept logging the same
  "longer than 255" error on every start and kept showing *unknown*. The text is
  now read as the list it contains, so the state is the **number of entries** and
  the full list is in the **`items`** attribute, as beta.9 described. Installs
  that already stored the rejected text fix themselves on the first start after
  updating; nothing to wait for.
- **The card wrote its own figures with a decimal point on a German
  dashboard.** Consumption, charged energy, capacity, trip distances and costs
  that the card works out itself read "19.8" and "0.2 kWh" right next to Home
  Assistant's "110,10 kWh". They now follow your profile's language and *Number
  format* setting, like every entity state does.
- **Tyre pressures showed two decimals** ("260,00 kPa"). BMW reports whole kPa,
  so they now show as "260 kPa", like distances already do. A display precision
  you set yourself on an entity is kept.

## [0.9.9-beta.9] - 2026-09-13

### Fixed
- **The card's charge ring could show "—" instead of the state of charge.**
  Beta.8 switched on the measured state-of-charge entity on installs where an old
  default had left it off, and taught the ring to prefer it. But a freshly
  enabled entity has no value until the car next reports one, and the ring
  preferred it anyway — so it went blank while the integration's own estimate
  had the right figure. The ring now uses whatever has a value, measured first,
  and only waits on the measured one when nothing else has a value either. Card
  **1.12.1**.
- **Condition Based Service and Check Control messages never showed anything.**
  BMW sends both as a list — the service items with their due dates, and the
  warnings the car raised. Home Assistant can't store a state that long, so it
  logged an error on every start and showed *unknown* instead. The state is now
  the **number of entries** (so "a Check Control message appeared" works in an
  automation), and the full list is in the entity's **`items`** attribute. It
  fills in the next time the car sends it.

## [0.9.9-beta.8] - 2026-09-13

### Added
- **The card's Overview fits the car's drivetrain.** It was built for electric
  cars only, so a petrol or diesel car got a "Charge" ring, "Not charging" and a
  charge *Target* tile — BMW streams an EV charge target even to a petrol F87 M2.
  The card now works out the drivetrain from what the car streams. A **petrol or
  diesel** car gets its tank in the ring (the fill level where the car sends a
  percentage, otherwise the volume), its remaining range, and no charging tiles. A
  **plug-in hybrid** keeps the charge ring and adds its tank and total range. An
  **electric** car looks exactly as before. If the guess is wrong, set
  **Drivetrain** in the card editor (`drivetrain: bev | phev | ice`). Only the
  electric layout has been seen on a real car so far — a screenshot from a hybrid
  or combustion car is very welcome. Card **1.12.0**.

### Fixed
- **A charge away from home could be booked with another car's energy from your
  wallbox.** The *wallbox energy sensor* was read for every charge the car
  reported, wherever it was plugged in. Had your car charged at work while someone
  else charged on your wallbox, that meter's advance would have been taken as
  this car's measured grid energy and cost — and a charge of a similar size
  passes every plausibility check. The meter is now read only for charges in your
  **Home** zone; a charge with no known position still uses it, cross-checked as
  before.
- **The "stream data has never arrived" repair appeared on every car.** BMW
  publishes one catalogue for its whole fleet, so no car sends every field of a
  data cluster — the maintainer's i5 was warned about 154 "missing" fields, from
  a third seat row to a fuel tank, on a perfectly healthy stream, and a petrol car
  was warned about the entire electric cluster. The warning now appears only when
  a selected cluster has sent **nothing at all** for 7 days, which is what a Data
  Selection that didn't save looks like. Partly-filled clusters, the *Vehicle
  events* cluster (teleservice calls can be months apart), and the *Electric
  vehicle* and *Vehicle basic data* clusters on a car that shows fuel data and no
  high-voltage battery never raise it. An existing warning clears itself on the
  next check. `get_coverage_report` still lists every missing field, and now also
  names the clusters that don't apply to the car.
- **The car's measured state of charge was hidden on every install from before
  v0.9.6.** That release switched the *HV battery state of charge* entity
  (`batteryManagement.header`) to enabled by default, but Home Assistant decides
  an entity's enabled state only once, when it is first registered — so every
  existing install kept it disabled, and nothing ever revisited it. Found on the
  maintainer's own car, where it had sat disabled since the July install. No
  recorded data was affected (the integration reads the stream, not the entity),
  but the measured figure was invisible next to the estimate, and a disabled
  entity never restores after a restart — which is why the evcc bridge's
  `updated` topic went missing after one until the car next reported. On start-up
  the integration now re-enables any entity **it** disabled whose default has
  since been turned on. Entities you disabled yourself are never touched, and
  descriptors still off by default stay off. Home Assistant reloads the
  integration once, about 30 seconds after the first start on this version, when
  something was re-enabled — one extra stream reconnect, once.
- **The card's state-of-charge ring could show the fuel tank or the 12 V
  battery.** The *Tank level (%)* sensor was tagged as a battery (its BMW name
  ends in `.level`), and every car also reports its 12 V battery as a
  percentage. The ring took the first battery percentage it found, so which one
  won came down to the order the entities were registered: a plug-in hybrid
  could show its tank instead of its charge, and a petrol or diesel car its 12 V
  battery. The ring now asks for the high-voltage state of charge by name and
  never takes the tank or the 12 V battery. The tank level is no longer a
  battery in Home Assistant either — it keeps its history and now carries a
  fuel-pump icon. On a petrol or diesel car the ring reads "—" for now; a
  drivetrain-aware overview is planned. Card **1.11.1**.

## [0.9.9-beta.7] - 2026-09-13

### Fixed
- **The evcc bridge published no plug state for a BMW i5.** Cars report "is a
  cable in" through different descriptors, and the bridge only read two of them
  — neither of which an i5 streams. So a plugged-in i5 (the maintainer's own,
  found on a live check) gave evcc no `status` and no `plugged` topic, and the
  troubleshooting text blamed the car. It now also reads *Charging Port plug
  state* and *Charging Port state text*. The source was checked against ten days
  of the recorder before trusting a charge controller to act on it: `connected`
  ahead of every charge, and never still `connected` when a drive began (27
  trips). The chain now lives in the HA-free `evcc.py` with its own tests,
  including one that refuses any source not delivered over the stream — a
  REST-polled plug state is stale by construction.
- **A genuine wallbox reading could have been refused on a small charge.** The
  cross-check rejected a meter delta below 90 % of our battery-side figure, on
  the reasoning that the grid cannot deliver less than the pack absorbed. Tested
  against a real wallbox over twelve sessions, the meter read a median **0.989**
  of our figure: below it, which the grid cannot do, so it is *our* figure running
  a little high — and three sessions sat within four percent of refusal. That
  floor was using the less reliable number to veto the measurement, on exactly
  the charges where ours is weakest. It now allows for our own error, which is
  bounded by the state-of-charge ceiling in absolute terms (about 1.5 kWh), not
  as a percentage. A meter that barely moved is still refused.

## [0.9.9-beta.6] - 2026-09-13

### Fixed
- **The bridge's settings screen failed Home Assistant's own validation.** Its
  help text spelled the topic layout the obvious way — `<prefix>/<VIN>/soc` —
  and hassfest rejects *any* translation string containing something tag-shaped,
  which fails validation for the whole integration rather than for that one
  string. Written as `PREFIX/VIN/soc` now. This is the same class of trap as the
  no-URLs-in-translations rule, so it has the same answer: a test
  (`test_translations_contain_no_html`) that catches it in CI before a release
  does, proven to fail on the exact string that got through.


## [0.9.9-beta.5] - 2026-09-13

### Added
- **evcc / wallbox bridge — hand your charge controller the state of charge, at
  no API cost.** BavarianData has the one thing evcc, openWB and friends cannot
  get cheaply: a charge level that arrives over BMW's stream as the car reports
  it. Their own BMW integrations poll a rate-limited vendor API on a timer, which
  is the most common complaint in their issue trackers. **Configure → evcc /
  wallbox bridge** now republishes what we already know onto your own MQTT
  broker, and the screen that follows hands you the evcc `custom` vehicle
  configuration with your VIN, your topic prefix and your pack size already
  filled in — paste-ready, the way the portal Data Selection snippet is.
  Published under `<prefix>/<VIN>/`: `soc`, `status` (evcc's A/B/C), `range`,
  `odometer`, `limitSoc`, `chargePower`, `plugged`, `charging`, `updated`, and
  `state` as one JSON document for openWB's MQTT SoC module or a Node-RED flow.
  It publishes through **Home Assistant's own MQTT integration**, so it lands on
  exactly the broker evcc already reads and there is no host, port or password to
  enter — and if you have no MQTT integration the settings screen says so
  instead of failing quietly. Off by default.

  Three decisions worth knowing, because a charge controller *acts* on what we
  publish — which makes this the one place where a confident wrong number does
  more than mislead a dashboard:
  - **Anything the car doesn't report is not published**, rather than sent as a
    zero. Told `soc: 0` a controller charges a full battery; told `status: A`
    ("no vehicle connected") an identifying charger can stop charging the car it
    is plugged into. A car that streams no charging-port descriptor therefore
    gets no `status` topic at all. Charging power is published only while the car
    is *known* to be charging, because BMW's reading lingers at its final value
    for days after the plug comes out.
  - **Everything is re-sent every five minutes, unchanged.** A parked car streams
    nothing for days and its charge level is no less true for it, so the
    generated config deliberately sets no `timeout` and the bridge keeps the
    values current on the broker instead.
  - **Switching the bridge off removes what it published**, and so does removing
    the integration. Retained messages are held by the broker, not by us — which
    is what lets evcc find the charge level the instant it starts, and equally
    what would leave it charging forever against a value that stopped updating.
    A restart or reload deliberately leaves them: the last thing we knew is still
    true for those few seconds.
- `bavariandata.get_evcc_config` returns that configuration again at any time,
  plus the topics the bridge owns, which of them are currently live, and whether
  Home Assistant has an MQTT integration to publish through — the three things
  worth knowing when nothing shows up on the broker. Local only, no quota.

### Fixed
- **The wallbox energy sensor now actually does something.** The setting has been
  offered since 0.9.0 and the manual promised "that exact grid figure is used
  instead" — but nothing ever read it: the entity id was stored, carried into
  the pricing config, and dropped. Bind your wallbox's cumulative energy total
  and each session now records a measured `grid_kwh` alongside the battery-side
  figure, which the monthly totals, the long-term statistics and the CSV export
  all prefer where it exists. The **cost is billed from the meter's own advance
  as the charge proceeds**, on the same sample as the source mix, so a dynamic
  tariff still prices each kilowatt-hour at the rate in force when it arrived —
  applying a session total at close would instead price the whole charge at
  whatever the tariff happened to be when the plug came out. The measured
  charging loss on the efficiency view stops being an assumption, and the
  *charging loss %* setting becomes what it was always meant to be: the fallback
  for people with no meter to bind.

  A measured number is only worth having if it is measuring *this car*, so each
  session's delta is **refused rather than believed** when it cannot be right:
  a meter that went down or nowhere (a reset or power cycle), one reporting less
  than the pack absorbed (physically impossible), or one reporting nearly twice
  it — which is the common misconfiguration of binding the *house* import meter,
  and would otherwise inflate every cost by whatever else the house was doing for
  those hours. A refused reading leaves the session on its battery-side figure;
  nothing is ever presented as measured that isn't. The cross-check is skipped
  for a session whose own energy is already known to be short — one interrupted
  by a restart, or one that started before we noticed — because there the meter
  is the only thing that saw the missing part, and that is exactly where it earns
  its keep. The baseline rides the open-session snapshot, so a restart mid-charge
  keeps it.

### Documentation
- New wiki page **evcc & wallbox bridge**, covering both directions, the full
  topic table, the three deliberate behaviours above, when a wallbox reading is
  refused, and the troubleshooting path for "nothing appears on the broker".
  Settings and Services reference, `Home`, the sidebar and the coverage matrix
  updated; `docs/clean-install.md` gains a section on retained MQTT messages,
  which are the one thing this integration leaves behind that lives on someone
  else's machine.
- The charging-history page no longer claims behaviour that did not exist, and
  `get_efficiency` — which had a reference section but no row — is now listed in
  the Services table.


## [0.9.9-beta.4] - 2026-09-12

### Fixed
- **Distances are whole kilometres again.** Home Assistant stamps two decimals on
  any sensor whose unit it can convert, so the card's headline read
  **"379.00 km"** — and the only cure was for every user to set the precision by
  hand, entity by entity. Ranges, the odometer and the lifetime reference
  distances now declare whole kilometres, which is the resolution BMW streams
  them at.
- **The car's own remaining range is now a properly classified sensor.** BMW
  ships `kombiRemainingElectricRange` with an empty unit ("Remaining electric
  range in km or mi"), so it arrived with no unit, no device class and no
  statistics — and the card's range tile, which looks for a distance, could not
  see the one range worth showing. It was only classified at all on installs
  where a restored state happened to carry "km". Now pinned to km / distance /
  measurement, next to the odometer override that exists for the same reason.

### Changed
- The month summary's `energy_balance` is documented as what it is: grid-side
  when a measured grid figure exists, battery-side otherwise, with `source`
  saying which. It was described in the code as always grid-side.

## [0.9.9-beta.3] - 2026-09-12

### Fixed
- **The main card showed the wrong range.** Three entities on an electric car
  answer to "electric range", they scored identically in the card's entity
  matching, and which one won came down to the order Home Assistant happened to
  list them in. The one that kept winning is BMW's *estimate during charging* —
  on a parked car that is whatever was predicted mid-charge, and it read **128 km
  on a car sitting at 86 % with a real 379**. The card now names the figure it
  wants, `kombiRemainingElectricRange`, the number on the car's own display, and
  explicitly rejects both impostors: the during-charging estimate and the range
  at the *target* state of charge. They stay available to the fallback for a car
  that streams nothing better, where they are chosen knowingly.
- **The Real Range sensor could still miss a restart.** v0.9.9-beta.2 taught it to
  watch its inputs arriving on the stream, but a restart delivers them without a
  stream message at all: every descriptor entity restores its own state and hands
  it back to the coordinator silently, in whatever order the entities are added.
  A car parked over a restart therefore kept the empty profile it wrote before
  that restore landed — no comparison against BMW, and a capacity figure left
  over from the previous run. It now also watches the stream heartbeat, which is
  the one tick that always comes, and re-reads the ledger only on the rare tick
  where one of those two figures has actually moved.

## [0.9.9-beta.2] - 2026-09-12

### Fixed
- **The Real Range sensor no longer freezes at what it knew when Home Assistant
  started.** It recomputed itself when a charge landed or the state of charge
  moved — but the two figures it is measured *against*, the car's own
  remaining-range prediction and the pack capacity, arrive as ordinary stream
  messages that do neither. On a car parked after a restart, that left the
  comparison against BMW missing from the sensor's attributes and from the card's
  *Efficiency & range* view, and it stayed missing until the next drive or
  charge. Found on a live instance: the sensor reported no BMW range at all while
  the `get_efficiency` action, reading the same data a moment later, answered
  379 km.

## [0.9.9-beta.1] - 2026-09-12

### Added
- **How far the car really goes — measured, not predicted.** A new **Real
  Range** sensor divides the usable battery capacity by the consumption your own
  charging history actually recorded, and scales it to the charge in the car
  right now. Its attributes carry the whole story: the consumption it used, which
  side of the charger that figure describes, how many days it was measured over,
  the capacity it divided into and where that came from, and what the car's own
  remaining-range prediction says for comparison.

  Consumption is measured the way the trips card's headline figure already is —
  two charging sessions bracket a window, and the odometer and state of charge at
  each end give the distance and the energy without a single drive having to have
  been detected. What is new is that it picks **the shortest window that can
  answer**: 30 days, then 90, then a year, then everything on file. A fixed month
  goes blank for anyone who charges rarely; “all time” is still quoting last
  winter in June. Whichever it used is published beside the number, because
  17.5 kWh/100 km means different things over a month and over a year.

  Battery-side and grid-side figures are never mixed. Range is computed from the
  battery side only — feeding it a grid figure would have the car driving on the
  charging losses — and a window that contains a charge which can only be read on
  one side reports nothing on the other rather than summing a hole.
- **A new `view: efficiency` card view.** The real range from here, how it
  compares with the car's own estimate, the measured consumption with its window
  and its side of the charger, the measured charging loss, the usable capacity,
  your cost per 100 km with the month's solar share, and a bar chart of
  consumption by calendar month — which is where the seasonal story shows up,
  since winter consumption on an EV runs routinely a third above summer.
- **A `get_efficiency` service** returning the same profile plus the month trend,
  for templates and automations. Local store only, no BMW API quota.
- **The charging loss is now measured, where it can be.** With a wallbox energy
  entity bound (or BMW's own imported charging records), grid-side and
  battery-side consumption are computed over **the same window** and their gap
  reported as `measured_loss_percent`. It is deliberately named apart from the
  *charging loss %* setting, which is an assumption you supply so cost can be
  grossed up when nothing measured the wall — the measured figure is a good
  sanity check on the number you typed there.
- **Where each charge's energy came from: PV, house battery, or the grid.**
  Point **Configure → Solar & energy sources** at your PV power and grid power
  sensors (house battery optional) and every session records the split in
  grid-side kWh, plus the share that came off your own roof. The card tags the
  session row with **☀ 62 % solar** and breaks it down when expanded; the
  month's share rides as `solar_percent` / `energy_mix` attributes on the
  existing *Charging energy this month* sensor — no new entities; the CSV export
  gains four columns and the printed month report a tile.

  Energy is attributed **as it is delivered** from the site's supply mix at that
  instant — the same live sampling the tariff already uses — so a charge that
  starts in sunshine and ends after dark is split rather than filed under
  whichever came last. The car is treated as just another load and gets the mix
  the rest of the house got at that moment: no convention that hands the car the
  sunshine first, none that makes it the marginal load carrying the import.
  Exported PV is excluded, and PV going into the house battery is attributed
  later, as battery, so nothing is counted twice. A missing sensor makes energy
  *unattributed* rather than *grid*, and a session that could attribute nothing
  records no mix at all — "we couldn't tell" must not look like "no sun".
- **Optionally, what that solar is worth.** Set **Value of own solar per kWh**
  (usually your feed-in tariff) and cost becomes what a charge really cost you.
  Left empty, solar is billed at the import price and existing totals keep their
  old meaning. House-battery energy is always billed at the import price: it
  could have come from the roof at noon or from a cheap-hour grid charge at
  three in the morning, and that is not knowable here.

### Fixed
- **The monthly driving-distance sensor now appears on cars that report
  `travelledDistance`.** It was created only for a car streaming
  `vehicle.vehicle.mileage` or `vehicle.isMoving` — and the i5 streams neither,
  only the other spelling of the odometer. On such a car the sensor was never
  created at all, however many trips were recorded underneath it; the
  cost-per-100 km sensor was gated the same way and had the same gap. Both now
  accept either odometer descriptor, which is what every other part of the
  integration already did.
- **A restart no longer loses the charge that was running.** An in-progress
  charging session lived only in memory, so any Home Assistant restart, update
  or options reload mid-charge deleted it — and Home Assistant does not unload
  config entries on shutdown, so the existing flush never ran on a restart at
  all. The session is now snapshotted to the history store as it charges, and
  picked up again on the way back in: still charging, and it carries on as the
  same record; already over, and it is filed ending at the last sample actually
  watched, not at the moment we noticed. The energy the pack gained during the
  gap is credited back from the SoC that measured it, bounded by the same
  ceiling as everything else, and such a record is flagged `interrupted` so
  nothing that divides energy by SoC treats it as a clean measurement.

  This was not a cosmetic loss. Measured on a live instance, two restarts that
  happened to land mid-charge cost about **22 kWh in a single week** — every
  total built on the ledger (session energy, cost, the Energy dashboard
  statistics, and the driving summary's energy balance) read low by exactly
  that much. It is why the trips dashboard could show a consumption figure well
  below what the trips underneath it added up to.
- **A restored charging rate no longer masquerades as a charge in progress.**
  The state was set from the restored rate sensor alone, so the next genuine
  `CHARGINGACTIVE` looked like no transition at all and opened no session.
- **A drive in progress at a restart is now captured too.** The same root
  cause: Home Assistant does not unload config entries when it shuts down, so
  the existing "close the open trip" step ran on a reload but never on a
  restart. Both flushes are now wired to the shutdown event.

## [0.9.8] - 2026-09-12

The first stable release since 0.9.7. No code has changed since
`v0.9.8-beta.2`: this promotes the two 0.9.8 betas unchanged, so everything
below has already been running in the betas.

### Breaking
- **"Doors overall state" now reports a lowercase slug** (`SECURED` →
  `secured`, displayed "Secured"). Automations that match the old ALL-CAPS text
  silently stop matching — open the condition and re-pick the state from the
  dropdown, which now offers the real values. This is the one disruptive part of
  this release; it is what made the entity usable from the automation editor in
  the first place.

### Also in this release
- **The streamed lock state is usable in automations, and the card follows it**
  (0.9.8-beta.1). `Doors overall state` is the lock BMW actually streams —
  `Doors lock` is REST-only and can sit stale for days on a 50-request budget —
  but its values parsed as no enum at all, so the state picker offered only
  *Unknown* and *Unavailable*. It is now a proper enum in both languages, the
  card's central-lock tile prefers it, and trip capture watches it. Reported by
  @nevryn ([#8](https://github.com/JustChr/BavarianData/issues/8)).
- **Two BMW accounts start up together again** (0.9.8-beta.2). Home Assistant
  sets all config entries up at once and both registered the bundled card's
  static route, so the second entry failed on every restart and stayed
  unavailable until reloaded by hand. Found and fixed by @netbasebe — the first
  external code contribution ([#9](https://github.com/JustChr/BavarianData/pull/9)).
- **BMW's unit spellings are canonicalised in one shared table** (0.9.8-beta.1),
  and the catalogue pipeline now refuses to build on a unit it cannot name —
  an unrecognised spelling used to strip a sensor's device class, unit
  conversion and long-term statistics with nothing in the build saying so.

See the beta sections below for the full detail of each.

## [0.9.8-beta.2] - 2026-09-11

### Fixed
- **With two BMW accounts, one of them no longer fails to set up after a restart.**
  Home Assistant starts all config entries at the same time, and both registered the
  bundled card's static route; the second hit `RuntimeError: Added route will never be
  executed, method GET is already registered` and stayed unavailable until it was
  reloaded by hand. The card is now registered exactly once, however many accounts
  start together. Thanks to @netbasebe for tracking it down and fixing it (#9).

## [0.9.8-beta.1] - 2026-09-09

### Changed
- **"Doors overall state" is now a proper enum, so it can be picked from the
  automation editor instead of typed.** It is the *streamed* central lock —
  `vehicle.cabin.door.lock.status` is not streamable and only refreshes on a
  quota-limited REST call, so it can sit on a stale value for days while this one
  follows every lock/unlock within seconds. BMW documents its allowed values as a
  compound of four raw sub-fields (`oldDoorStatus: ASN_secured …`), which parsed
  as no enum at all, leaving it a free-text sensor whose state picker offered
  only *Unknown* and *Unavailable*. It now carries the lock vocabulary the stream
  actually sends — `Secured`, `Locked`, `Partially locked`, `Unlocked` — in both
  languages. Thanks to @nevryn for the report (#8).
  **Breaking for existing automations:** the state is now a lowercase slug
  (`SECURED` → `secured`, shown as "Secured"), so conditions that match the old
  ALL-CAPS text need updating — re-pick the state from the dropdown.
- **The card's central-lock tile follows the streamed lock.** It read
  `Doors lock`, which meant the padlock could show "Secured" for days after the
  car was unlocked. It now prefers `Doors overall state` and falls back to
  `Doors lock` on cars that never stream it.
- **Trip capture watches the streamed lock too.** The `[trip.watch]` line listed
  only the REST-only `door.lock.status` as an entry/exit bracket, which never
  arrives on the stream; it now also carries `door.status`, which does.
- **`SELECTIVE-LOCKED` now reads "Partially locked" ("Teilweise verriegelt")**
  on `Doors lock`, matching the card's wording; it previously read "Selective
  locked" and had no German label at all.
- **BMW's unit spellings are now canonicalised in one place instead of two.**
  The catalogue export and the live stream do not use the same vocabulary — the
  export says `percent`, `Celsius`, `degrees`, `l`; the stream says `kpa` for
  the very descriptors the catalogue calls `kPa`. There was a translation table
  for each side, and only the build-time one had been filled in (24 entries
  against the runtime's one), so stream spellings reached entities and
  diagnostics unnormalised. Both sides now share
  `custom_components/bavariandata/units.py`. Visible effect is small — GPS
  latitude/longitude/heading show `°` rather than `degrees` — and no sensor that
  records long-term statistics changes unit, so no history is affected.

### Fixed
- **A future BMW catalogue update can no longer silently strip a sensor's device
  class.** A descriptor's device class and state class are derived from its unit
  string by exact match, and an unrecognised unit was passed through unchanged —
  so a catalogue that spelled `kPa` as `kpa` would have turned all eight
  tyre-pressure sensors into plain unclassified ones: no pressure device class,
  no unit conversion, and no long-term statistics, with nothing in the build
  saying so. The generator now refuses to run on a unit it cannot name, tests
  pin the device classes that carry a feature, and the whole unit vocabulary is
  covered by tests for the first time.

## [0.9.7] - 2026-09-09

### Fixed
- **Sensor values no longer shrink a little more with every restart.** Home
  Assistant saves the value it *displayed*, not the one we reported, and the
  integration read that back as if it were the raw reading — so any sensor shown
  in a unit other than the one BMW sends had its conversion applied again on
  every restart. Tyre pressure held in kPa but displayed in bar was divided by
  100 each time: 250 kPa became 2.5, then 0.025, and after five restarts the
  2.5e-10 bar reported in
  [#7](https://github.com/JustChr/BavarianData/issues/7). It could not
  self-correct, because the unit never disagreed with itself — only a fresh
  message from the car reset it, which is why slow-moving readings like tyre
  pressure were where it showed. The same descent is visible in the maintainer's
  own history on a charge-time sensor displayed in hours, dividing by 60 a step
  at a time.

  Sensors now save their native value *and* its unit (Home Assistant's
  `RestoreSensor`), so there is nothing left to infer. This affected any entity
  whose unit was changed in its settings, and — with no user action at all —
  distance, speed, temperature, pressure and volume on installs using the US
  customary unit system, where Home Assistant picks the display unit itself.

  **After updating, an affected sensor reads as unknown until the car next
  reports it** (for tyre pressure, that means the next drive). A value already
  decayed cannot be recovered, and restoring it would only preserve a wrong
  number; recorded history for those entities keeps the bad readings.

## [0.9.6] - 2026-09-08

### Documentation
- **The wiki now asks for feedback on the pages users actually reach.** A short
  ask closes *4. Choose which data to stream* (which model, how many entities
  appeared, whether setup needed the portal snippet), *The dashboard card* (a
  screenshot on anything that isn't an i5) and *Troubleshooting & FAQ* (say so
  when nothing on the page matched). Placed only where a reader has just
  succeeded or just failed — the earlier Getting Started steps are mid-funnel and
  are left uninterrupted. The links point at the Discussions index rather than a
  numbered thread, so they survive announcement-thread rotation.
- **Install instructions now describe the HACS default store.** BavarianData was
  accepted into the HACS default list
  ([hacs/default#9018](https://github.com/hacs/default/pull/9018), merged
  2026-08-25), so it installs by searching HACS — the README quick start and the
  *Install via HACS* wiki page no longer walk users through adding a custom
  repository. That route is kept on the wiki page as a fallback for instances
  whose HACS data hasn't refreshed yet, alongside a note that the missing logo
  in the HACS list is a HACS-side limitation and not a broken install.

### Security
**If you have attached a diagnostics download to a public issue or forum post,
it may contain your VIN and the entity id of your price sensor. Both are fixed
below; a file downloaded before this release is not retroactively cleaned, so
consider replacing it.**

- **The VIN escaped the diagnostics redaction through a repair id.**
  `diagnostics.py` builds a safe payload and runs `async_redact_data` over it,
  but that covers only *our* payload: Home Assistant's own diagnostics wrapper
  appends the registered repair issues to the download, and the coverage repair's
  id was `stream_coverage_gaps_{entry_id}_{vin}`. The VIN therefore rode straight
  into the one file users are asked to attach to an issue. The v0.9.5 log masking
  was never at fault and is intact — this escaped as an *identifier*, not a
  message. The id is now a stable 12-character digest of the VIN, and the
  pre-0.9.6 id is deleted on every refresh so an existing repair is cleared
  rather than orphaned, which also removes the leaked value from the issue
  registry. The repair body's vehicle name also fell back to the raw VIN for a
  car with no name, and now falls back to the masked form. Guarded in
  `tests/test_services_and_privacy.py`.
- **Diagnostics dumped the entity id of your price and wallbox sensors.** The
  config-entry options are included verbatim, and `price_entity` /
  `grid_energy_entity` hold an entity id the user picked — free text named by
  whichever integration created it, which routinely embeds identifiers of its
  own. Energy-supplier integrations in particular name theirs after the meter
  serial and supply-point number, so a home's electricity connection could travel
  with the file. Both are now reduced to their domain (`sensor.**REDACTED**`);
  whether one is configured is all the triage ever used.

### Fixed
- **The state of charge was never activated on the stream.** `enabled_default`
  in `descriptor_metadata.py` is generated by substring-matching the descriptor
  in `tools/generate_metadata.py`, and it decides far more than whether an entity
  starts enabled: `descriptors_for_sections()` streams only what it marks, so the
  flag governs what the portal snippet ticks, what the stream activator turns on,
  what onboarding selects, and what the coverage self-test expects. The pattern
  `.header` matched exactly one descriptor in BMW's 295-field catalogue —
  `vehicle.drivetrain.batteryManagement.header`, which despite the name is the
  **high-voltage state of charge** the whole charging history is built on. It was
  therefore never ticked in Data Selection, never arrived, and was not reported
  missing either, because it had been excluded from the expected set as well.
  Anyone who set up Data Selection with our snippet has had a state of charge
  frozen at whatever the REST bootstrap last wrote
  ([#6](https://github.com/JustChr/BavarianData/issues/6)). Fixed in the
  generator and regenerated; a new guard in `tests/test_review_guards.py` pins
  every stream-critical descriptor into the activation set so a future pattern
  can't quietly drop one. **Existing installs must re-run the Data Selection
  snippet** under Configure — the coverage repair now names the missing
  descriptor and says so.
- **The card's gauge showed the trip-end state of charge.** Two battery-class
  percentages impersonate the live SoC in the overview's entity pick: BMW's
  *predicted* SoC (`charging.level`, REST-only, so it never updates on the
  stream) and the SoC at the end of the last trip, which only moves when a drive
  finishes. With the live SoC missing (above) one of them silently won the pick,
  so the reported iX showed a confident 58 % that was hours old and disagreed
  with its own charging history. Both are now excluded from the primary pick and
  kept only as an explicit fallback. The predicted one is matched on its
  descriptor rather than its name: the old `"predicted"` keyword only rejected it
  in English, so a German install picked it in preference to the real thing.
  Card **1.11.0**.
- **The state-of-charge sensor had no `device_class`.** The generator infers it
  from `stateofcharge`/`soc`/`.level` in the descriptor and
  `batteryManagement.header` contains none of them, so HA had no idea the most
  important sensor in the integration was a battery percentage — and the card's
  gauge could not find it even once it was streaming. Now set explicitly.
- **A frozen state of charge no longer wrecks the charging figures.** Downstream
  of the above, and the reason it was so destructive rather than merely missing:
  with the same stale reading at both ends of every session, the SoC arc read
  "38 → 38%" and the energy ceiling saw a rise of zero, pinning every charge to
  its bare margin — 1.4 kWh on a 71 kWh pack, whatever the car actually took.
  Four DC charges peaking above 100 kW were each filed as 1.4 kWh, with the
  average power and the cost that follow from it. A SoC reading now only
  describes a session if it was taken during it; without one there is no ceiling
  (the energy stands on the power integration alone) and no SoC arc, which leaves
  both ends free for BMW's own charging history to fill in on the next import.
  Duration and peak power were always right and are unchanged. This holds for any
  car that genuinely doesn't produce the descriptor, not just for the
  misconfiguration above.
- **README overstated the export formats.** The feature summary advertised
  "CSV/PDF export", but `export_history` emits CSV and a self-contained HTML
  report — there is deliberately no PDF renderer (see `history/export.py`); the
  HTML report prints to PDF from any browser. Wording only, no code change.
  Spotted by @frenck during the HACS default review
  ([hacs/default#9018](https://github.com/hacs/default/pull/9018)).

## [0.9.5] - 2026-08-20

### Security
- **The last unescaped value in the bundled card.** v0.9.4 escaped every value
  the card renders, but one site survived: the cluster view's empty state passes
  the card's `title:` option through a translation placeholder, and `t()`
  substitutes placeholders raw so that a caller can deliberately pass markup.
  A cluster card whose title contained markup therefore had it parsed rather
  than shown, on any vehicle where that cluster has no entities. Card **1.10.1**.
- **The VIN is masked in ordinary log lines.** Verbose debug logging is opt-in
  because it carries the VIN and GPS position — but 27 lines at INFO and above
  wrote the full VIN to `home-assistant.log` on every install, and that file is
  what users paste into public issues. Those now show the last four characters
  (`***1234`), which still tells two cars apart while reading a log. Debug lines
  are unchanged: triage needs the full value, and the user opted in to it.

### Fixed
- **`webhook` is now declared in `manifest.json`.** Guided setup registers a
  webhook for the in-browser stream activator to report its result to, but never
  declared the dependency. On an install without `default_config` the route
  would not have existed, and the guided flow would have silently fallen back to
  the manual paste step.

### Changed
- The charging-price options are read through the shared `OPTION_*` constants
  instead of repeated string literals, so renaming one cannot silently reset
  everybody's pricing to the defaults.

### Documentation
- **The diagnostics download is documented at last.** It was shipped but
  described nowhere — despite being the one artifact that answers most "it
  doesn't work" reports. Troubleshooting now has a *Download diagnostics*
  section covering what it contains, what it redacts, and that it costs no API
  quota, and *Where to get help* points at it.
- **Settings reference now matches the screen.** Seven rows on the
  *Charging costs & history* and *Debug logging* screens were documented under
  paraphrased names (“Price mode”, “Charging loss %”, “History retain months”)
  that never appeared in the UI. They now read exactly as the dialog does.
- Fixed a broken link on the card page pointing at a retention page that does
  not exist; it now goes to the retention setting itself.

### Added
- **The HACS review audit now runs in CI.** Two Home Assistant-free guard
  modules replace a checklist that was being re-derived by hand before each
  release: `tests/test_card_escaping.py` scans the card for user-controlled text
  reaching `innerHTML` unescaped (it catches the bug above), for Leaflet tooltips
  and for external resource loads; `tests/test_review_guards.py` pins the classes
  HACS review actually rejects for — disabled TLS verification, new
  unauthenticated HTTP views, credentials reaching logs or diagnostics,
  undeclared integration dependencies and payload size.

## [0.9.4] - 2026-08-18

### Security
- **The bundled card now escapes every value it renders.** The card composes its
  views as HTML strings, and several sources of user-controllable text reached
  `innerHTML` unescaped: the card's `title:` option (in both the heading and the
  subtitle), the device name as renamed in Home Assistant, entity
  `friendly_name`s, formatted entity states and their units, the free-text
  **currency** option, and the cluster heading. The trip map was affected too —
  Leaflet treats a tooltip string as HTML, and an endpoint tooltip carries a zone
  name or a reverse-geocoded address. Markup placed in any of those was parsed
  rather than shown.

  Escaping now happens at the source wherever there is one — `_fmt()`,
  `_shortName()` and `_fmtCost()` escape what they return — plus at each
  individual site the vehicle name, card title or currency is interpolated, and
  on the map tooltip. A value containing `&`, `<`, `>` or `"` now displays as
  typed. The one deliberate exception is the trip-map subtitle, which is written
  through `textContent` and must stay unescaped.

  Setting any of those strings requires an authenticated Home Assistant user, so
  this was not remotely reachable — but a card should not depend on that.

### Changed
- The onboarding helper view now carries a full rationale for why it is served
  unauthenticated (one-time capability token, GET-only, no identifiers in the
  page, torn down with the flow), and `stream.py` records why `paho-mqtt` stays
  declared in the manifest even though Home Assistant's container image already
  ships it — a Home Assistant Core install does not.

### Also in this release
This is the first stable release since 0.9.3. It carries the two fixes published
in the 0.9.4 betas: **average consumption was badly overstated** (0.9.4-beta.1)
and **charged energy could overshoot when the stream went quiet mid-charge**
(0.9.4-beta.2). See those sections below for the detail.

## [0.9.4-beta.2] - 2026-08-14

### Fixed
- **Charged energy could overshoot badly when the stream went quiet mid-charge.**
  BMW sends charging power in *bursts*, sometimes with over an hour between them,
  while the integration assumes the last reported power held until the next
  reading — and it re-integrates on a watchdog tick as well as on each message.
  Held across a long gap, one unrepresentative sample dominates: a real session
  integrated a 3.54 kW reading for 162 minutes and recorded **11.10 kWh where the
  battery had taken 5.46**. Another claimed 11.04 against 7.02.

  The running total is now bounded by what the pack can actually have absorbed —
  the SoC rise times the capacity, plus a margin for SoC arriving a whole percent
  at a time. It is a **ceiling, not a correction**: a session that under-read is
  left exactly as it is, because nothing can distinguish an under-read from a
  genuinely slow charge. The bound applies to the running total rather than to
  each step, so a charge held back while a SoC reading is pending recovers in
  full once it lands instead of being written off. Where SoC or capacity is
  unknown, nothing is bounded.

  This was not a uniform inflation — five of seven measurable sessions were
  already within a few percent, and one *under*-read by 2.5 kWh. It was
  occasional and large. It affected the charged-energy sensors, charging **cost**
  (billed on this energy), long-term statistics, battery-health capacity samples,
  and the plug-side consumption figure added in 0.9.4-beta.1.

## [0.9.4-beta.1] - 2026-08-14

### Fixed
- **Average consumption was badly overstated.** The monthly figure averaged the
  *per-trip* consumption ratios, so a 1 km hop counted exactly as much as a
  200 km run. Because BMW streams SoC as a whole percent — about 0.8 kWh a step
  on a 78 kWh pack — short drives can only record 0 kWh or a full step, and the
  0 kWh ones drop out while the full-step ones stay, so the survivors all
  over-read. On one real month the card showed **35.3 kWh/100 km** against a true
  figure near 21. The month is now measured two ways, both shown:
  - **An energy balance** (the headline): from the charging ledger alone — two
    charging sessions bracket a window, each carrying an odometer reading and an
    SoC, so distance and energy are both known without any drive having to have
    been detected. It deliberately reads nothing from the trip record: a month
    where a drive was missed used to divide a full month of charging by a partial
    month of driving (86.8 kWh/100 km on real data, against 20.4 from the
    odometer). It is labelled **at the battery** or **at the plug** according to
    its new `source` field — plug-side only when every contributing charge
    carried a *measured* `grid_kwh`, since BMW streams battery-side charging
    power and an estimated session never saw the wall.
  - **The battery-side trip figure**: total trip energy over total trip distance —
    a distance-weighted total, not an average of ratios. Shown beside the balance
    only when the balance is grid-side, where the gap between them is the
    charging loss; otherwise both measure the same quantity and showing two would
    dress the difference between their windows up as a loss.
- **Per-trip consumption is withheld below a 3 % SoC drop**, where the
  quantisation *is* the measurement. Such trips keep their distance, duration and
  energy but show no rate, and can no longer be nominated "best" or "worst" trip
  of the month — a 1 km errand was being reported as the month's worst drive at
  79 kWh/100 km. The figure now ships with the record instead of being
  recomputed by the card, which had been re-deriving the numbers the integration
  refuses to publish.
- **Recuperation was summed in the wrong unit.** BMW documents
  `recuperationTotal` as an average per 100 km, not a kWh total, so adding a
  month of them together produced a meaningless number. It is now a
  distance-weighted mean, labelled kWh/100 km. Records written under the old key
  are still read.
- **`to:` on `get_trips` / `get_charging_sessions` dropped the last day.** A bare
  date resolved to midnight, so `to: 2026-08-31` excluded everything that
  happened on the 31st. A bare date now means the whole day at either end.

- **Battery health could never leave "Learning (0/10)" on some cars.** A charge
  had to span **40 % of SoC** to count as a capacity sample — a threshold set
  before there was data to calibrate it, and unreachable for anyone who tops up
  little and often rather than running the pack down: one real car went 39
  sessions without a single qualifying charge, so the sensor was stuck
  permanently rather than learning slowly. The gate is now **25 %**, calibrated
  against measured error (on that car a 21 % charge implied 77 kWh against BMW's
  own 78, a 12 % charge 82 kWh, a 9 % charge 123 kWh). Two further rules are now
  explicit and documented: sessions imported from BMW's charging history carry
  only a grid-side figure and can never be capacity samples, and a charge that
  was **already running when the integration noticed it** is now detected
  (`late_start`) and skipped — its energy and SoC span both begin late by
  different amounts, and one such session implied a 123 kWh pack on a 78 kWh
  car. Its energy and cost still count everywhere else, as a floor.

### Added
- **The trips and charging card views show one month at a time**, with a
  `‹ August 2026 ›` control under the header. History is kept for two years, so
  both lists had grown into a single unbounded scroll that nothing on screen
  described — and on the trips view it disagreed with the month-in-review band
  right above it. The month scopes the list, the summary and the CSV / Report
  export together. A drive still under way stays pinned to the top of the current
  month: `get_trips` now returns `open_trips` for any window containing the
  present moment, not only for an unbounded query. Card **1.10.0**.

## [0.9.3] - 2026-07-31

### Added
- **Actions are now translated.** All 15 actions — their names, descriptions and
  every field — now live in `translations/en.json` and `translations/de.json`
  instead of being hardcoded English in `services.yaml`. German installs showed
  English action names in the UI; they no longer do.

### Fixed
- **Removed real vehicle identifiers from the shipped integration.** A real VIN
  was used as the `example:` for every VIN field in `services.yaml` (rendered to
  every user in the actions UI), a real config entry id as the `entry_id`
  example, and `const.py` carried three pasted debug-log dumps containing two
  VINs plus colour, build date, country and the full option list of the cars
  they came from. All replaced with the synthetic placeholder
  `WBAEXAMPLE0000000` or deleted; the response shapes those dumps documented are
  in `docs/reference/customer-api.swagger.json` anyway. A test now fails if a
  VIN- or entry-id-shaped literal reappears in any shipped file.

## [0.9.3-beta.1] - 2026-07-30

### Added
- **You can see the drive that's happening now.** Until it ended, a trip was
  invisible: nothing on the card, no entity, nothing in `get_trips`. Now there's a
  **Trip in Progress** binary sensor per vehicle carrying the trip so far
  (`started`, `start_location`, `distance_km`, `duration_s`, `soc_start`,
  `soc_now`, `energy_kwh`, `last_movement`, `held`), a **badge on the overview
  card** with the distance and minutes so far, and a **live row at the top of the
  trips view** — where you set off from, the figures so far, and the route as it
  grows when *Record route* is on. `get_trips` returns it as `open_trips`
  alongside the recorded ones. Card **1.9.0**.

  It is deliberately **not** a "car is moving" sensor and isn't named one: it says
  a *trip is open*, which starts at the first position report showing movement and
  ends five minutes after the last one — longer while the stream is quiet, which is
  what parking underground looks like. So it stays on for a few minutes after you
  arrive. The recorded trip's end is backdated correctly regardless; only the live
  flag lingers. Use `last_movement` for the finer question.
- **A configurable default type for trips.** Anything that isn't a recognised
  home ↔ work commute is now filed as your **Default type** under
  **Configure → Trips** — **Private** out of the box, **Business** if that is the
  honest default for your driving, or **Leave unclassified** to keep sorting every
  trip by hand (the previous behaviour). Trips whose endpoints fall outside any
  zone are covered too; they used to be left blank however obvious they were. An
  automatic class is never more than a starting point: a trip you classified
  yourself is never overwritten.
- **A commute survives a stop on the way.** Buying groceries between home and work
  parks the car long enough that the detector records two drives, neither of which
  is home → work on its own. With the new **Commute stop tolerance** (default
  **30 minutes**) they are recognised as one commute and *both* legs are badged as
  such — retroactively, once the chain arrives. The stops stay visible as separate
  trips in the journal. A chain ends when it reaches home or work, so a lunch run
  out of the office and back is not dragged into the morning commute, and a round
  trip that starts and finishes at home stays private. Set the tolerance to 0 to
  switch chaining off.

### Fixed
- **A quiet position stream no longer splits one drive into two trips.** "No
  movement for five minutes" was treated as the car having stopped, when it can
  just as easily be the stream going silent — a tunnel, a coverage hole, or the
  i5's own sparse cadence. A stop is now only acted on once something confirms it
  (a position report showing the car standing still, or an explicit "not moving");
  otherwise the drive is held open until the reports come back and settle it. A
  car that reappears where it vanished still ends its trip back at the last
  movement, so a park in a signal-dead garage is not merged into the next drive.

## [0.9.2] - 2026-07-27

Trips grow up: every recorded drive can now be drawn on a map — a route line per
trip and a clustering map of where you actually go — and a trip's start and end
times finally describe the drive rather than the moment the detector noticed it.
Tires gain BMW's wear diagnosis next to pressure on a rebuilt tire card. And the
REST poller stops eating your quota: the daily container now carries the 41
fields the stream cannot, taking normal running from about 36 requests a day
down to 2 — while filling entities that until now could only ever sit empty.
Everything below accumulated across the 0.9.2 pre-releases; upgrading from 0.9.1
gets it all at once.

### Added
- **Each trip now shows its route on a map.** Expanding a trip in the Trips card
  view draws that drive on a small map — a single clean line with a start and an
  end marker — for trips recorded with **Record route** on. No map data leaves
  your browser to do it.
- **A destinations map (`view: map`) on the dashboard card.** A new card view
  plots where your trips **end** as markers that **cluster into counted bubbles
  when zoomed out and split apart as you zoom in** — a quick read on where you go
  most, with an honest "times arrived here" count (a trip's start is the previous
  trip's end, so plotting both would double-count). A time-window chip row (This
  month / 3 months / All) filters it. It reuses Home Assistant's own map and
  clustering, so there are no new dependencies, and it reads routes via
  `get_trips`, so it spends no API quota. Destinations appear once **Record
  route** (`trip_track`) is enabled; the map shows a hint until then.
- **Tire wear, on a rebuilt tire card** (card 1.8.1). BMW's smart-maintenance
  tyre diagnosis was being fetched and thrown away — `fetch_tyre_diagnosis`
  logged it and nothing else. It now becomes five entities per car (**Tyre
  Condition** plus one per wheel BMW reports), and the card is a tire card rather
  than a tire-*pressure* card: titled **Tires**, it opens with the two things
  that can actually be wrong with one, side by side — **Pressure** (the measured
  spread across the set, with the shared target under it) and **Wear** (BMW's
  verdict, with the mileage until the soonest wheel is due). Each wheel carries
  its own size, tread pattern, season and fitting date beside it, because
  staggered setups are normal: the i5 runs 245s at the front and 275s at the
  rear, and a single shared line had to show the wrong size for half the car.
  Wear outranks pressure in the wheel colour and the header badge — a tyre BMW
  flags as worn reads "Check tires" even at perfect pressure. Note that BMW
  reports **remaining mileage, not tread depth**; `tread` is the tread *pattern*
  ("EcoContact 6 Q"). Cars with no tyre service record on file get no tyre
  entities and an unchanged card.
- **Sharper trip start and end on cars that stream the driver door** (e.g. the
  i5). The driver door brackets the drive: closing it (you got in) anchors where
  a trip starts, and opening it again after the car has stopped (you got out)
  ends the trip promptly instead of waiting out the 5-minute stationary timer.
  Used only as an accelerator — cars that don't stream the door fall back to GPS
  exactly as before.
- **Recorded routes now carry timing.** With **Record route** (`trip_track`) on,
  each GPS fix in a trip's track is stored with the number of seconds since the
  trip started (`track` points become `[lat, lon, t]`), so a map can replay a
  drive in real time, colour it by pace and show where the car stopped. Only
  affects opted-in recording; routes captured before this update keep their
  two-element `[lat, lon]` points and read back without timing (their times
  can't be backfilled).
- **Trip-capture diagnostics (`Configure → Trips`).** An opt-in troubleshooting
  toggle for improving trip detection. When on, the integration logs the raw
  detector substrate under greppable tags — every GPS fix with its cadence,
  latency, odometer and the close-timer countdown (`[trip.gps]`), the timer
  lifecycle (`[trip.timer]`), full BMW segment batches (`[trip.seg]`), a
  per-message descriptor firehose (`[trip.raw]`) and a per-trip post-mortem
  (`[trip.post]`) — and writes a replayable `bavariandata_trip_capture.ndjson`
  capture to the config folder. Each `[trip.gps]` line also carries the GPS fix
  state, satellite count and heading (to tell a stopped car from a lost fix), and
  a `[trip.watch]` line surfaces catalogue signals that might drive a better
  detector (speed, HV-system and connector state, the ignition trio, driver
  door/lock, active navigation) whenever the car streams them. Independent of
  Debug logging, off by default, and contains GPS/VIN, so it's meant to be
  switched on for a test drive and back off.
- **Documented how to remove BavarianData completely.** Troubleshooting & FAQ has
  a new "Removing BavarianData completely" section: deleting the integration
  already wipes your tokens, your charging/trip history and the statistics it
  published, but the quota log, the cached vehicle image and any trip-capture
  file are left behind — and a trip capture contains GPS coordinates, so it's
  worth deleting. Also covers the one trap when testing a fresh install: long-term
  statistics live in the recorder database, so a partial removal can leave
  `bavariandata:…` series showing up in your Energy dashboard with nothing
  installed.

### Changed
- **The REST container is polled once a day instead of every 40 minutes, and now
  carries everything the stream cannot.** The container held 30 descriptors of
  which 26 duplicated the stream, and was refetched every 40 minutes — about 36
  of the 50 daily requests. It now holds the 41 non-streamable descriptors the
  container endpoint can serve (service demands, Condition Based Servicing,
  check-control messages, door-lock status, lifetime-consumption counters, state
  of health) plus the battery keys for a fast first paint, and refreshes daily.

  **Net effect: from ~36 requests a day to 2** (the container, plus the tyre
  diagnosis on its own endpoint), leaving 48 free for manual fetches — while
  filling entities that until now could only ever sit empty. Existing installs
  migrate on the next token refresh: the old container is deleted and replaced,
  rather than left to idle against BMW's 10-container limit.
- **A trip's start and end times now describe the drive, not the detection.** A
  trip was stamped from the first position fix that registered movement to the
  moment the five-minute stationary timer expired — so a drive from 10:51 to
  10:57 was recorded as 10:54 → 11:00, and its duration overstated by minutes at
  both ends. The start now falls back to when the car was last seen parked (on
  cars that stream the driver door, bounded to five minutes before detection, so
  sitting in the car before pulling away doesn't count as driving), and a
  stationary or segment close ends the trip at the last fix that showed movement
  instead of when the timer fired. A driver-door arrival still ends the trip
  where it always did — the door opening *is* the arrival. Trips already
  recorded keep their old timestamps.
- **The tire-pressure band is no longer symmetric: low from 8% under target, high
  only past 15% over.** The old ±4% flagged every wheel of a perfectly healthy
  car — BMW's target is the *cold* pressure and a tire you have just driven on
  reads 8–10% high. Under-inflation is the condition worth an early hint;
  over-inflation is only worth one past what warm-up explains.
- **The dashboard card is now the "BavarianData Card".** It was previously shown
  as the "BMW CarData Card" (element `custom:bmw-cardata-card`); the card, its
  element (`custom:bavariandata-card`) and its bundled file have been renamed to
  match the integration's name. Existing dashboards keep working: the old
  `custom:bmw-cardata-card` element is still registered as a hidden alias, so no
  card needs to be re-added. The old name simply no longer appears in the card
  picker.
- **Refreshed BMW's API reference material from source.** `docs/reference/` now
  carries Integration Guide **v1.5 (09/01/2026)** and the current Swagger files,
  re-fetched from BMW. Notable spec changes: the charging-history session gained
  `energyDecreaseHvbKwh` and `energyDischargedKwh` and lost
  `chargingCostInformation`; `basicData` gained `reessNominalCapacityGross`; the
  device-code response no longer documents `verification_uri_complete`; and the
  streaming chapter now states MQTT **QoS 0 only** plus a per-IP connection-rate
  policy over a one-minute window. No integration behaviour changes. The README
  in that folder records the exact URLs to re-fetch from, and `tools/README.md`
  now records the direct Telematics Data Catalogue download URL and spells out
  that the catalogue — not the Swagger — is the stream's contract.

### Fixed
- **Cards no longer break on a browser reload.** Every BavarianData card turned
  into a "Configuration error" box after pressing F5 — a hard refresh didn't
  help, only closing and reopening the browser did. The card was published as a
  frontend module, which Home Assistant renders into the page as a
  fire-and-forget `import()`; the frontend's service worker can serve that page
  from cache without it, so the `bavariandata-card` element was never defined
  and every placed card fell back to the error box
  ([home-assistant/frontend#18728](https://github.com/home-assistant/frontend/issues/18728)).
  The card is now registered as a proper Lovelace dashboard resource, which is
  loaded before any dashboard renders and is version-stamped on every update.
  Installations whose dashboard resources are YAML-managed keep the old
  behaviour and should add the resource by hand — see
  [Troubleshooting](https://github.com/JustChr/BavarianData/wiki/Troubleshooting-and-FAQ#config-error-after-reload).
- **Trip routes were drawn from mismatched latitude/longitude pairs**, putting
  every recorded point somewhere the car never was: a right-angle staircase where
  each vertex took its latitude from the *previous* fix and its longitude from the
  current one. BMW sends the two coordinates as separate messages, and the pairing
  guard compared each coordinate only against its own previous value — so once a
  single unpaired message slipped through (the first one after connect always
  does, with nothing to compare against), the stale half counted as "advanced"
  too and every later fix paired one message behind, permanently. Pairing now
  waits for both halves of a fix to actually *arrive*, and drops BMW's duplicate
  redelivery by the fix's own timestamp. The phantom right-angle points also
  inflated the measured trip distance, which is now correct too. Routes recorded
  before this fix keep their bad points; new drives are correct.
- **Routes now start where the car was parked.** A trip's track (and its start
  place) began at the first point that registered as movement — often a block or
  more past the actual start. It is now seeded from the last known parked
  position, so the line connects from where the drive really began.
- **The tire diagnosis now survives a restart.** Wear, tread, size, season and
  fitting date were held in memory only, so every Home Assistant restart blanked
  the tire sensors and the wear half of the tire card until the next daily
  refresh came due — up to 24 hours later — or `fetch_tyre_diagnosis` was called
  by hand. The last fetched diagnosis is now stored and restored at startup, at
  no cost to the API quota. The sensors also carry a `fetched_at` attribute now,
  so a day-old reading is recognisable as one.
- **The coverage report no longer reports gaps that can never close.** BMW's
  telematic catalogue marks each field with whether the MQTT stream can carry it
  (246 of 295 can), but that column is drawn as a tick glyph rather than text, so
  the catalogue generator read it as empty and the flag never existed. As a
  result **35 fields BMW cannot stream** — tyre diagnosis, vehicle image, state of
  health, Condition Based Servicing, door-lock status, the lifetime-consumption
  counters — were being requested on the stream and counted as expected by
  `get_coverage_report`, which then listed them as missing on every car, forever.
  That is exactly the false alarm the self-test exists to prevent.

  The flag is now parsed and carried through the pipeline, and non-streamable
  fields are excluded from the cluster picker, the portal snippet,
  `activate_stream_fields` and the coverage comparison. **Entities are unaffected**
  — several of these fields arrive over REST via a container, so they keep their
  entity and simply are not expected on the stream. `telematics-fields.md` gained
  a **Stream** column so you can see which is which per field.

## [0.9.1] - 2026-07-26

### Added
- **Optional route recording for trips.** A new **Record route** toggle under
  **Configure → Trips** (off by default) makes each new trip additionally store
  its GPS track — the polyline of coordinates along the drive — so a map can show
  where the car went. It is the only setting that persists raw coordinates, is
  independent of address resolution, and takes effect on the next trip that
  starts. The track is served through `bavariandata.get_trips` (a `track` list of
  `[lat, lon]` points) and is never included in the CSV / printable export, which
  stays place-names-only. Trips keep storing named places only when the toggle is
  off, exactly as before.

## [0.9.1-beta.7] - 2026-07-26

### Changed
- **Changing your streamed data is now one click, like guided setup.**
  **Configure → Choose streamed data** no longer hands you a console snippet to
  paste on the portal's Data Selection page. Instead it reuses the guided-setup
  activator: pick your clusters, then run the **Activate BMW data** bookmarklet on
  the portal's stream-setup page and Home Assistant turns the fields on for you
  and continues automatically (on an http instance it falls back to the same
  Copy-and-paste screen guided setup uses). The activator is **additive** — it
  adds the chosen clusters to your live stream but never removes a field you
  already stream; to stop streaming a field, untick it under Data Selection in the
  portal.

## [0.9.1-beta.6] - 2026-07-26

### Fixed
- **MINI vehicles are now handled in guided setup.** The activator recognised only
  a `bmw` portal address, so it would refuse to run on the MINI portal
  (`mini.at`); it now accepts both, and the setup wording is brand-neutral
  ("BMW or MINI"). BMW and MINI share the same CarData backend — the API path is
  `/utilities/bmw/api/cd/…` on both — so a MINI's own portal and MINI-branded
  sign-in page are correct and work identically.

## [0.9.1-beta.5] - 2026-07-25

### Fixed
- **Guided setup no longer hangs on an http Home Assistant.** The browser
  activator can only auto-report to an **https** Home Assistant (an http instance
  blocks the https→http POST as mixed content). The guided flow now detects this
  and, on an http instance, goes **straight to a self-contained paste screen**
  (open the setup page → run the bookmarklet → Copy → paste) instead of a webhook
  wait that could never complete. On https it still auto-continues; the wait's
  fallback timeout dropped from 10 to 5 minutes.

## [0.9.1-beta.4] - 2026-07-25

### Changed
- **Guided setup is now one click, not a copy-paste.** The guided path no longer
  hands you a console snippet to paste. Instead Home Assistant serves a small
  setup page with a one-click **"Activate BMW data"** bookmarklet; you run it on
  the BMW portal and it activates the stream **in your own browser** (no password
  or session ever leaves it), then **reports the result straight back to Home
  Assistant via a webhook** — so setup continues automatically, with nothing to
  copy. A paste fallback remains for Home Assistant instances reached over plain
  HTTP (where the browser blocks the automatic report).
- **The activator is now bulletproof.** It reads BMW's per-vehicle *streamable
  catalogue* and only turns on fields BMW will accept (fixes an HTTP 500 when a
  descriptor wasn't streamable for that car), is **additive** (never removes a
  field you already had) and **idempotent** (re-running a fully-set car does
  nothing), has **per-request timeouts** so a stalled request can't hang it, shows
  live progress, and detects when you're on the wrong page.

## [0.9.1-beta.3] - 2026-07-25

### Added
- **Guided setup (one-snippet onboarding).** Setup now opens with a Guided vs.
  Manual choice. Guided asks which data clusters you want, then hands you a single
  snippet to run on the BMW portal: it discovers your **Client ID** (no more
  copying it by hand), checks your vehicle mapping, and **activates the stream
  fields** for those clusters — all in your browser, so no password or session
  ever leaves it. You paste back a short, non-secret result and the flow fills in
  the Client ID and continues to device authorization. The classic Manual path
  (paste a Client ID) is unchanged. New module `onboarding.py`; portal route
  documented in
  [`docs/reference/stream-attribute-activation.md`](docs/reference/stream-attribute-activation.md).
- **Activate stream fields in one call** — a new `bavariandata.activate_stream_fields`
  service replays the exact request the BMW portal's stream-setup page sends when
  you save *Datenauswahl ändern*, replacing your whole streamed-attribute
  selection at once instead of ticking checkboxes. Stream selection has no CarData
  API and is gated by your browser session (behind BMW's bot-defense), so the
  service takes a **captured portal session** (`base_url`/`locale`/`mapped_vehicle_id`/`cookie`)
  and is a manual, occasional tool — it can't run unattended and spends no API
  quota. Attributes default to your chosen streamed-data clusters. The captured
  cookie is never logged; the service reports requested/accepted counts. See
  [`docs/reference/stream-attribute-activation.md`](docs/reference/stream-attribute-activation.md).

### Fixed
- **Long-term statistics no longer log a deprecation warning.** The statistics
  backfill now sets `unit_class` on each external-statistics series (energy for
  kWh, distance for km, none for currency), which Home Assistant requires from
  2026.11 — silences the "doesn't specify unit_class" warning.
- **Trip/charge close timers now run on the event loop.** The debounced trip- and
  charge-close timer callbacks were plain functions, so Home Assistant dispatched
  them to a worker thread, where `async_create_task` / `async_dispatcher_send` are
  not thread-safe (HA logged a thread-safety warning and warned of possible
  corruption). Both are now `@callback`, so they run inline on the loop.

## [0.9.1-beta.2] - 2026-07-25

### Fixed
- **Trip distance now uses BMW's odometer, not just the GPS track.** The i5
  streams its cumulative odometer as `vehicle.vehicle.travelledDistance` (km),
  but the code only ever read `vehicle.vehicle.mileage` (which the i5 doesn't
  stream), so every trip fell back to the GPS haversine track — which undercounts
  winding roads. The odometer is now read from either descriptor, giving BMW's
  own exact distance on cars that stream it; sub-kilometre trips that don't tick
  the (1 km-resolution) odometer still fall back to GPS.
- **Trips no longer fragment mid-drive.** On the i5 (and other cars that stream
  live GPS), BMW emits `trip.segment` batches repeatedly *during* a drive, not
  just at its end. Each one was treated as a completed-trip marker and closed the
  open trip, chopping one continuous drive into sub-minute pieces that then
  dropped out as noise — so a long drive recorded as a single 0.7 km trip. A
  segment batch now closes a trip only when the GPS track shows the car has
  actually stopped; otherwise the drive stays open and the GPS stationary-close
  debounce owns the end.

## [0.9.1-beta.1] - 2026-07-25

### Added
- **Diagnostics download.** Settings → Devices & Services → BavarianData → ⋮ →
  Download diagnostics now produces a redacted snapshot for triage: integration
  and Home Assistant versions, REST quota state, selected clusters, per-VIN
  descriptor arrival counts and last-message timestamps, and the MQTT
  connect/disconnect history with rc codes. VIN, GCID, client ID, tokens and GPS
  are redacted.
- **Two new repair issues** (Settings → Repairs), each linking to the matching
  Troubleshooting anchor: **no stream data received in 48 h**, and **stream
  unauthorized (MQTT rc=5) persisting** past reauth. The existing quota-exhausted
  repair now links to its Troubleshooting section too.
- **GitHub issue templates.** A bug report form that requires the diagnostics
  attachment and the "did you save Data Selection?" answer, and routes setup /
  BMW-registration questions to Discussions.

## [0.9.0] - 2026-07-24

The big one: a full **history layer**. BavarianData now keeps its own local
store — charging sessions with real cost, a Fahrtenbuch/trips log with a
month-in-review, a learned battery-health estimate, and long-term statistics
that feed the Energy dashboard — none of which touches your 50-request BMW API
quota. Past charges and drives can be imported from BMW's history, and the
Lovelace card gained views for all of it. Everything below accumulated across
the 0.9.0 pre-releases; upgrading from 0.8.1 gets it all at once.

### Added
- **History layer — the foundation (Phases 0–2).** A local history store that
  records **charging sessions with real cost** and surfaces them in a new
  **charging-history card view**, plus a **battery-health estimate** learned from
  wide-SoC charges with its own view. All local — no BMW API quota.
- **Trips / Fahrtenbuch with a month-in-review (Phase 3).** Trips are recorded
  locally with their endpoints stored as place names, never coordinates. The
  `get_trips` service lists them, and `get_driving_summary` aggregates a month —
  distance, the business/private/commute split, consumption, recuperation, a
  driving-style score, top destinations, and (with a tariff configured) an
  estimated driving cost.
- **Statistics backfill & month export (Phase 4).** The new `import_statistics`
  service rebuilds long-term statistics from recorded history, so charging and
  driving from before the install — or from while Home Assistant was down —
  appear on the Energy dashboard. The new `export_history` service returns a
  month of charging sessions and/or trips as CSV files or a self-contained,
  printable HTML report. Both read the local store and cost no BMW API quota.
- **`fetch_charging_history` now imports into the local history**, instead of
  only logging BMW's response. Past charges — including ones from before the
  integration was installed, or from while Home Assistant was down — appear on
  the card's charging view and in the monthly summaries. BMW's measured grid
  energy, SoC, odometer, location and power curve are mapped into session
  records; a charge that also streamed live is enriched in place (no duplicate),
  and cost is backfilled for a fixed tariff. Re-running the import is idempotent.
- **Descriptor coverage self-test.** A new `get_coverage_report` service (costs
  no BMW API quota) lists, per vehicle, which descriptors from the stream
  clusters you enabled have never actually arrived — so you can tell whether a
  missing entity is down to your BMW Data Selection, your car, or a bug. A
  dismissible repair issue is raised once a gap is genuinely overdue (7-day
  grace period), never a notification.
- **Selectors for every service action.** Action fields (VIN, config entry, date
  ranges, limits, month) now render in Home Assistant's visual action editor with
  proper pickers, instead of being reachable only in YAML mode.
- German translations for the derived entities and the setup/config flow.
- Tagged debug tracing across the history layer
  (`[trip]`/`[charge]`/`[health]`/`[stats]`/`[history]`) to make the opt-in debug
  log readable.

### Changed
- **Imported charging sessions now resolve their location to a Home Assistant
  zone** (Home, Work, …) from BMW's coordinates, the same way live-recorded
  sessions do — so the card shows "Home" for a home charge instead of "Away".
  Only the resolved zone is stored; the raw latitude/longitude BMW returns are
  used for the lookup and then dropped, matching the live path's privacy stance.
- **Card charging view:** the collapsed session row now leads with the energy
  (kWh) instead of the price; the per-session cost moves into the expanded
  detail. The power-curve chart is now stepped — each sampled power holds until
  the next reading rather than being drawn as a diagonal ramp between samples.

### Fixed
- **A charge that streamed live *and* was imported from BMW no longer becomes two
  records.** A brief `charging.status` blip (a momentary "not charging" that came
  straight back) split one plug-in into two live sessions; BMW's import then
  enriched only one of them and orphaned the other, so the monthly total counted
  the same charge's energy twice. Two fixes: the session close is now debounced,
  so a status flap no longer splits a live session in the first place; and on
  import, every live-only fragment that falls inside BMW's charge window is folded
  into the single measured record instead of being left behind. Re-running "Fetch
  charging history" once reconciles any already-split charge into one record.
- **The charging-state sensor ("Ladestatus") now shows readable states.** BMW's
  catalogue lists the wrong allowed values for this field (a charging-*mode*
  list), so the actual stream states — `nocharging`, `chargingactive`,
  `initialization`, `chargingpaused`, `chargingended`, `chargingerror` — were
  shown raw and untranslated. The real enum (which BMW documents in the field's
  own description) is now pinned, so the sensor reads "Not charging" / "Charging"
  / "Charging paused" … in English and "Lädt nicht" / "Lädt" / … in German.
- **Already-imported home charges now show "Home" instead of "Away".** Sessions
  imported by an earlier build kept their unresolved location, and a re-import
  wouldn't overwrite it — so a charge at home stayed labelled "Away" forever. On
  startup those legacy records are now re-resolved locally (no BMW request, no
  quota) and a re-import upgrades an unresolved location in place.
- **Public charges now show BMW's address.** When a charge's location matches no
  Home Assistant zone, BMW's own `formattedAddress` (which the charging-history
  API already returns) is kept as the label and shown on the card, in the CSV/
  HTML export, and as a sensor attribute — no reverse geocoding, and still no raw
  coordinates stored.
- **Trips are now detected from the live GPS position stream.** On vehicles that
  don't stream a live `isMoving` / ignition signal or a fresh completed-trip
  batch (e.g. the i5, even with those descriptors selected in Data Selection), no
  trip was ever recorded. Trip detection now opens on GPS movement, sums the
  drive's distance from the position track when no odometer or BMW
  `travelledDistance` is available, and closes after the car has been stationary
  — so drives finally appear in the trip list and the monthly distance sensor.
- **A stale "last trip end" field can no longer close a live trip.** BMW repeats
  the previous drive's `trip.segment.end.*` fields (with their old timestamp) in
  every telematic snapshot; these are now ignored unless their timestamp is
  recent, so a parked, charging car no longer looks like a just-finished trip.
- **Imported BMW charging now counts toward the monthly energy total.** An
  imported session carries only BMW's measured grid energy (`grid_kwh`), never
  the stream-integrated battery-side figure, so it was silently excluded from the
  "charging energy this month" sensor. The monthly summary now counts the
  measured grid figure — the same rule the Energy-dashboard statistics and the
  CSV/HTML export already use.
- **The Lovelace card showed "not charging" while the car was charging.** The
  overview picked the wrong status entity (`charging.hvStatus`) over the
  authoritative `charging.status`, and did not recognise BMW's uncatalogued
  `chargingactive` value. The card now prefers `charging.status`, treats
  `chargingactive`/`charging_in_progress` as active, and renders them as a clean
  localized "Charging" label.
- **Card entity auto-selection ignored multi-word keywords on non-English
  installs.** The picker matched keys like "charging status", "electric range" or
  "connection status" only against the localized friendly name, never the English
  descriptor path — so on a German (or other) install it fell back to arbitrary
  tie-breaks. The descriptor is now also matched word-normalized, fixing
  selection of the charging-status, range, plug and time-to-full tiles regardless
  of Home Assistant's language.
- **`fetch_charging_history` failed with HTTP 400 when run without a date
  range.** BMW requires `from`/`to`; the service now defaults to the last 30 days
  when they are omitted and sends the ISO 8601 UTC timestamps BMW expects. The
  `from`/`to` fields also get date/time pickers.
- **Duplicate unique-ID warning after a restart** for the monthly charging
  summary sensors (e.g. "energy this month"), which also spawned a phantom
  duplicate sensor. The restore path now recreates only the correct entity.
- **Vehicle location went unavailable after every restart or upgrade** until the
  car next streamed a GPS position (often hours away). The device tracker is now
  recreated immediately and its last known position restored, so the map shows
  where the car was parked straight away.
- **hassfest validation:** declared the `recorder` dependency (now required
  because the history layer writes long-term statistics) and sorted the manifest
  keys into the required order.

## [0.8.1] - 2026-07-21

### Added
- Options-flow toggle to enable debug logging (opt-in, since debug output can
  contain VIN/GPS).

### Fixed
- GPS and length sensors could fail to be added because of an `AttributeError`
  reading `_attr_device_class`; the read is now guarded.
- Invalid energy `state_class` (`measurement` → `None`) corrected through the
  descriptor metadata pipeline, restoring Energy-dashboard compatibility.
- Device tracker crash (`_update_name`) and a blocking manifest read during
  setup.

### Changed
- Minimum supported Home Assistant raised to **2026.3** (needed for self-served
  brand icons). Untracked `.venv` and dropped the obsolete `brands/` staging dir.
- A clean MQTT `rc=0` disconnect is now logged at debug instead of warning.
- README images use absolute `raw.githubusercontent.com` URLs so they render on
  the HACS info screen.
