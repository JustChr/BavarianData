"""The Spritmonitor log: which records are due, what an entry holds, and the calls.

``spritmonitor.py`` is Home Assistant-free; the timing glue in
``spritmonitor_push.py`` runs in ``tests_ha``. The rules throughout: one
plug-in is one entry, sent once; an entry says which reading its energy is;
an incomplete energy figure never gets a consumption of its own.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone, UTC

import aiohttp
import pytest

from .conftest import load_module

spritmonitor = load_module("spritmonitor")
models = load_module("history.models")
readings = load_module("readings")
flow_answers = load_module("flow_answers")
vehicle_options = load_module("vehicle_options")
const = load_module("const")

VIN = "WBAEXAMPLE0000001"
OTHER = "WBAEXAMPLE0000002"
SINCE = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
START = datetime(2026, 12, 6, 21, 40, tzinfo=UTC)
BERLIN = timezone(timedelta(hours=1))


def record(*, start=START, hours=3.0, **fields):
    data = {
        "vin": VIN,
        "start": start,
        "end": start + timedelta(hours=hours),
        "soc_start": 22.0,
        "soc_end": 80.0,
        "energy_kwh": 46.4,
        "mileage_km": 22115.4,
    }
    data.update(fields)
    return models.ChargingSession(**data)


def car(**fields):
    data = {
        "enabled": True,
        "token": "tok",
        "vehicle": 1234,
        "tank": 1,
        "since": SINCE,
    }
    data.update(fields)
    return spritmonitor.SpritmonitorCar(**data)


def entry(session, *, currencies=None, tz=UTC, first=False, salt="", clientid=None, **car_fields):
    return spritmonitor.charge_entry(
        session,
        vin=VIN,
        car=car(**car_fields),
        currencies={"EUR": 0, "CHF": 1, "YEN": 31} if currencies is None else currencies,
        tz=tz,
        first=first,
        clientid=clientid,
        salt=salt,
    )


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------


def _options(**cars):
    return {const.OPTION_VEHICLES: cars}


def _stored(**fields):
    values = {
        "spritmonitor_enabled": True,
        "spritmonitor_token": " tok ",
        "spritmonitor_vehicle": 1234,
        "spritmonitor_tank": 2,
        "spritmonitor_fuelsort": 24,
        "spritmonitor_trip_unit": "mi",
        "spritmonitor_label": "BMW i4 (M-AB 123)",
        "spritmonitor_since": SINCE.isoformat(),
    }
    values.update(fields)
    return values


def test_config_per_car():
    config = spritmonitor.SpritmonitorConfig.from_options(
        _options(
            **{
                VIN: _stored(),
                OTHER: _stored(spritmonitor_vehicle=None),
            }
        )
    )
    assert config.sends(VIN)
    mine = config.car(VIN)
    assert (mine.token, mine.vehicle, mine.tank) == ("tok", 1234, 2)
    assert (mine.fuelsort, mine.trip_unit, mine.since) == (24, "mi", SINCE)
    # Switched on before a vehicle was picked: nowhere to send to.
    assert not config.sends(OTHER)
    assert not config.sends("UNKNOWN")
    assert config.any_enabled


@pytest.mark.parametrize(
    "missing",
    [
        {"spritmonitor_enabled": False},
        {"spritmonitor_token": ""},
        {"spritmonitor_tank": None},
        {"spritmonitor_since": None},
        {"spritmonitor_since": "not a time"},
    ],
)
def test_a_car_sends_only_when_complete(missing):
    config = spritmonitor.SpritmonitorConfig.from_options(_options(**{VIN: _stored(**missing)}))
    assert not config.sends(VIN)


def test_the_application_id_is_spritmonitors_one_for_bavariandata():
    # Issued by Spritmonitor for this integration; every install uses it.
    assert re.fullmatch(r"[0-9a-f]{32}", spritmonitor.APP_ID)


def test_a_stored_fuelsort_that_is_not_electricity_falls_back():
    assert spritmonitor.fuelsort(24) == 24
    assert spritmonitor.fuelsort("19") == 19
    assert spritmonitor.fuelsort(7) == spritmonitor.FUELSORT_ELECTRICITY
    assert spritmonitor.fuelsort(None) == spritmonitor.FUELSORT_ELECTRICITY


def test_a_naive_since_is_read_as_utc():
    config = spritmonitor.SpritmonitorConfig.from_options(
        _options(**{VIN: _stored(spritmonitor_since="2026-12-01T08:00:00")})
    )
    assert config.car(VIN).since == SINCE


def test_settings_are_always_the_cars_own():
    stored = vehicle_options.store_spritmonitor({}, VIN, _stored(spritmonitor_token="tok"))
    assert stored[const.OPTION_VEHICLES][VIN]["spritmonitor_token"] == "tok"
    assert "spritmonitor_token" not in stored
    assert vehicle_options.spritmonitor_values(stored, VIN)["spritmonitor_vehicle"] == 1234
    assert vehicle_options.spritmonitor_values(stored, OTHER) == {}


# --------------------------------------------------------------------------
# Which records are due
# --------------------------------------------------------------------------


def test_client_id_is_32_hex_and_stable():
    first = spritmonitor.client_id(VIN, "a")
    assert first == spritmonitor.client_id(VIN, "a")
    assert len(first) == 32 and int(first, 16) >= 0
    assert first != spritmonitor.client_id(VIN, "b")
    assert first != spritmonitor.client_id(OTHER, "a")
    # The install's salt changes it, so the VIN can't be guessed back from it.
    salted = spritmonitor.client_id(VIN, "a", "0" * 32)
    assert salted == spritmonitor.client_id(VIN, "a", "0" * 32)
    assert salted != first and salted != spritmonitor.client_id(VIN, "a", "1" * 32)


def test_a_new_entry_takes_the_salt_and_a_resend_keeps_its_key():
    salted = entry(record(), salt="0" * 32)
    assert salted["clientid"] == spritmonitor.client_id(VIN, record().id, "0" * 32)
    assert entry(record(), salt="0" * 32, clientid="f" * 32)["clientid"] == "f" * 32


def _due(sessions, *, plugged_at=None, sent=None):
    return spritmonitor.due(
        sessions, since=SINCE, plugged_at=plugged_at, sent=sent or spritmonitor.SentLog()
    )


def test_due_oldest_first():
    older = record(start=START - timedelta(days=2))
    newer = record()
    assert _due([newer, older]) == [older, newer]


def test_charges_that_ended_before_switching_on_are_not_sent():
    assert _due([record(start=SINCE - timedelta(hours=4))]) == []
    # Ended after it, even if it began before.
    straddling = record(start=SINCE - timedelta(hours=1), hours=2)
    assert _due([straddling]) == [straddling]


def test_an_open_record_waits():
    assert _due([record(end=None)]) == []


def test_a_charge_inside_an_open_plug_in_waits_for_the_unplug():
    charge = record()
    # The cable went in before the charge and is still in: the unplug may
    # fold more runs into it.
    assert _due([charge], plugged_at=START - timedelta(minutes=5)) == []
    # A plug-in that began after this charge ended is a later one.
    assert _due([charge], plugged_at=START + timedelta(hours=5)) == [charge]


def test_each_held_back_charge_says_which_rule_held_it():
    """The log's answer when nothing is due (Dominik, 9 Dec 2026)."""

    sent = spritmonitor.SentLog()
    old = record(start=SINCE - timedelta(hours=4))
    done = record(start=START - timedelta(days=1))
    sent.note(done, 5)
    plugged = record(start=START + timedelta(days=1))

    reasons = spritmonitor.held_back(
        [old, done, plugged],
        since=SINCE,
        plugged_at=plugged.start - timedelta(minutes=5),
        sent=sent,
    )

    assert reasons == [(plugged, "plug_in_open"), (done, "sent"), (old, "before_switched_on")]


