"""The live instance's entity-state and log checks, on made-up states.

``scripts/live_checks.py`` proves a beta on the maintainer's Home Assistant;
these pin what its state and foreign-log checks call a finding, so a check
that never fires (or always does) shows up here instead of on the live run.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "live_checks.py"
_spec = importlib.util.spec_from_file_location("live_checks", _PATH)
live = importlib.util.module_from_spec(_spec)
sys.modules["live_checks"] = live
_spec.loader.exec_module(live)

TRIP_TIME = "vehicle.trip.segment.end.time"
PROFILE = "vehicle.drivetrain.electricEngine.charging.profile.mode"
GROUPED = {"cluster": "status", "category": "Charging EV"}


def _state(descriptor, value, entity_id="sensor.car_field", **attributes):
    return {
        "entity_id": entity_id,
        "state": value,
        "attributes": {"descriptor": descriptor, **attributes},
    }


def _run(check, *args):
    report = live.Report()
    check(report, *args)
    return {name: (level, detail) for level, name, detail in report.lines}


def _failing(results):
    return {name: detail for name, (level, detail) in results.items() if level != "PASS"}


def test_healthy_states_pass_every_check() -> None:
    states = [
        _state(TRIP_TIME, "2026-12-03T11:18:41+00:00", device_class="timestamp", **GROUPED),
        _state(PROFILE, "immediate_charging", options=["immediate_charging"], **GROUPED),
        _state("vehicle.vehicle.travelledDistance", "1796", unit_of_measurement="km", **GROUPED),
        # A derived sensor has no BMW cluster, by design.
        _state("soc_estimate", "52.0"),
        # Not ours: no descriptor.
        {"entity_id": "sensor.other", "state": "1796296721", "attributes": {}},
        _state(TRIP_TIME, "unavailable"),
    ]
    assert _failing(_run(live.check_states, states)) == {}


def test_unix_seconds_shown_as_a_number_fail() -> None:
    """D#433: the last trip time showed 1796296721."""

    results = _failing(_run(live.check_states, [_state(TRIP_TIME, "1796296721", **GROUPED)]))
    assert results == {"states: no Unix time shown as a bare number": f"{TRIP_TIME} = 1796296721"}


def test_milliseconds_count_too_but_a_number_with_a_unit_does_not() -> None:
    states = [
        _state(TRIP_TIME, "1796296721000", **GROUPED),
        _state(
            "vehicle.vehicle.travelledDistance", "1796296721", unit_of_measurement="km", **GROUPED
        ),
    ]
    found = _failing(_run(live.check_states, states))
    assert list(found) == ["states: no Unix time shown as a bare number"]
    assert "travelledDistance" not in found["states: no Unix time shown as a bare number"]


def test_a_raw_bmw_token_warns() -> None:
    """The i5's charging profile showed IMMEDIATE_CHARGING untranslated."""

    results = _run(live.check_states, [_state(PROFILE, "IMMEDIATE_CHARGING", **GROUPED)])
    assert results["states: no raw BMW token left untranslated"][0] == "WARN"


def test_a_broken_timestamp_an_unknown_option_and_a_lost_cluster_fail() -> None:
    states = [
        _state(TRIP_TIME, "yesterday", device_class="timestamp", **GROUPED),
        _state(PROFILE, "boost", options=["immediate_charging"], **GROUPED),
        _state("vehicle.cabin.door.status", "locked"),
    ]
    assert set(_failing(_run(live.check_states, states))) == {
        "states: every timestamp reads as a date",
        "states: every enum state is one of its options",
        "states: every BMW field has its cluster and category",
    }


def test_home_assistant_warnings_about_our_entities_are_found() -> None:
    states = [_state(TRIP_TIME, "x", entity_id="sensor.wbatest0000000001_trip_time")]
    log = "\n".join(
        [
            "2026-12-04 12:58:08 WARNING (SyncWorker_0) [homeassistant.loader] We found a "
            "custom integration bavariandata which has not been tested",
            "2026-12-04 13:00:00 WARNING (MainThread) [homeassistant.helpers.entity] Updating "
            "state for sensor.wbatest0000000001_trip_time took 0.6 seconds",
            "2026-12-04 13:00:01 WARNING (MainThread) [homeassistant.helpers.entity] Updating "
            "state for sensor.someone_else took 0.6 seconds",
            "2026-12-04 13:00:02 ERROR (MainThread) [custom_components.bavariandata.stream] ours",
            "2026-12-04 13:00:03 INFO (MainThread) [homeassistant.setup] bavariandata set up",
        ]
    )
    level, detail = _run(live.check_foreign_log, log, states)[
        "error log: nothing from Home Assistant about our entities"
    ]
    assert level == "WARN"
    assert "took 0.6" in detail and "someone_else" not in detail
    # The VIN in the entity id is masked before the line is printed.
    assert "WBATEST0000000001".lower() not in detail.lower()


def test_a_clean_log_passes() -> None:
    log = "2026-12-04 12:58:08 WARNING (SyncWorker_0) [homeassistant.loader] bavariandata"
    level, _ = _run(live.check_foreign_log, log, [])[
        "error log: nothing from Home Assistant about our entities"
    ]
    assert level == "PASS"
