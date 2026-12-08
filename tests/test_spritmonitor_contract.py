"""The Spritmonitor wire contract: exactly what goes out, frozen.

``test_spritmonitor.py`` checks each rule on its own. This file pins what the
logbook receives as a whole, so a refactor that changes a single byte of it
fails here and has to be approved on purpose:

- **every request** (method, full URL, headers, query, form) of every call,
  snapshotted (``__snapshots__/test_spritmonitor_contract.ambr``);
- **the entry** for a catalogue of real-world charges, snapshotted;
- **the clientid** as literal hashes: a changed derivation turns every resend
  of an unanswered entry into a duplicate in the user's logbook;
- **the stored sent log** as written today, which a later release must still
  read (its clientids are what a retry goes out with);
- **the form's grammar**: field names Spritmonitor's ``fueling.json`` takes and
  the shape of each value, held over a seeded fuzz of whole charges.

An intended change: ``python -m pytest tests/test_spritmonitor_contract.py
--snapshot-update``, read the diff, and say what changed for the logbook in the
changelog.
"""

from __future__ import annotations

import asyncio
import random
import re
from datetime import datetime, timedelta, timezone, UTC

import pytest

from .conftest import load_module

spritmonitor = load_module("spritmonitor")
models = load_module("history.models")

VIN = "WBAEXAMPLE0000001"
START = datetime(2026, 12, 6, 21, 40, tzinfo=UTC)
BERLIN = timezone(timedelta(hours=1))
CURRENCIES = {"EUR": 0, "CHF": 1, "GBP": 2, "YEN": 31}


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
    data = {"enabled": True, "token": "tok", "vehicle": 1234, "tank": 1, "since": START}
    data.update(fields)
    return spritmonitor.SpritmonitorCar(**data)


# --------------------------------------------------------------------------
# The constants the API is addressed with
# --------------------------------------------------------------------------


def test_the_endpoint_and_identity_are_fixed():
    assert spritmonitor.API_URL == "https://api.spritmonitor.de/v1/"
    assert spritmonitor.APP_ID == "587cd2596d3f4e4a55a5ffe4c3f348ff"
    assert spritmonitor.USER_AGENT == (
        "BavarianData/HomeAssistant (https://github.com/JustChr/BavarianData)"
    )


def test_spritmonitors_own_ids_are_fixed():
    # Spritmonitor's ids (fuelsorts.json, tanks.json, quantityunits.json):
    # theirs, not ours, so a "tidy-up" here files charges as something else.
    assert spritmonitor.TANKTYPE_ELECTRICITY == 5
    assert spritmonitor.FUELSORT_ELECTRICITY == 19
    assert spritmonitor.FUELSORT_GREEN_ELECTRICITY == 24
    assert spritmonitor.QUANTITY_UNIT_KWH == 5
    assert spritmonitor.PRICE_TOTAL == 0
    assert spritmonitor.NOTE_INCOMPLETE == (
        "BavarianData: energy incomplete (charge seen only in part)"
    )


# --------------------------------------------------------------------------
# The clientid: a changed derivation duplicates every resent entry
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("salt", "session_id", "expected"),
    [
        ("", f"{VIN}-2026-12-06T21:40:00+00:00", "970b1870aba6f6a099fac418ace7a43a"),
        (
            "0123456789abcdef0123456789abcdef",
            f"{VIN}-2026-12-06T21:40:00+00:00",
            "5a8a91ef11629c0f1729bc2662b869a7",
        ),
    ],
)
def test_the_clientid_derivation_is_frozen(salt, session_id, expected):
    assert record().id == f"{VIN}-2026-12-06T21:40:00+00:00"
    assert spritmonitor.client_id(VIN, session_id, salt) == expected


# --------------------------------------------------------------------------
# The entry, for the charges a logbook sees
# --------------------------------------------------------------------------

SALT = "0123456789abcdef0123456789abcdef"

