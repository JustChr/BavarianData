"""The history store against Home Assistant's real storage.

The repair rules are ``history/sessions.py``'s, tested in ``tests/``; this
checks what the store does with what it reads back, and that each one-time
repair saves only when it changed something.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, UTC
from unittest.mock import patch

from homeassistant.core import HomeAssistant

from custom_components.bavariandata.debug import set_debug_enabled
from custom_components.bavariandata.history.models import ChargingSession
from custom_components.bavariandata.history.store import SCHEMA_VERSION, HistoryStore
from custom_components.bavariandata.history.trips import Trip

from .conftest import VIN

KEY = "bavariandata_entry-1_history"
STATE = "bavariandata_entry-1_history_state"
START = datetime.now(UTC) - timedelta(days=3)
OTHER = "WBATEST0000000002"


def _session(vin: str = VIN, hours: int = 0, **fields) -> ChargingSession:
    start = START + timedelta(hours=hours)
    return ChargingSession(vin=vin, start=start, end=start + timedelta(hours=1), **fields)


async def test_an_unreadable_store_starts_empty(hass: HomeAssistant, caplog) -> None:
    store = HistoryStore(hass, "entry-1")
    with patch("homeassistant.helpers.storage.Store.async_load", side_effect=ValueError("bad")):
        await store.async_load()

    assert "starting empty" in caplog.text
    assert store.sessions() == []


async def test_a_newer_schema_is_left_untouched(hass: HomeAssistant, hass_storage, caplog) -> None:
    hass_storage[KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": KEY,
        "data": {"schema": SCHEMA_VERSION + 1, "sessions": {VIN: [{"bogus": True}]}},
    }
    store = HistoryStore(hass, "entry-1")
    await store.async_load()

    assert "newer version" in caplog.text
    assert store.sessions() == []

    # H11: nothing the older release does may overwrite it, not even unload's flush.
    store.add_session(_session())
    await store.async_save_now()
    await hass.async_block_till_done()
    assert hass_storage[KEY]["data"]["schema"] == SCHEMA_VERSION + 1
    assert hass_storage[KEY]["data"]["sessions"] == {VIN: [{"bogus": True}]}


async def test_a_record_that_cannot_be_read_costs_only_itself(
    hass: HomeAssistant, hass_storage, caplog
) -> None:
    """H12: one malformed record aborted the whole entry's setup."""

    good = _session().to_dict()
    trip = Trip(vin=VIN, start=START, end=START + timedelta(minutes=20)).to_dict()
    hass_storage[KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": KEY,
        "data": {
            "schema": SCHEMA_VERSION,
            "sessions": {VIN: [good, "not a record", {**good, "start": 17}], OTHER: "nonsense"},
            "trips": {VIN: [trip, {**trip, "track": 5}]},
            "reports": ["not", "a", "mapping"],
        },
    }
    store = HistoryStore(hass, "entry-1")
    await store.async_load()

    assert [session.start for session in store.sessions()] == [_session().start]
    assert len(store.trips(VIN)) == 1
    assert "could not be read" in caplog.text


