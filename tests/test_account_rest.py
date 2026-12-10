"""An account's REST side: its containers, the catch-up, tyres and its records.

``account_rest`` runs here against ``tests/fake_account.py``. The bootstrap,
the container fetch and the per-car refresh have their own files
(``test_bootstrap``, ``test_service_container``, ``test_vehicles``); this one
holds the rest.
"""

from __future__ import annotations

import asyncio
import logging
import time

import aiohttp
import pytest

from .conftest import load_module
from .fake_account import FakeBmw, FakeContainer, FakeHost, api, container, stored_containers

account_rest = load_module("account_rest")
const = load_module("const")
rest = load_module("rest")
device_flow = load_module("device_flow")

CAR_A = "WBA00000000000001"
CAR_B = "WBA00000000000002"
FULL = container.FULL


def _account(host: FakeHost):
    return account_rest.AccountRest(host)


# -- containers -------------------------------------------------------------


def test_a_current_container_is_used_as_it_is() -> None:
    host = FakeHost(FakeBmw(), data=stored_containers())

    assert asyncio.run(_account(host).container_id(FULL)) == "id-full"
    assert not host.writes and host.containers[FULL.key].calls == []
    assert host.containers[FULL.key].synced == ["id-full"]


def test_an_entry_from_before_signatures_takes_its_container_as_current() -> None:
    host = FakeHost(FakeBmw(), data={FULL.id_key: "old"})

    assert asyncio.run(_account(host).container_id(FULL)) == "old"
    assert host.writes == [{FULL.signature_key: "sig-full"}]


def test_a_container_holding_another_descriptor_set_is_replaced() -> None:
    host = FakeHost(FakeBmw(), data={FULL.id_key: "old", FULL.signature_key: "sig-before"})
    host.containers[FULL.key] = FakeContainer(FULL, created="new")

    assert asyncio.run(_account(host).container_id(FULL)) == "new"
    assert host.containers[FULL.key].calls == ["reset"]
    assert host.data[FULL.id_key] == "new" and host.data[FULL.signature_key] == "sig-full"


def test_an_entry_without_a_container_gets_one() -> None:
    host = FakeHost(FakeBmw())

    assert asyncio.run(_account(host).container_id(FULL)) == "id-full"
    assert host.containers[FULL.key].calls == ["ensure"]


@pytest.mark.parametrize("error", [True, False])
def test_a_container_bmw_will_not_create_is_none_and_nothing_stored(error: bool) -> None:
    host = FakeHost(FakeBmw())
    host.containers[FULL.key] = FakeContainer(FULL, created=None, error=error)

    assert asyncio.run(_account(host).container_id(FULL)) is None
    assert not host.writes


def test_two_fetches_at_once_create_one_container() -> None:
    host = FakeHost(FakeBmw())

    async def both():
        account = _account(host)
        return await asyncio.gather(account.container_id(FULL), account.container_id(FULL))

    assert asyncio.run(both()) == ["id-full", "id-full"]
    assert host.containers[FULL.key].calls == ["ensure"]


# -- the catch-up -----------------------------------------------------------


def _catch_up(**kwargs) -> FakeHost:
    bmw = FakeBmw({api.async_get_telematic_data: {"telematicData": {"x": {"value": 1}}}})
    data = {**stored_containers(), **kwargs.pop("data", {})}
    host = FakeHost(bmw, vins=(CAR_A, CAR_B), data=data, **kwargs)
    asyncio.run(_account(host).catch_up("after startup"))
    return host


def _fetched(host: FakeHost) -> list[str]:
    return list(dict.fromkeys(args[0] for args in host.rest.asked(api.async_get_telematic_data)))


def test_a_start_catches_up_every_car_and_stamps_it_first() -> None:
    host = _catch_up()

    assert _fetched(host) == [CAR_A, CAR_B]
    assert host.writes[0] == {const.LAST_STARTUP_REFRESH: pytest.approx(time.time(), abs=5)}


def test_a_start_right_after_a_fetch_asks_nothing() -> None:
    host = _catch_up(data={"last_telematic_poll": time.time() - 60})

    assert not host.rest.sent and not host.writes


