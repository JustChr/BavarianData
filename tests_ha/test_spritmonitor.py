"""The Spritmonitor log and its Configure screen in a real Home Assistant.

``tests/test_spritmonitor.py`` checks the entry, which records are due and the
calls; this checks when records go out (the debounce, the retry, a refused
token, a refused entry, a restart) against a real history store with the HTTP
calls patched, and what the screen saves.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, UTC
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.bavariandata.debug import set_debug_enabled
from custom_components.bavariandata.history.models import ChargingSession
from custom_components.bavariandata.spritmonitor import (
    AddResult,
    Result,
    SpritmonitorConfig,
    Target,
    client_id,
)
from custom_components.bavariandata.spritmonitor_push import (
    REFUSED_RETRY_S,
    RETRY_S,
    SEND_DEBOUNCE_S,
    SERVER_FAILURES_MAX,
    SpritmonitorPush,
    async_forget_vehicles,
    store_key,
)

from .conftest import PACKAGE, VIN
from .test_flow_snapshots import VIN_B, _account, _configure, _submit, _Walk

ADD = f"{PACKAGE}.spritmonitor_push.async_add"
CURRENCIES = f"{PACKAGE}.spritmonitor_push.async_currencies"
EMPTY = f"{PACKAGE}.spritmonitor_push.async_tank_empty"
TARGETS = f"{PACKAGE}.options_cars.spritmonitor_targets"

SINCE = datetime(2026, 12, 1, tzinfo=UTC)
START = datetime(2026, 12, 6, 21, 0, tzinfo=UTC)
ON = {
    "spritmonitor_enabled": True,
    "spritmonitor_token": "tok",
    "spritmonitor_vehicle": 1234,
    "spritmonitor_tank": 1,
    "spritmonitor_fuelsort": 19,
    "spritmonitor_trip_unit": "km",
    "spritmonitor_label": "BMW i4",
    "spritmonitor_since": SINCE.isoformat(),
}
TARGET = Target(1234, 1, "BMW i4 (M-AB 123)", "km", 19)


def _options(car=ON, **shared):
    return {"vehicles": {VIN: dict(car)}, **shared}


def _record(day=0, **fields):
    start = START + timedelta(days=day)
    data = {
        "vin": VIN,
        "start": start,
        "end": start + timedelta(hours=3),
        "soc_start": 30.0,
        "soc_end": 80.0,
        "energy_kwh": 40.0,
        "mileage_km": 22000.0 + 100 * day,
    }
    data.update(fields)
    return ChargingSession(**data)


async def _push(hass: HomeAssistant, options=None, *records) -> SpritmonitorPush:
    entry = await _account(hass, VIN)
    coordinator = entry.runtime_data.coordinator
    for record in records:
        coordinator.history.add_session(record)
    config = SpritmonitorConfig.from_options(options if options is not None else _options())
    push = SpritmonitorPush(hass, coordinator, config=config, entry_id=entry.entry_id)
    await push.async_load()
    return push


def _patched(add_result=None, *, empty=False):
    added = AddResult(Result.OK, entry_id=1) if add_result is None else add_result
    return (
        patch(ADD, new_callable=AsyncMock, return_value=added),
        patch(CURRENCIES, new_callable=AsyncMock, return_value=(Result.OK, {"EUR": 0})),
        patch(EMPTY, new_callable=AsyncMock, return_value=(Result.OK, empty)),
    )


# --------------------------------------------------------------------------
# The push
# --------------------------------------------------------------------------


async def test_a_finished_charge_is_sent_once(hass: HomeAssistant, no_bmw, caplog) -> None:
    push = await _push(hass, None, _record(1), _record(0))
    add_patch, currencies_patch, empty_patch = _patched()
    set_debug_enabled(True, entry_id="spritmonitor")
    try:
        with (
            add_patch as add,
            currencies_patch,
            empty_patch,
            caplog.at_level(logging.DEBUG, logger="custom_components.bavariandata"),
        ):
            await push.async_send_all()
            await push.async_send_all()
    finally:
        set_debug_enabled(False, entry_id="spritmonitor")
    assert add.await_count == 2, "each charge once, however often it is looked at"
    first, second = (call.kwargs for call in add.await_args_list)
    assert (first["token"], first["vehicle"], first["tank"]) == (
        "tok",
        1234,
        1,
    )
    assert first["entry"]["odometer"] == "22000", "oldest first"
    assert second["entry"]["odometer"] == "22100"
    assert first["entry"]["type"] == "notfull"
    assert "[spritmonitor]" in caplog.text


async def test_the_logbooks_first_entry_is_a_first(hass: HomeAssistant, no_bmw) -> None:
    push = await _push(hass, None, _record(0), _record(1))
    add_patch, currencies_patch, empty_patch = _patched(empty=True)
    with add_patch as add, currencies_patch, empty_patch as empty:
        await push.async_send_all()
    types = [call.kwargs["entry"]["type"] for call in add.await_args_list]
    assert types == ["first", "notfull"]
    empty.assert_awaited_once()
    # Once something was sent, the tank is never asked about again.
    add_patch, currencies_patch, empty_patch = _patched(empty=True)
    with add_patch, currencies_patch, empty_patch as empty:
        push.sent_log(VIN).entries.clear()
        push.sent_log(VIN).entries["x"] = 1
        await push.async_send_all()
    empty.assert_not_awaited()


async def test_a_charge_still_plugged_in_waits(hass: HomeAssistant, no_bmw, caplog) -> None:
    push = await _push(hass, None, _record(0))
    push._coordinator.history.async_set_plugged_at(VIN, START - timedelta(minutes=5))
    add_patch, currencies_patch, empty_patch = _patched()
    with (
        add_patch as add,
        currencies_patch,
        empty_patch,
        caplog.at_level(logging.DEBUG, logger="custom_components.bavariandata"),
    ):
        await push.async_send_all()
        add.assert_not_awaited()
        assert "nothing due" in caplog.text and "plug_in_open" in caplog.text
        push._coordinator.history.async_set_plugged_at(VIN, None)
        await push.async_send_all()
    add.assert_awaited_once()


async def test_nothing_with_the_switch_off(hass: HomeAssistant, no_bmw, caplog) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        push.apply_config(
            SpritmonitorConfig.from_options(_options(dict(ON, spritmonitor_enabled=False)))
        )
        await push.async_send_all()
        push.async_schedule()
        with caplog.at_level(logging.DEBUG, logger="custom_components.bavariandata"):
            await push.async_send_due(VIN)
    add.assert_not_awaited()
    assert "not looked at" in caplog.text


async def test_unreachable_leaves_it_due(hass: HomeAssistant, no_bmw) -> None:
    push = await _push(hass, None, _record(0), _record(1))
    add_patch, currencies_patch, empty_patch = _patched(AddResult(Result.UNREACHABLE))
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    assert add.await_count == 1, "stops at the first failure, keeping the order"
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    assert add.await_count == 2


async def test_a_refused_entry_is_logged_and_passed(hass: HomeAssistant, no_bmw, caplog) -> None:
    push = await _push(hass, None, _record(0), _record(1))
    refused = AddResult(Result.INVALID, messages=["quantity: too big"])
    add_patch, currencies_patch, empty_patch = _patched(refused)
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
        await push.async_send_all()
    assert add.await_count == 2, "both tried, neither again"
    assert caplog.text.count("Spritmonitor refused the charge") == 2
    assert "quantity: too big" in caplog.text


async def test_a_refused_application_id_says_update_not_token(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    push = await _push(hass, None, _record(0))
    now = [1000.0]
    push._clock = lambda: now[0]
    add_patch, currencies_patch, empty_patch = _patched(AddResult(Result.APP_REFUSED))
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
        now[0] += RETRY_S
        await push.async_send_all()
        assert add.await_count == 1, "paused like a refused token"
    assert caplog.text.count("no longer accepts this version of BavarianData") == 1
    assert "refused the token" not in caplog.text
    # The charge waits: a later release with an id Spritmonitor takes sends it.
    assert push.sent_log(VIN).entries == {}


async def test_a_refused_token_is_logged_once_and_left_alone(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    push = await _push(hass, None, _record(0))
    now = [1000.0]
    push._clock = lambda: now[0]
    add_patch, currencies_patch, empty_patch = _patched(AddResult(Result.REJECTED))
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
        for _ in range(5):
            now[0] += RETRY_S
            await push.async_send_all()
        assert add.await_count == 1
        now[0] = 1000.0 + REFUSED_RETRY_S
        await push.async_send_all()
        assert add.await_count == 2
    assert caplog.text.count("Spritmonitor refused the token") == 1
    # New settings (a corrected token) are tried at once.
    push.apply_config(SpritmonitorConfig.from_options(_options(dict(ON, spritmonitor_token="new"))))
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    add.assert_awaited_once()


async def test_what_was_sent_survives_a_restart(hass: HomeAssistant, no_bmw, hass_storage) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    assert add.await_count == 1
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    key = store_key(push._coordinator.entry_id)
    stored = hass_storage[key]["data"]["vehicles"][VIN]
    assert list(stored["entries"]) == [_record(0).id]
    # The clientid is salted with the install's own value, kept beside the log.
    salt = hass_storage[key]["data"]["salt"]
    assert len(salt) == 32 and int(salt, 16) >= 0
    sent = add.await_args.kwargs["entry"]
    assert sent["clientid"] == client_id(VIN, _record(0).id, salt)

    # A fresh push reading the same store, as after a restart.
    hass_storage[key] = {
        "version": 1,
        "minor_version": 1,
        "key": key,
        "data": {"salt": salt, "vehicles": {VIN: stored}},
    }
    again = SpritmonitorPush(
        hass, push._coordinator, config=push.config, entry_id=push._coordinator.entry_id
    )
    await again.async_load()
    assert again._salt == salt
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        await again.async_send_all()
    add.assert_not_awaited()
    await again.async_clear()
    assert key not in hass_storage


async def test_a_broken_store_starts_empty(hass: HomeAssistant, no_bmw, caplog) -> None:
    push = await _push(hass, None)
    with patch.object(push._store, "async_load", side_effect=ValueError("broken")):
        await push.async_load()
    assert "Could not read the Spritmonitor log" in caplog.text
    assert push.sent_log(VIN).entries == {}


async def test_a_burst_becomes_one_look(hass: HomeAssistant, no_bmw) -> None:
    push = await _push(hass, None, _record(0))
    with patch.object(push, "async_send_due", new_callable=AsyncMock) as look:
        push.async_schedule(VIN)
        push.async_schedule(VIN)
        push.async_schedule()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=SEND_DEBOUNCE_S + 1))
        await hass.async_block_till_done()
    look.assert_awaited_once_with(VIN)


async def test_shutdown_cancels_what_was_queued(hass: HomeAssistant, no_bmw) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        push.async_schedule(VIN)
        await push.async_shutdown()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=SEND_DEBOUNCE_S + 1))
        await hass.async_block_till_done()
        await push.async_send_all()
    add.assert_not_awaited()
    assert not push.enabled


async def test_setup_wires_the_history_signal_and_the_retry(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    runtime = entry.runtime_data
    push = runtime.spritmonitor
    assert push is not None and not push.enabled
    runtime.coordinator.history.add_session(_record(0))
    push.apply_config(SpritmonitorConfig.from_options(_options()))
    with patch.object(push, "async_send_due", new_callable=AsyncMock) as look:
        async_dispatcher_send(hass, runtime.coordinator.signal_history, VIN)
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=SEND_DEBOUNCE_S + 1))
        await hass.async_block_till_done()
        assert look.await_count == 1, "a change in the history is looked at"
    with patch.object(push, "async_send_all", new_callable=AsyncMock) as retry:
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=RETRY_S + 5))
        await hass.async_block_till_done()
    retry.assert_awaited()


async def test_another_logbook_starts_its_own_log(hass: HomeAssistant, no_bmw) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch, currencies_patch, empty_patch:
        await push.async_send_all()
    assert push.sent_log(VIN).target == "1234:1"
    # Pointed at another (empty) logbook, its first charge is its first entry.
    push._coordinator.history.add_session(_record(1))
    push.apply_config(
        SpritmonitorConfig.from_options(
            _options(dict(ON, spritmonitor_vehicle=5678, spritmonitor_tank=2))
        )
    )
    add_patch, currencies_patch, empty_patch = _patched(empty=True)
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    assert [call.kwargs["vehicle"] for call in add.await_args_list] == [5678, 5678]
    assert add.await_args_list[0].kwargs["entry"]["type"] == "first"
    assert push.sent_log(VIN).target == "5678:2"


async def test_no_battery_capacity_sends_the_charge_without_its_level(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    push = await _push(hass, None, _record(0), _record(1))
    refused = AddResult(Result.INVALID, messages=["base: percent: x"], percent_refused=True)
    answers = [refused, AddResult(Result.OK, entry_id=1), refused, AddResult(Result.OK, entry_id=2)]
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        add.side_effect = answers
        await push.async_send_all()
    sent = [call.kwargs["entry"] for call in add.await_args_list]
    assert ["percent" in item for item in sent] == [True, False, True, False]
    assert sent[0]["clientid"] == sent[1]["clientid"]
    assert caplog.text.count("battery capacity") == 1, "said once"
    assert push.sent_log(VIN).entries == {_record(0).id: 1, _record(1).id: 2}


async def test_a_logbook_vehicle_gone_holds_the_charges(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    push = await _push(hass, None, _record(0))
    now = [1000.0]
    push._clock = lambda: now[0]
    gone = AddResult(Result.NO_TARGET, messages=["Invalid vehicle"])
    add_patch, currencies_patch, empty_patch = _patched(gone)
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
        now[0] += RETRY_S
        await push.async_send_all()
    assert add.await_count == 1, "left alone until the retry"
    assert caplog.text.count("takes no entries") == 1
    assert "Invalid vehicle" in caplog.text
    assert push.sent_log(VIN).entries == {}, "the charge waits"


async def test_a_charge_with_a_cost_waits_for_the_currencies(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    priced = _record(0, cost={"amount": 12.4, "currency": "EUR", "source": "tariff"})
    push = await _push(hass, None, priced)
    add_patch, _currencies, empty_patch = _patched()
    with (
        add_patch as add,
        patch(CURRENCIES, new_callable=AsyncMock, return_value=(Result.UNREACHABLE, None)),
        empty_patch,
    ):
        await push.async_send_all()
        await push.async_send_all()
    add.assert_not_awaited()
    assert caplog.text.count("list of currencies could not be read") == 1, "said, once"
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    assert add.await_args.kwargs["entry"]["price"] == "12.4"


async def test_a_charge_without_a_cost_needs_no_currencies(hass: HomeAssistant, no_bmw) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, _currencies, empty_patch = _patched()
    with (
        add_patch as add,
        patch(CURRENCIES, new_callable=AsyncMock, return_value=(Result.UNREACHABLE, None)),
        empty_patch,
    ):
        await push.async_send_all()
    add.assert_awaited_once()


async def test_a_charge_the_server_fails_on_is_given_up(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    push = await _push(hass, None, _record(0), _record(1))
    broken = AddResult(Result.UNREACHABLE, status=500)
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        add.side_effect = [broken, broken, broken, AddResult(Result.OK, entry_id=7)]
        for _ in range(SERVER_FAILURES_MAX):
            await push.async_send_all()
    clientids = {call.kwargs["entry"]["clientid"] for call in add.await_args_list[:3]}
    assert len(clientids) == 1, "every retry under the same key"
    assert add.await_count == SERVER_FAILURES_MAX + 1, "then skipped, and the next one goes"
    assert "failed on the charge" in caplog.text
    assert caplog.text.count("it answered HTTP 500") == 1
    assert push.sent_log(VIN).entries == {_record(0).id: None, _record(1).id: 7}


async def test_silence_is_never_given_up(hass: HomeAssistant, no_bmw, caplog) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, empty_patch = _patched(AddResult(Result.UNREACHABLE))
    with add_patch as add, currencies_patch, empty_patch:
        for _ in range(SERVER_FAILURES_MAX + 2):
            await push.async_send_all()
    assert add.await_count == SERVER_FAILURES_MAX + 2
    assert push.sent_log(VIN).entries == {}
    assert caplog.text.count("it did not answer") == 1, "an outage is said once, not hourly"


async def test_a_wait_is_said_again_after_an_entry_went_through(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    push = await _push(hass, None, _record(0), _record(1))
    silent = AddResult(Result.UNREACHABLE)
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch as add, currencies_patch, empty_patch:
        add.side_effect = [silent, AddResult(Result.OK, entry_id=1), silent]
        await push.async_send_all()  # the first waits
        await push.async_send_all()  # the first goes, the second waits
    assert caplog.text.count("did not take the charge") == 2


async def test_a_lost_reply_to_the_first_entry_resends_it_as_the_first(
    hass: HomeAssistant, no_bmw
) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, empty_patch = _patched(AddResult(Result.UNREACHABLE), empty=True)
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    lost = add.await_args.kwargs["entry"]
    assert lost["type"] == "first"
    # It was stored after all: the tank isn't empty any more.
    add_patch, currencies_patch, empty_patch = _patched(empty=False)
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    again = add.await_args.kwargs["entry"]
    assert (again["type"], again["clientid"]) == ("first", lost["clientid"])


async def test_a_refused_first_entry_leaves_the_logbook_empty(hass: HomeAssistant, no_bmw) -> None:
    # The logbook's first charge refused: nothing landed, so the next charge
    # is the first -- in the same look and in a later one (review N3).
    push = await _push(hass, None, _record(0), _record(1), _record(2))
    refused = AddResult(Result.INVALID, messages=["quantity: too big"])
    add_patch, currencies_patch, empty_patch = _patched(empty=True)
    with add_patch as add, currencies_patch, empty_patch:
        add.side_effect = [
            refused,
            AddResult(Result.OK, entry_id=1),
            AddResult(Result.OK, entry_id=2),
        ]
        await push.async_send_all()
    types = [call.kwargs["entry"]["type"] for call in add.await_args_list]
    assert types == ["first", "first", "notfull"]


async def test_after_a_refused_first_entry_the_next_charge_asks_again(
    hass: HomeAssistant, no_bmw
) -> None:
    # The refused one was the only charge due; the next comes days later and
    # must still go as the logbook's first, so the tank is asked about again.
    push = await _push(hass, None, _record(0))
    refused = AddResult(Result.INVALID, messages=["quantity: too big"])
    add_patch, currencies_patch, empty_patch = _patched(refused, empty=True)
    with add_patch, currencies_patch, empty_patch:
        await push.async_send_due(VIN)
    push._coordinator.history.add_session(_record(1))
    add_patch, currencies_patch, empty_patch = _patched(empty=True)
    with add_patch as add, currencies_patch, empty_patch as empty:
        await push.async_send_due(VIN)
    empty.assert_awaited_once()
    assert add.await_args.kwargs["entry"]["type"] == "first"


async def test_a_token_refused_on_the_currency_list_is_said_as_the_token(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    priced = _record(0, cost={"amount": 12.4, "currency": "EUR", "source": "tariff"})
    push = await _push(hass, None, priced)
    now = [1000.0]
    push._clock = lambda: now[0]
    add_patch, _currencies, empty_patch = _patched()
    refused = patch(CURRENCIES, new_callable=AsyncMock, return_value=(Result.REJECTED, None))
    with add_patch as add, refused as currencies, empty_patch:
        await push.async_send_all()
        now[0] += RETRY_S
        await push.async_send_all()
    add.assert_not_awaited()
    assert currencies.await_count == 1, "left alone for hours, like a refused entry"
    assert caplog.text.count("Spritmonitor refused the token") == 1
    assert "list of currencies could not be read" not in caplog.text


async def test_the_first_charge_waits_until_the_logbook_is_known_empty(
    hass: HomeAssistant, no_bmw, caplog
) -> None:
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, _empty = _patched()
    with (
        add_patch as add,
        currencies_patch,
        patch(EMPTY, new_callable=AsyncMock, return_value=(Result.UNREACHABLE, None)),
    ):
        await push.async_send_all()
    add.assert_not_awaited()
    assert "could not say whether the logbook is empty" in caplog.text
    add_patch, currencies_patch, empty_patch = _patched(empty=True)
    with add_patch as add, currencies_patch, empty_patch:
        await push.async_send_all()
    assert add.await_args.kwargs["entry"]["type"] == "first"


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        (Result.REJECTED, "Spritmonitor refused the token"),
        (Result.NO_TARGET, "Pick it again in Configure"),
    ],
)
async def test_a_refusal_on_the_empty_logbook_check_is_said_as_such(
    hass: HomeAssistant, no_bmw, caplog, answer, said
) -> None:
    # A token revoked, or the Spritmonitor vehicle deleted, before anything
    # was sent: said for what it is, not as a wait.
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, _empty = _patched()
    with (
        add_patch as add,
        currencies_patch,
        patch(EMPTY, new_callable=AsyncMock, return_value=(answer, None)),
    ):
        await push.async_send_all()
    add.assert_not_awaited()
    assert said in caplog.text
    assert "could not say whether the logbook is empty" not in caplog.text


async def test_unloading_shuts_the_push_down(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    push = entry.runtime_data.spritmonitor
    assert push is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert push._closed


async def test_a_removed_car_stays_removed_from_the_log(
    hass: HomeAssistant, no_bmw, hass_storage
) -> None:
    # Sent, then the car is removed within the second the log waits to be
    # written: the late write must not bring the car back.
    push = await _push(hass, None, _record(0))
    add_patch, currencies_patch, empty_patch = _patched()
    with add_patch, currencies_patch, empty_patch:
        await push.async_send_all()
    await push.async_shutdown()
    await async_forget_vehicles(hass, push._coordinator.entry_id, [VIN])
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    key = store_key(push._coordinator.entry_id)
    assert VIN not in hass_storage[key]["data"]["vehicles"]


# --------------------------------------------------------------------------
# The screen
# --------------------------------------------------------------------------


async def _spritmonitor(hass, entry, user_input, *, vin=None):
    result = await _configure(hass, entry, _Walk(), "share_live_data", "action_spritmonitor")
    if vin is not None:
        result = await _submit(hass, _Walk(), result, {"vehicle": vin})
    return await _submit(hass, _Walk(), result, user_input)


SWITCH_ON = {"spritmonitor_enabled": True, "spritmonitor_token": " tok "}


async def test_switching_on_picks_the_vehicle_and_starts_now(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    other = Target(5678, 2, "BMW X5, Strom", "mi", 24)
    with (
        patch(TARGETS, new_callable=AsyncMock, return_value=(Result.OK, [TARGET, other])) as look,
        patch(f"{PACKAGE}.spritmonitor_push.SpritmonitorPush.async_schedule") as schedule,
    ):
        result = await _spritmonitor(hass, entry, SWITCH_ON)
        assert result["step_id"] == "spritmonitor_target"
        result = await _submit(hass, _Walk(), result, {"spritmonitor_target": "5678:2"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert look.await_args.kwargs == {"token": "tok"}
    saved = entry.options["vehicles"][VIN]
    assert (saved["spritmonitor_vehicle"], saved["spritmonitor_tank"]) == (5678, 2)
    assert (saved["spritmonitor_fuelsort"], saved["spritmonitor_trip_unit"]) == (24, "mi")
    assert saved["spritmonitor_token"] == "tok"
    assert datetime.fromisoformat(saved["spritmonitor_since"]) <= dt_util.utcnow()
    schedule.assert_called_once_with(VIN)
    assert entry.runtime_data.spritmonitor.config.sends(VIN)


async def test_switching_off_needs_no_lookup(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    with patch(TARGETS, new_callable=AsyncMock) as look:
        result = await _spritmonitor(hass, entry, {"spritmonitor_enabled": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    look.assert_not_awaited()
    assert entry.options["vehicles"][VIN]["spritmonitor_enabled"] is False


async def test_lookup_problems_are_said_on_the_screen(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    for answer, error in (
        ((Result.REJECTED, []), {"spritmonitor_token": "spritmonitor_token_rejected"}),
        ((Result.APP_REFUSED, []), {"base": "spritmonitor_app_refused"}),
        ((Result.UNREACHABLE, []), {"base": "spritmonitor_unreachable"}),
        ((Result.OK, []), {"base": "spritmonitor_no_electric_tank"}),
    ):
        with (
            patch(TARGETS, new_callable=AsyncMock, return_value=answer),
        ):
            result = await _spritmonitor(hass, entry, SWITCH_ON)
        assert result["errors"] == error


async def test_two_cars_each_their_own_spritmonitor_vehicle(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN, VIN_B)
    with patch(TARGETS, new_callable=AsyncMock, return_value=(Result.OK, [TARGET])):
        result = await _spritmonitor(hass, entry, SWITCH_ON, vin=VIN_B)
        result = await _submit(hass, _Walk(), result, {"spritmonitor_target": TARGET.key})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["vehicles"][VIN_B]["spritmonitor_vehicle"] == 1234
    assert VIN not in entry.options.get("vehicles", {})


async def test_an_emptied_token_is_cleared_not_kept(hass: HomeAssistant, no_bmw) -> None:
    entry = await _account(hass, VIN)
    with (
        patch(TARGETS, new_callable=AsyncMock, return_value=(Result.OK, [TARGET])),
    ):
        result = await _spritmonitor(hass, entry, SWITCH_ON)
        await _submit(hass, _Walk(), result, {"spritmonitor_target": TARGET.key})
    assert entry.options["vehicles"][VIN]["spritmonitor_token"] == "tok"
    # Switched off with the field emptied: the token goes.
    result = await _spritmonitor(hass, entry, {"spritmonitor_enabled": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["vehicles"][VIN]["spritmonitor_token"] == ""
    # Left on with the field emptied: asked for one.
    result = await _spritmonitor(hass, entry, {"spritmonitor_enabled": True})
    assert result["errors"] == {"spritmonitor_token": "spritmonitor_token_missing"}