def test_only_the_newest_are_explained_and_due_ones_left_out():
    charges = [record(start=START + timedelta(days=day)) for day in range(5)]
    charges[4].mileage_km = None
    held = spritmonitor.held_back(
        charges, since=SINCE, plugged_at=None, sent=spritmonitor.SentLog(), count=2
    )
    assert held == [(charges[4], "no_odometer")], "the second newest is due, so not listed"


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"preconditioning_only": True}, "preconditioning"),
        ({"energy_kwh": None}, "no_energy"),
        ({"energy_kwh": 0.0}, "no_energy"),
        ({"mileage_km": None}, "no_odometer"),
        ({"end": None}, "open"),
    ],
)
def test_records_that_are_never_sent(fields, reason):
    session = record(**fields)
    assert spritmonitor.skip_reason(session) == reason
    assert _due([session]) == []


def test_a_metered_record_without_battery_energy_is_still_sent():
    session = record(energy_kwh=None, grid_kwh=12.3)
    assert spritmonitor.skip_reason(session) is None


def test_a_sent_record_is_not_sent_again():
    sent = spritmonitor.SentLog()
    charge = record()
    sent.note(charge, 777)
    assert sent.entries == {charge.id: 777}
    assert _due([charge], sent=sent) == []


def test_a_record_widened_after_sending_is_the_same_charge():
    # BMW's charging history can widen a plug-in to its own window, which
    # changes the record's id; it still overlaps what was sent.
    sent = spritmonitor.SentLog()
    sent.note(record(), 777)
    widened = record(start=START - timedelta(minutes=20), hours=3.5)
    assert widened.id != record().id
    assert _due([widened], sent=sent) == []
    # A charge after it is not.
    later = record(start=START + timedelta(hours=5))
    assert _due([later], sent=sent) == [later]


