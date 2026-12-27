---
paths:
  - "tests/**"
  - "tests_ha/**"
  - "scripts/golden.py"
  - "scripts/prove_fix.py"
  - "scripts/coverage*.py"
  - "custom_components/bavariandata/coordinator.py"
  - "custom_components/bavariandata/vehicle_*.py"
  - "custom_components/bavariandata/trip_*.py"
  - "custom_components/bavariandata/charging_*.py"
---

# Test harness, refactoring gate, real-HA suite

The detail behind CLAUDE.md's *Tests* section. Loads when tests, the gate scripts or the coordinator and its engines are touched.

Deps: `requirements_test.txt` — light on purpose (aiohttp, pytest, PyYAML,
paho-mqtt so `stream.py` imports, plus a pinned `ruff`); nothing there pulls in
Home Assistant. paho is the one shipped dependency nothing else watches (HA pins
it): `tests/test_paho_contract.py` pins every paho call the stream makes with real
clients, and `.github/workflows/paho-canary.yml` runs the stream tests weekly on the
newest paho, pre-releases included. Test fakes of paho must keep its real
signatures. `tests/conftest.py`
loads integration modules in isolation via a synthetic package so nothing
imports Home Assistant — keep new test targets HA-import-free, or they won't be
testable here.

**The coordinator does run under test**, against `tests/fake_ha.py` — eight
small stand-ins for the HA names it imports, plus a virtual clock. Drive it with
`tests/harness.py`: `send()` batches in BMW's wire shape, `advance_to()` fires
timers and the 30 s watchdog, `restart()` replays HA's stop flush and the entity
restore (lowercase enum slugs, either order), `fix()` sends GPS halves the way
BMW does. After **every** step it checks invariants and fails on any error the
integration logged and swallowed, or on a history section a restart would not
load back as held (saved to the wrong one of its two files, or not saved). On top of it:

- `test_scenarios_charging.py` / `test_scenarios_trips.py` — named scenarios
  that assert their point and snapshot their timeline;
- `test_coordinator_robustness.py` — malformed input and two seeded fuzzers,
  loose charging timelines and whole random days (drives, home/away/AC
  charges, the meter, a price, the real cars' descriptors from `tests/cars`,
  tyres, restarts); a failure prints its seed (`_fuzz(seed)`, `_fuzz_day(seed)`);
- `test_replays.py` — every `tests/replays/*.ndjson` (a trip capture, run
  through `tools/anonymize_capture.py` first — this repo is public) replayed
  and snapshotted.

**The refactoring gate** (`scripts/golden.py`, `tests/trace.py`): with
`BAVARIANDATA_TRACE_DIR` set, every harness step writes down everything the
coordinator lets the outside world see — events with payloads, signals,
repairs, store writes, timers and every public getter, per car. `python
scripts/golden.py gate` proves a change behaves identically: traces twice
(determinism), against the base's code with this tree's tests laid over it
(behaviour), and with `BAVARIANDATA_TWIN=<min>` — a second car repeating the
first one's input later — where car A's lines must not change (isolation). A
refactor PR carries the `refactor` label, which runs the gate in CI. Keep the
harness on the coordinator's public methods only (so the base can run it),
and give a new public method a probe in `trace.py` (`test_trace.py` fails
otherwise). A test that asserts something account-wide is `@pytest.mark.solo`.
What Home Assistant shows is the gate's other half, in `tests_ha/` as
snapshots: `test_surface.py` (every device, entity entry, state and service of
a three-car account) and `test_flow_snapshots.py` (every setup and Configure
step). Approve an intended change with `--snapshot-update` and read the diff.

**Every coordinator bug fix adds a scenario or a replay** that fails without
the fix — prove it by reverting the fix once. A known bug not yet fixed is
pinned with `xfail(strict=True)`, so the fix has to remove the marker. `python scripts/prove_fix.py <tests>` does
the revert-and-rerun.

**`tests_ha/` runs against a real Home Assistant** (`pytest-homeassistant-custom-component`,
Linux only): `bash scripts/test_ha.sh` re-runs itself in WSL. It covers what must import HA --
the config flow, setup/unload, platforms, services -- with BMW answered at `api.py`'s request
functions (see `tests_ha/README.md`). CI's *Home Assistant tests* job combines both suites'
coverage and gates it per module (`scripts/coverage_modules.py --gate`): Silver's `test-coverage`
rule wants >95 % of every module, and the README's coverage badge says so. The README claims
Platinum *self-assessed* (HA grades only core); its quality badges link to the wiki Reference's
"Code quality" section, which must stay true to `quality_scale.yaml`.

**Mutation testing:** `bash scripts/mutation.sh run <group>` (WSL) runs mutmut on
one group of the rules (`scripts/mutation.py`'s `GROUPS`; CI runs every group
weekly in `mutation.yml`): each module's share of planted bugs the tests catch
may not drop below `scripts/mutation_baseline.json`, and `--update` locks a rise in.

What keeps the rate up: `tests/test_*_exact.py` ask one step at a time with the value
on, just under and just over each limit; `test_recorded_*_days.py` snapshot whole days,
events, timers and debug log included (`day_record.py`); and the harness itself
(`car_state_check.py`) refuses a call that names no car, a field of the wrong type and a
malformed trip-log line. New rules in a mutated module need tests of the first kind.