async def test_the_one_time_repairs_change_only_what_they_must(hass: HomeAssistant, caplog) -> None:
    store = HistoryStore(hass, "entry-1", remember_locations=True)
    await store.async_load()
    store.add_session(_session(hours=0, location={"zone": None, "lat": 48.1, "lon": 11.5}))
    store.add_session(_session(hours=2, location={"zone": None, "lat": 1.0, "lon": 1.0}))
    store.add_session(_session(hours=4, location={"zone": None}))
    store.add_session(_session(hours=6, location={"zone": "Home"}))
    store.add_session(
        _session(
            hours=8,
            location={"zone": None, "address": "Motorway services"},
            energy_mix={"grid_kwh": 10.0},
            cost={"amount": 3.0, "currency": "EUR", "source": "tariff"},
        )
    )
    store.add_session(
        _session(
            hours=10,
            location={"zone": "Home"},
            grid_source="meter",
            grid_kwh=40.0,
            energy_mix={"grid_kwh": 10.0},
            cost={"amount": 3.0, "currency": "EUR", "source": "tariff"},
        )
    )

    def home_only(lat, lon):
        return "Home" if lat == 48.1 else None

    set_debug_enabled(True, entry_id="entry-1")
    try:
        with caplog.at_level(logging.DEBUG, logger="custom_components.bavariandata"):
            assert store.reresolve_zones(None) == 0
            assert store.reresolve_zones(home_only) == 1
            assert store.drop_house_figures_elsewhere() == 1
            assert store.flag_unbilled_meter_energy() == 1
    finally:
        set_debug_enabled(False, entry_id="entry-1")

    # Idempotent: a second run finds nothing.
    assert store.reresolve_zones(home_only) == 0
    assert store.drop_house_figures_elsewhere() == 0
    assert store.flag_unbilled_meter_energy() == 0
    resolved = next(s for s in store.sessions(VIN) if s.start == START)
    assert resolved.location == {"zone": "Home", "lat": 48.1, "lon": 11.5}
    assert "re-resolved 1" in caplog.text
    assert "cleared house mix/cost" in caplog.text
    assert "short-billed" in caplog.text


async def test_reads_filter_by_car_time_and_count(hass: HomeAssistant) -> None:
    store = HistoryStore(hass, "entry-1")
    await store.async_load()
    for hours in (0, 24, 48):
        store.add_session(_session(hours=hours))
        trip = Trip(
            vin=OTHER, start=START + timedelta(hours=hours), end=START + timedelta(hours=hours + 1)
        )
        trip.distance_km = 10.0
        store.add_trip(trip)
    store.add_session(_session(vin=OTHER, hours=1))

    assert [s.vin for s in store.sessions()][:2] == [VIN, VIN]
    assert len(store.sessions(start=START + timedelta(hours=12))) == 2
    assert len(store.sessions(VIN, end=START + timedelta(hours=12))) == 1
    assert len(store.sessions(limit=2)) == 2
    assert len(store.trips()) == 3
    assert (
        len(store.trips(OTHER, start=START + timedelta(hours=12), end=START + timedelta(hours=30)))
        == 1
    )
    assert len(store.trips(limit=1)) == 1


async def test_an_import_that_brings_nothing_new_saves_nothing(hass: HomeAssistant) -> None:
    store = HistoryStore(hass, "entry-1")
    await store.async_load()

    assert store.import_cardata_sessions(VIN, None) == (0, 0)
    assert store.import_cardata_sessions(VIN, [{"no": "session"}]) == (0, 0)


async def test_an_import_seen_before_adds_nothing(hass: HomeAssistant) -> None:
    store = HistoryStore(hass, "entry-1")
    await store.async_load()
    begin = int(START.timestamp())
    raw = {
        "startTime": begin,
        "endTime": begin + 3600,
        "energyConsumedFromPowerGridKwh": 15.9,
        "displayedStartSoc": 66,
        "displayedSoc": 82,
    }

    assert store.import_cardata_sessions(VIN, [raw]) == (1, 0)
    with patch.object(store, "async_schedule_save") as save:
        assert store.import_cardata_sessions(VIN, [raw]) == (0, 0)
    save.assert_not_called()
    assert len(store.sessions(VIN)) == 1


async def test_the_days_outside_temperature_survives_and_goes_with_the_car(
    hass: HomeAssistant, hass_storage
) -> None:
    reading = {"date": "2026-11-14", "temp_c": 5.0, "source": "car"}
    hass_storage[KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": KEY,
        "data": {"schema": SCHEMA_VERSION, "outside": {VIN: reading, OTHER: "garbage"}},
    }
    store = HistoryStore(hass, "entry-1")
    await store.async_load()
    assert store.outside(VIN) == reading
    assert store.outside(OTHER) is None

    store.async_set_outside(OTHER, reading)
    await store.async_save_now()
    assert hass_storage[KEY]["data"]["outside"][OTHER] == reading

    store.forget_vehicle(VIN)
    assert store.outside(VIN) is None
    await store.async_clear()
    assert store.outside(OTHER) is None