def test_a_folded_record_answers_to_its_first_runs_id():
    first = models.ChargeRun(start=START, end=START + timedelta(hours=1))
    second = models.ChargeRun(start=START + timedelta(hours=2), end=START + timedelta(hours=3))
    folded = record(runs=[first, second])
    sent = spritmonitor.SentLog(entries={f"{VIN}-{readings.iso_utc(second.start)}": 5})
    assert sent.has(folded)


def test_the_sent_log_round_trips_and_stays_bounded():
    sent = spritmonitor.SentLog()
    for day in range(spritmonitor.SENT_LOG_SIZE + 5):
        sent.note(record(start=START + timedelta(days=day), hours=1), day)
    assert len(sent.entries) == spritmonitor.SENT_LOG_SIZE
    assert len(sent.windows) == spritmonitor.SENT_LOG_SIZE
    # The oldest went first.
    assert record(start=START, hours=1).id not in sent.entries
    again = spritmonitor.SentLog.from_dict(sent.as_dict())
    assert again.entries == sent.entries
    assert again.windows == sent.windows


@pytest.mark.parametrize(
    "data",
    [None, [], {"entries": "x", "windows": "y"}, {"windows": [["bad", "worse"], [1], "z"]}],
)
def test_a_broken_sent_log_reads_as_empty(data):
    log = spritmonitor.SentLog.from_dict(data)
    assert log.entries == {} and log.windows == []


# --------------------------------------------------------------------------
# The entry
# --------------------------------------------------------------------------


def test_partial_charge_with_its_soc():
    assert entry(record()) == {
        "date": "07.12.2026",
        "quantity": "46.4",
        "quantityunitid": "5",
        "fuelsortid": "19",
        "clientid": spritmonitor.client_id(VIN, record().id),
        "odometer": "22115",
        "type": "notfull",
        "percent": "80",
        "charge_info": "source_vehicle",
        "charging_duration": "180",
    }


def test_the_date_is_the_local_day_the_charge_ended():
    late = record(start=datetime(2026, 12, 6, 20, 0, tzinfo=UTC), hours=3.5)
    assert entry(late)["date"] == "06.12.2026"
    assert entry(late, tz=BERLIN)["date"] == "07.12.2026"


