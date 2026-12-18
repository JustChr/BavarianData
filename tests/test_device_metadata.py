"""The device registry fields built from BMW's basic data.

Home Assistant takes text only for a device's name, model, versions and serial
number: from 2026.10 anything else is reported as a deprecation, and from
2026.12 it breaks. BMW's basic data is not typed, so every field is made text.
"""

from __future__ import annotations

from .harness import VIN, CoordinatorHarness

REGISTRY_FIELDS = ("name", "manufacturer", "model", "sw_version", "hw_version", "serial_number")


def test_untyped_basic_data_reaches_the_registry_as_text() -> None:
    with CoordinatorHarness() as h:
        metadata = h.coordinator.apply_basic_data(
            VIN, {"modelName": 5, "brand": "BMW", "puStep": 723, "headUnit": 60}
        )

    for field in REGISTRY_FIELDS:
        assert isinstance(metadata[field], str), field
    assert metadata["sw_version"] == "723"
    assert metadata["name"] == "5"


def test_text_basic_data_is_left_as_it_is() -> None:
    with CoordinatorHarness() as h:
        metadata = h.coordinator.apply_basic_data(
            VIN,
            {
                "modelName": "i5 eDrive40",
                "puStep": "0723",
                "bodyType": "Touring",
                "headUnit": "MGU_02_L",
            },
        )

    assert metadata["model"] == "i5 eDrive40"
    assert metadata["sw_version"] == "0723"
    assert metadata["hw_version"] == "MGU_02_L"


def test_the_older_spelling_of_paint_and_options_reaches_the_attributes() -> None:
    # A 2021 X3 sends ``colourCodeRAW`` and ``saList`` (#277).
    with CoordinatorHarness() as h:
        metadata = h.coordinator.apply_basic_data(
            VIN, {"modelName": "iX3", "colourCodeRAW": "A90", "saList": "01VE,02PA"}
        )

    assert metadata["extra_attributes"]["color"] == "A90"
    assert metadata["extra_attributes"]["special_equipment_codes"] == "01VE,02PA"


def test_a_car_without_a_model_is_never_named_by_its_vin() -> None:
    """Review C5: the VIN as the car's name reached diagnostics and repair texts.

    The device itself still needs a name and gets the VIN; the name readers
    and the model attribute get nothing, and use their own fallbacks.
    """

    with CoordinatorHarness() as h:
        metadata = h.coordinator.apply_basic_data(VIN, {"brand": "BMW", "puStep": "0723"})
        names = dict(h.coordinator.names)

    assert metadata["name"] == VIN
    assert VIN not in names
    assert metadata["extra_attributes"]["model_name"] is None


GOOD_TYRES = {
    "passengerCar": {
        "mountedTyres": {
            "aggregatedQualityStatus": {"qualityStatus": "GOOD", "label": "Zustand"},
            "frontLeft": {"tyreWear": {"status": "OK", "statusColor": "GREEN"}},
        }
    }
}
TYRES_DOWN = {"errors": [{"type": "UPSTREAM", "message": "Service unavailable"}]}


def test_a_tyre_answer_of_errors_alone_keeps_the_last_good_diagnosis() -> None:
    """Review H4: BMW's outage answer emptied the wheels, and was stored.

    The sensors read unknown for a day, and the store dated the outage as the
    newest diagnosis.
    """

    with CoordinatorHarness() as h:
        h.tyres(GOOD_TYRES, minute=1)
        good = dict(h.coordinator.tyre_diagnosis[VIN])
        h.tyres(TYRES_DOWN, minute=60)
        now = h.coordinator.tyre_diagnosis[VIN]
        stamp = h.coordinator.tyre_store.fetched_at(VIN)

    assert now["wheels"] == good["wheels"]
    assert now["aggregated_status"] == "GOOD"
    assert now["errors"] == ["Service unavailable"]
    assert stamp == good["fetched_at"]
