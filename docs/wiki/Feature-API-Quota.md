# API quota

> 🇩🇪 [Deutsch](DE-Feature-API-Quota)

BMW caps the CarData REST API at **50 requests a day per account**. BMW's day
runs from midnight to midnight UTC: the count resets at **00:00 UTC**, not 24
hours after each request. The integration tracks and enforces this itself.

## What spends quota

- Every manual **`fetch_*`** service call
  ([Services reference](Services-Reference)).
- The **daily refresh**: **2 requests every 24 h per vehicle**, covering
  everything BMW cannot stream (see below).
- One-off fetches at setup (basic vehicle data, the vehicle image), which are
  not repeated because that data does not change. **Submit** on
  [Picture source](Settings-Reference#your-car) with BMW CarData chosen fetches
  each car's picture again: one request per car.
- **Re-authorizing**, and finishing
  [Choose streamed data](Settings-Reference#the-configure-menu): one request each,
  to look for a car the account gained. A car it finds costs one more, once.
- Setting up the telematics container, and replacing it (**Reset telemetry
  container**, or after an update that changes what it holds): one request each
  to list, create and delete one, so a reset costs about three. BMW counts these
  too.

## The daily refresh

BMW cannot stream 49 of its ~295 telematic fields — service demands, Condition
Based Servicing, check-control messages, tread wear, lifetime-consumption
counters, door-lock status. The REST API is their only route into Home
Assistant, so the integration fetches them once a day:

| Request | Covers |
| --- | --- |
| The telematics **container** | All 41 non-streamable fields the container endpoint can serve, plus every field of the data groups you chose that the stream could carry, so a field your car never streams can still arrive (an X3 30e's charge level, for one). An answer older than what the stream already said is ignored — **one request for the lot** |
| **Tire diagnosis** | Tread wear and remaining mileage per wheel — its own endpoint, so its own request |

Both endpoints are per vehicle, so the refresh costs **2 requests per car**: 2 a
day for one car, 4 for two, 6 for three — out of 50. Daily is deliberate: these
values move on the scale of days, not minutes.

The refresh runs 24 hours after the last one. Fetching by hand with a `fetch_*`
service doesn't move it. If BMW couldn't be reached at all (no network, say),
the refresh is tried again an hour later, twice at most, and then waits for the
next day.

## What does not

- The **MQTT stream** — the primary data path. All the streamed sensors, the
  charging/trip/health history, statistics and export are **free**.
- The **`get_*`** and `export_history` / `import_statistics` / `set_trip_class` /
  `merge_trips` / `separate_trip` / `delete_trips` / `set_charge_cost` / `set_refuel_cost` services — they read or write the integration's own local store.

Prefer the stream. Poll only what the stream genuinely cannot carry, and cache
what's fetched — the vehicle image and the tire diagnosis are both kept across
restarts for exactly this reason, so a reboot never costs a request to get back
what was already fetched.

## Watching it

An **API Quota Remaining** diagnostic sensor exposes how many of the 50 requests
are left, with `used`, `limit` and `next_reset` attributes.

If the quota is ever exhausted, a **repair issue** appears under **Settings →
Repairs** telling you when it resets. **Streaming data keeps flowing
throughout** — only REST fetches are paused until the count resets at 00:00 UTC.