def test_the_logbooks_first_entry_keeps_its_soc():
    first = entry(record(soc_end=100.0), first=True)
    assert (first["type"], first["percent"]) == ("first", "100")
    assert "note" not in first
    unknown = entry(record(soc_end=None), first=True)
    assert unknown["type"] == "first" and "percent" not in unknown
    floored = entry(record(late_start=True), first=True)
    assert (floored["type"], floored["note"]) == ("first", spritmonitor.NOTE_INCOMPLETE)


def test_a_full_battery_is_a_full_charge():
    full = entry(record(soc_end=100.0))
    assert full["type"] == "full"
    assert "percent" not in full


def test_an_unknown_soc_is_a_partial_charge_without_one():
    unknown = entry(record(soc_end=None))
    assert unknown["type"] == "notfull"
    assert "percent" not in unknown


@pytest.mark.parametrize("flag", ["late_start", "interrupted"])
def test_an_incomplete_charge_gets_no_consumption_of_its_own(flag):
    incomplete = entry(record(soc_end=100.0, **{flag: True}))
    assert incomplete["type"] == "notfull"
    assert "percent" not in incomplete
    assert incomplete["note"] == spritmonitor.NOTE_INCOMPLETE


def test_a_metered_charge_says_it_was_measured_at_the_wallbox():
    metered = entry(record(grid_kwh=51.234, charge_method="ac"))
    assert metered["quantity"] == "51.23"
    assert metered["charge_info"] == "ac,source_wallbox"


def test_dc_and_its_power():
    fast = entry(record(charge_method="dc", peak_power_kw=148.27, hours=0.5))
    assert fast["charge_info"] == "dc,source_vehicle"
    assert fast["charging_power"] == "148.3"
    assert fast["charging_duration"] == "30"


def test_waiting_time_is_not_charging_time():
    waited = entry(record(hours=8, paused_s=5 * 3600))
    assert waited["charging_duration"] == "180"


def test_odometer_in_miles_for_a_logbook_kept_in_miles():
    assert entry(record(mileage_km=16093.44), trip_unit="mi")["odometer"] == "10000"


def test_green_electricity_is_kept():
    assert entry(record(), fuelsort=24)["fuelsortid"] == "24"


def test_price_in_the_logbook_currency():
    priced = entry(record(cost={"amount": 12.345, "currency": "EUR", "source": "tariff"}))
    assert (priced["price"], priced["currencyid"], priced["pricetype"]) == ("12.35", "0", "0")
    assert entry(record(cost={"amount": 9.9, "currency": "chf"}))["currencyid"] == "1"
    assert entry(record(cost={"amount": 900, "currency": "JPY"}))["currencyid"] == "31"


@pytest.mark.parametrize(
    ("cost", "currencies"),
    [
        (None, None),
        ({"amount": 12.0, "currency": "EUR", "partial": True}, None),
        ({"amount": 12.0, "currency": "XXX"}, None),
        ({"amount": -1.0, "currency": "EUR"}, None),
        ({"amount": "x", "currency": "EUR"}, None),
        ({"amount": 12.0, "currency": ""}, None),
        ({"amount": 12.0, "currency": "EUR"}, {}),
    ],
)
def test_no_price_unless_it_is_whole_and_its_currency_known(cost, currencies):
    unpriced = entry(record(cost=cost), currencies=currencies)
    assert "price" not in unpriced
    assert "currencyid" not in unpriced


# --------------------------------------------------------------------------
# The form's checks and what it saves
# --------------------------------------------------------------------------


def test_form_errors():
    check = flow_answers.spritmonitor_error
    assert check(enabled=False, token="") is None
    assert check(enabled=True, token="") == (
        "spritmonitor_token",
        "spritmonitor_token_missing",
    )
    assert check(enabled=True, token="t") is None


def _target(vehicle=1234, tank=2):
    return spritmonitor.Target(vehicle, tank, "BMW i4", "km", 19)


