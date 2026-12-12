"""Where a car is: one list of position fields, and every reader of it.

Review C4 found the position spelled out in three places, one of which (the
shared stream) forgot the trip segment's end and published where the car
parked. ``car_signals`` now names the position once: ``POSITION_SOURCES``
(what the places and the tracker read) and ``POSITION_PREFIXES`` (what the
shared stream holds back). These tests keep it that way -- a module that
spells a coordinate field again is the next sibling to drift.
"""

from __future__ import annotations

import pathlib
import re

from .conftest import load_module

car_signals = load_module("car_signals")
descriptors = load_module("descriptors")
stream_share = load_module("stream_share")

_PKG = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "bavariandata"
# The generator's output lists every catalogue field; it is data, not a reader.
_GENERATED = {"descriptor_metadata.py"}
_COORDINATE = re.compile(r"\.(?:latitude|longitude)\"")


def test_only_car_signals_spells_a_coordinate_field() -> None:
    spelled = {
        str(path.relative_to(_PKG))
        for path in _PKG.rglob("*.py")
        if "__pycache__" not in path.parts
        and path.name not in _GENERATED
        and _COORDINATE.search(path.read_text(encoding="utf-8"))
    }

    assert spelled == {"car_signals.py"}


def test_every_position_source_is_held_back_from_the_shared_stream() -> None:
    for pair in car_signals.POSITION_SOURCES:
        for descriptor in pair:
            assert stream_share.is_position(descriptor), descriptor


def test_the_live_fix_comes_first_and_each_source_is_a_pair() -> None:
    sources = car_signals.POSITION_SOURCES

    assert sources[0] == (car_signals.DESC_GPS_LAT, car_signals.DESC_GPS_LON)
    for latitude, longitude in sources:
        assert latitude.endswith(".latitude")
        assert longitude.endswith(".longitude")
        assert latitude.removesuffix("latitude") == longitude.removesuffix("longitude")


def test_the_position_sensors_are_the_live_fixs_own_fields() -> None:
    live = car_signals.DESC_GPS_LAT.removesuffix("latitude")

    assert descriptors.OPT_IN_LOCATION_DESCRIPTORS == set(car_signals.POSITION_SOURCES[0])
    for descriptor in descriptors.TRACKER_ONLY_LOCATION_DESCRIPTORS:
        assert descriptor.startswith(live)
        assert stream_share.is_position(descriptor)