# name: (record fields, car fields, charge_entry keywords)
CHARGES = {
    "home_ac_partial": ({"charge_method": "ac"}, {}, {}),
    "home_ac_metered_priced": (
        {
            "charge_method": "ac",
            "grid_kwh": 51.234,
            "grid_source": "meter",
            "peak_power_kw": 10.96,
            "cost": {"amount": 14.355, "currency": "EUR", "source": "tariff"},
        },
        {},
        {},
    ),
    "fast_dc_full": (
        {
            "charge_method": "dc",
            "hours": 0.45,
            "soc_start": 8.0,
            "soc_end": 100.0,
            "energy_kwh": 70.18,
            "peak_power_kw": 205.4,
            "cost": {"amount": 39.6, "currency": "EUR", "source": "bmw"},
        },
        {},
        {},
    ),
    "logbooks_first_entry": ({"soc_end": 64.6}, {}, {"first": True}),
    "first_entry_incomplete": ({"late_start": True}, {}, {"first": True}),
    "late_start": ({"late_start": True, "soc_end": 100.0}, {}, {}),
    "interrupted_by_restart": ({"interrupted": True, "grid_kwh": 20.0}, {}, {}),
    "bmw_history_makes_it_whole": (
        {"interrupted": True, "grid_kwh": 50.0, "grid_source": "bmw", "charge_method": "ac"},
        {},
        {},
    ),
    "unknown_soc": ({"soc_end": None}, {}, {}),
    "waited_before_charging": ({"hours": 8, "paused_s": 5 * 3600}, {}, {}),
    "logbook_in_miles_green_power_gbp": (
        {"mileage_km": 16093.44, "cost": {"amount": 7.2, "currency": "gbp"}},
        {"trip_unit": "mi", "fuelsort": 24},
        {},
    ),
    "yen_cost": ({"cost": {"amount": 900, "currency": "JPY"}}, {}, {}),
    "partial_cost_has_no_price": (
        {"cost": {"amount": 4.0, "currency": "EUR", "partial": True}},
        {},
        {},
    ),
    "power_and_duration_outside_limits": (
        {"peak_power_kw": 0.7, "hours": 24 * 50},
        {},
        {},
    ),
    "ends_after_midnight_in_berlin": (
        {"start": datetime(2026, 12, 6, 20, 0, tzinfo=UTC), "hours": 3.5},
        {},
        {"tz": BERLIN},
    ),
    "resend_keeps_its_clientid": ({}, {}, {"clientid": "a" * 32}),
}


def _charge(name):
    session_fields, car_fields, keywords = CHARGES[name]
    keywords = {"tz": UTC, "salt": SALT, **keywords}
    return spritmonitor.charge_entry(
        record(**session_fields),
        vin=VIN,
        car=car(**car_fields),
        currencies=CURRENCIES,
        **keywords,
    )


def test_every_charge_becomes_the_same_entry(snapshot):
    assert {name: _charge(name) for name in CHARGES} == snapshot


# --------------------------------------------------------------------------
# Every request on the wire
# --------------------------------------------------------------------------


class _Response:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    async def json(self, content_type=None):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Recorder:
    """Answers by path and writes down every request whole."""

    def __init__(self, answers):
        self.answers = answers
        self.requests = []

    def request(self, method, url, *, headers, data, params, timeout):
        self.requests.append(
            {
                "method": method,
                "url": url,
                "headers": headers,
                "params": params,
                "data": data,
                "timeout_s": timeout.total,
            }
        )
        path = url.removeprefix(spritmonitor.API_URL)
        return _Response(*self.answers.get(path, (404, None)))


