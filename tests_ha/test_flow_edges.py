"""The setup and Configure paths the snapshot walks leave out.

``test_flow_snapshots.py`` pins every screen; these assert the rarer turns a
flow can take -- BMW refusing a code after the activator reported, the guided
path re-adding an account, a helper page without a known URL, a flow closed
mid-wait, the evcc bridge switched off car by car, a mileage with no car --
so Bronze's ``config-flow-test-coverage`` holds for every line of the flows.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.network import NoURLAvailableError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bavariandata.const import DOMAIN
from custom_components.bavariandata.device_flow import CardataAuthError
from custom_components.bavariandata.flow_activator import (
    _ONBOARDING_STORE,
    _handle_onboarding_webhook,
)
from custom_components.bavariandata.onboarding import REPORT_ACK

from .conftest import PACKAGE, VIN
from .test_config_flow import CLIENT_ID
from .test_flow_snapshots import (
    ACTIVATED,
    VIN_B,
    _account,
    _configure,
    _released,
    _start,
    _step,
    _submit,
    _token,
    _Walk,
)
from . import test_flow_snapshots as walks

# The walks' fixtures, asked for here by name.
bmw_auth = walks.bmw_auth
device_flow = walks.device_flow
https = walks.https

BRIDGE = f"{PACKAGE}.bridge.VehicleBridge"


# --- Setup ------------------------------------------------------------------------


async def test_a_code_bmw_refuses_after_the_activator_reported_can_be_retried(
    hass: HomeAssistant, https, bmw_auth, hass_client_no_auth
) -> None:
    client = await hass_client_no_auth()
    result = await _start(hass, _Walk(), "guided")
    await client.post(f"/api/webhook/{_token(result)}", data=ACTIVATED)
    await hass.async_block_till_done()
    bmw_auth.device_code.side_effect = CardataAuthError("refused")

    result = await _step(hass, _Walk(), result)

    assert result["step_id"] == "authorize_failed"
    assert "refused" in result["description_placeholders"]["error"]


async def test_a_failed_client_id_does_not_take_its_entry_to_the_next_one(
    hass: HomeAssistant, bmw_auth
) -> None:
    """Review F4: the entry an earlier client id matched stayed picked.

    Its device code failed; the client id typed next belongs to another
    account, whose tokens were merged into the first one's entry.
    """

    other = "99999999-8888-7777-6666-555555555555"
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=other, data={"client_id": other, "gcid": "gcid-other"}
    )
    entry.add_to_hass(hass)
    result = await _start(hass, _Walk(), "manual")
    bmw_auth.device_code.side_effect = CardataAuthError("refused")
    result = await _step(hass, _Walk(), result, {"client_id": other})
    bmw_auth.device_code.side_effect = None
    result = await _step(hass, _Walk(), result, {"client_id": CLIENT_ID})
    await _released(hass, bmw_auth)
    await _step(hass, _Walk(), result)

    assert entry.data == {"client_id": other, "gcid": "gcid-other"}


async def test_only_this_setups_webhook_answers_with_what_the_activator_looks_for(
    hass: HomeAssistant, https, bmw_auth, hass_client_no_auth
) -> None:
    # A bookmark kept from an earlier setup reports to a webhook that is gone;
    # Home Assistant answers that with a 200 too, so the activator tells the two
    # apart by REPORT_ACK alone (#293).
    client = await hass_client_no_auth()
    result = await _start(hass, _Walk(), "guided")

    heard = await client.post(f"/api/webhook/{_token(result)}", data=ACTIVATED)
    gone = await client.post("/api/webhook/an-earlier-setup", data=ACTIVATED)

    assert (await heard.text()).startswith(REPORT_ACK)
    assert gone.status == 200
    assert not (await gone.text()).startswith(REPORT_ACK)


async def test_the_guided_path_re_adds_an_account_with_what_it_activated(
    hass: HomeAssistant, bmw_auth
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=CLIENT_ID,
        data={
            "client_id": CLIENT_ID,
            "gcid": "gcid-1",
            "keep": True,
            "stream_sections": ["contract", "electric"],
        },
    )
    entry.add_to_hass(hass)
    result = await _start(hass, _Walk(), "guided")
    result = await _step(hass, _Walk(), result, {"result": ACTIVATED})
    await _released(hass, bmw_auth)
    result = await _step(hass, _Walk(), result)

    assert result["type"] is FlowResultType.ABORT
    assert entry.data["mapped_vehicle_id"] == "abcdef1234567890"
    # The defaults it activated, and what was chosen before (review F5: the
    # defaults replaced it), in the catalogue's order.
    assert entry.data["stream_sections"] == [
        "electric",
        "status",
        "events",
        "tire",
        "basic",
        "usage",
        "contract",
    ]
    assert entry.data["keep"] is True


async def test_without_a_known_url_the_helper_page_link_is_relative(
    hass: HomeAssistant, bmw_auth
) -> None:
    with patch(f"{PACKAGE}.flow_activator.get_url", side_effect=NoURLAvailableError):
        result = await _start(hass, _Walk(), "guided")

    assert f"/{DOMAIN}/onboarding?token=" in result["description_placeholders"]["link_open"]


async def test_a_report_for_no_waiting_flow_is_turned_away(hass: HomeAssistant) -> None:
    response = await _handle_onboarding_webhook(hass, "nobody-waits", None)

    assert response.status == 404


async def test_closing_a_flow_mid_wait_stops_the_wait_and_the_webhook(
    hass: HomeAssistant, https, bmw_auth
) -> None:
    result = await _start(hass, _Walk(), "guided")
    token = _token(result)
    wait = hass.config_entries.flow._progress[result["flow_id"]]._onboarding_wait_task

    hass.config_entries.flow.async_abort(result["flow_id"])
    await hass.async_block_till_done()

    assert wait.cancelled()
    assert token not in hass.data.get(DOMAIN, {}).get(_ONBOARDING_STORE, {})


# --- Configure --------------------------------------------------------------------


async def test_streamed_data_without_a_report_in_time_offers_the_paste(
    hass: HomeAssistant, https, no_bmw
) -> None:
    entry = await _account(hass, VIN)
    with patch(f"{PACKAGE}.flow_activator.ONBOARDING_WAIT_TIMEOUT", 0):
        result = await _configure(hass, entry, _Walk(), "action_select_clusters")
        result = await _submit(hass, _Walk(), result, {"sections": ["electric"]})
        await hass.async_block_till_done()
        result = await _submit(hass, _Walk(), result)

    assert result["step_id"] == "activate_stream_paste"


async def test_charging_costs_with_statistics_rebuild_them(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    result = await _configure(hass, entry, _Walk(), "action_charging_costs")
    with patch.object(entry.runtime_data.statistics, "async_publish", AsyncMock()) as publish:
        result = await _submit(
            hass,
            _Walk(),
            result,
            {
                "price_mode": "none",
                "price_currency": "EUR",
                "charging_loss_percent": 0,
                "history_retain_months": 0,
                "statistics_import": True,
                "charge_locations": False,
            },
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    publish.assert_awaited_once_with(force=True)


async def _bridge_for(
    hass: HomeAssistant, entry, vin: str, enabled: bool, *, stream: bool = False, **shared: Any
) -> str | None:
    """Set one car's switches; the evcc configuration shown after, if any."""

    result = await _configure(hass, entry, _Walk(), "share_live_data", "action_evcc_bridge")
    result = await _submit(hass, _Walk(), result, {"vehicle": vin})
    result = await _submit(
        hass,
        _Walk(),
        result,
        {
            "bridge_enabled": enabled,
            "bridge_stream_enabled": stream,
            "all_vehicles": {"bridge_retain": False, **shared},
        },
    )
    if result["type"] is FlowResultType.CREATE_ENTRY:
        return None
    snippet = result["description_placeholders"]["snippet"]
    await _submit(hass, _Walk(), result, {})
    return snippet


