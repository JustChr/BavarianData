# Privacy: what leaves your home

> 🇩🇪 [Deutsch](DE-Privacy-and-Your-Data)

BavarianData runs inside your Home Assistant. It has no server of its own, no
account with us and no usage statistics: nothing about you or your car is sent
to the project. This page lists every place data **does** go, what each one
receives, and the switch that controls it.

## Out of the box

With the default settings, the integration talks to **BMW only**:

| Where | What it receives | Why |
| --- | --- | --- |
| **BMW CarData** (`bmwgroup.com`) | Your Client ID and the login tokens; the requests for your car's data | This is where the data comes from. BMW already has it: it is your car's own data, which you chose to share in the [portal](Getting-Started-1-BMW-Portal-Setup). |

Everything else on this page is **off** until you turn it on.

The [stream activator](Getting-Started-4-Choose-Data) runs in your own browser
on BMW's portal page and hands its result to your Home Assistant, nothing else.

## What you can switch on

| Feature | Goes to | What it receives | Default |
| --- | --- | --- | --- |
| [Resolve addresses](Feature-Trips#privacy-by-default) | OpenStreetMap's Nominatim | The coordinates of a trip's start or end, **only** when that point lies outside every Home Assistant zone. A point inside a zone never leaves the house. | Off |
| [Weather along the route](Feature-Trips#weather-along-the-route-opt-in) | Open-Meteo | After each trip, its waypoints rounded to about 1 km, with their times. Once a day, each parked car's position, rounded the same way, for the day's low and high. | Off |
| [Picture source: BMW's configurator](Settings-Reference#your-car) | BMW's public online configurator | The car's model code, paint, factory options and market country, as BMW's basic data lists them. **No VIN**, no position. | Off (BMW CarData's own picture) |
| [ABRP](Feature-ABRP) | Iternio (A Better Routeplanner) | Per car: charge level, charging, parked or driving, range, odometer, speed. The **position** only with its own switch. | Off; position off |
| [Spritmonitor](Feature-Spritmonitor) | Spritmonitor.de (your own vehicle there) | Per car, once per charge after the cable is out: date, odometer, energy, charge level at the end, AC or DC, charging power and duration, cost. **No position**, address or energy mix. | Off |
| [MQTT bridge](Feature-evcc-and-Wallbox-Bridge) | **Your own** MQTT broker | The state of charge for evcc; with *Share this car's whole stream*, every field the car streams. The position stays out unless you turn off *Leave out the position*. Who reads your broker is up to you. | Off; position left out |
| [Assist & AI](Feature-Assist-and-AI) | The conversation agent you set up (which may be a cloud service) | Short answers about charge, range, charging, driving and mileage. **Never** the VIN, coordinates, trip ids or charging curves. | Only if you tick the BavarianData API in your agent |

## What is kept on disk

Stored in Home Assistant's own `.storage` folder, on your machine:

- **Trips** keep place names, not coordinates: a zone's name, or the address when
  *Resolve addresses* is on. The coordinates are only written when you turn on
  [Record route](Feature-Trips#recording-the-route-opt-in) (off by default).
- **Charging sessions** keep the zone, not the spot. The coordinates are only
  kept with
  [Remember charging locations](Feature-Charging-History-and-Cost#remember-charging-locations)
  (off by default); turning it off again deletes them.
- **Weather** keeps temperatures and rain, no coordinates; the waypoints are
  dropped once Open-Meteo has answered.
- **Spritmonitor**, when switched on, keeps a list of the charges already sent
  (so none goes twice) and the Spritmonitor token in the integration's
  settings. Removing a car drops its list; deleting the integration deletes
  it all. The entries in your Spritmonitor logbook are yours and stay there.

Home Assistant itself also keeps a history of every entity, the car's position
on the [device tracker](Feature-Entities-and-Devices#device-tracker) included.
That is Home Assistant's recorder, with its own retention setting, and it never
leaves your machine unless you send it somewhere.

## When you ask for help

- **[Diagnostics](Troubleshooting-Getting-Help#download-diagnostics)** leave out the
  VIN, tokens and positions. Read the file before you attach it anyway.
- **[Debug logging](Troubleshooting-Getting-Help#debug-logging)** writes the full VIN
  and GPS positions into Home Assistant's log, which is why it is off by default.
  Turn it off again when you are done, and redact a log before sharing it.
- Nobody working on BavarianData will ask you for your VIN or your car's
  position.

## Read-only

BavarianData can't send anything **to** the car: BMW CarData has no commands.
No setting here can unlock, open or start it.