def test_an_unconfirmed_charge_is_asked_about_sooner() -> None:
    bmw = FakeBmw({api.async_get_telematic_data: {"telematicData": {"x": {"value": 1}}}})
    host = FakeHost(
        bmw,
        vins=(CAR_A, CAR_B),
        data={**stored_containers(), const.LAST_STARTUP_REFRESH: time.time() - 45 * 60},
    )
    host.coordinator.unconfirmed = [CAR_B]
    asyncio.run(_account(host).catch_up("after startup"))

    assert _fetched(host) == [CAR_B]


def test_the_catch_up_can_be_switched_off() -> None:
    host = _catch_up(options={const.OPTION_REFRESH_ON_START: False})

    assert not host.rest.sent


def test_the_catch_up_never_spends_the_last_of_the_quota() -> None:
    host = _catch_up(quota_remaining=11)

    assert _fetched(host) == [CAR_A]


# -- tyres ------------------------------------------------------------------


def test_a_car_without_tyre_data_does_not_stop_the_next() -> None:
    refused = api.CardataApiError("HTTP 404", status=404)
    bmw = FakeBmw(
        {api.async_get_tyre_diagnosis: lambda vin: refused if vin == CAR_A else {"wheels": []}}
    )
    host = FakeHost(bmw, vins=(CAR_A, CAR_B))

    assert asyncio.run(_account(host).fetch_tyres()) is True
    assert list(host.coordinator.tyres) == [CAR_B]


@pytest.mark.parametrize(
    "error", [rest.CardataQuotaError("limit"), device_flow.CardataAuthError("invalid_grant")]
)
def test_a_spent_quota_or_lost_token_ends_the_tyre_round(error) -> None:
    host = FakeHost(FakeBmw({api.async_get_tyre_diagnosis: error}), vins=(CAR_A, CAR_B))

    assert asyncio.run(_account(host).fetch_tyres()) is False
    assert host.rest.asked(api.async_get_tyre_diagnosis) == [(CAR_A,)]


# -- basic data -------------------------------------------------------------


def test_basic_data_bmw_refuses_is_logged_without_the_request_path(caplog) -> None:
    refused = api.CardataApiError(
        f"HTTP 403 for /customers/vehicles/{CAR_A}/basicData", status=403, error_id="CU-403"
    )
    host = FakeHost(FakeBmw({api.async_get_basic_data: refused}))

    with caplog.at_level(logging.WARNING):
        asyncio.run(_account(host).fetch_basic_data([CAR_A, CAR_B]))

    assert "HTTP 403 CU-403" in caplog.text
    assert CAR_A not in caplog.text, "the VIN stays out of the log"
    assert host.rest.asked(api.async_get_basic_data) == [(CAR_A,), (CAR_B,)]


def test_basic_data_lost_to_the_network_says_so(caplog) -> None:
    host = FakeHost(FakeBmw({api.async_get_basic_data: api.CardataApiError("timeout")}))

    with caplog.at_level(logging.WARNING):
        asyncio.run(_account(host).fetch_basic_data([CAR_A]))

    assert "network error" in caplog.text


@pytest.mark.parametrize(
    "error", [rest.CardataQuotaError("limit"), device_flow.CardataAuthError("invalid_grant")]
)
def test_a_spent_quota_or_lost_token_ends_the_basic_data_round(error) -> None:
    host = FakeHost(FakeBmw({api.async_get_basic_data: error}))

    asyncio.run(_account(host).fetch_basic_data([CAR_A, CAR_B]))

    assert host.rest.asked(api.async_get_basic_data) == [(CAR_A,)]


@pytest.mark.parametrize("answer", [None, "text", {}])
def test_empty_basic_data_names_no_device(answer) -> None:
    host = FakeHost(FakeBmw({api.async_get_basic_data: answer}))

    asyncio.run(_account(host).fetch_basic_data([CAR_A]))

    assert not host.devices and not host.writes


# -- the entry's records ----------------------------------------------------


def test_unchanged_basic_data_is_not_written_again() -> None:
    host = FakeHost(FakeBmw(), data={const.VEHICLE_METADATA: {CAR_A: {"a": 1}}})
    account = _account(host)

    account.store_vehicle_metadata(CAR_A, {"a": 1})
    assert not host.writes
    account.store_vehicle_metadata(CAR_B, {"b": 2})
    assert host.data[const.VEHICLE_METADATA] == {CAR_A: {"a": 1}, CAR_B: {"b": 2}}