async def test_switching_the_bridge_off_car_by_car_clears_what_each_published(
    hass: HomeAssistant, no_bmw
) -> None:
    MockConfigEntry(domain="mqtt").add_to_hass(hass)
    entry = await _account(hass, VIN, VIN_B)
    with (
        patch(f"{BRIDGE}.async_publish_all", new_callable=AsyncMock),
        patch(f"{BRIDGE}.async_clear_vehicle", new_callable=AsyncMock) as clear_car,
        patch(f"{BRIDGE}.async_clear_all", new_callable=AsyncMock) as clear_all,
    ):
        await _bridge_for(hass, entry, VIN, True)
        await _bridge_for(hass, entry, VIN_B, True)

        assert await _bridge_for(hass, entry, VIN_B, False) is None, "nothing to paste"
        assert [call.args for call in clear_car.await_args_list] == [(VIN_B,)]
        snippet = await _bridge_for(hass, entry, VIN, True)
        assert VIN in snippet and VIN_B not in snippet, "only a published car is offered"
        clear_all.assert_not_awaited()

        await _bridge_for(hass, entry, VIN, False)
        clear_all.assert_awaited_once()


async def test_a_car_shares_its_stream_without_being_published_for_evcc(
    hass: HomeAssistant, no_bmw
) -> None:
    entry = await _account(hass, VIN, VIN_B)
    result = await _configure(hass, entry, _Walk(), "share_live_data", "action_evcc_bridge")
    result = await _submit(hass, _Walk(), result, {"vehicle": VIN})
    result = await _submit(
        hass,
        _Walk(),
        result,
        {"bridge_enabled": False, "bridge_stream_enabled": True, "all_vehicles": {}},
    )
    assert result["errors"] == {"base": "mqtt_missing"}, "sharing needs a broker too"

    MockConfigEntry(domain="mqtt").add_to_hass(hass)
    with patch(f"{PACKAGE}.options_cars.async_clear_shared", new_callable=AsyncMock) as sweep:
        assert await _bridge_for(hass, entry, VIN, False, stream=True) is None
        assert entry.options["vehicles"][VIN] == {
            "bridge_enabled": False,
            "bridge_stream_enabled": True,
        }
        assert entry.runtime_data.bridge.config.shares(VIN)
        assert not entry.runtime_data.bridge.config.shares(VIN_B)
        sweep.assert_not_awaited()

        await _bridge_for(hass, entry, VIN, False, stream=True, bridge_stream_hide_position=False)
        await _bridge_for(hass, entry, VIN, False, stream=True, bridge_stream_hide_position=True)
        await hass.async_block_till_done()
        assert sweep.await_args.kwargs == {
            "prefix": "bavariandata",
            "vins": None,
            "position_only": True,
        }, "hiding the position again takes it off the broker"

        await _bridge_for(hass, entry, VIN, False, stream=False)
        await hass.async_block_till_done()
        assert sweep.await_args.kwargs["vins"] is None, "the last car off: everything goes"
        assert sweep.await_args.kwargs["position_only"] is False