# -- the hot sections apart (review H9) ----------------------------------------------


def _stored(hass_storage, key: str, data: dict) -> None:
    hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": data}


async def test_a_reading_on_the_road_saves_the_state_not_the_archive(
    hass: HomeAssistant, hass_storage
) -> None:
    """H9: each kilometre rewrote every charge and trip, half a second with routes."""

    store = HistoryStore(hass, "entry-1")
    await store.async_load()
    store.add_session(_session())
    await store.async_save_now()
    await hass.async_block_till_done()
    archived = hass_storage[KEY]["data"]

    store.async_note_odometer(VIN, START.date(), 12345.0)
    with patch.object(store._store, "async_delay_save") as archive:
        store.async_note_odometer(VIN, START.date() + timedelta(days=1), 12400.0)
    archive.assert_not_called()

    await store.async_save_now()
    await hass.async_block_till_done()
    assert hass_storage[STATE]["data"]["odometer"][VIN]
    # The archive still carries the hot sections: an older release reads only it.
    assert "odometer" in hass_storage[KEY]["data"]
    assert hass_storage[KEY]["data"]["sessions"] == archived["sessions"]


async def test_the_newer_copy_of_the_hot_sections_wins(hass: HomeAssistant, hass_storage) -> None:
    now = datetime.now(UTC)
    _stored(
        hass_storage,
        KEY,
        {
            "schema": SCHEMA_VERSION,
            "saved_at": (now - timedelta(minutes=5)).isoformat(),
            "odometer": {VIN: {"2026-12-01": 100.0}},
        },
    )
    _stored(
        hass_storage,
        STATE,
        {
            "schema": SCHEMA_VERSION,
            "saved_at": now.isoformat(),
            "odometer": {VIN: {"2026-12-01": 100.0, "2026-12-02": 150.0}},
        },
    )
    store = HistoryStore(hass, "entry-1")
    await store.async_load()
    assert store.odometer_log(VIN) == {"2026-12-01": 100.0, "2026-12-02": 150.0}

    # An archive saved after the state is the newer copy.
    hass_storage[STATE]["data"]["saved_at"] = (now - timedelta(hours=1)).isoformat()
    older = HistoryStore(hass, "entry-1")
    await older.async_load()
    assert older.odometer_log(VIN) == {"2026-12-01": 100.0}


async def test_a_state_without_an_archive_or_from_a_newer_release(
    hass: HomeAssistant, hass_storage, caplog
) -> None:
    _stored(hass_storage, STATE, {"schema": SCHEMA_VERSION, "plug_ins": {VIN: START.isoformat()}})
    store = HistoryStore(hass, "entry-1")
    await store.async_load()
    assert store.plugged_at(VIN) == START

    _stored(hass_storage, KEY, {"schema": SCHEMA_VERSION, "plug_ins": {}})
    _stored(hass_storage, STATE, {"schema": SCHEMA_VERSION + 1, "plug_ins": {VIN: "x"}})
    newer = HistoryStore(hass, "entry-1")
    await newer.async_load()
    assert newer.plugged_at(VIN) is None

    with patch.object(newer._state_store, "async_load", side_effect=ValueError("bad")):
        await newer.async_load()
    assert "using the archive's copy" in caplog.text


async def test_deleting_the_history_deletes_both(hass: HomeAssistant, hass_storage) -> None:
    store = HistoryStore(hass, "entry-1")
    await store.async_load()
    store.add_session(_session())
    store.async_set_plugged_at(VIN, START)
    await store.async_save_now()
    await hass.async_block_till_done()
    assert KEY in hass_storage and STATE in hass_storage

    await store.async_clear()
    await hass.async_block_till_done()
    assert KEY not in hass_storage and STATE not in hass_storage