def test_lookup_errors():
    check = flow_answers.spritmonitor_targets_error
    result = spritmonitor.Result
    assert check(result.OK, [_target()]) is None
    assert check(result.OK, []) == ("base", "spritmonitor_no_electric_tank")
    assert check(result.REJECTED, []) == ("spritmonitor_token", "spritmonitor_token_rejected")
    # A refused application id is no token problem: the user can only update.
    assert check(result.APP_REFUSED, []) == ("base", "spritmonitor_app_refused")
    assert check(result.UNREACHABLE, []) == ("base", "spritmonitor_unreachable")


NOW = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)


def test_switching_on_starts_now():
    saved = flow_answers.spritmonitor_to_store(
        {}, enabled=True, token="tok", target=_target(), now=NOW
    )
    assert saved == {
        "spritmonitor_enabled": True,
        "spritmonitor_token": "tok",
        "spritmonitor_vehicle": 1234,
        "spritmonitor_tank": 2,
        "spritmonitor_fuelsort": 19,
        "spritmonitor_trip_unit": "km",
        "spritmonitor_label": "BMW i4",
        "spritmonitor_since": NOW.isoformat(),
    }


def test_saving_the_same_vehicle_again_keeps_since():
    before = flow_answers.spritmonitor_to_store(
        {}, enabled=True, token="tok", target=_target(), now=SINCE
    )
    again = flow_answers.spritmonitor_to_store(
        before, enabled=True, token="new", target=_target(), now=NOW
    )
    assert again["spritmonitor_since"] == SINCE.isoformat()
    assert again["spritmonitor_token"] == "new"


def test_another_vehicle_starts_afresh():
    before = flow_answers.spritmonitor_to_store(
        {}, enabled=True, token="tok", target=_target(), now=SINCE
    )
    moved = flow_answers.spritmonitor_to_store(
        before, enabled=True, token="tok", target=_target(tank=3), now=NOW
    )
    assert moved["spritmonitor_since"] == NOW.isoformat()


def test_switching_off_keeps_the_pick_and_drops_since():
    before = flow_answers.spritmonitor_to_store(
        {}, enabled=True, token="tok", target=_target(), now=SINCE
    )
    off = flow_answers.spritmonitor_to_store(
        before, enabled=False, token="tok", target=None, now=NOW
    )
    assert off["spritmonitor_vehicle"] == 1234
    assert off["spritmonitor_since"] is None
    # On again: the charges of the time it was off are not sent.
    on = flow_answers.spritmonitor_to_store(
        off, enabled=True, token="tok", target=_target(), now=NOW
    )
    assert on["spritmonitor_since"] == NOW.isoformat()