ACCOUNT = {
    "vehicles.json": (
        200,
        [
            {"id": 1234, "make": "BMW", "model": "i4", "sign": "M-AB 123", "tripunit": "km"},
            {"id": 5678, "make": "BMW", "model": "X5", "sign": "", "tripunit": "mi"},
        ],
    ),
    "vehicle/1234/tanks.json": (200, [{"id": 1, "fuelsorttype": 5, "name": "Strom"}]),
    "vehicle/5678/tanks.json": (
        200,
        [{"id": 1, "fuelsorttype": 2, "name": "Super"}, {"id": 2, "fuelsorttype": 5}],
    ),
    "vehicle/1234/tank/1/fuelings.json": (200, [{"id": 8, "fuelsortid": 24}]),
    "vehicle/5678/tank/2/fuelings.json": (200, []),
    "currencies.json": (200, [{"id": 0, "name": "EUR"}, {"id": 1, "name": "CHF"}]),
    "vehicle/1234/tank/1/fueling.json": (200, {"id": 4711}),
}


async def _every_call(session):
    await spritmonitor.async_targets(session, token="TOKEN")
    await spritmonitor.async_currencies(session, token="TOKEN")
    await spritmonitor.async_tank_empty(session, token="TOKEN", vehicle=1234, tank=1)
    for name in ("home_ac_metered_priced", "logbooks_first_entry"):
        await spritmonitor.async_add(
            session, token="TOKEN", vehicle=1234, tank=1, entry=_charge(name)
        )


def test_every_request_goes_out_the_same(snapshot):
    session = _Recorder(ACCOUNT)
    asyncio.run(_every_call(session))
    assert session.requests == snapshot


def test_a_write_is_a_form_post_never_a_query():
    # The form holds the odometer and the clientid: it stays out of URLs and logs.
    session = _Recorder(ACCOUNT)
    asyncio.run(_every_call(session))
    posts = [request for request in session.requests if request["method"] == "POST"]
    assert posts and all(request["params"] is None for request in posts)
    assert all(request["url"].endswith("/fueling.json") for request in posts)
    reads = [request for request in session.requests if request["method"] == "GET"]
    assert all(request["data"] is None for request in reads)


# --------------------------------------------------------------------------
# The stored sent log a later release must still read
# --------------------------------------------------------------------------

STORED_LOG = {
    "target": "1234:1",
    "entries": {f"{VIN}-2026-12-05T18:00:00+00:00": 4711},
    "windows": [["2026-12-05T18:00:00+00:00", "2026-12-05T21:00:00+00:00"]],
    "attempts": [
        [
            "2026-12-06T21:40:00+00:00",
            "2026-12-07T00:40:00+00:00",
            "0123456789abcdef0123456789abcdef",
            2,
            True,
        ]
    ],
}


def test_a_stored_log_reads_and_writes_back_unchanged():
    log = spritmonitor.SentLog.from_dict(STORED_LOG)
    assert log.as_dict() == STORED_LOG
    assert log.has(record(start=datetime(2026, 12, 5, 18, 0, tzinfo=UTC)))
    retry = log.attempt(record())
    assert retry is not None
    assert (retry.clientid, retry.failures, retry.first) == (
        "0123456789abcdef0123456789abcdef",
        2,
        True,
    )


def test_a_stored_retry_goes_out_under_its_stored_clientid():
    log = spritmonitor.SentLog.from_dict(STORED_LOG)
    # BMW's history widened the charge since: a new id, the same entry.
    widened = record(start=START - timedelta(minutes=20), hours=4)
    retry = log.attempt(widened)
    sent = spritmonitor.charge_entry(
        widened,
        vin=VIN,
        car=car(),
        currencies=CURRENCIES,
        tz=UTC,
        first=retry.first,
        clientid=retry.clientid,
        salt=SALT,
    )
    assert sent["clientid"] == "0123456789abcdef0123456789abcdef"
    assert sent["type"] == "first"


# --------------------------------------------------------------------------
# The form's grammar, over whole random charges
# --------------------------------------------------------------------------

