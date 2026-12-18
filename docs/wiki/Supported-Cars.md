# Which cars work

> 🇩🇪 [Deutsch](DE-Supported-Cars)

BavarianData has no model list and no model-specific code. It works with
whatever BMW CarData delivers for your car, so the question is really whether
**your car has CarData**, and how much it sends.

## The quick check

Open your car in the BMW or MINI portal (**My Vehicles → Vehicle overview**, see
[step 1](Getting-Started-1-BMW-Portal-Setup#open-the-cardata-portal)). If there is a
**BMW CarData** or **Mini CarData** tile, BavarianData works with that car.

**No tile because your country's site has none?** Look on the UK vehicle overview
with the same login ([how](Getting-Started-1-BMW-Portal-Setup#open-the-cardata-portal)).
Cars in Australia work that way. **Cars in the US don't:** the European site
doesn't accept a US login, and a US car can't be added to a new account there
([D#531](https://github.com/JustChr/BavarianData/discussions/531)). Other markets
outside Europe haven't been reported yet; if yours works, say so in
[Discussions](https://github.com/JustChr/BavarianData/discussions).

The one exception is **BMW Motorrad**: motorcycles are listed in CarData, but BMW
streams no data for them ([more](Troubleshooting-Values#does-bavariandata-work-with-a-bmw-motorcycle)).

## What you get, by drivetrain

The integration works out the drivetrain from what the car reports and adapts
the [dashboard card](The-Dashboard-Card) and the derived sensors to it.

| Drivetrain | What works |
| --- | --- |
| **Electric** | Everything: live state of charge and range, [charging history and cost](Feature-Charging-History-and-Cost), [battery health](Feature-Battery-Health), [efficiency and real range](Feature-Efficiency-and-Range), the [evcc bridge](Feature-evcc-and-Wallbox-Bridge), [trips](Feature-Trips). |
| **Plug-in hybrid** | All of the above except consumption, real range and charging cost per 100 km, which the odometer can't support on a car that also drives on fuel ([why](Feature-Efficiency-and-Range#plug-in-hybrids)); BMW's own lifetime consumption figures take their place where the car sends them. Adds tank level, combined range and the [Fuel view](The-Dashboard-Card#fuel-view-fuel). |
| **Petrol / diesel** | Tank level, range, odometer, doors, windows and locks, tire pressure, service and Check Control messages, location and trips, and the [Fuel view](The-Dashboard-Card#fuel-view-fuel): refuels and consumption read off the tank. |

## Cars owners have confirmed

These are the models people have reported running, in issues and discussions.
Any car with CarData should work; this list is only what has been seen.

| Car | Drivetrain | Worth knowing |
| --- | --- | --- |
| BMW i5 eDrive40 | Electric | The maintainer's car. |
| BMW i4 M60 xDrive, i4 eDrive35 | Electric | — |
| BMW i4 M50 | Electric | Runs in Australia, set up from the UK portal because the Australian site has no CarData tile ([D#293](https://github.com/JustChr/BavarianData/discussions/293)). |
| BMW iX3 (G08) | Electric | BMW streams a repeating 100 % charge target on top of the real setting ([#52](https://github.com/JustChr/BavarianData/issues/52)); the integration learns to ignore it ([Smart charging](Feature-Smart-Charging)). |
| BMW i3s 120 Ah | Electric | — |
| BMW X3 30e xDrive | Plug-in hybrid | Doesn't stream the state of charge; it arrives with the [daily REST refresh](Feature-API-Quota#the-daily-refresh). |
| BMW X3 M40d (G01) | Diesel | — |
| BMW M240i xDrive (G42) | Petrol | — |
| BMW 530d Touring (G31, iDrive 6) | Diesel | Sends mileage, fuel and position only when a trip ends. Set **Trip detection** to **End-of-trip reports** for a trip journal ([more](Feature-Trips#older-cars-that-report-only-at-the-end-of-a-trip)). No tire diagnosis: BMW doesn't offer it on iDrive 6 ([#174](https://github.com/JustChr/BavarianData/issues/174)). |
| MINI (petrol), incl. Countryman JCW (U25) | Petrol | Set up through the MINI portal. Sends fewer fields than a BMW: no lifetime fuel-consumption counters, and the cars seen so far send **no tank level** either ([#23](https://github.com/JustChr/BavarianData/issues/23), [#100](https://github.com/JustChr/BavarianData/issues/100)). Ticking it in Data Selection doesn't change that. |
| MINI Cooper SE (F56) | Electric | Set up through the MINI portal. Sleeps while charging: it sends the state of charge only when a charge starts and again when it ends; each charge is still recorded in full ([#180](https://github.com/JustChr/BavarianData/discussions/180)). The one seen so far sent **no tire pressure**, although its sensors are fitted. |

## What differs from car to car

- **Which fields arrive.** BMW's catalogue has [hundreds of descriptors](Reference),
  and no car sends them all. Run
  [`get_coverage_report`](Services-Reference#get_coverage_report) to see which of
  the ones you selected your car actually delivers, and
  [why a listed field may never arrive](Troubleshooting-Values#field-never-arrives).
- **How often.** Some cars send a value only when it changes, others repeat
  everything every half minute while awake. A parked car can be quiet for hours;
  that is normal.
- **During a drive.** Most cars stream position and mileage while driving, which
  is what the [trip journal](Feature-Trips) is built from. Some older ones only
  report at the end.

## Your car isn't listed?

It almost certainly works anyway. Once it runs, say so in
[Discussions](https://github.com/JustChr/BavarianData/discussions) with the model
and drivetrain, so the next owner of that car finds it here. If something looks
wrong, open an [issue](https://github.com/JustChr/BavarianData/issues) and attach a
[diagnostics download](Troubleshooting-Getting-Help#download-diagnostics): it shows
what your car sends.