async def test_a_mileage_needs_a_car(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass)
    result = await _configure(hass, entry, _Walk(), "action_mileage")
    result = await _submit(hass, _Walk(), result, {"mileage_kind": "yearly"})

    assert result["step_id"] == "action_mileage"
    assert result["errors"] == {"base": "no_vins"}
    assert "vehicles" not in entry.options


async def test_abrp_needs_a_car(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass)
    result = await _configure(hass, entry, _Walk(), "share_live_data", "action_abrp")
    result = await _submit(hass, _Walk(), result, {"abrp_enabled": False, "abrp_position": False})

    assert result["step_id"] == "action_abrp"
    assert result["errors"] == {"base": "no_vins"}
    assert "vehicles" not in entry.options


async def test_spritmonitor_needs_a_car(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass)
    result = await _configure(hass, entry, _Walk(), "share_live_data", "action_spritmonitor")
    result = await _submit(hass, _Walk(), result, {"spritmonitor_enabled": False})

    assert result["step_id"] == "action_spritmonitor"
    assert result["errors"] == {"base": "no_vins"}
    assert "vehicles" not in entry.options


async def test_spritmonitor_target_without_a_lookup_goes_back(hass: HomeAssistant, no_bmw) -> None:
    # Reached with nothing looked up (a stale form): back to the first screen.
    entry = await _account(hass, VIN)
    result = await _configure(hass, entry, _Walk(), "share_live_data", "action_spritmonitor")
    flow = hass.config_entries.options._progress[result["flow_id"]]
    result = await flow.async_step_spritmonitor_target({"spritmonitor_target": "1:1"})

    assert result["step_id"] == "action_spritmonitor"


async def test_switching_route_weather_on_fills_in_the_stored_trips(
    hass: HomeAssistant, no_bmw
) -> None:
    entry = await _account(hass, VIN)
    weather = entry.runtime_data.coordinator.weather
    result = await _configure(hass, entry, _Walk(), "action_trips")
    with (
        patch.object(weather, "schedule_backfill") as backfill,
        patch.object(weather, "schedule_day") as day,
    ):
        result = await _submit(hass, _Walk(), result, {**walks.TRIPS, "trip_weather": True})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.coordinator.route_weather.enabled is True
    backfill.assert_called_once_with()
    day.assert_called_once_with()


async def test_the_evcc_configuration_of_a_bridge_that_is_off_says_so(
    hass: HomeAssistant, no_bmw
) -> None:
    # The snippet screen only follows a car switched on, so the flow never asks
    # for it with the bridge off; the answer is there for a bridge (or an
    # account) that went away in between.
    entry = await _account(hass, VIN)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    flow = hass.config_entries.options._progress[result["flow_id"]]

    assert flow._evcc_snippet({}) == "(the bridge is switched off -- nothing is published)"
    hass.config_entries.options.async_abort(result["flow_id"])