# --------------------------------------------------------------------------
# The calls
# --------------------------------------------------------------------------


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    async def json(self, content_type=None):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    """Answers by path; an answer is ``(status, body)`` or an exception to raise."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def request(self, method, url, *, headers, data, params, timeout):
        path = url.removeprefix(spritmonitor.API_URL)
        self.calls.append((method, path, headers, data, params))
        answer = self.answers.get(path, (404, None))
        if isinstance(answer, Exception):
            raise answer
        return FakeResponse(*answer)


VEHICLES = [
    {"id": 1234, "make": "BMW", "model": "i4", "sign": "M-AB 123", "tripunit": "km"},
    {"id": 5678, "make": "BMW", "model": "X5 xDrive50e", "sign": "", "tripunit": "mi"},
    {"id": 9999, "make": "VW", "model": "Golf", "sign": "", "tripunit": "km"},
]
TANKS = {
    "vehicle/1234/tanks.json": [{"id": 1, "fuelsorttype": 5, "name": "Strom"}],
    "vehicle/5678/tanks.json": [
        {"id": 1, "fuelsorttype": 2, "name": "Super"},
        {"id": 2, "fuelsorttype": 5, "name": "Strom"},
    ],
    "vehicle/9999/tanks.json": [{"id": 1, "fuelsorttype": 2, "name": "Super"}],
}


def _account(**extra):
    answers = {"vehicles.json": (200, VEHICLES)}
    answers.update({path: (200, body) for path, body in TANKS.items()})
    answers["vehicle/1234/tank/1/fuelings.json"] = (200, [{"id": 8, "fuelsortid": 24}])
    answers["vehicle/5678/tank/2/fuelings.json"] = (200, [])
    answers.update(extra)
    return FakeSession(answers)


def _targets(session):
    return asyncio.run(spritmonitor.async_targets(session, token="TOK"))


def test_targets_are_the_electricity_tanks():
    session = _account()
    result, targets = _targets(session)
    assert result is spritmonitor.Result.OK
    assert targets == [
        spritmonitor.Target(1234, 1, "BMW i4 (M-AB 123)", "km", 24),
        spritmonitor.Target(5678, 2, "BMW X5 xDrive50e, Strom", "mi", 19),
    ]
    assert targets[0].key == "1234:1"
    method, path, headers, data, params = session.calls[0]
    assert (method, path, data) == ("GET", "vehicles.json", None)
    assert headers == {
        "Application-Id": spritmonitor.APP_ID,
        "Authorization": "Bearer TOK",
        "User-Agent": spritmonitor.USER_AGENT,
    }
    newest = [call for call in session.calls if call[1].endswith("fuelings.json")]
    assert newest[0][4] == {"limit": "1"}


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ({"vehicles.json": (401, None)}, spritmonitor.Result.REJECTED),
        ({"vehicles.json": (403, None)}, spritmonitor.Result.APP_REFUSED),
        ({"vehicles.json": (500, None)}, spritmonitor.Result.UNREACHABLE),
        ({"vehicles.json": (200, {"oops": 1})}, spritmonitor.Result.UNREACHABLE),
        ({"vehicles.json": aiohttp.ClientError()}, spritmonitor.Result.UNREACHABLE),
        ({"vehicles.json": TimeoutError()}, spritmonitor.Result.UNREACHABLE),
        ({"vehicles.json": (200, ValueError("not json"))}, spritmonitor.Result.UNREACHABLE),
    ],
)
def test_lookup_failures_are_results(answers, expected):
    result, targets = _targets(FakeSession(answers))
    assert (result, targets) == (expected, [])


def test_a_tank_lookup_failing_fails_the_whole_lookup():
    session = _account(**{"vehicle/5678/tanks.json": (500, None)})
    assert _targets(session) == (spritmonitor.Result.UNREACHABLE, [])


def test_a_failed_newest_entry_lookup_falls_back_to_electricity():
    session = _account(**{"vehicle/1234/tank/1/fuelings.json": (500, None)})
    _result, targets = _targets(session)
    assert targets[0].fuelsort == spritmonitor.FUELSORT_ELECTRICITY


def test_junk_in_the_vehicle_list_is_skipped():
    session = FakeSession(
        {
            "vehicles.json": (200, ["x", {"id": "nope"}, {"id": 1234, "make": "BMW"}]),
            "vehicle/1234/tanks.json": (200, ["y", {"id": 1, "fuelsorttype": 5}]),
        }
    )
    result, targets = _targets(session)
    assert result is spritmonitor.Result.OK
    assert [target.label for target in targets] == ["BMW"]


def test_currencies_by_code():
    session = FakeSession(
        {"currencies.json": (200, [{"id": 0, "name": "EUR"}, {"id": 31, "name": "YEN"}, "x"])}
    )
    found = asyncio.run(spritmonitor.async_currencies(session, token="TOK"))
    assert found == (spritmonitor.Result.OK, {"EUR": 0, "YEN": 31})
    failed = FakeSession({"currencies.json": (500, None)})
    assert asyncio.run(spritmonitor.async_currencies(failed, token="TOK")) == (
        spritmonitor.Result.UNREACHABLE,
        None,
    )
    # A revoked token is told apart, so the user hears about the token.
    refused = FakeSession({"currencies.json": (401, None)})
    assert asyncio.run(spritmonitor.async_currencies(refused, token="TOK")) == (
        spritmonitor.Result.REJECTED,
        None,
    )
    empty = FakeSession({"currencies.json": (200, [])})
    assert asyncio.run(spritmonitor.async_currencies(empty, token="TOK"))[1] is None


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ((200, []), (spritmonitor.Result.OK, True)),
        ((200, [{"id": 1}]), (spritmonitor.Result.OK, False)),
        ((500, None), (spritmonitor.Result.UNREACHABLE, None)),
        ((200, {"errors": 1}), (spritmonitor.Result.UNREACHABLE, None)),
        ((401, None), (spritmonitor.Result.REJECTED, None)),
        ((404, None), (spritmonitor.Result.NO_TARGET, None)),
    ],
)
def test_tank_empty(answer, expected):
    session = FakeSession({"vehicle/1234/tank/1/fuelings.json": answer})
    found = asyncio.run(spritmonitor.async_tank_empty(session, token="TOK", vehicle=1234, tank=1))
    assert found == expected
    assert session.calls[0][4] == {"limit": "1"}


def _add(session):
    return asyncio.run(
        spritmonitor.async_add(
            session, token="TOK", vehicle=1234, tank=1, entry={"date": "07.12.2026"}
        )
    )


def test_add_posts_the_form_and_returns_the_entry_id():
    session = FakeSession({"vehicle/1234/tank/1/fueling.json": (200, {"id": "4711"})})
    added = _add(session)
    assert (added.result, added.entry_id) == (spritmonitor.Result.OK, 4711)
    method, _path, _headers, data, params = session.calls[0]
    assert (method, data, params) == ("POST", {"date": "07.12.2026"}, None)


def test_a_refused_entry_says_why():
    body = {"errors": 2, "errormessages": {"quantity": {"isEmpty": "required"}, "x": ["bad"]}}
    added = _add(FakeSession({"vehicle/1234/tank/1/fueling.json": (200, body)}))
    assert added.result is spritmonitor.Result.INVALID
    assert list(added.messages) == ["quantity: isEmpty: required", "x: bad"]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ((401, None), spritmonitor.Result.REJECTED),
        ((403, None), spritmonitor.Result.APP_REFUSED),
        ((502, None), spritmonitor.Result.UNREACHABLE),
        # The vehicle or tank is gone: a setting to fix, as the empty-logbook
        # check says too, never a charge to retry hourly forever (review N1).
        ((404, None), spritmonitor.Result.NO_TARGET),
        ((200, ["not", "an", "object"]), spritmonitor.Result.UNREACHABLE),
        (aiohttp.ClientError(), spritmonitor.Result.UNREACHABLE),
    ],
)
def test_add_failures_are_results(answer, expected):
    assert _add(FakeSession({"vehicle/1234/tank/1/fueling.json": answer})).result is expected


# --------------------------------------------------------------------------
# What the review found (2026-12-07)
# --------------------------------------------------------------------------


def test_a_refusal_of_the_vehicle_is_not_a_refusal_of_the_charge():
    # The controller's own refusals come as a plain list, the form's per field.
    for message in ("Invalid vehicle", "No permission: authorized user is not owner"):
        body = {"errors": 1, "errormessages": [message]}
        added = _add(FakeSession({"vehicle/1234/tank/1/fueling.json": (200, body)}))
        assert added.result is spritmonitor.Result.NO_TARGET
        assert list(added.messages) == [message]


def test_a_refused_charge_level_is_told_apart():
    body = {
        "errors": 1,
        "errormessages": {
            "base": {"percent": {"tankCapacityNotSet": "Batterie capacity not set."}}
        },
    }
    added = _add(FakeSession({"vehicle/1234/tank/1/fueling.json": (200, body)}))
    assert added.result is spritmonitor.Result.INVALID
    assert added.percent_refused
    other = {"errors": 1, "errormessages": {"base": {"quantity": {"x": "y"}}}}
    added = _add(FakeSession({"vehicle/1234/tank/1/fueling.json": (200, other)}))
    assert not added.percent_refused


def test_a_server_error_carries_its_status():
    added = _add(FakeSession({"vehicle/1234/tank/1/fueling.json": (500, None)}))
    assert (added.result, added.status) == (spritmonitor.Result.UNREACHABLE, 500)
    added = _add(FakeSession({"vehicle/1234/tank/1/fueling.json": aiohttp.ClientError()}))
    assert added.status is None


def test_optional_fields_outside_spritmonitors_limits_are_left_out():
    slow = entry(record(peak_power_kw=0.7, hours=0.5))
    assert "charging_power" not in slow
    assert entry(record(peak_power_kw=0.96, hours=0.5))["charging_power"] == "1"
    assert "charging_power" not in entry(record(peak_power_kw=1200.0, hours=0.5))
    long = entry(record(hours=24 * 50))
    assert long["charging_duration"] == str(spritmonitor.DURATION_MAX_MIN)


def test_energy_that_rounds_to_nothing_is_not_sent():
    assert spritmonitor.skip_reason(record(energy_kwh=0.004)) == "no_energy"
    assert spritmonitor.skip_reason(record(energy_kwh=0.006)) is None


def test_bmws_history_makes_a_partly_seen_charge_whole():
    merged = entry(record(interrupted=True, grid_kwh=50.0, grid_source="bmw"))
    assert merged["percent"] == "80"
    assert "note" not in merged
    metered = entry(record(interrupted=True, grid_kwh=20.0, grid_source="meter"))
    assert "percent" not in metered


def test_a_resend_keeps_its_clientid():
    first = entry(record())
    again = spritmonitor.charge_entry(
        record(start=START - timedelta(minutes=20)),
        vin=VIN,
        car=car(),
        currencies=None,
        tz=UTC,
        clientid=first["clientid"],
    )
    assert again["clientid"] == first["clientid"]


def test_an_unanswered_send_is_remembered_by_its_window():
    sent = spritmonitor.SentLog(target="1234:1")
    sent_record = record()
    attempt = sent.note_attempt(sent_record, "a" * 32, failed=False, first=True)
    assert attempt.failures == 0 and attempt.first
    # BMW's history widened the record since: a new id, the same charge.
    widened = record(start=START - timedelta(minutes=20), hours=4)
    assert widened.id != sent_record.id
    assert sent.attempt(widened) is attempt
    sent.note_attempt(widened, "b" * 32, failed=True)
    assert (attempt.clientid, attempt.failures) == ("a" * 32, 1)
    assert sent.attempt(record(start=START + timedelta(days=1))) is None

    again = spritmonitor.SentLog.from_dict(sent.as_dict())
    assert again.target == "1234:1"
    assert again.attempts == sent.attempts

    sent.note(widened, 99)
    assert sent.attempts == []


@pytest.mark.parametrize(
    "attempts",
    [
        "x",
        [["bad", "2026-12-06T21:40:00+00:00", "a" * 32, 0, False]],
        [["2026-12-06T21:40:00+00:00", "2026-12-07T00:40:00+00:00", "short", 0, False]],
        [["2026-12-06T21:40:00+00:00", "2026-12-07T00:40:00+00:00", "a" * 32]],
    ],
)
def test_broken_attempts_are_dropped(attempts):
    assert spritmonitor.SentLog.from_dict({"attempts": attempts}).attempts == []


def test_a_broken_failure_count_reads_as_none():
    log = spritmonitor.SentLog.from_dict(
        {"attempts": [["2026-12-06T21:40:00+00:00", "2026-12-07T00:40:00+00:00", "a" * 32, "x", 1]]}
    )
    assert (log.attempts[0].failures, log.attempts[0].first) == (0, False)


def test_a_moment_overlaps_the_window_it_lies_in():
    sent = spritmonitor.SentLog()
    sent.note(record(hours=0), 1)
    assert sent.has(record(start=START - timedelta(minutes=5), hours=1))
    assert not sent.has(record(start=START + timedelta(minutes=5), hours=1))
