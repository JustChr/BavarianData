# Architecture

How BavarianData is built: what talks to what, where a reading goes, and which
module owns which question. For contributors; users want the
[wiki](https://github.com/JustChr/BavarianData/wiki). The rules of the road
(tests, generated files, releases) are in [`CLAUDE.md`](../CLAUDE.md).

The diagrams are Mermaid: GitHub draws them, and they diff as text. When a part
is added, moved or renamed, change its box here in the same commit.
`tests/test_architecture_doc.py` fails on any module missing from the
[module map](#module-map).

## 1. The system around it

```mermaid
flowchart LR
  subgraph BMW["BMW CarData (read-only)"]
    AUTH["Device-code OAuth<br/>(customer.bmwgroup.com)"]
    REST["REST API<br/>50 requests / 24 h"]
    MQTT["MQTT broker<br/>TLS 1.3, one stream per account"]
    PORTAL["Customer portal<br/>Data Selection (no API)"]
  end

  subgraph HA["Home Assistant"]
    INT["BavarianData<br/>(one config entry per BMW account)"]
    ENT["Entities<br/>sensor, binary_sensor, device_tracker,<br/>image, calendar"]
    SVC["Services, events,<br/>device triggers, blueprints"]
    LLM["LLM API<br/>(Assist, MCP server)"]
    REC["Recorder<br/>long-term statistics"]
    CARD["Lovelace card<br/>(www/, served by the integration)"]
    BRK["HA's MQTT broker"]
  end

  AUTH -->|"tokens"| INT
  MQTT -->|"live readings"| INT
  INT -->|"containers, basic data,<br/>telematics, tyres, history"| REST
  INT -.->|"bookmarklet in the user's<br/>browser"| PORTAL

  INT --> ENT & SVC & LLM & REC
  ENT --> CARD
  INT -->|"evcc bridge,<br/>stream share"| BRK

  INT -.->|"opt-in"| ABRP["ABRP<br/>live telemetry"]
  INT -.->|"opt-in"| SPR["Spritmonitor.de<br/>charging log"]
  INT -.->|"opt-in"| OM["Open-Meteo<br/>trip weather"]
  INT -.->|"opt-in"| CFG["BMW configurator<br/>360° pictures"]
  INT -.->|"opt-in"| GEO["Reverse geocoding<br/>trip places"]
```

**What shapes everything:**

- **The stream carries the integration; REST garnishes it.** 50 requests a day
  per account, so nothing polls. REST is for what never streams (basic data,
  tyres, BMW's charging history) and for catching up after a gap.
- **CarData cannot command the car.** Every outbound arrow above is opt-in and
  leaves BMW alone.
- **Cars differ by trait, not by model.** No model-specific code: `car_profile.py`
  measures how a car reports from what it sends.

## 2. Inside one account

`async_setup_entry` (`__init__.py`) builds these parts in order and hangs them
on `entry.runtime_data` (`runtime.py`'s `CardataRuntimeData`). What it decides
(options, repairs, restored devices) is in `entry_setup.py`.

```mermaid
flowchart TB
  subgraph AUTHN["Login and tokens"]
    DF["device_flow.py<br/>config_flow.py"]
    TK["rest.py TokenKeeper<br/>renews near expiry"]
    RG["reauth.py ReauthGate<br/>refused login → reauth flow"]
  end

  subgraph RESTP["REST path"]
    GW["rest.py RestGateway<br/>token → quota → request"]
    Q["quota.py QuotaManager<br/>50/day, resets 00:00 UTC"]
    API["api.py<br/>HTTP, BMW's CU- errors"]
    AR["account_rest.py<br/>what to ask, when"]
    ACC["account.py<br/>bootstrap, catch-up, new cars"]
  end

  ST["stream.py<br/>paho MQTT client"]
  CO["coordinator.py<br/>CardataCoordinator"]
  HS[("history/store.py<br/>HistoryStore")]
  STAT["history/backfill.py<br/>StatisticsPublisher"]
  OUT["bridge.py, stream_share.py,<br/>abrp_push.py, spritmonitor_push.py"]
  PLAT["Entity platforms<br/>sensor.py, binary_sensor.py, …"]
  SV["services.py → service_*.py"]

  DF --> TK
  TK -->|"every renewal reconnects"| ST
  TK --> GW
  RG -.-|"stream login refused"| ST
  ACC --> AR --> GW --> Q
  GW --> API
  ST -->|"async_handle_message"| CO
  AR -->|"REST readings as if streamed"| CO
  CO <--> HS
  HS --> STAT
  CO --> PLAT
  CO --> OUT
  SV -->|"ctx.resolve_target"| CO
  SV -->|"fetch_* spends quota"| AR
```

Every REST call goes through `runtime.rest`. A strict fetch that fails raises
`FetchFailed`; the service wrapper turns it into a `HomeAssistantError` through
`refusal.py`, the one place a user-facing error is worded.

## 3. Where a reading goes

One stream message, from BMW's broker to the card:

```mermaid
sequenceDiagram
  participant B as BMW broker
  participant S as stream.py
  participant C as CardataCoordinator
  participant V as car_state.Vehicle
  participant E as Engines
  participant H as HistoryStore
  participant R as DescriptorRouter
  participant N as Entities
  B->>S: MQTT payload (one VIN, a batch of descriptors)
  S->>C: async_handle_message(payload)
  C->>V: store each reading (coordinator._car(vin))
  C->>E: charging, trips, events, reports, weather
  E->>H: sessions, trips, odometer, health samples
  E-->>N: bavariandata_* events, signal_history
  C->>R: readings that changed, by VIN and descriptor
  R->>N: only the entities subscribed to them
  N->>N: async_write_ha_state()
```

- **One reading, one subscriber list.** Entities subscribe through
  `router.subscribe(vin, descriptors, …)`, never to `signal_update`, which HA
  would run on a worker thread for every reading of every car.
- **Reads never create a car.** Write through `coordinator._car(vin)`, read
  through `_peek(vin)`; the empty `NO_CAR` refuses writes.
- **The engines see the coordinator through small host Protocols**, so each
  runs under `tests/fake_ha.py` without Home Assistant.

## 4. The coordinator and its engines

`CardataCoordinator` is the hub, but it decides little itself. Each question
has an engine; the coordinator feeds them and keeps the public API. Its read
side (fuel, mileage, SoC, range, efficiency) is the `CarReports` mixin.

```mermaid
flowchart LR
  CO["CardataCoordinator<br/>(+ CarReports mixin)"]

  subgraph CHG["vehicle_charging.py — VehicleCharging"]
    CR["charging_restart.py"]
    CP["charging_plug_in.py"]
    CH["charging_house.py"]
  end
  subgraph TRP["vehicle_trips.py — VehicleTrips"]
    TG["trip_gps.py"]
    TRd["trip_readings.py"]
    TRc["trip_recorder.py"]
    TRs["trip_restart.py"]
  end
  EV["vehicle_events.py<br/>VehicleEvents"]
  RP["vehicle_reports.py<br/>VehicleReports"]
  TW["trip_weather.py<br/>TripWeather"]
  SOC["soc_tracking.py<br/>SocTracking"]
  PL["places.py<br/>Places"]
  SR["stream_repairs.py<br/>StreamRepairs"]
  SH["stream_health.py"]
  RT["descriptor_router.py<br/>DescriptorRouter"]

  CO --> CHG & TRP & EV & RP & TW & SOC & RT
  CO --> PL & SR & SH
  CHG -.->|"host.places"| PL
  TRP -.->|"host.places"| PL
```

The charging rules are written down in
[`reference/charging-model.md`](reference/charging-model.md); change a rule
there first. Every event's payload is a `TypedDict` in `event_payloads.py`.

## 5. Testing seams

The architecture is shaped by what can be tested on Windows, where Home
Assistant cannot be imported:

| Layer | Runs under | How |
| --- | --- | --- |
| HA-free modules (most of them) | `tests/` | loaded in isolation by `tests/conftest.py` |
| The coordinator and its engines | `tests/` | `tests/fake_ha.py` + `tests/harness.py`, invariants after every step |
| Refactors | `scripts/golden.py gate` | traces everything the coordinator shows, before vs after |
| Whether the tests notice a wrong answer | `mutation.yml` (weekly, Linux) | mutmut plants bugs in the rules; each module's catch rate is a ratchet |
| Flows, platforms, services, setup | `tests_ha/` (Linux/WSL) | a real HA, BMW answered at `api.py` |
| The card | `tests/` (Node) | golden renders of every view, every drivetrain |
| The card's types | `npm run typecheck` | `tsc` over the plain JS; strict mode as a ratchet |
| The card's accessibility | `tests/` (Node) | axe-core over every golden render (`scripts/a11y_card.mjs`) |

So the rule for a new feature: put the decision in an HA-free module behind a
small Protocol, and leave the HA-importing file to wire it.

## Module map

Every module of `custom_components/bavariandata/`, by job. `history/` is its own
package and listed at the end.

### Setup, account and login

| Module | Job |
| --- | --- |
| `__init__.py` | Builds an entry's parts in order and wires them; setup, unload, removal. |
| `entry_setup.py` | What setup decides: options → coordinator, history repairs, devices, registry fixes. |
| `runtime.py` | `CardataRuntimeData`, everything a loaded entry holds. |
| `account.py` | Tokens and reauth, the REST bootstrap, catch-up and poll loop, new cars. |
| `account_rest.py` | What an account asks BMW over REST, and when (HA-free). |
| `startup_refresh.py` | Which cars to fetch after we stopped listening. |
| `vehicles.py` | Which vehicles a config entry speaks for. |
| `vehicle_support.py` | Vehicles CarData lists but BavarianData cannot serve. |
| `vehicle_removal.py` | Forgetting a car. |
| `device_flow.py` | The OAuth 2.0 device-authorization flow (HA-free). |
| `reauth.py` | The token-refresh loop and `ReauthGate`. |
| `config_flow.py` | Setup wizard and reauth. |
| `flow_activator.py` | The stream activator (helper page, webhook, wait/paste/done). |
| `onboarding.py` | The guided activator: one click in the user's own browser session. |
| `stream_activation.py` | Activating stream attributes through BMW's customer portal. |
| `options_flow.py` | The Configure menu. |
| `options_cars.py` | Configure screens holding a car's own settings (`PerCarScreens`). |
| `flow_answers.py` | What the flows work out, HA-free. |
| `vehicle_options.py` | Settings a car holds for itself. |
| `trip_settings.py` | Trip settings, per car. |
| `registry_repair.py` | Re-enables entities an older release created disabled. |
| `frontend.py` | The card's Lovelace resource. |
| `blueprint_files.py` | Copies the shipped blueprints into the user's config. |
| `const.py` | Constants. |
| `debug.py` | The debug flag, and what may appear in a log line. |
| `refusal.py` | Every error a user reads, by translation key. |

### BMW: REST and stream

| Module | Job |
| --- | --- |
| `api.py` | REST client: auth headers, BMW's `CU-` error codes. |
| `rest.py` | `TokenKeeper` and `RestGateway`: the one way into REST. |
| `quota.py` | The 50-a-day count (`QuotaManager`). |
| `container.py` | The REST container every car reads. |
| `stream.py` | The MQTT client (paho). |
| `stream_health.py` | Whether the stream is healthy, and when that becomes a repair. |
| `stream_repairs.py` | The stream's two repairs, latched. |
| `descriptors.py` | Descriptor → entity mapping. |
| `descriptor_metadata.py` | *Generated* descriptor metadata. |
| `catalogue_enums.py` | Enum options from the catalogue's value ranges. |
| `keys.py` | Translation keys, shared with the generators. |
| `units.py` | Unit spellings and conversions. |
| `placeholders.py` | Values BMW sends that stand for "no reading". |
| `readings.py` | Parsing a reading's value and time. |
| `structured_values.py` | A list-valued descriptor as a sensor. |
| `tyre.py` | BMW's tyre diagnosis, flattened per wheel. |
| `tyre_store.py` | Persists the tyre diagnosis. |
| `coverage.py` | The descriptor coverage self-test. |
| `coverage_store.py` | Persists what the self-test has seen. |
| `coverage_issues.py` | The self-test's repairs. |

### The coordinator and its engines

| Module | Job |
| --- | --- |
| `coordinator.py` | Central state, the stream's entry point, the public API. |
| `car_reports.py` | `CarReports`: the coordinator's read side. |
| `car_state.py` | `Vehicle`: everything remembered about one car. |
| `car_profile.py` | How a car reports, measured from what it sends. |
| `car_signals.py` | Signal and event names the engines share. |
| `descriptor_router.py` | Hands each reading to the entities that show it. |
| `places.py` | A car's position, the zone a record is filed under, Home and work. |
| `geo.py` | The one distance formula. |
| `gps_fix.py` | When a position may be shown: only a whole fix. |
| `plug.py` | The one answer to "is a cable in". |
| `target_split.py` | Which charge-target reading to believe. |
| `steering.py` | Which side the driver sits on. |
| `soc_tracking.py` | The running SoC estimate between BMW's sparse readings. |
| `vehicle_charging.py` | Charging sessions, the meter, derived energy. |
| `charging_restart.py` | A charge across a restart. |
| `charging_plug_in.py` | The plug-in, the fold, silent draw. |
| `charging_house.py` | Price, meter, supply mix. |
| `vehicle_trips.py` | Trip detection. |
| `trip_gps.py` | A trip's GPS fix. |
| `trip_readings.py` | What a trip records at its ends. |
| `trip_recorder.py` | Storing a trip, late readings, the commute chain. |
| `trip_restart.py` | The stop flush, cut and resume. |
| `trip_capture.py` | The opt-in raw trip capture. |
| `trip_repairs.py` | The *Trips that can't be real* repair. |
| `repairs.py` | The fix flows behind Settings → Repairs (that repair so far). |
| `phone_route.py` | A report trip's route, from a phone that rode along. |
| `trip_weather.py` | When to ask for a trip's weather (engine). |
| `route_weather.py` | Trip waypoints and the Open-Meteo request (HA-free). |
| `vehicle_events.py` | The device-trigger events: situations, edges, leaving a zone. |
| `vehicle_triggers.py` | The rules for when a situation starts, ends and fires (HA-free). |
| `vehicle_reports.py` | A new odometer reading as an event, and as a report-mode trip. |
| `vehicle_report.py` | When the car has reported a new odometer reading. |
| `event_payloads.py` | Every event's data as a `TypedDict`. |
| `mileage.py` | Mileage overview and allowance. |
| `service_calendar.py` | Service items and a lease's end, as calendar events. |

### What Home Assistant shows

| Module | Job |
| --- | --- |
| `entity.py` | `CardataEntity`, the base of every entity. |
| `sensor.py` | The descriptor sensor and the platform's setup. |
| `sensor_plan.py` | Which sensors each car gets. |
| `sensor_values.py` | What the derived sensors show. |
| `sensor_classes.py` | A catalogue sensor's classes and unit. |
| `sensor_restore.py` | The restoring sensor base. |
| `restore_units.py` | When a restored state may be reused. |
| `sensor_account.py` | The account's own sensors: stream diagnostics, API quota. |
| `sensor_charging.py` | Charging sensors. |
| `sensor_history.py` | Sensors read off the history. |
| `sensor_tyres.py` | Tyre sensors. |
| `binary_sensor.py` | The binary-sensor platform. |
| `binary_sensor_plan.py` | Which binary sensors a car gets. |
| `device_tracker.py` | The car's position. |
| `image.py` | The vehicle picture, stored and served behind login. |
| `configurator.py` | Pictures and option names from BMW's configurator. |
| `configurator_images.py` | The Pillow work on those pictures. |
| `calendar.py` | The service calendar entity. |
| `device_trigger.py` | Device triggers ("arrived at a zone", "left unlocked"…). |
| `distance.py` | Which units one car's values are shown in. |
| `diagnostics.py` | The diagnostics download. |
| `diagnostics_privacy.py` | What that download may say about the user's setup. |

### Services and the LLM API

| Module | Job |
| --- | --- |
| `services.py` | Registers every service once. |
| `service_context.py` | `ServiceContext`, what a handler is bound to. |
| `service_target.py` | Which account and car a call means (HA-free). |
| `service_fetch.py` | Services that ask BMW and spend quota. |
| `service_read.py` | The `get_*` answers. |
| `service_history.py` | Trip class, export, statistics. |
| `service_trips.py` | Delete, merge and separate trips. |
| `service_answers.py` | What the handlers work out, HA-free. |
| `assist.py` | What an LLM answer may hold (HA-free). |
| `assist_api.py` | The LLM API adapter and its tools. |

### Sharing outward

| Module | Job |
| --- | --- |
| `bridge.py` | Publishes the car to HA's MQTT broker for a charge controller. |
| `evcc.py` | What the car looks like to evcc, and the config to read it. |
| `stream_share.py` | A car's whole stream, shared on HA's MQTT broker. |
| `abrp.py` | The ABRP push: what is sent and how (HA-free). |
| `abrp_push.py` | When it is sent. |
| `abrp_key.py` | The project key, written in by the release workflow. |
| `spritmonitor.py` | The Spritmonitor charging log (HA-free). |
| `spritmonitor_push.py` | When it is sent, the sent log. |

### `history/`: what the integration remembers

| Module | Job |
| --- | --- |
| `history/store.py` | `HistoryStore`: persistence, the often-changing sections apart from the archive. Imports HA, as `backfill.py` does; the rest of `history/` is HA-free. |
| `history/models.py` | The persisted records and their retention rules. |
| `history/sessions.py` | Builds a charging session from live samples (the coordinator decides when). |
| `history/plug_in.py` | The runs of one plug-in, folded into one record. |
| `history/held_energy.py` | Energy the SoC ceiling holds back, with its mix and price. |
| `history/silent_draw.py` | Energy the wallbox counted while the car said nothing. |
| `history/meter_reading.py` | A meter reading that went backwards: glitch or reset. |
| `history/meter_rate.py` | How the meter's kWh turn into this car's SoC. |
| `history/pricing.py` | Charging cost, accumulated alongside the energy. |
| `history/energy_mix.py` | Where a charge's energy came from. |
| `history/stations.py` | The places a car charges at, from its sessions. |
| `history/cardata_history.py` | BMW's REST charging history, mapped into our session records. |
| `history/health.py` | Battery-health maths from recorded charges. |
| `history/efficiency.py` | What the car really uses, and how far that reaches. |
| `history/weather_consumption.py` | Consumption by temperature band. |
| `history/fuel.py` | A fuel log for combustion cars: refuels and consumption. |
| `history/obfcm.py` | BMW's lifetime consumption figures (OBFCM counters). |
| `history/odometer.py` | The daily odometer log. |
| `history/trips.py` | Trip records and their retention. |
| `history/trip_builder.py` | Builds a trip record from the stream (the coordinator decides when). |
| `history/classify.py` | Business, private or commute, automatically. |
| `history/impossible_trips.py` | Trips that cannot be real. |
| `history/trip_edit.py` | Merging trips, and taking a merged one apart. |
| `history/geocoding.py` | Opt-in reverse geocoding for trip ends outside any zone. |
| `history/stretch.py` | The driving between two charges or refuels: distance, consumption, temperature, speed. |
| `history/summary.py` | Month buckets and totals over sessions and trips. |
| `history/stats.py` | Hourly buckets for long-term statistics. |
| `history/backfill.py` | Publishes them into HA's long-term statistics. |
| `history/export.py` | CSV and the month report. |
