"""The Configure paths the screen walks don't take: refusals and partial results.

``test_flow_snapshots.py`` pins what each screen shows; these assert what the
rarer outcomes do -- a picture only some cars get, a container reset BMW
breaks off half way, a fetch with no car to ask about, a sign-in BMW refuses.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bavariandata.const import DOMAIN
from custom_components.bavariandata.container import (
    KINDS,
    CardataContainerError,
    CardataContainerManager,
)
from custom_components.bavariandata.device_flow import CardataAuthError

from .conftest import PACKAGE, VIN, make_entry
from .test_flow_snapshots import UPHOLSTERY, VIN_B, _account, _configure, _submit, _Walk


async def _open(hass: HomeAssistant, entry, *path: str) -> dict:
    return await _configure(hass, entry, _Walk(), *path)


async def _send(hass: HomeAssistant, result: dict, user_input=None) -> dict:
    return await _submit(hass, _Walk(), result, user_input)


async def test_the_configurator_picture_is_saved_and_drawn_in_full(
    hass: HomeAssistant, no_bmw
) -> None:
    entry = await _account(hass, VIN)
    result = await _open(hass, entry, "action_fetch_image", "image_source")
    with (
        patch(f"{PACKAGE}.image.async_refresh_configurator_render", AsyncMock(return_value=None)),
        patch(f"{PACKAGE}.image.async_schedule_full_render") as full,
    ):
        result = await _send(hass, result, {"image_source": "configurator"})

    # Saved; the closing message says where the upholstery is now set.
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "configurator_saved")
    assert entry.options["image_source"] == "configurator"
    assert [call.args[2] for call in full.call_args_list] == [VIN]


async def test_with_the_configurator_vehicle_image_is_a_menu(hass: HomeAssistant, no_bmw) -> None:
    no_bmw["rest_bytes"].side_effect = None
    no_bmw["rest_bytes"].return_value = (b"\x89PNG-official", "image/png")
    entry = await _account(hass, VIN)
    hass.config_entries.async_update_entry(entry, options={"image_source": "configurator"})
    result = await _open(hass, entry, "action_fetch_image")
    assert (result["type"], result["step_id"]) == (FlowResultType.MENU, "vehicle_image")
    assert result["menu_options"] == ["image_source", "action_car_details", "action_upholstery"]

    result = await _send(hass, result, {"next_step_id": "image_source"})
    assert (result["step_id"], _default(result, "image_source")) == (
        "action_fetch_image",
        "configurator",
    )
    with patch(f"{PACKAGE}.options_cars.async_upholstery") as upholstery:
        result = await _send(hass, result, {"image_source": "official"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["image_source"] == "official"
    upholstery.assert_not_called()


async def test_resubmitting_the_configurator_closes_quietly(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    hass.config_entries.async_update_entry(entry, options={"image_source": "configurator"})
    result = await _open(hass, entry, "action_fetch_image", "image_source")
    with (
        patch(f"{PACKAGE}.image.async_refresh_configurator_render", AsyncMock(return_value=None)),
        patch(f"{PACKAGE}.image.async_schedule_full_render"),
    ):
        result = await _send(hass, result, {"image_source": "configurator"})

    # Already the configurator: no hint about Upholstery again.
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_a_car_the_configurator_cannot_draw_keeps_its_official_picture(
    hass: HomeAssistant, no_bmw
) -> None:
    entry = await _account(hass, VIN, VIN_B)
    result = await _open(hass, entry, "action_fetch_image", "image_source")
    render = AsyncMock(side_effect=lambda _hass, _runtime, vin, **_kw: vin == VIN_B and "unknown")
    with (
        patch(f"{PACKAGE}.image.async_refresh_configurator_render", render),
        patch(f"{PACKAGE}.image.async_schedule_full_render") as full,
        patch(f"{PACKAGE}.image.async_official_fallback", AsyncMock()) as fallback,
    ):
        result = await _send(hass, result, {"image_source": "configurator"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "configurator_partial"
    assert result["description_placeholders"] == {"vehicles": "iX1 xDrive30"}
    assert entry.options["image_source"] == "configurator"
    assert [call.args[3] for call in fallback.call_args_list] == [VIN_B]
    assert [call.args[2] for call in full.call_args_list] == [VIN]


def _offers(*models: str):
    """BMW's configurator listing ``UPHOLSTERY`` for the cars of ``models`` only."""

    async def offer(_session, raw, languages=(), home=None):
        return UPHOLSTERY if raw.get("modelName") in models else []

    return patch(f"{PACKAGE}.options_cars.async_upholstery", side_effect=offer)