DECIMAL_2 = r"\d+(\.\d{1,2})?"
GRAMMAR = {
    "date": r"\d{2}\.\d{2}\.\d{4}",
    "quantity": DECIMAL_2,
    "quantityunitid": r"5",
    "fuelsortid": r"19|24",
    "clientid": r"[0-9a-f]{32}",
    "odometer": r"\d+",
    "type": r"first|full|notfull",
    "percent": r"\d{1,3}",
    "note": re.escape(spritmonitor.NOTE_INCOMPLETE),
    "charge_info": r"((ac|dc),)?source_(wallbox|vehicle)",
    "charging_duration": r"\d+",
    "charging_power": r"\d+(\.\d)?",
    "price": DECIMAL_2,
    "currencyid": r"\d+",
    "pricetype": r"0",
}
ALWAYS = {"date", "quantity", "quantityunitid", "fuelsortid", "clientid", "odometer", "type"}
ALWAYS |= {"charge_info"}


def _maybe(rng, value, chance=0.8):
    return value if rng.random() < chance else None


def _random_charge(rng):
    start = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=rng.randrange(0, 525600))
    hours = rng.choice([0.0, 0.01, 0.4, 3.0, 11.5, 200.0, 24 * 60])
    session = record(
        start=start,
        hours=hours,
        soc_start=_maybe(rng, rng.uniform(0, 60)),
        soc_end=_maybe(rng, rng.choice([0.4, 1.0, rng.uniform(1, 100), 99.5, 100.0])),
        energy_kwh=_maybe(rng, rng.choice([0.004, 0.006, rng.uniform(0, 120)])),
        grid_kwh=_maybe(rng, rng.uniform(0, 130), chance=0.4),
        grid_source=rng.choice([None, "meter", "bmw"]),
        peak_power_kw=_maybe(rng, rng.choice([0.2, 0.96, rng.uniform(1, 400), 1500.0])),
        mileage_km=_maybe(rng, rng.uniform(0, 400000), chance=0.95),
        charge_method=rng.choice([None, "ac", "dc", "unknown"]),
        late_start=rng.random() < 0.15,
        interrupted=rng.random() < 0.15,
        preconditioning_only=rng.random() < 0.05,
        paused_s=rng.choice([0, 0, 600]),
        cost=rng.choice(
            [
                None,
                {"amount": rng.uniform(0, 80), "currency": rng.choice(["EUR", "chf", "JPY"])},
                {"amount": 3.0, "currency": "EUR", "partial": True},
                {"amount": 3.0, "currency": "USD"},
            ]
        ),
    )
    seller = car(
        trip_unit=rng.choice(["km", "mi"]),
        fuelsort=rng.choice([19, 24]),
    )
    return session, seller


@pytest.mark.parametrize("seed", range(4))
def test_every_entry_speaks_spritmonitors_form(seed):
    rng = random.Random(seed)
    checked = 0
    for _ in range(500):
        session, seller = _random_charge(rng)
        if spritmonitor.skip_reason(session) is not None:
            continue
        sent = spritmonitor.charge_entry(
            session,
            vin=VIN,
            car=seller,
            currencies=CURRENCIES,
            tz=rng.choice([UTC, BERLIN]),
            first=rng.random() < 0.1,
            salt=SALT,
        )
        checked += 1
        assert set(sent) <= set(GRAMMAR), (seed, sorted(set(sent) - set(GRAMMAR)))
        assert ALWAYS <= set(sent), (seed, sorted(ALWAYS - set(sent)))
        for key, value in sent.items():
            assert isinstance(value, str), (seed, key, value)
            assert re.fullmatch(GRAMMAR[key], value), (seed, key, value)
        assert float(sent["quantity"]) > 0
        if "percent" in sent:
            assert 1 <= int(sent["percent"]) <= 100
            assert sent["type"] != "full"
        if "note" in sent:
            assert sent["type"] in ("first", "notfull")
            if sent["type"] == "notfull":
                assert "percent" not in sent
        if "charging_power" in sent:
            low, high = spritmonitor.POWER_KW_RANGE
            assert low <= float(sent["charging_power"]) <= high
        if "charging_duration" in sent:
            assert 1 <= int(sent["charging_duration"]) <= spritmonitor.DURATION_MAX_MIN
        price_fields = {"price", "currencyid", "pricetype"} & set(sent)
        assert price_fields in (set(), {"price", "currencyid", "pricetype"})
    assert checked > 100
