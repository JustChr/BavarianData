"""The *Trips that can't be real* repair (#407), through Home Assistant's own repairs API.

The rule (which trips count) is ``history/impossible_trips.py``'s, tested in
``tests/``; this checks the repair a user meets: raised at setup, its tick list,
what Submit removes and keeps, and that it clears.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC
from http import HTTPStatus

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.bavariandata.const import DOMAIN
from custom_components.bavariandata.history.store import SCHEMA_VERSION
from custom_components.bavariandata.history.trips import Trip

from .conftest import VIN, make_entry, set_up

ENTRY_ID = "entry-trips"
OTHER = "WBATEST0000000002"
START = datetime.now(UTC) - timedelta(days=3)
ISSUE_ID = f"impossible_trips_{ENTRY_ID}"


def _trip(km: float, seconds: int, *, vin: str = VIN, days: int = 0) -> Trip:
    start = START - timedelta(days=days)
    return Trip(
        vin=vin,
        start=start,
        end=start + timedelta(seconds=seconds),
        start_place={"label": "Home"},
        end_place={"label": "Home"},
        distance_km=km,
    )


GHOST = _trip(170.3, 0)
OLDER_GHOST = _trip(120.0, 0, vin=OTHER, days=1)
REAL = _trip(30.0, 1800, days=2)
SHORT_HOP = _trip(1.0, 0, days=4)


def _seed(hass_storage, *trips: Trip) -> None:
    by_vin: dict[str, list] = {}
    for trip in trips:
        by_vin.setdefault(trip.vin, []).append(trip.to_dict())
    key = f"{DOMAIN}_{ENTRY_ID}_history"
    hass_storage[key] = {
        "version": 1,
        "minor_version": 1,
        "key": key,
        "data": {"schema": SCHEMA_VERSION, "trips": by_vin},
    }


async def _loaded(hass: HomeAssistant):
    entry = make_entry(entry_id=ENTRY_ID)
    await set_up(hass, entry)
    assert await async_setup_component(hass, "repairs", {})
    return entry


async def _open_fix(client) -> dict:
    response = await client.post(
        "/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": ISSUE_ID}
    )
    assert response.status == HTTPStatus.OK
    return await response.json()


async def test_the_repair_removes_the_ticked_and_keeps_the_rest(
    hass: HomeAssistant, hass_client, hass_storage, no_bmw
) -> None:
    _seed(hass_storage, GHOST, OLDER_GHOST, REAL, SHORT_HOP)
    entry = await _loaded(hass)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID)
    assert issue is not None and issue.is_fixable
    assert issue.translation_key == "impossible_trips"

    client = await hass_client()
    flow = await _open_fix(client)
    assert flow["step_id"] == "confirm"
    field = flow["data_schema"][0]
    assert field["name"] == "remove"
    assert field["default"] == ["0", "1"]  # all ticked
    labels = [option["label"] for option in field["selector"]["select"]["options"]]
    # Two cars in the history: each line names its car, newest first; no VIN.
    assert labels[0].endswith("Home → Home · 170.3 km · 0 min")
    assert labels[1].endswith("120 km · 0 min")
    assert not any(VIN in label or OTHER in label for label in labels)

    # Keep the older one, remove the newer.
    response = await client.post(
        f"/api/repairs/issues/fix/{flow['flow_id']}", json={"remove": ["0"]}
    )
    assert (await response.json())["type"] == "create_entry"
    await hass.async_block_till_done()

    history = entry.runtime_data.history
    assert [trip.id for trip in history.trips()] == [OLDER_GHOST.id, REAL.id, SHORT_HOP.id]
    assert history.impossible_trips() == []
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID) is None

    # The choice survives a restart: the kept trip isn't offered again.
    await history.async_save_now()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID) is None
    assert len(entry.runtime_data.history.trips()) == 3


async def test_a_history_without_impossible_trips_raises_nothing(
    hass: HomeAssistant, hass_storage, no_bmw
) -> None:
    _seed(hass_storage, REAL, SHORT_HOP)
    await _loaded(hass)

    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_a_repair_with_nothing_left_clears_itself(
    hass: HomeAssistant, hass_client, hass_storage, no_bmw
) -> None:
    _seed(hass_storage, GHOST)
    entry = await _loaded(hass)
    entry.runtime_data.history.async_settle_impossible([GHOST], [])

    flow = await _open_fix(await hass_client())

    assert flow["type"] == "abort"
    assert flow["reason"] == "nothing_left"
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_an_unloaded_account_clears_the_repair_and_refuses_the_flow(
    hass: HomeAssistant, hass_client, hass_storage, no_bmw
) -> None:
    _seed(hass_storage, GHOST)
    entry = await _loaded(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID) is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID) is None

    # A stale dialog opened anyway: nothing to work on.
    from custom_components.bavariandata.repairs import async_create_fix_flow  # noqa: PLC0415

    flow = await async_create_fix_flow(hass, ISSUE_ID, None)
    flow.hass = hass
    result = await flow.async_step_init()
    assert result["type"] == "abort"
    assert result["reason"] == "not_loaded"
