"""Tests for the cluster / descriptor / streaming-scope helpers.

Home Assistant-free: they validate that the cluster picker's data derivation is
total, stable and round-trips, so the scope selection can't silently drift from
the catalogue.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys
from types import SimpleNamespace

import pytest

from .conftest import load_module
from .conftest import sensor_source

_PKG = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "bavariandata"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, _PKG / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # so sibling standalone imports resolve
    spec.loader.exec_module(mod)
    return mod


_load("car_signals", "car_signals.py")
_META_MOD = _load("descriptor_metadata", "descriptor_metadata.py")
META = _META_MOD.DESCRIPTOR_META
SECTIONS = _META_MOD.SECTIONS
D = _load("descriptors", "descriptors.py")


def test_sections_cover_every_descriptor_section():
    used = {meta["section"] for meta in META.values()}
    assert used <= set(SECTIONS), "descriptor references an unknown section"
    # Every advertised cluster is actually used by at least one descriptor.
    assert set(SECTIONS) == used


def test_default_sections_are_relevant_and_ordered():
    defaults = D.default_sections()
    assert defaults, "expected some relevant clusters"
    # Only clusters carrying an enabled-by-default, streamable descriptor qualify.
    relevant = {m["section"] for m in META.values() if m["enabled_default"] and m["streamable"]}
    assert set(defaults) == relevant
    # Order follows the catalogue's section order.
    assert defaults == [s for s in SECTIONS if s in relevant]


def test_descriptors_for_sections_is_total_and_scoped():
    # Selecting every section, holding back neither filter, yields every descriptor.
    all_desc = D.descriptors_for_sections(
        SECTIONS, include_diagnostic=True, include_unstreamable=True
    )
    assert set(all_desc) == set(META)
    # Default excludes the diagnostic long tail *and* the non-streamable ones.
    relevant = D.descriptors_for_sections(SECTIONS)
    assert set(relevant) == {d for d, m in META.items() if m["enabled_default"] and m["streamable"]}
    assert set(relevant) < set(all_desc)


def test_descriptors_for_sections_omits_unstreamable():
    # BMW's catalogue marks descriptors it cannot put on the MQTT stream. Asking
    # for them would leave the coverage self-test reporting permanent gaps, so
    # every stream-facing caller must never see them.
    unstreamable = {d for d, m in META.items() if not m["streamable"]}
    assert unstreamable, "expected the catalogue to mark some as non-streamable"
    offered = set(D.descriptors_for_sections(SECTIONS, include_diagnostic=True))
    assert not (offered & unstreamable)
    # They are still real catalogue entries and still get entities.
    assert unstreamable < set(META)
    # ...and the escape hatch brings them back.
    with_all = set(
        D.descriptors_for_sections(SECTIONS, include_diagnostic=True, include_unstreamable=True)
    )
    assert unstreamable < with_all


def test_descriptors_are_partitioned_by_section():
    # A descriptor belongs to exactly one cluster, so per-section sets are disjoint
    # and their union (unfiltered) is the whole catalogue.
    seen: set[str] = set()
    for slug in SECTIONS:
        got = set(
            D.descriptors_for_sections([slug], include_diagnostic=True, include_unstreamable=True)
        )
        assert not (got & seen), f"{slug} overlaps another section"
        seen |= got
    assert seen == set(META)


# --- position as an opt-in sensor ------------------------------------------------

_SENSOR_SRC = sensor_source()


def test_opt_in_location_is_the_two_coordinates_only():
    lat, lon = sorted(D.OPT_IN_LOCATION_DESCRIPTORS)
    assert lat.endswith("currentLocation.latitude")
    assert lon.endswith("currentLocation.longitude")
    # Heading stays on the device tracker; nothing is in both sets.
    assert all(d.endswith("currentLocation.heading") for d in D.TRACKER_ONLY_LOCATION_DESCRIPTORS)
    assert not D.OPT_IN_LOCATION_DESCRIPTORS & D.TRACKER_ONLY_LOCATION_DESCRIPTORS
    assert (D.OPT_IN_LOCATION_DESCRIPTORS | D.TRACKER_ONLY_LOCATION_DESCRIPTORS) <= set(META)


def test_position_stays_in_the_stream_request():
    """The opt-in is the *entity's* registry default, never the metadata flag.

    ``enabled_default`` also selects what Data Selection and the stream ask BMW
    for (see ``descriptors_for_sections``); clearing it would stop the position
    streaming and break trips, charge zones and the device tracker.
    """

    requested = set(D.descriptors_for_sections(D.default_sections()))
    for descriptor in D.OPT_IN_LOCATION_DESCRIPTORS:
        assert META[descriptor]["enabled_default"] is True
        assert descriptor in requested


def test_sensor_platform_creates_the_coordinates_per_car_and_disabled():
    plan_module = load_module("sensor_plan")
    coordinator = SimpleNamespace(
        history=None,
        tyre_diagnosis={},
        get_state=lambda vin, descriptor: None,
        is_combustion_only=lambda vin: False,
    )
    made = []
    plan = plan_module.SensorPlan(
        coordinator, "entry", lambda wants, update: made.extend(wants) or list(wants)
    )
    # Per car, not per descriptor: a restored position is never a *new*
    # descriptor, so creation keyed on lat/lon arriving never fires. Any
    # descriptor of the car, and the startup walk over known cars, make them.
    plan.descriptor("VIN1", "vehicle.vehicle.speed")
    plan.known([], ["VIN2"], [])
    locations = {(w.vin, w.key) for w in made if w.kind == plan_module.LOCATION}
    assert locations == {
        (vin, descriptor)
        for vin in ("VIN1", "VIN2")
        for descriptor in D.OPT_IN_LOCATION_DESCRIPTORS
    }
    # And the generic path must not also mint them (duplicate unique_id).
    for descriptor in D.OPT_IN_LOCATION_DESCRIPTORS:
        plan.descriptor("VIN1", descriptor, assume_sensor=True)
    assert not [w for w in made if w.kind == plan_module.DESCRIPTOR]
    # Disabled through the entity's registry default (sensor.py imports Home
    # Assistant, so that half is read, not run).
    assert "_attr_entity_registry_enabled_default = False" in _SENSOR_SRC


def test_rest_answers_take_the_stream_shape_only_for_streamed_fields():
    door = "vehicle.cabin.door.row1.driver.isOpen"
    assert D.rest_as_streamed(door, "OPEN") is True
    assert D.rest_as_streamed(door, "CLOSED") is False
    assert D.rest_as_streamed(door, "INVALID") is None
    assert D.rest_as_streamed(door, False) is False
    ac = "vehicle.powertrain.electric.battery.charging.acLimit.isActive"
    assert D.rest_as_streamed(ac, "true") is True
    assert D.rest_as_streamed(ac, "False") is False
    # Never streamed: the entity was made from REST's own text.
    care = "vehicle.powertrain.electric.battery.charging.batteryCarePersisted.isActive"
    assert D.rest_as_streamed(care, "true") == "true"
    assert D.rest_as_streamed("vehicle.madeUp.field", "true") == "true"
    status = "vehicle.drivetrain.electricEngine.charging.status"
    assert D.rest_as_streamed(status, "CHARGINGACTIVE") == "CHARGINGACTIVE"


@pytest.mark.parametrize(
    "text, number",
    [("34271", 34271), ("34271.55", 34271.55), (" 80 ", 80), ("-5", -5), ("1e3", 1000.0)],
)
def test_a_rest_number_is_stored_as_a_number(text, number):
    for field in (
        "vehicle.vehicle.travelledDistance",  # streamed
        "vehicle.powertrain.electric.battery.stateOfHealth.displayed",  # REST only
    ):
        value = D.rest_as_streamed(field, text)
        assert value == number and type(value) is type(number)


@pytest.mark.parametrize("text", ["-", "", "INVALID", "nan", "inf", "1_000", "0x10", "1,5"])
def test_rest_text_that_is_no_plain_number_stays_text(text):
    assert D.rest_as_streamed("vehicle.vehicle.travelledDistance", text) == text


def test_only_a_catalogue_number_becomes_one():
    # An enum's tokens, a text field (an id keeps its leading zeros) and a
    # field the catalogue doesn't know keep REST's text.
    assert D.rest_as_streamed("vehicle.drivetrain.electricEngine.charging.status", "1") == "1"
    assert D.rest_as_streamed("vehicle.body.chargingPort.plugEventId", "0042") == "0042"
    assert D.rest_as_streamed("vehicle.madeUp.field", "12") == "12"
    assert D.is_numeric("vehicle.vehicle.travelledDistance")
    assert not D.is_numeric("vehicle.drivetrain.electricEngine.charging.status")


def test_open_closed_flags_are_streamed_and_documented_as_words():
    for descriptor in D.OPEN_CLOSED_FLAGS:
        meta = _META_MOD.DESCRIPTOR_META[descriptor]
        assert meta.get("streamable", True), descriptor