def test_damaged_stored_basic_data_is_replaced() -> None:
    host = FakeHost(FakeBmw(), data={const.VEHICLE_METADATA: "junk"})

    _account(host).store_vehicle_metadata(CAR_A, {"a": 1})
    assert host.data[const.VEHICLE_METADATA] == {CAR_A: {"a": 1}}


def test_the_poll_stamp_is_not_rewritten_within_a_second() -> None:
    host = FakeHost(FakeBmw(), data={"last_telematic_poll": 1000.0})
    account = _account(host)

    account.update_last_telematic_poll(1000.5)
    assert not host.writes
    account.update_last_telematic_poll(1002.0)
    assert host.data["last_telematic_poll"] == 1002.0


def test_the_bootstrap_is_marked_complete_once() -> None:
    host = FakeHost(FakeBmw())
    account = _account(host)

    account.mark_bootstrap_complete()
    account.mark_bootstrap_complete()
    assert host.writes == [{const.BOOTSTRAP_COMPLETE: True}]


def test_asking_bmw_pings_the_diagnostics() -> None:
    bmw = FakeBmw({api.async_get_telematic_data: {"telematicData": {}}})
    host = FakeHost(bmw, data=stored_containers())

    assert asyncio.run(_account(host).fetch_telematics([CAR_A])) is True
    assert host.diagnostics == 1
    assert host.coordinator.last_telematic_api_at is not None
    assert not host.coordinator.handled, "an empty answer feeds nothing in"


def test_the_daily_refresh_is_due_a_day_after_the_last() -> None:
    day = const.TELEMATIC_POLL_INTERVAL

    assert account_rest.seconds_until_poll(100.0, 100.0) == day
    assert account_rest.seconds_until_poll(100.0, 100.0 + day) == 0
    assert account_rest.seconds_until_poll(None, 10.0**9) < 0, "never polled: due now"


def test_a_token_lost_to_the_network_does_not_stop_the_other_cars() -> None:
    """Review R3: the raw network error ended the round for every car."""

    async def renew() -> None:
        raise aiohttp.ClientConnectionError("token endpoint unreachable")

    stale = {"access_token": "old", "received_at": 0, "expires_in": 3600}
    tokens = rest.TokenKeeper(renew, lambda: stale)
    host = FakeHost(FakeBmw(), vins=(CAR_A, CAR_B), data=stored_containers())
    host.rest = rest.RestGateway(None, tokens, None)

    with pytest.raises(account_rest.FetchFailed) as raised:
        asyncio.run(_account(host).fetch_telematics([CAR_A, CAR_B], strict=True))
    assert raised.value.key == "fetch_incomplete"


def test_a_start_right_after_a_manual_fetch_asks_nothing() -> None:
    host = _catch_up(data={const.LAST_MANUAL_FETCH: time.time() - 60})

    assert not host.rest.sent and not host.writes


def test_a_manual_fetch_does_not_postpone_the_daily_refresh() -> None:
    """Review R1: a daily automation calling the service meant no refresh ever."""

    host = FakeHost(FakeBmw(), data={account_rest.LAST_TELEMATIC_POLL: 1000.0})
    _account(host).update_last_manual_fetch(5000.0)

    assert host.data[account_rest.LAST_TELEMATIC_POLL] == 1000.0
    assert host.data[const.LAST_MANUAL_FETCH] == 5000.0


def test_a_daily_refresh_that_reached_nobody_is_not_stamped_done() -> None:
    """Review R5: a day the network was down was stamped as refreshed."""

    lost = api.CardataApiError("Timed out")  # no status: BMW never reached
    bmw = FakeBmw({api.async_get_telematic_data: lost, api.async_get_tyre_diagnosis: lost})
    host = FakeHost(bmw, vins=(CAR_A, CAR_B), data=stored_containers())

    assert asyncio.run(_account(host).daily_refresh()) is False
    assert account_rest.LAST_TELEMATIC_POLL not in host.data


