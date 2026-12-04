# Troubleshooting: diagnostics & getting help

> 🇩🇪 [Deutsch](DE-Troubleshooting-Getting-Help)

Part of [Troubleshooting & FAQ](Troubleshooting-and-FAQ). Diagnostics, debug logging, capturing a drive, removing BavarianData completely, and where to ask.

- [Download diagnostics](#download-diagnostics)
- [Debug logging](#debug-logging)
- [Capturing a drive for trip detection](#capturing-a-drive-for-trip-detection)
- [Removing BavarianData completely](#clean-uninstall)
- [Where to get help](#where-to-get-help)

## Download diagnostics

<a id="download-diagnostics"></a>

The fastest way to turn "it doesn't work" into an answer. Go to **Settings →
Devices & Services → BavarianData → ⋮ → Download diagnostics** and attach the
file to your issue.

It costs **no API quota** — everything in it is state the integration already
holds — and it is built to be safe to post in public: your **VIN, GCID, client
ID, tokens, MQTT topic and GPS coordinates are redacted automatically**, and so
are the names of the entities you picked in the settings (a phone, a zone, an
energy sensor): the file only says that one is set. The
file does carry a short one-way fingerprint derived from your GCID: it cannot be
turned back into the id, and its only use is telling whether two downloads came
from the same account — which matters because BMW allows one live stream per
account.

What's left is exactly what distinguishes the common failures from each other:

| In the file | Answers |
| --- | --- |
| Quota state (used / remaining / next reset) | Whether you've spent the day's 50 requests. |
| Selected clusters + descriptor coverage per car | Whether Data Selection actually saved, and whether the car produces what you picked. |
| Per-descriptor arrival counts and last-seen times | Whether the stream is delivering, and what. |
| Connection history with MQTT `rc` codes | Authorization failures, and another client stealing the single stream. |
| Bootstrap state and your options | Setup that never finished; a setting that isn't what you thought. |
| The permissions BMW granted (their names only, never a token) | Whether your client may use BMW's REST API at all. Without **CarData API**, the stream still works but every fetch is refused with HTTP 403. |
| How BMW answered REST requests since the last restart: how many worked, how many failed, and the last failure (which request, the HTTP status, BMW's `CU-` code) | Whether fetching works at all, even while the stream does. |
| The car's model and drivetrain | Which overview the card should draw, and which electric-only entities should exist. |
| How the car reports, since the last restart (counts only, no values) | Whether the charge level streams or only comes with a fetch, whether the car reports while driving or once after parking, and which fields repeat unchanged. |
| How the car's stored trips are timed (counts only: with a duration, in 0 seconds, with none) | Whether the car tells each drive in one go when it parks, and so whether the *Trips that can't be real* repair judges its trips at all. |

## Debug logging

<a id="debug-logging"></a>
Off by default. Turn it on in **Configure → Connection → Debug logging** and reload. It's
verbose and can include vehicle data such as **GPS and the full VIN**, so leave
it off unless you're chasing a problem. (Separate from Home Assistant's generic
per-integration log level.)

Ordinary log lines — the ones written without debug enabled — show the VIN
masked to its last four characters (`***1234`), which is still enough to tell
two cars apart when you read the log.

Prefer the [diagnostics download](#download-diagnostics) when reporting a
problem: it carries more of what's needed and less of what isn't.

## Capturing a drive for trip detection

<a id="capturing-a-drive-for-trip-detection"></a>

If trips are being missed, split or mis-measured, a capture of one drive gives
us the raw data to improve detection. Turn on **Trip-capture diagnostics** under
**Configure → Trips** (independent of Debug logging), take a normal drive that
reproduces the problem, then **turn it back off**.

For the richest capture, first **select as many data fields as you can** in the
BMW portal's Data Selection ([Choose data](Getting-Started-4-Choose-Data)) —
especially the navigation/GPS, speed and drivetrain fields. The capture can only
show what the car actually streams, and part of what we're looking for is which
extra signals (GPS fix quality and satellite count, heading, speed, HV-system
and door/lock state) your car sends while driving.

It produces two things:

- **Log lines** tagged for easy filtering — grep the Home Assistant log for
  `[trip.`:
  - `[trip.gps]` — every GPS fix with its step, inter-fix gap, stream latency,
    odometer, SoC, the close-timer countdown, **and GPS fix state / satellite
    count / heading** (so a "no movement" run can be told apart from a lost fix).
  - `[trip.timer]` — when the stationary-close timer arms and fires.
  - `[trip.door]` — driver-door start/end refinements (when the car streams the
    door).
  - `[trip.seg]` — each BMW trip-segment batch in full, with timestamps.
  - `[trip.watch]` — a curated set of candidate "is it driving?" signals (speed,
    HV-system state, ignition, driver door, both central-lock descriptors, active
    navigation) whenever the
    car streams them.
  - `[trip.raw]` — every other descriptor each message carried.
  - `[trip.post]` — a one-line summary per closed trip (distances side by side,
    fix counts, largest GPS gap).
- **A capture file** `bavariandata_trip_capture.ndjson` in your Home Assistant
  **config folder** — one JSON record per message, so a drive can be replayed
  offline while testing detector changes.

Both contain **GPS coordinates and your VIN**. Don't send them as they are,
not even privately. Scrub the capture file first with
[`anonymize_capture.py`](https://github.com/JustChr/BavarianData/blob/main/tools/anonymize_capture.py)
(plain Python, nothing to install):

```
python anonymize_capture.py bavariandata_trip_capture.ndjson trip.ndjson
```

It replaces the VIN, shifts every position and time (distances and gaps stay
exact) and drops address and destination fields. Search `trip.ndjson` for your
VIN, including its last 7 characters, and for your street and town, then attach
it to your issue or discussion. Delete the original when you're done; it stops
growing at ~25 MB. The log lines aren't scrubbed by the script, so share those
only with the VIN and coordinates removed by hand.

## Removing BavarianData completely

<a id="clean-uninstall"></a>

Deleting the integration under **Settings → Devices & Services** does the important
part: it removes your tokens *and* deletes the recorded history — charging
sessions, trips, any recorded routes — plus the long-term statistics it published.
That is deliberate: your driving and charging record should not outlive the
integration.

A few things are **not** removed automatically:

- The **API quota log**, the **cached vehicle image** and, if you used the
  configurator picture, the `bavariandata_renders` folder in `.storage`.
- `bavariandata_trip_capture.ndjson` in your config folder, if you ever enabled
  trip debugging. **It contains GPS coordinates — delete it.**
- Devices and entities occasionally linger in the registries; delete leftovers
  under **Settings → Devices & Services → Devices / Entities**.

**If you are testing a fresh install**, one extra check matters: long-term
statistics live in the recorder database, not the entity registry, so a *partial*
removal (deleted folder, crash mid-removal) can leave `bavariandata:…` series
behind that reappear in your Energy dashboard with nothing installed. Look under
**Developer tools → Statistics** for orphaned ids and delete them.

The complete artifact list and a step-by-step checklist:
[clean-install.md](https://github.com/JustChr/BavarianData/blob/main/docs/clean-install.md).

> **Upgrading from an older `cardata` / `bmw_cardata` install?** There is no
> cross-domain migration — the domain rename is a breaking change. Remove the old
> integration using the checklist above, then set BavarianData up fresh.

## Where to get help

<a id="where-to-get-help"></a>
- Bugs in the integration → [Issues](https://github.com/JustChr/BavarianData/issues).
  Attach a [diagnostics download](#download-diagnostics) — it is redacted, costs
  no quota, and usually answers the first three questions we'd ask.
- BMW-side registration trouble, setup help, or general questions →
  [Discussions](https://github.com/JustChr/BavarianData/discussions).
- **Nothing here matched?** Say so anyway — in
  [Discussions](https://github.com/JustChr/BavarianData/discussions). A problem
  this page failed to answer is worth knowing about even when you worked around
  it, and it is how this page gets better for the next car.
