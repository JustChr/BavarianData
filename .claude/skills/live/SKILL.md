---
name: live
description: Query the maintainer's live Home Assistant instance for real stored data — states, recorder history, the entity registry, current options, the evcc MQTT topics. Use when verifying coordinator, entity or flow behaviour, which the test suite cannot cover, or when a number needs proving over time. All calls here cost zero BMW quota.
---

# Read the live instance

Host and the MQTT broker address are in this project's memory
(`live-ha-instance-access`) — they are deliberately not written into this repo.
Read them from there.

**Everything below costs zero BMW REST quota.** The 50-requests/24 h budget is
only spent by calls that reach BMW.

## Token

A long-lived token sits in the Windows **user** environment variable `HA_TOKEN`.
A session started before it was set won't have it in its process env; read it
with `[Environment]::GetEnvironmentVariable('HA_TOKEN','User')` in PowerShell and
pass it on as `$env:HA_TOKEN`. Never print it.

Send it as `Authorization: Bearer <token>`; the websocket takes the same token
(`{"type":"auth","access_token":…}`). The old password login flow is dead
(`invalid_auth`).

## Reading the results

- Entity ids are **German** (HA's language at setup), e.g. `sensor.<car>_ladestatus`;
  find them by their `cluster`/`category` attributes (or the registry's
  `platform: bavariandata`), not by an English name.
- Some sensors are **disabled by default** and never appear in `/api/states` —
  check the registry before calling one missing.

## The calls worth knowing

| Want | Call |
| --- | --- |
| Any entity's state and attributes | `GET /api/states` |
| **Proof a value misbehaves over time** | `GET /api/history/period/<from-iso>?filter_entity_id=<e>&minimal_response&end_time=<to-iso>` |
| The actual stored sessions/trips | `POST /api/services/bavariandata/get_charging_sessions?return_response` `{}` |
| Per-cluster coverage | `POST /api/services/bavariandata/get_coverage_report?return_response` `{}` |
| What the evcc bridge *would* publish | `POST /api/services/bavariandata/get_evcc_config?return_response` `{}` |
| The integration's current options | `GET /api/diagnostics/config_entry/<entry_id>` → `data.config_entry.options` |
| BMW basic data (`drive_train`, `propulsion_type`…) | entity attribute `vehicle_basic_data` |

## Traps that have cost time

- **`/api/history/period/<start>` covers ONE DAY unless you pass `end_time`.** A
  45-day query without it silently returns nothing.
- **The entity registry has no REST list endpoint.** Use the websocket
  (`config/entity_registry/list`) via a small aiohttp script. It is the only way
  to see *disabled* entities, which never appear in `/api/states`.
- Repairs are websocket-only too: `{"type": "repairs/list_issues"}`.
- Windows Python cannot open Git Bash's `/tmp` — write intermediates to the
  session scratchpad.
- Diagnostics redacts `grid_energy_entity` and `price_entity`, so which wallbox
  meter is bound cannot be read that way.
- The coverage report holds the VIN. Don't leave it in a file.

## Proving a beta

`release` leaves each beta's predictions in `current-status.md`. To check them:

1. **Is the beta installed?** The integration's `update.*` entity names the
   installed build. If it isn't, it can be installed by version through
   `POST /api/services/update/install` (the recipe is in memory; HACS keeps
   offering the stable as `latest_version`). A restart is needed afterwards, and
   it stops the car charging (see below): **ask first**, and Chris restarts.
2. **Run the standing checks:** `HA_URL=<host> HA_TOKEN=… python scripts/live_checks.py`
   (host from memory). They are the invariants every build must hold live: a clean
   log, no open repair, no overlapping or impossible records, folded charges with
   their runs and mix. A FAIL is a bug: a scenario first, then the fix. A bug found
   live adds its check there, so the next beta is proven against it too.
3. **Check each prediction at its time, not before.** Use the recorder with an
   explicit `end_time` so the window brackets the predicted moment. An event that
   hasn't happened yet is *pending*, not *failed*. If the time is hours away,
   offer to schedule the check rather than waiting.
4. **Record the verdict** next to the prediction in `current-status.md`: held
   (with the measured value), failed (with what happened instead, which is a bug
   for a scenario first), or waived by Chris. Once all have held, say the stable
   is ready. Releasing it is still `release`, and still only when asked.

## MQTT

The broker accepts anonymous subscribers. Subscribe to `bavariandata/#` to see
what the evcc bridge publishes; redact the VIN from topics and payloads before
writing anything down. **Never subscribe to `#`** beyond counting topic roots —
the broker carries the rest of the household. Retention only shows on a *fresh*
subscriber: a live subscriber sees `retain=0` even for retained publishes.

## Two things to say out loud

- The running integration is **whatever HACS build is installed**, not this
  working tree. Code changes take effect only after the user updates.
- **Restarting this HA stops the car charging** — a separate wallbox integration
  comes back with charging disabled about 60 s later and does not resume. Warn
  before asking for a restart, and tell the user afterwards.