def test_a_daily_refresh_bmw_refused_still_counts_as_done() -> None:
    """A refusal is an answer: asking again within the hour changes nothing."""

    refused = api.CardataApiError("Forbidden", status=403)
    bmw = FakeBmw({api.async_get_telematic_data: refused, api.async_get_tyre_diagnosis: refused})
    host = FakeHost(bmw, vins=(CAR_A, CAR_B), data=stored_containers())

    assert asyncio.run(_account(host).daily_refresh()) is True
    assert host.data[account_rest.LAST_TELEMATIC_POLL] > 0


# -- a container BMW forgot -------------------------------------------------

VANISHED = api.CardataApiError(
    "HTTP 403 (CU-105: No permission for specified containerId)", status=403, error_id="CU-105"
)


def _forgetful_bmw() -> FakeBmw:
    """BMW refuses the stored container's id and answers for the new one."""

    def telematics(vin, container_id):
        if container_id == "id-full":
            return VANISHED
        return {"telematicData": {"x": {"value": 1}}}

    return FakeBmw({api.async_get_telematic_data: telematics})


def test_a_container_bmw_no_longer_knows_is_replaced_and_asked_again() -> None:
    """Review R6: only *Reset data container* cured it; every fetch failed till then."""

    host = FakeHost(_forgetful_bmw(), vins=(CAR_A, CAR_B), data=stored_containers())
    host.containers[FULL.key] = FakeContainer(FULL, created="new")

    asyncio.run(_account(host).fetch_telematics([CAR_A, CAR_B], strict=True))

    assert host.containers[FULL.key].calls == ["ensure"], "one new container for both cars"
    assert host.data[FULL.id_key] == "new"
    # Every car is asked first: only a container that served none is lost.
    assert host.rest.asked(api.async_get_telematic_data) == [
        (CAR_A, "id-full"),
        (CAR_B, "id-full"),
        (CAR_A, "new"),
        (CAR_B, "new"),
    ]


def test_a_new_container_bmw_refuses_too_is_not_replaced_again() -> None:
    bmw = FakeBmw({api.async_get_telematic_data: VANISHED})
    host = FakeHost(bmw, vins=(CAR_A, CAR_B), data=stored_containers())
    host.containers[FULL.key] = FakeContainer(FULL, created="new")

    account = _account(host)
    with pytest.raises(account_rest.FetchFailed):
        asyncio.run(account.fetch_telematics([CAR_A, CAR_B], strict=True))

    assert host.containers[FULL.key].calls == ["ensure"]
    assert len(host.rest.asked(api.async_get_telematic_data)) == 4

    # Nor in the next run: BMW refuses the cars, and a container per run
    # would only spend requests. Each car is asked once.
    with pytest.raises(account_rest.FetchFailed):
        asyncio.run(account.fetch_telematics([CAR_A, CAR_B], strict=True))
    assert host.containers[FULL.key].calls == ["ensure"]
    assert len(host.rest.asked(api.async_get_telematic_data)) == 6


@pytest.mark.parametrize(
    "order", [(CAR_A, CAR_B), (CAR_B, CAR_A)], ids=["served-first", "refused-first"]
)
def test_a_container_that_answered_for_one_car_is_kept_when_another_is_refused(order) -> None:
    """CU-105 for car B while car A is served: B's refusal, not a lost container."""

    def telematics(vin, container_id):
        return VANISHED if vin == CAR_B else {"telematicData": {"x": {"value": 1}}}

    bmw = FakeBmw({api.async_get_telematic_data: telematics})
    host = FakeHost(bmw, vins=(CAR_A, CAR_B), data=stored_containers())
    host.containers[FULL.key] = FakeContainer(FULL, created="new")

    asyncio.run(_account(host).fetch_telematics(list(order)))

    assert host.containers[FULL.key].calls == [] and host.data[FULL.id_key] == "id-full"
    assert sorted(host.rest.asked(api.async_get_telematic_data)) == [
        (CAR_A, "id-full"),
        (CAR_B, "id-full"),
    ]


def test_another_refusal_keeps_the_container() -> None:
    refused = api.CardataApiError("HTTP 404", status=404)
    host = FakeHost(FakeBmw({api.async_get_telematic_data: refused}), data=stored_containers())

    asyncio.run(_account(host).fetch_telematics([CAR_A]))

    assert host.containers[FULL.key].calls == [] and host.data[FULL.id_key] == "id-full"