def _default(result: dict, key: str):
    """The value a form shows in ``key`` before anything is touched."""

    return next(marker.default() for marker in result["data_schema"].schema if marker == key)


async def _configurator_account(hass: HomeAssistant, *vins: str, **options):
    """An account drawn by the configurator, whose cars BMW has described."""

    entry = await _account(hass, *vins)
    names = {VIN: "i5 eDrive40", VIN_B: "iX1 xDrive30"}
    metadata = entry.runtime_data.coordinator.device_metadata
    for vin in vins:
        metadata.setdefault(vin, {})["raw_data"] = {"vin": vin, "modelName": names[vin]}
    hass.config_entries.async_update_entry(
        entry, options={"image_source": "configurator", **options}
    )
    return entry


async def test_the_picked_upholstery_is_drawn_and_kept_for_the_car(
    hass: HomeAssistant, no_bmw
) -> None:
    entry = await _configurator_account(hass, VIN)
    render = AsyncMock(return_value=None)
    with (
        _offers("i5 eDrive40"),
        patch(f"{PACKAGE}.image.async_refresh_configurator_render", render),
        patch(f"{PACKAGE}.image.async_schedule_full_render") as full,
    ):
        # One car: no picker.
        result = await _open(hass, entry, "action_fetch_image", "action_upholstery")
        assert result["step_id"] == "action_upholstery"
        assert result["description_placeholders"] == {"vehicle": "i5 eDrive40"}
        assert _default(result, "configurator_upholstery") == "default"
        result = await _send(hass, result, {"configurator_upholstery": "FMAMU"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["image_source"] == "configurator"
    assert entry.options["vehicles"] == {VIN: {"configurator_upholstery": "FMAMU"}}
    # Drawn in it before it was saved, and drawn in full once saved.
    assert render.call_args.kwargs == {"full": False, "options": dict(entry.options)}
    assert [call.args[2] for call in full.call_args_list] == [VIN]


async def test_only_the_picked_car_is_asked_and_redrawn(hass: HomeAssistant, no_bmw) -> None:
    entry = await _configurator_account(hass, VIN, VIN_B)
    render = AsyncMock(return_value=None)
    with (
        _offers("i5 eDrive40", "iX1 xDrive30") as offer,
        patch(f"{PACKAGE}.image.async_refresh_configurator_render", render),
        patch(f"{PACKAGE}.image.async_schedule_full_render") as full,
    ):
        result = await _open(hass, entry, "action_fetch_image", "action_upholstery")
        assert result["step_id"] == "upholstery_vehicle"
        result = await _send(hass, result, {"vehicle": VIN_B})
        assert result["description_placeholders"] == {"vehicle": "iX1 xDrive30"}
        result = await _send(hass, result, {"configurator_upholstery": "FKHKC"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["vehicles"] == {VIN_B: {"configurator_upholstery": "FKHKC"}}
    assert offer.call_count == 1
    assert [call.args[2] for call in render.call_args_list] == [VIN_B]
    assert [call.args[2] for call in full.call_args_list] == [VIN_B]


async def test_the_upholstery_screen_shows_the_one_in_use(hass: HomeAssistant, no_bmw) -> None:
    own = {"bridge_enabled": True}
    entry = await _configurator_account(
        hass,
        VIN,
        VIN_B,
        vehicles={
            VIN: {**own, "configurator_upholstery": "FKHKC"},
            VIN_B: {"configurator_upholstery": "FGONE"},  # BMW no longer lists it
        },
    )
    with (
        _offers("i5 eDrive40", "iX1 xDrive30"),
        patch(f"{PACKAGE}.image.async_refresh_configurator_render", AsyncMock(return_value=None)),
        patch(f"{PACKAGE}.image.async_schedule_full_render"),
    ):
        result = await _open(hass, entry, "action_fetch_image", "action_upholstery")
        result = await _send(hass, result, {"vehicle": VIN})
        assert _default(result, "configurator_upholstery") == "FKHKC"
        result = await _send(hass, result, {"configurator_upholstery": "default"})
        assert result["type"] is FlowResultType.CREATE_ENTRY

        # A code BMW stopped listing would be drawn as BMW's default, so says so.
        result = await _open(hass, entry, "action_fetch_image", "action_upholstery")
        result = await _send(hass, result, {"vehicle": VIN_B})
        assert _default(result, "configurator_upholstery") == "default"

    # BMW's default leaves no upholstery behind; the car's other settings stay.
    assert entry.options["vehicles"] == {VIN: own, VIN_B: {"configurator_upholstery": "FGONE"}}


async def test_a_car_that_cannot_be_drawn_keeps_the_form_and_the_pick(
    hass: HomeAssistant, no_bmw
) -> None:
    entry = await _configurator_account(hass, VIN)
    with (
        _offers("i5 eDrive40") as offer,
        patch(
            f"{PACKAGE}.image.async_refresh_configurator_render",
            AsyncMock(side_effect=["unavailable", None]),
        ),
        patch(f"{PACKAGE}.image.async_schedule_full_render"),
    ):
        result = await _open(hass, entry, "action_fetch_image", "action_upholstery")
        result = await _send(hass, result, {"configurator_upholstery": "FMAMU"})
        assert result["errors"] == {"configurator_upholstery": "configurator_unavailable"}
        assert _default(result, "configurator_upholstery") == "FMAMU"
        assert "vehicles" not in entry.options
        result = await _send(hass, result, {"configurator_upholstery": "FMAMU"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["vehicles"] == {VIN: {"configurator_upholstery": "FMAMU"}}
    # BMW's list was asked for once, not again for the retry.
    assert offer.call_count == 1


async def test_a_change_made_meanwhile_is_kept(hass: HomeAssistant, no_bmw) -> None:
    entry = await _configurator_account(hass, VIN)
    with (
        _offers("i5 eDrive40"),
        patch(f"{PACKAGE}.image.async_refresh_configurator_render", AsyncMock(return_value=None)),
        patch(f"{PACKAGE}.image.async_schedule_full_render"),
    ):
        result = await _open(hass, entry, "action_fetch_image", "action_upholstery")
        # Another dialog saves something while this one is open.
        hass.config_entries.async_update_entry(entry, options={**entry.options, "debug_log": True})
        result = await _send(hass, result, {"configurator_upholstery": "FMAMU"})

    assert entry.options["debug_log"] is True
    assert entry.options["vehicles"] == {VIN: {"configurator_upholstery": "FMAMU"}}


async def test_a_car_bmw_lists_no_upholstery_for_says_so(hass: HomeAssistant, no_bmw) -> None:
    entry = await _configurator_account(hass, VIN)
    with _offers():
        result = await _open(hass, entry, "action_fetch_image", "action_upholstery")

    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "upholstery_none")
    assert result["description_placeholders"] == {"vehicle": "i5 eDrive40"}


async def test_upholstery_needs_a_running_account(hass: HomeAssistant, no_bmw) -> None:
    entry = await _configurator_account(hass, VIN)
    result = await _open(hass, entry, "action_fetch_image")
    await hass.config_entries.async_unload(entry.entry_id)
    result = await _send(hass, result, {"next_step_id": "action_upholstery"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "runtime_missing")


async def test_upholstery_needs_a_car(hass: HomeAssistant, no_bmw) -> None:
    entry = await _configurator_account(hass)
    result = await _open(hass, entry, "action_fetch_image", "action_upholstery")
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "no_vins")


async def test_a_picture_needs_a_car(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass)
    result = await _open(hass, entry, "action_fetch_image", "image_source")
    result = await _send(hass, result, {"image_source": "official"})

    assert result["errors"] == {"base": "no_vins"}
    assert "image_source" not in entry.options


async def test_a_refused_container_reset_keeps_the_old_container(
    hass: HomeAssistant, no_bmw
) -> None:
    entry = await _account(hass, VIN)
    (full,) = KINDS
    hass.config_entries.async_update_entry(entry, data={**entry.data, full.id_key: "old"})
    result = await _open(hass, entry, "connection", "action_reset_container")
    with (
        patch.object(entry.runtime_data.tokens, "access_token", AsyncMock(return_value="a")),
        patch.object(
            CardataContainerManager,
            "async_reset_hv_container",
            AsyncMock(side_effect=CardataContainerError("BMW said no")),
        ),
    ):
        result = await _send(hass, result, {})

    assert result["errors"] == {"base": "reset_failed"}
    assert result["description_placeholders"] == {"error": "BMW said no"}
    assert entry.data[full.id_key] == "old"


async def test_a_container_reset_keeps_tokens_renewed_while_it_ran(
    hass: HomeAssistant, no_bmw
) -> None:
    """Review R2: the reset wrote back a copy of the entry from before it began."""

    entry = await _account(hass, VIN)
    (full,) = KINDS
    result = await _open(hass, entry, "connection", "action_reset_container")

    async def reset(_manager) -> str:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "access_token": "renewed-meanwhile"}
        )
        return "new-container"

    with patch.object(CardataContainerManager, "async_reset_hv_container", reset):
        await _send(hass, result, {})

    assert entry.data[full.id_key] == "new-container"
    assert entry.data["access_token"] == "renewed-meanwhile"


async def test_fetches_need_a_car(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass)
    for path in (("fetch_now", "action_fetch_basic"), ("fetch_now", "action_fetch_tyre")):
        result = await _open(hass, entry, *path)
        assert result["errors"] == {"base": "no_vins"}, path


async def test_fetches_need_a_running_account(hass: HomeAssistant, no_bmw) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    for action in ("action_fetch_mappings", "action_fetch_telematic"):
        result = await _open(hass, entry, "fetch_now", action)
        assert result["errors"] == {"base": "runtime_missing"}, action


async def test_a_fetch_bmw_answers_closes_the_dialog(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN, VIN_B)
    result = await _open(hass, entry, "fetch_now", "action_fetch_tyre")
    asked: list[str] = []

    async def answered(call: ServiceCall) -> None:
        asked.append(call.data["vin"])

    hass.services.async_register(DOMAIN, "fetch_tyre_diagnosis", answered)
    result = await _send(hass, result, {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert asked == sorted([VIN, VIN_B])


async def test_a_sign_in_bmw_refuses_says_why(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    result = await _open(hass, entry, "connection", "action_reauth")
    with patch(
        f"{PACKAGE}.config_flow.request_device_code",
        AsyncMock(side_effect=CardataAuthError("client unknown")),
    ):
        result = await _send(hass, result, {})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_device_code_failed"
    assert result["description_placeholders"] == {"error": "client unknown"}
    assert entry.data["client_id"] == "client-1"
    assert not entry.runtime_data.reauth.in_progress


async def test_a_failed_sign_in_leaves_the_gates_own_flow_alone(
    hass: HomeAssistant, no_bmw
) -> None:
    # The gate waits on a reauth flow it opened; one the user starts from
    # Configure that BMW refuses must not make it forget that one.
    entry = await _account(hass, VIN)
    gate = entry.runtime_data.reauth
    gate.flow_id, gate.in_progress = "the-gates-flow", True
    result = await _open(hass, entry, "connection", "action_reauth")
    with patch(
        f"{PACKAGE}.config_flow.request_device_code",
        AsyncMock(side_effect=CardataAuthError("client unknown")),
    ):
        result = await _send(hass, result, {})

    assert result["reason"] == "reauth_device_code_failed"
    assert gate.flow_id == "the-gates-flow"


# --- Your car -> Car details (#381, #240) --------------------------------------

SIZE = "vehicle.drivetrain.batteryManagement.batterySizeMax"
LEVEL = "vehicle.drivetrain.fuelSystem.level"


async def _stream(hass: HomeAssistant, entry, vin: str, **values) -> None:
    data = {
        descriptor: {"value": value, "unit": None, "timestamp": "2026-11-29T08:00:00Z"}
        for descriptor, value in values.items()
    }
    await entry.runtime_data.coordinator.async_handle_message({"vin": vin, "data": data})
    await hass.async_block_till_done()


def _fields(result: dict) -> list[str]:
    return [str(marker) for marker in result["data_schema"].schema]


async def test_car_details_ask_only_what_applies_to_the_car(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    await _stream(hass, entry, VIN, **{SIZE: 0.0})
    result = await _open(hass, entry, "action_fetch_image", "action_car_details")
    # A battery car that sends 0 for its size: the battery only, no tank.
    assert (result["step_id"], _fields(result)) == ("action_car_details", ["battery_nominal_kwh"])
    result = await _send(hass, result, {"battery_nominal_kwh": 81.2})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["vehicles"][VIN] == {"battery_nominal_kwh": 81.2}
    coordinator = entry.runtime_data.coordinator
    assert coordinator.battery_nominal_kwh(VIN) == 81.2

    # It turns out a hybrid, and now sends its size: both are asked, and the
    # owner's battery size still wins over the car's (#472).
    await _stream(hass, entry, VIN, **{SIZE: 19.4, LEVEL: 40})
    result = await _open(hass, entry, "action_fetch_image", "action_car_details")
    assert _fields(result) == ["battery_nominal_kwh", "fuel_tank_l"]
    await _send(hass, result, {"battery_nominal_kwh": 81.2, "fuel_tank_l": 60})
    assert entry.options["vehicles"][VIN] == {"battery_nominal_kwh": 81.2, "fuel_tank_l": 60.0}
    assert coordinator.battery_nominal_kwh(VIN) == 81.2


async def test_car_details_fill_in_the_cars_own_size(hass: HomeAssistant, no_bmw) -> None:
    """#472: the car's size is shown, kept only when changed, and back when emptied."""

    entry = await _account(hass, VIN)
    entry.runtime_data.coordinator.apply_basic_data(
        VIN, {"driveTrain": "BEV", "modelName": "i3s 120", "brand": "BMW"}
    )
    await _stream(hass, entry, VIN, **{SIZE: 36.7})
    coordinator = entry.runtime_data.coordinator
    result = await _open(hass, entry, "action_fetch_image", "action_car_details")
    (marker,) = result["data_schema"].schema
    assert marker.description == {"suggested_value": 36.7}
    # Submit untouched: the car's own size, nothing stored.
    await _send(hass, result, {"battery_nominal_kwh": 36.7})
    assert "vehicles" not in entry.options

    result = await _open(hass, entry, "action_fetch_image", "action_car_details")
    await _send(hass, result, {"battery_nominal_kwh": 37.9})
    assert entry.options["vehicles"][VIN] == {"battery_nominal_kwh": 37.9}
    assert coordinator.battery_nominal_kwh(VIN) == 37.9

    result = await _open(hass, entry, "action_fetch_image", "action_car_details")
    (marker,) = result["data_schema"].schema
    assert marker.description == {"suggested_value": 37.9}
    await _send(hass, result, {})
    assert "vehicles" not in entry.options
    assert coordinator.battery_nominal_kwh(VIN) == 36.7


async def test_car_details_without_a_car_or_a_running_account(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass)
    result = await _open(hass, entry, "action_fetch_image", "action_car_details")
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "no_vins")

    # The account stops while the menu is open.
    result = await _open(hass, entry, "action_fetch_image")
    await hass.config_entries.async_unload(entry.entry_id)
    result = await _send(hass, result, {"next_step_id": "action_car_details"})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "runtime_missing")


async def test_car_details_pick_the_car_first_with_two(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN, VIN_B)
    result = await _open(hass, entry, "action_fetch_image", "action_car_details")
    assert result["step_id"] == "car_details_vehicle"
    result = await _send(hass, result, {"vehicle": VIN_B})
    assert result["step_id"] == "action_car_details"
    await _send(hass, result, {})
    # Nothing entered: nothing stored.
    assert "vehicles" not in entry.options


# --- the account's home zone (#382) --------------------------------------------


async def test_the_home_zone_is_set_on_trips_and_applies_at_once(
    hass: HomeAssistant, no_bmw
) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(
        hass,
        "zone",
        {"zone": [{"name": "Cottage", "latitude": 52.37, "longitude": 4.89, "radius": 100}]},
    )
    entry = await _account(hass, VIN)
    result = await _open(hass, entry, "action_trips")
    assert _default(result, "home_zone") == "zone.home"
    assert _fields(result)[0] == "home_zone"
    result = await _send(hass, result, {"home_zone": "zone.cottage"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["home_zone"] == "zone.cottage"
    coordinator = entry.runtime_data.coordinator
    assert coordinator.home_zone_name() == "Cottage"
    assert coordinator.places.zone_name(52.37, 4.89) == "Cottage"


async def test_the_bridge_is_saved_before_its_evcc_snippet_is_shown(
    hass: HomeAssistant, no_bmw
) -> None:
    """Review F1: closing the snippet with X left the bridge unsaved.

    It was already publishing, and the next restart switched it off again.
    """

    from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: PLC0415

    entry = await _account(hass, VIN)
    MockConfigEntry(domain="mqtt").add_to_hass(hass)
    with patch(f"{PACKAGE}.bridge.VehicleBridge.async_publish_all", new_callable=AsyncMock):
        result = await _open(hass, entry, "share_live_data", "action_evcc_bridge")
        result = await _send(hass, result, {"bridge_enabled": True, "bridge_retain": False})

    assert result["step_id"] == "evcc_snippet"
    # The dialog is left open here, as a user closing it with X leaves it.
    from custom_components.bavariandata.evcc import BridgeConfig  # noqa: PLC0415

    assert BridgeConfig.from_options(entry.options).any_enabled


_COSTS = {
    "price_currency": "EUR",
    "charging_loss_percent": 0,
    "history_retain_months": 24,
    "statistics_import": False,
    "charge_locations": False,
}


async def test_a_cleared_price_does_not_block_the_next_save(hass: HomeAssistant, no_bmw) -> None:
    """Review F2: the cleared price stayed, refilled the form, and refused it."""

    entry = await _account(hass, VIN)
    result = await _open(hass, entry, "action_charging_costs")
    await _send(hass, result, {**_COSTS, "price_mode": "fixed", "price_fixed": 0.30})

    # The price cleared and the source set to None: HA submits no price at all.
    result = await _open(hass, entry, "action_charging_costs")
    await _send(hass, result, {**_COSTS, "price_mode": "none"})
    assert entry.options.get("price_fixed") is None

    # The next visit's form has no price to refill, so a change elsewhere saves.
    result = await _open(hass, entry, "action_charging_costs")
    result = await _send(hass, result, {**_COSTS, "price_mode": "none", "charging_loss_percent": 5})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_a_removed_power_meter_is_no_longer_read(hass: HomeAssistant, no_bmw) -> None:
    """Review F3: PV, grid and battery meters could not be removed."""

    entry = await _account(hass, VIN)
    result = await _open(hass, entry, "action_energy_sources")
    await _send(
        hass,
        result,
        {
            "pv_power_entity": "sensor.pv",
            "grid_power_entity": "sensor.grid",
            "battery_power_entity": "sensor.battery",
            "battery_power_invert": False,
        },
    )
    result = await _open(hass, entry, "action_energy_sources")
    await _send(hass, result, {"battery_power_invert": False})

    for key in ("pv_power_entity", "grid_power_entity", "battery_power_entity"):
        assert entry.options.get(key) is None, key
    assert entry.runtime_data.coordinator.pricing.pv_power_entity is None


async def test_clearing_the_tariff_removes_the_cost_sensors(hass: HomeAssistant, no_bmw) -> None:
    """Chris's call on E4: no tariff, no cost sensor (they never come without one)."""

    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

    entry = await _account(hass, VIN)
    registry = er.async_get(hass)
    for suffix in ("charging_cost_month", "charging_energy_month"):
        registry.async_get_or_create("sensor", DOMAIN, f"{VIN}_{suffix}", config_entry=entry)
    result = await _open(hass, entry, "action_charging_costs")
    await _send(hass, result, {**_COSTS, "price_mode": "fixed", "price_fixed": 0.30})
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{VIN}_charging_cost_month")

    result = await _open(hass, entry, "action_charging_costs")
    await _send(hass, result, {**_COSTS, "price_mode": "none"})

    assert not registry.async_get_entity_id("sensor", DOMAIN, f"{VIN}_charging_cost_month")
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{VIN}_charging_energy_month")


async def test_a_car_added_later_is_not_published(hass: HomeAssistant, no_bmw) -> None:
    """Chris's call (review §6): the one car's switch is its own, not the account's."""

    from custom_components.bavariandata.evcc import BridgeConfig  # noqa: PLC0415

    entry = await _account(hass, VIN)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "bridge_enabled": True})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    config = BridgeConfig.from_options(entry.options)
    assert "bridge_enabled" not in entry.options, "moved onto the car"
    assert config.publishes(VIN)
    assert not config.publishes("WBANEWCAR00000001")


async def test_a_car_that_has_not_streamed_since_the_restart_is_still_offered(
    hass: HomeAssistant, no_bmw
) -> None:
    """Review F7: Configure counted only the cars heard from since the restart.

    With the second car silent, a two-car account looked like a one-car one:
    no picker, and its settings written to the account-wide keys.
    """

    entry = make_entry(
        vehicle_metadata={
            VIN: {"modelName": "i5 eDrive40", "brand": "BMW"},
            VIN_B: {"modelName": "iX1 xDrive30", "brand": "BMW"},
        }
    )
    from .conftest import set_up

    await set_up(hass, entry)
    assert VIN_B not in entry.runtime_data.coordinator.data

    result = await _open(hass, entry, "action_charging_costs")

    assert result["type"] is FlowResultType.FORM
    (field,) = result["data_schema"].schema
    assert str(field) == "vehicle"
    options = result["data_schema"].schema[field].config["options"]
    assert {option["value"] for option in options} == {VIN, VIN_B}
