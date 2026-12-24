"""Unit tests for importing BMW's REST charging history.

Covers the payload mapping and the enrich-in-place merge without an HA install
(``history.store``, which persists, is excluded on purpose). The merge is the
part that must not regress: importing a charge that also streamed live has to
update the existing session, never duplicate it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

models = load_module("history.models")
cardata_history = load_module("history.cardata_history")
pricing = load_module("history.pricing")

ChargingSession = models.ChargingSession
session_from_cardata = cardata_history.session_from_cardata
merge_cardata_sessions = cardata_history.merge_cardata_sessions

# 2026-07-19 09:14:04 UTC-ish; exact value only matters for round-tripping.
START_EPOCH = 1784628184
START_DT = datetime.fromtimestamp(START_EPOCH, tz=UTC)


def _raw(**overrides) -> dict:
    raw = {
        "startTime": START_EPOCH,
        "endTime": START_EPOCH + 3600,
        "energyConsumedFromPowerGridKwh": 15.92,
        "displayedStartSoc": 66,
        "displayedSoc": 82,
        "mileage": 17796,
        "mileageUnits": "KM",
        "chargingLocation": {
            "municipality": "Stockerau",
            "formattedAddress": "Professor-Otto-Zeiller-Straße 24, 2000 Stockerau",
            "mapMatchedLatitude": 48.39092,
            "mapMatchedLongitude": 16.22995,
        },
        "chargingBlocks": [
            {"startTime": START_EPOCH, "endTime": START_EPOCH + 60, "averagePowerGridKw": 10.8},
            {
                "startTime": START_EPOCH + 60,
                "endTime": START_EPOCH + 120,
                "averagePowerGridKw": 11.2,
            },
            {
                "startTime": START_EPOCH + 120,
                "endTime": START_EPOCH + 180,
                "averagePowerGridKw": 3.5,
            },
        ],
    }
    raw.update(overrides)
    return raw


# A tariff is only ever applied to a charge at home (#97); the fixture's own
# address is a public charger.
_HOME = {"zone_fn": lambda lat, lon: "Home", "home_zone": "Home"}


# --- mapping ---------------------------------------------------------------


def test_maps_core_fields():
    session = session_from_cardata("WBY1", _raw())
    assert session is not None
    assert session.vin == "WBY1"
    assert session.start == START_DT
    assert session.end == START_DT + timedelta(hours=1)
    assert session.grid_kwh == 15.92
    assert session.energy_kwh is None  # battery-side is never invented from REST
    assert session.soc_start == 66
    assert session.soc_end == 82
    assert session.mileage_km == 17796
    assert session.enriched is True
    # Without a zone resolver the point matches no zone, so BMW's own address is
    # kept as the label -- raw coordinates are never persisted.
    assert session.location == {
        "zone": None,
        "address": "Professor-Otto-Zeiller-Straße 24, 2000 Stockerau",
    }


def test_zone_fn_resolves_location():
    session = session_from_cardata("WBY1", _raw(), zone_fn=lambda lat, lon: "Home")
    # A matching zone wins over (and replaces) the address; no coordinates kept.
    assert session.location == {"zone": "Home"}


def test_address_kept_when_no_zone_matches():
    session = session_from_cardata("WBY1", _raw(), zone_fn=lambda lat, lon: None)
    assert session.location == {
        "zone": None,
        "address": "Professor-Otto-Zeiller-Straße 24, 2000 Stockerau",
    }


def test_location_dropped_without_coordinates_or_address():
    session = session_from_cardata("WBY1", _raw(chargingLocation={"municipality": "Stockerau"}))
    assert session.location is None


def test_peak_from_all_blocks_and_curve_offsets():
    session = session_from_cardata("WBY1", _raw())
    assert session.peak_power_kw == 11.2
    # Offsets are seconds since the session start, not epochs.
    assert session.power_curve[0] == [0.0, 10.8]
    assert session.power_curve[1] == [60.0, 11.2]


def test_ongoing_session_is_skipped():
    # The top-of-list charge has no endTime and no grid energy yet.
    assert (
        session_from_cardata("WBY1", _raw(endTime=None, energyConsumedFromPowerGridKwh=None))
        is None
    )


def test_miles_converted_to_km():
    session = session_from_cardata("WBY1", _raw(mileage=100, mileageUnits="MILES"))
    assert session.mileage_km == 160.9


def test_curve_downsampled_to_cap():
    blocks = [
        {"startTime": START_EPOCH + i, "averagePowerGridKw": 1.0 + i / 1000.0} for i in range(1000)
    ]
    session = session_from_cardata("WBY1", _raw(chargingBlocks=blocks))
    assert len(session.power_curve) <= cardata_history.MAX_CURVE_POINTS
    # Peak is taken before downsampling, so thinning never lowers it.
    assert session.peak_power_kw == round(1.0 + 999 / 1000.0, 3)


def test_cost_fn_backfills_from_grid_kwh():
    def cost_fn(grid_kwh):
        return pricing.fixed_cost(grid_kwh, 0.30, "EUR")

    session = session_from_cardata("WBY1", _raw(), cost_fn=cost_fn, **_HOME)
    assert session.cost == {"amount": round(15.92 * 0.30, 2), "currency": "EUR", "source": "tariff"}


def test_no_home_tariff_on_a_charge_elsewhere():
    """#97: the fixed tariff is the home price, not a public charger's."""

    def cost_fn(grid_kwh):
        return pricing.fixed_cost(grid_kwh, 0.30, "EUR")

    away = session_from_cardata("WBY1", _raw(), cost_fn=cost_fn, home_zone="Home")
    assert away.location["zone"] is None
    assert away.cost is None
    work = session_from_cardata(
        "WBY1", _raw(), cost_fn=cost_fn, zone_fn=lambda lat, lon: "Work", home_zone="Home"
    )
    assert work.cost is None
    # No position at all is not "elsewhere": priced as before.
    unplaced = session_from_cardata(
        "WBY1", _raw(chargingLocation=None), cost_fn=cost_fn, home_zone="Home"
    )
    assert unplaced.cost is not None


# --- merge / enrichment ----------------------------------------------------


def _live_session(**overrides) -> ChargingSession:
    """A session as the live stream would have recorded it (battery-side only)."""
    data = {
        "vin": "WBY1",
        "start": START_DT + timedelta(minutes=2),  # stream lag vs BMW's startTime
        "end": START_DT + timedelta(minutes=58),
        "energy_kwh": 14.0,
        "soc_start": 66.0,
    }
    data.update(overrides)
    return ChargingSession(**data)


def test_new_charge_is_added():
    result, added, updated = merge_cardata_sessions([], [session_from_cardata("WBY1", _raw())])
    assert (added, updated) == (1, 0)
    assert len(result) == 1


def test_overlapping_live_session_is_enriched_in_place():
    live = _live_session()
    live_id = live.id
    imported = session_from_cardata("WBY1", _raw())

    result, added, updated = merge_cardata_sessions([live], [imported])

    assert (added, updated) == (0, 1)
    assert len(result) == 1
    survivor = result[0]
    # Kept the live session's identity/timeline (no duplicate on the card)...
    assert survivor.id == live_id
    assert survivor.start == live.start
    assert survivor.energy_kwh == 14.0  # battery-side figure preserved
    # ...but gained BMW's measured grid figure and metadata.
    assert survivor.grid_kwh == 15.92
    assert survivor.mileage_km == 17796
    assert survivor.enriched is True


def test_import_is_idempotent():
    live = _live_session()
    imported = session_from_cardata("WBY1", _raw())
    once, _, _ = merge_cardata_sessions([live], [imported])
    twice, added, updated = merge_cardata_sessions(once, [session_from_cardata("WBY1", _raw())])
    assert (added, updated) == (0, 0), "nothing changed, so nothing is counted"
    assert len(twice) == 1


def test_reimport_upgrades_unresolved_location_to_zone():
    # A legacy record imported before the zone lookup existed: no zone.
    legacy = session_from_cardata("WBY1", _raw())
    assert legacy.location == {
        "zone": None,
        "address": "Professor-Otto-Zeiller-Straße 24, 2000 Stockerau",
    }
    # Re-importing now that the point resolves to a zone corrects it in place.
    fresh = session_from_cardata("WBY1", _raw(), zone_fn=lambda lat, lon: "Home")
    result, added, updated = merge_cardata_sessions([legacy], [fresh])
    assert (added, updated) == (0, 1)
    assert result[0].location == {"zone": "Home"}


def _assumed_home(**overrides) -> ChargingSession:
    """A charge with no position, metered and priced as *Home, assumed*."""

    data = {
        "location": None,
        "location_assumed": True,
        "grid_kwh": 16.5,
        "grid_source": "meter",
        "energy_mix": {"grid": 16.5, "solar_percent": 0.0},
        "cost": {"amount": 4.95, "currency": "EUR", "source": "tariff"},
    }
    return _live_session(**{**data, **overrides})


def test_an_assumed_home_charge_bmw_places_elsewhere_loses_the_house_figures():
    """Review G8: BMW's location replaced the guess, the home figures stayed.

    The charge was then filed at a public charger with the wallbox's kWh, the
    house's energy mix and the home tariff on it.
    """

    imported = session_from_cardata("WBY1", _raw(), home_zone="Home")
    (survivor,), _added, updated = merge_cardata_sessions(
        [_assumed_home()], [imported], home_zone="Home"
    )

    assert updated == 1
    assert survivor.location["zone"] is None
    assert survivor.location_assumed is False
    assert (survivor.grid_kwh, survivor.grid_source) == (15.92, "bmw")
    assert survivor.energy_mix is None
    assert survivor.cost is None


def test_an_assumed_home_charge_bmw_places_at_home_keeps_them():
    imported = session_from_cardata(
        "WBY1", _raw(), zone_fn=lambda lat, lon: "Home", home_zone="Home"
    )
    (survivor,), _added, _updated = merge_cardata_sessions(
        [_assumed_home()], [imported], home_zone="Home"
    )

    assert survivor.location == {"zone": "Home"}
    assert survivor.location_assumed is False
    assert (survivor.grid_kwh, survivor.grid_source) == (16.5, "meter")
    assert survivor.energy_mix is not None
    assert survivor.cost["source"] == "tariff"


def test_a_cost_entered_on_an_assumed_home_charge_bmw_places_elsewhere_stays():
    entered = pricing.entered_cost(
        12.0, "EUR", {"amount": 4.95, "currency": "EUR", "source": "tariff"}
    )
    imported = session_from_cardata("WBY1", _raw(), home_zone="Home")
    (survivor,), _added, _updated = merge_cardata_sessions(
        [_assumed_home(cost=entered)], [imported], home_zone="Home"
    )

    assert survivor.cost["amount"] == 12.0
    # Clearing it later brings back what is known now: nothing from the tariff.
    assert survivor.cost.get("replaced") is None


def test_reimport_does_not_downgrade_a_resolved_zone():
    resolved = session_from_cardata("WBY1", _raw(), zone_fn=lambda lat, lon: "Home")
    # A later import whose point matched no zone must not blank the Home label.
    blank = session_from_cardata("WBY1", _raw(), zone_fn=lambda lat, lon: None)
    result, _, updated = merge_cardata_sessions([resolved], [blank])
    assert updated == 0, "it brought nothing the record lacked"
    assert result[0].location == {"zone": "Home"}


def test_distinct_charges_stay_separate():
    first = session_from_cardata("WBY1", _raw())
    later = session_from_cardata(
        "WBY1",
        _raw(startTime=START_EPOCH + 6 * 3600, endTime=START_EPOCH + 7 * 3600),
    )
    result, added, updated = merge_cardata_sessions([], [first, later])
    assert (added, updated) == (2, 0)
    assert len(result) == 2


def test_status_flap_fragments_are_collapsed():
    # One physical plug-in that a charging.status flap split into two live
    # sessions: a short fragment then the bulk of the charge. Both fall inside
    # BMW's charge window.
    fragment = _live_session(
        start=START_DT + timedelta(minutes=2),
        end=START_DT + timedelta(minutes=5),
        energy_kwh=1.0,
        soc_start=66.0,
        soc_end=67.0,
        peak_power_kw=3.5,
    )
    bulk = _live_session(
        start=START_DT + timedelta(minutes=6),
        end=START_DT + timedelta(minutes=58),
        energy_kwh=13.0,
        soc_start=67.0,
        soc_end=82.0,
        peak_power_kw=11.0,
    )
    imported = session_from_cardata("WBY1", _raw())

    result, added, updated = merge_cardata_sessions([fragment, bulk], [imported])

    # Collapsed to a single enriched record -- not two live fragments plus an
    # import, which would triple-count the energy in the monthly total.
    assert (added, updated) == (0, 1)
    assert len(result) == 1
    survivor = result[0]
    assert survivor.enriched is True
    assert survivor.grid_kwh == 15.92
    # The one figure every aggregate counts is BMW's grid energy, once.
    assert survivor.effective_energy_kwh == 15.92
    # Timeline and SoC swing span the whole charge, not the one merge target.
    assert survivor.start == START_DT + timedelta(minutes=2)
    assert survivor.soc_start == 66.0
    assert survivor.soc_end == 82.0
    # Peak is the max across the fragments and BMW's own curve (11.2 kW here).
    assert survivor.peak_power_kw == 11.2


def test_reimport_heals_a_previously_split_charge():
    # The state a pre-fix build leaves behind: the import enriched one fragment
    # and orphaned the other as a live-only record.
    enriched = _live_session(
        start=START_DT + timedelta(minutes=2),
        end=START_DT + timedelta(minutes=5),
        energy_kwh=1.0,
        grid_kwh=15.92,
        enriched=True,
    )
    orphan = _live_session(
        start=START_DT + timedelta(minutes=6),
        end=START_DT + timedelta(minutes=58),
        energy_kwh=13.0,
    )

    result, added, updated = merge_cardata_sessions(
        [enriched, orphan], [session_from_cardata("WBY1", _raw())]
    )

    # A single re-import reconciles them: the enriched half survives, the
    # live-only orphan is absorbed.
    assert (added, updated) == (0, 1)
    assert len(result) == 1
    assert result[0].enriched is True
    assert result[0].effective_energy_kwh == 15.92


# --- repairing a frozen SoC arc (issue #6) ---------------------------------


def _frozen_session(**overrides) -> ChargingSession:
    """A charge as a pre-v0.9.6 build stored it: SoC never streamed."""
    data = {
        "soc_start": 38.0,
        "soc_end": 38.0,
        "energy_kwh": 1.4,  # the energy ceiling's bare margin
        "cost": {"amount": 0.42, "currency": "EUR", "source": "tariff"},
        "energy_mix": {"pv": 0.4, "grid": 1.0, "solar_percent": 28.6},
    }
    data.update(overrides)
    return _live_session(**data)


def test_import_repairs_a_frozen_soc_arc():
    frozen = _frozen_session()
    frozen_id = frozen.id

    result, added, updated = merge_cardata_sessions(
        [frozen], [session_from_cardata("WBY1", _raw())]
    )

    assert (added, updated) == (0, 1)
    survivor = result[0]
    assert survivor.id == frozen_id
    assert (survivor.soc_start, survivor.soc_end) == (66, 82)
    assert survivor.grid_kwh == 15.92
    # Everything that accrued from the capped figure is dropped, not kept wrong.
    assert survivor.energy_kwh is None
    assert survivor.energy_mix is None
    # A live-price cost can't be rebuilt: kept, but no longer passed off as whole.
    assert survivor.cost == {
        "amount": 0.42,
        "currency": "EUR",
        "source": "tariff",
        "partial": True,
    }


def test_repaired_charge_is_costed_again_on_a_fixed_tariff():
    def cost_fn(grid_kwh):
        return pricing.fixed_cost(grid_kwh, 0.30, "EUR")

    result, _, _ = merge_cardata_sessions(
        [_frozen_session()], [session_from_cardata("WBY1", _raw(), cost_fn=cost_fn, **_HOME)]
    )
    assert result[0].cost == {
        "amount": round(15.92 * 0.30, 2),
        "currency": "EUR",
        "source": "tariff",
    }


def test_a_rise_of_exactly_the_threshold_repairs():
    result, _, _ = merge_cardata_sessions(
        [_frozen_session()],
        [session_from_cardata("WBY1", _raw(displayedStartSoc=38, displayedSoc=40))],
    )
    assert (result[0].soc_start, result[0].soc_end) == (38, 40)
    assert result[0].energy_kwh is None


def test_frozen_soc_repair_is_idempotent():
    once, _, _ = merge_cardata_sessions([_frozen_session()], [session_from_cardata("WBY1", _raw())])
    twice, added, updated = merge_cardata_sessions(once, [session_from_cardata("WBY1", _raw())])
    assert (added, updated) == (0, 0)
    assert len(twice) == 1
    assert (twice[0].soc_start, twice[0].soc_end) == (66, 82)
    assert twice[0].cost["partial"] is True


def _assert_untouched(existing: ChargingSession, raw: dict) -> None:
    before = existing.to_dict()
    result, _, _ = merge_cardata_sessions([existing], [session_from_cardata("WBY1", raw)])
    assert len(result) == 1
    survivor = result[0]
    assert (survivor.soc_start, survivor.soc_end) == (before["soc_start"], before["soc_end"])
    assert survivor.energy_kwh == before["energy_kwh"]
    assert survivor.energy_mix == before["energy_mix"]
    assert not (survivor.cost or {}).get("partial")


def test_flat_on_both_sides_is_left_alone():
    # Plugged in at full charge, pre-heating: grid energy flows, SoC really is flat.
    _assert_untouched(
        _frozen_session(soc_start=80.0, soc_end=80.0, energy_kwh=2.1),
        _raw(displayedStartSoc=80, displayedSoc=80, energyConsumedFromPowerGridKwh=2.3),
    )


def test_a_one_point_rise_is_left_alone():
    # A small top-up whose single step landed on BMW's side of the rounding only.
    _assert_untouched(
        _frozen_session(soc_start=80.0, soc_end=80.0, energy_kwh=0.9),
        _raw(displayedStartSoc=80, displayedSoc=81, energyConsumedFromPowerGridKwh=1.0),
    )


def test_a_real_arc_is_left_alone():
    _assert_untouched(
        _frozen_session(soc_start=66.0, soc_end=81.0, energy_kwh=14.0),
        _raw(),
    )


def test_a_restart_cut_record_is_left_alone():
    _assert_untouched(_frozen_session(late_start=True), _raw())
    _assert_untouched(_frozen_session(interrupted=True), _raw())


def test_a_record_reaching_outside_bmws_window_is_left_alone():
    # Overlaps BMW's charge through the merge tolerance but runs well past its
    # end, so it is a neighbouring charge, not a stale copy of this one.
    _assert_untouched(
        _frozen_session(
            start=START_DT + timedelta(minutes=40),
            end=START_DT + timedelta(minutes=100),
        ),
        _raw(),
    )


def test_bmw_without_soc_is_left_alone():
    _assert_untouched(_frozen_session(), _raw(displayedStartSoc=None, displayedSoc=None))


# --- the wallbox meter's figure survives the merge -------------------------
#
# Merging BMW's history used to replace a home charge's meter-measured
# ``grid_kwh`` with BMW's own figure. The meter's is the exact one, and the
# only kind the meter model may learn from (``history/meter_rate.py``), so every
# enriched home charge silently dropped out of what teaches it.

_TARIFF_COST = {"amount": 3.81, "currency": "EUR", "source": "tariff"}


def _metered_session(**overrides) -> ChargingSession:
    data = {
        "grid_kwh": 15.31,
        "grid_source": "meter",
        "cost": dict(_TARIFF_COST),
        "location": {"zone": "Home"},
    }
    data.update(overrides)
    return _live_session(**data)


def test_the_meters_grid_figure_survives_enrichment():
    imported = session_from_cardata("WBY1", _raw())
    assert imported.grid_source == "bmw"

    result, _, updated = merge_cardata_sessions([_metered_session()], [imported])

    assert updated == 1
    survivor = result[0]
    assert survivor.grid_kwh == 15.31
    assert survivor.grid_source == "meter"
    assert survivor.enriched is True
    # The rest of BMW's record still lands.
    assert survivor.mileage_km == 17796
    assert survivor.soc_end == 82


def test_the_cost_billed_from_the_meter_stays_with_it():
    """BMW's tariff cost is priced on BMW's kWh; the meter's is the matching one."""

    priced = session_from_cardata(
        "WBY1", _raw(), cost_fn=lambda kwh: {**_TARIFF_COST, "amount": 9.0}, **_HOME
    )
    result, _, _ = merge_cardata_sessions([_metered_session()], [priced])
    assert result[0].cost == _TARIFF_COST


def test_bmws_own_billed_cost_still_wins():
    billed = {"amount": 5.5, "currency": "EUR", "source": "bmw"}
    priced = session_from_cardata("WBY1", _raw(), cost_fn=lambda kwh: billed, **_HOME)
    result, _, _ = merge_cardata_sessions([_metered_session()], [priced])
    assert result[0].cost == billed


# --- an amount the user entered (#324) ------------------------------------


def test_an_entered_amount_keeps_what_it_replaces_and_gives_it_back():
    entered = pricing.entered_cost(23.4, "EUR", _TARIFF_COST)
    assert entered == {
        "amount": 23.4,
        "currency": "EUR",
        "source": "user",
        "replaced": _TARIFF_COST,
    }
    # A second amount keeps the original underneath, not the first typed one.
    again = pricing.entered_cost(25, "EUR", entered)
    assert again["amount"] == 25.0 and again["replaced"] == _TARIFF_COST
    assert pricing.cleared_cost(again) == _TARIFF_COST
    # Nothing underneath (an away charge): clearing leaves no cost.
    assert "replaced" not in pricing.entered_cost(9, "EUR", None)
    assert pricing.cleared_cost(pricing.entered_cost(9, "EUR", None)) is None
    # Clearing a cost nobody entered changes nothing.
    assert pricing.cleared_cost(_TARIFF_COST) == _TARIFF_COST


def test_an_entered_amount_keeps_its_fees_apart():
    """D#398: a public charger's time fee, inside the receipt's total."""

    entered = pricing.entered_cost(23.4, "CHF", None, fees=4.504)
    assert (entered["amount"], entered["fees"]) == (23.4, 4.5)
    assert "fees" not in pricing.entered_cost(23.4, "CHF", None, fees=0)


def test_bmws_history_does_not_overwrite_an_entered_amount():
    billed = {"amount": 5.5, "currency": "EUR", "source": "bmw"}
    priced = session_from_cardata("WBY1", _raw(), cost_fn=lambda kwh: billed, **_HOME)
    mine = _metered_session(cost=pricing.entered_cost(30.0, "EUR", _TARIFF_COST))

    result, _, _ = merge_cardata_sessions([mine], [priced])

    cost = result[0].cost
    assert (cost["amount"], cost["source"]) == (30.0, "user")
    # BMW's billed figure lands underneath, where clearing will find it.
    assert cost["replaced"] == billed
    assert pricing.cleared_cost(cost) == billed


def test_an_entered_amount_on_a_frozen_arc_is_not_flagged_partial():
    frozen = _frozen_session(cost=pricing.entered_cost(12.0, "EUR", _TARIFF_COST))
    result, _, _ = merge_cardata_sessions([frozen], [session_from_cardata("WBY1", _raw())])
    cost = result[0].cost
    assert cost["source"] == "user" and "partial" not in cost
    assert cost["replaced"]["partial"] is True


def test_a_charge_without_a_meter_figure_takes_bmws():
    result, _, _ = merge_cardata_sessions([_live_session()], [session_from_cardata("WBY1", _raw())])
    assert result[0].grid_kwh == 15.92
    assert result[0].grid_source == "bmw"


def test_a_frozen_arc_keeps_the_meters_cost_and_mix():
    """Billed and attributed from the meter's steps, they never saw the cap."""

    mix = {"pv": 4.0, "grid": 11.31, "solar_percent": 26.1}
    frozen = _frozen_session(grid_kwh=15.31, grid_source="meter", energy_mix=mix)
    result, _, _ = merge_cardata_sessions([frozen], [session_from_cardata("WBY1", _raw())])

    survivor = result[0]
    assert (survivor.soc_start, survivor.soc_end) == (66, 82)
    assert survivor.energy_kwh is None  # the battery side was capped all the same
    assert survivor.grid_kwh == 15.31
    assert survivor.energy_mix == mix
    assert "partial" not in survivor.cost


def test_folded_fragments_hand_the_whole_charge_to_bmws_figure():
    """The meter measured one fragment; widened past it, it no longer covers the record."""

    metered = _metered_session(end=START_DT + timedelta(minutes=40))
    fragment = _live_session(
        start=START_DT + timedelta(minutes=42),
        end=START_DT + timedelta(minutes=58),
        energy_kwh=3.0,
    )
    result, _, _ = merge_cardata_sessions(
        [metered, fragment], [session_from_cardata("WBY1", _raw())]
    )

    assert len(result) == 1
    assert result[0].id == metered.id
    assert result[0].grid_kwh == 15.92
    assert result[0].grid_source == "bmw"


def test_grid_source_round_trips_and_is_inferred_for_old_records():
    metered = _metered_session(end=START_DT + timedelta(hours=1))
    assert ChargingSession.from_dict(metered.to_dict()).grid_source == "meter"

    old_live = _live_session(grid_kwh=12.0).to_dict()
    old_live.pop("grid_source")
    assert ChargingSession.from_dict(old_live).grid_source == "meter"

    # Enriched before the source was kept: the figure may be either.
    old_enriched = _live_session(grid_kwh=12.0, enriched=True).to_dict()
    old_enriched.pop("grid_source")
    assert ChargingSession.from_dict(old_enriched).grid_source is None

    no_figure = _live_session().to_dict()
    no_figure.pop("grid_source")
    assert ChargingSession.from_dict(no_figure).grid_source is None


# --- charging places (Remember charging locations) ---------------------------


def test_coordinates_are_dropped_unless_remembered():
    assert "lat" not in session_from_cardata("WBY1", _raw()).location
    kept = session_from_cardata("WBY1", _raw(), keep_coordinates=True).location
    assert (kept["lat"], kept["lon"]) == (48.39092, 16.22995)
    home = session_from_cardata("WBY1", _raw(), keep_coordinates=True, **_HOME).location
    assert home == {"zone": "Home", "lat": 48.39092, "lon": 16.22995}


def _matches(*names):
    return {"potentialChargingPointMatches": [{"providerName": n, "city": "X"} for n in names]}


def test_provider_only_when_every_candidate_agrees():
    agreed = session_from_cardata("WBY1", _raw(publicChargingPoint=_matches("Ionity", "Ionity")))
    assert agreed.location["provider"] == "Ionity"

    torn = session_from_cardata("WBY1", _raw(publicChargingPoint=_matches("Ionity", "EnBW")))
    assert "provider" not in torn.location

    at_home = session_from_cardata("WBY1", _raw(publicChargingPoint=_matches("Ionity")), **_HOME)
    assert at_home.location == {"zone": "Home"}


def test_preconditioning_flag_is_carried():
    assert session_from_cardata("WBY1", _raw(isPreconditioningActivated=True)).preconditioned
    assert (
        session_from_cardata("WBY1", _raw(isPreconditioningActivated=False)).preconditioned is False
    )
    assert session_from_cardata("WBY1", _raw()).preconditioned is None


def test_merge_adds_what_bmw_knows_about_the_same_place():
    """A live charge at a public point keeps its place and gains the operator."""

    live = ChargingSession(
        vin="WBY1",
        start=START_DT + timedelta(minutes=2),
        end=START_DT + timedelta(minutes=58),
        energy_kwh=14.0,
        location={"zone": None, "address": "Somewhere"},
    )
    imported = session_from_cardata(
        "WBY1",
        _raw(publicChargingPoint=_matches("Ionity"), isPreconditioningActivated=True),
        keep_coordinates=True,
    )
    merged, added, updated = merge_cardata_sessions([live], [imported])

    assert (added, updated) == (0, 1)
    (session,) = merged
    assert session.location["address"] == "Somewhere"
    assert session.location["provider"] == "Ionity"
    assert session.location["lat"] == 48.39092
    assert session.preconditioned is True


def test_new_fields_survive_a_round_trip():
    session = session_from_cardata("WBY1", _raw(isPreconditioningActivated=True))
    session.charge_method = "dc"
    again = ChargingSession.from_dict(session.to_dict())
    assert again.charge_method == "dc"
    assert again.preconditioned is True


# --- what BMW sends that cannot be read ---------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"startTime": "never"},  # not an epoch
        {"endTime": START_EPOCH - 60},  # ends before it starts
        {"endTime": None},  # still charging
    ],
)
def test_an_entry_without_a_readable_span_is_skipped(overrides) -> None:
    assert cardata_history.session_from_cardata("VIN", _raw(**overrides)) is None
    assert cardata_history.session_from_cardata("VIN", ["not", "an", "entry"]) is None


def test_unreadable_fields_are_left_empty_not_guessed() -> None:
    session = cardata_history.session_from_cardata(
        "VIN",
        _raw(
            mileage=None,
            displayedSoc="full",
            chargingLocation={"mapMatchedLatitude": 48.4, "mapMatchedLongitude": 16.2},
            publicChargingPoint={"potentialChargingPointMatches": "one"},
            chargingBlocks=[
                "junk",
                {"averagePowerGridKw": None},
                {"averagePowerGridKw": 7.0},  # no start: counts for the peak only
                {"startTime": "soon", "averagePowerGridKw": 8.0},
                {"startTime": START_EPOCH - 60, "averagePowerGridKw": 9.0},  # before start
            ],
        ),
    )
    assert session.mileage_km is None and session.soc_end is None
    # Coordinates that name nothing: "public", not "assumed home".
    assert session.location == {"zone": None}
    assert session.power_curve == [] and session.peak_power_kw == 9.0


def test_blocks_that_are_not_a_list_make_no_curve() -> None:
    session = cardata_history.session_from_cardata("VIN", _raw(chargingBlocks={"a": 1}))
    assert session.power_curve == [] and session.peak_power_kw is None


@pytest.mark.parametrize(
    ("location", "rank"),
    [(None, 0), ({"zone": "zone.home"}, 2), ({"zone": None, "address": "Ring 1"}, 1), ({}, 0)],
)
def test_a_location_ranks_zone_over_address_over_nothing(location, rank) -> None:
    assert cardata_history._location_rank(location) == rank


# --- one BMW record, several metered runs (#369) ---------------------------------


def _run(start_min: float, end_min: float, *, grid: float, soc: tuple, **overrides):
    """A charging run as a car on a wallbox meter records it live."""

    data = {
        "vin": "WBY1",
        "start": START_DT + timedelta(minutes=start_min),
        "end": START_DT + timedelta(minutes=end_min),
        "energy_kwh": round(grid * 0.95, 3),
        "grid_kwh": grid,
        "grid_source": "meter",
        "soc_start": soc[0],
        "soc_end": soc[1],
        "cost": {"amount": round(grid * 0.3, 2), "currency": "EUR", "source": "tariff"},
        "energy_mix": {"grid": grid, "solar_percent": 0.0},
        "power_curve": [[0, 10.6], [60, 10.6]],
        "location": {"zone": "Home"},
    }
    data.update(overrides)
    return ChargingSession(**data)


def test_the_runs_of_one_plug_in_fold_into_bmws_record():
    """#369: BMW keeps one record from plug-in to unplug; we recorded three runs.

    A short charge at plug-in, the scheduled night charge, and preconditioning
    before the departure, all on the wallbox meter. They stayed three sessions
    after the import, and BMW's ``preconditioned`` landed on the run nearest
    BMW's start -- the short charge, which had nothing to do with it.
    """

    short = _run(0, 9, grid=1.2, soc=(20, 22))
    night = _run(740, 920, grid=30.0, soc=(22, 80))
    precon = _run(968, 976, grid=1.3, soc=(80, 80), preconditioning_only=True)
    imported = session_from_cardata(
        "WBY1",
        _raw(
            endTime=START_EPOCH + 984 * 60,
            energyConsumedFromPowerGridKwh=33.0,
            displayedStartSoc=20,
            displayedSoc=80,
            isPreconditioningActivated=True,
        ),
        **_HOME,
    )

    result, added, updated = merge_cardata_sessions([short, night, precon], [imported])

    assert (added, updated, len(result)) == (0, 1, 1)
    (whole,) = result
    assert (whole.start, whole.end) == (short.start, START_DT + timedelta(minutes=984))
    assert (whole.soc_start, whole.soc_end) == (20, 80)
    # The meter measured every run exactly: their sum, not BMW's estimate.
    assert (whole.grid_kwh, whole.grid_source) == (32.5, "meter")
    assert whole.energy_kwh == pytest.approx((1.2 + 30.0 + 1.3) * 0.95, abs=0.002)
    assert whole.cost == {"amount": 9.75, "currency": "EUR", "source": "tariff"}
    assert whole.energy_mix == {"grid": 32.5, "solar_percent": 0.0}
    # BMW's flag now describes the whole record, as BMW means it, and the
    # record is a charge, not only preconditioning.
    assert whole.preconditioned is True
    assert whole.preconditioning_only is False
    # The gaps between the runs are time paused with the cable in.
    assert whole.paused_s == (740 - 9) * 60 + (968 - 920) * 60 + (984 - 976) * 60
    # One curve across the runs, dropping to zero in each gap.
    assert [0, 10.6] in whole.power_curve and [9 * 60, 0.0] in whole.power_curve
    assert [740 * 60, 10.6] in whole.power_curve


def test_a_metered_charge_outside_bmws_record_stays_its_own():
    """Only runs inside BMW's window fold: the next plug-in is another charge."""

    inside = _run(0, 50, grid=10.0, soc=(20, 40))
    next_day = _run(60 * 24, 60 * 24 + 50, grid=9.0, soc=(30, 45))
    imported = session_from_cardata("WBY1", _raw(), **_HOME)

    result, _added, _updated = merge_cardata_sessions([inside, next_day], [imported])

    assert len(result) == 2
    assert next_day in result and next_day.grid_kwh == 9.0


def test_a_folded_plug_in_says_what_it_could_not_price_or_attribute():
    """A run billed with no price leaves the sum partial; one with no mix, its kWh unknown."""

    priced = _run(0, 9, grid=1.2, soc=(20, 22), power_curve=[[t * 30, 3.6] for t in range(100)])
    unpriced = _run(740, 920, grid=30.0, soc=(22, 80), cost=None, energy_mix=None)
    imported = session_from_cardata(
        "WBY1", _raw(endTime=START_EPOCH + 930 * 60, energyConsumedFromPowerGridKwh=32.0), **_HOME
    )

    (whole,), _added, _updated = merge_cardata_sessions([priced, unpriced], [imported])

    assert whole.cost == {
        "amount": 0.36,
        "currency": "EUR",
        "source": "tariff",
        "partial": True,
        "unpriced_kwh": 30.0,
    }
    assert whole.energy_mix == {"grid": 1.2, "unknown": 30.0, "solar_percent": 0.0}
    assert len(whole.power_curve) <= 120
    assert whole.grid_kwh == 31.2


# --- a charge that waited with the cable in (#484) ---------------------------

stats = load_module("history.stats")

# frostfuzz's iX1, price-optimised: plugged in 14:43:39 UTC, a short handshake,
# then nothing until 23:00:47, four hours at 8.45 kW, unplugged at 10:07:16.
PLUG_IN = int(datetime(2026, 11, 25, 14, 43, 39, tzinfo=UTC).timestamp())
NIGHT = PLUG_IN + 29828
UNPLUG = int(datetime(2026, 11, 26, 10, 7, 16, tzinfo=UTC).timestamp())


def _waited(**overrides) -> dict:
    return _raw(
        startTime=PLUG_IN,
        endTime=UNPLUG,
        energyConsumedFromPowerGridKwh=30.21,
        chargingBlocks=[
            {"startTime": PLUG_IN + 36, "endTime": PLUG_IN + 96, "averagePowerGridKw": 8.5},
            {"startTime": NIGHT, "endTime": NIGHT + 1800, "averagePowerGridKw": 8.45},
            {"startTime": NIGHT + 1800, "endTime": NIGHT + 12780, "averagePowerGridKw": 8.45},
        ],
        **overrides,
    )


def test_an_imported_charge_lands_in_the_hours_it_charged():
    """#484: the energy went to every hour the cable was in, at 1.56 kWh each."""

    session = session_from_cardata("WBY1", _waited())

    hours = stats.hourly_energy([session])

    assert sum(hours.values()) == pytest.approx(30.21, abs=0.01)
    waiting = [
        value
        for hour, value in hours.items()
        if datetime(2026, 11, 25, 15, tzinfo=UTC) <= hour < datetime(2026, 11, 25, 23, tzinfo=UTC)
    ]
    assert not waiting
    assert hours[datetime(2026, 11, 26, 0, tzinfo=UTC)] == pytest.approx(8.45, abs=0.1)
    assert not any(
        value for hour, value in hours.items() if hour >= datetime(2026, 11, 26, 4, tzinfo=UTC)
    )


def test_its_runs_wait_and_curve_say_when_it_charged():
    session = session_from_cardata("WBY1", _waited())

    assert [(run.start, run.end) for run in session.runs] == [
        (_at(PLUG_IN + 36), _at(PLUG_IN + 96)),
        (_at(NIGHT), _at(NIGHT + 12780)),
    ]
    assert sum(run.grid_kwh for run in session.runs) == pytest.approx(30.21, abs=0.002)
    assert session.paused_s == UNPLUG - PLUG_IN - 60 - 12780
    assert session.duration_s == 60 + 12780
    # Zero across the wait, as a folded plug-in's curve is.
    assert [96.0, 0.0] in session.power_curve
    assert session.power_curve[-1] == [float(NIGHT + 1800 - PLUG_IN), 8.45]


def test_a_charge_that_used_its_whole_window_keeps_no_runs():
    blocks = [
        {
            "startTime": START_EPOCH + 60 * i,
            "endTime": START_EPOCH + 60 * (i + 1),
            "averagePowerGridKw": 11.0,
        }
        for i in range(60)
    ]
    session = session_from_cardata("WBY1", _raw(chargingBlocks=blocks))

    assert (session.runs, session.paused_s) == ([], 0)
    assert all(power for _at_s, power in session.power_curve)


def test_a_reimport_gives_a_stored_charge_its_runs():
    """The charges imported before the fix heal on the next import, once."""

    stored = session_from_cardata("WBY1", _waited())
    stored.runs, stored.paused_s = [], 0
    stored.power_curve = [[36.0, 8.5], [29828.0, 8.45]]

    result, added, updated = merge_cardata_sessions(
        [stored], [session_from_cardata("WBY1", _waited())]
    )

    assert (added, updated, len(result)) == (0, 1, 1)
    assert len(stored.runs) == 2 and stored.paused_s == UNPLUG - PLUG_IN - 60 - 12780
    assert [96.0, 0.0] in stored.power_curve
    again = merge_cardata_sessions(result, [session_from_cardata("WBY1", _waited())])
    assert again[1:] == (0, 0)


def test_a_live_record_of_the_night_charge_keeps_its_own_window():
    """Live, the stream recorded only the stretch that charged: it needs no runs."""

    live = ChargingSession(
        vin="WBY1",
        start=_at(NIGHT),
        end=_at(NIGHT + 12780),
        soc_start=40,
        soc_end=80,
        energy_kwh=28.5,
        power_curve=[[0, 8.4]],
    )

    result, _added, _updated = merge_cardata_sessions(
        [live], [session_from_cardata("WBY1", _waited())]
    )

    assert result == [live]
    assert (live.start, live.end, live.runs, live.paused_s) == (
        _at(NIGHT),
        _at(NIGHT + 12780),
        [],
        0,
    )
    assert live.power_curve == [[0, 8.4]]


def _at(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, tz=UTC)


def test_the_handshake_and_the_night_recorded_live_become_bmws_runs():
    """Two live records of one plug-in, widened into one: BMW's runs say when it charged."""

    handshake = ChargingSession(
        vin="WBY1", start=_at(PLUG_IN + 40), end=_at(PLUG_IN + 100), energy_kwh=0.1
    )
    night = ChargingSession(
        vin="WBY1", start=_at(NIGHT + 20), end=_at(NIGHT + 12780), energy_kwh=28.5
    )

    result, _added, _updated = merge_cardata_sessions(
        [night, handshake], [session_from_cardata("WBY1", _waited())]
    )

    (whole,) = result
    assert len(whole.runs) == 2
    assert whole.paused_s == int((whole.end - whole.start).total_seconds()) - 60 - 12780
    hours = stats.hourly_energy([whole])
    assert not any(
        value
        for hour, value in hours.items()
        if datetime(2026, 11, 25, 15, tzinfo=UTC) <= hour < datetime(2026, 11, 25, 23, tzinfo=UTC)
    )


# --- two BMW charges minutes apart (#581) ----------------------------------


def _charge(start_min: float, end_min: float, **overrides) -> ChargingSession:
    return ChargingSession(
        vin="WBY1",
        start=START_DT + timedelta(minutes=start_min),
        end=START_DT + timedelta(minutes=end_min),
        **overrides,
    )


def _bmw_pair() -> list[ChargingSession]:
    """Two charges ten minutes apart, as BMW reports them."""

    def one(start_min, end_min, kwh, soc):
        return _charge(
            start_min,
            end_min,
            grid_kwh=kwh,
            grid_source="bmw",
            enriched=True,
            soc_start=soc[0],
            soc_end=soc[1],
            cost={"amount": kwh / 10, "currency": "CHF", "source": "tariff"},
        )

    return [one(0, 20, 30.0, (10, 40)), one(30, 50, 25.0, (40, 65))]


def _spans(sessions) -> list[tuple]:
    return sorted(
        (
            (item.start - START_DT).total_seconds() / 60,
            (item.end - START_DT).total_seconds() / 60,
            item.grid_kwh,
            item.energy_kwh,
        )
        for item in sessions
    )


# BMW's order must decide nothing: both ways round.
@pytest.mark.parametrize("order", [1, -1])
@pytest.mark.parametrize(
    ("live", "expected"),
    [
        ([], [(0, 20, 30.0, None), (30, 50, 25.0, None)]),
        ([(1, 20, 28.0)], [(1, 20, 30.0, 28.0), (30, 50, 25.0, None)]),
        ([(31, 50, 23.0)], [(0, 20, 30.0, None), (31, 50, 25.0, 23.0)]),
        (
            [(1, 20, 28.0), (31, 50, 23.0)],
            [(1, 20, 30.0, 28.0), (31, 50, 25.0, 23.0)],
        ),
        # The live record ended late, inside the next charge.
        ([(1, 33, 28.0)], [(1, 33, 30.0, 28.0), (30, 50, 25.0, None)]),
    ],
    ids=["none live", "first live", "second live", "both live", "first ended late"],
)
def test_two_bmw_charges_minutes_apart_stay_two(live, expected, order) -> None:
    existing = [_charge(start, end, energy_kwh=kwh) for start, end, kwh in live]
    merged, added, updated = merge_cardata_sessions(existing, _bmw_pair()[::order])
    assert _spans(merged) == expected
    assert (added, updated) == (2 - len(live), len(live))

    again, added, updated = merge_cardata_sessions(merged, _bmw_pair()[::order])
    assert _spans(again) == expected
    assert (added, updated) == (0, 0)


def test_a_second_charge_fetched_later_is_added() -> None:
    first, second = _bmw_pair()
    merged, added, _ = merge_cardata_sessions([first], [second])
    assert added == 1
    assert [item.grid_kwh for item in merged] == [25.0, 30.0]


def test_a_short_next_charge_is_no_fragment_of_the_one_before() -> None:
    first = _bmw_pair()[0]
    short = _charge(22, 24, grid_kwh=2.0, grid_source="bmw", enriched=True)
    live = [_charge(1, 20, energy_kwh=28.0), _charge(22, 24, energy_kwh=1.8)]
    merged, _, _ = merge_cardata_sessions(live, [first, short])
    assert _spans(merged) == [(1, 20, 30.0, 28.0), (22, 24, 2.0, 1.8)]


@pytest.mark.parametrize("order", [1, -1])
def test_one_live_record_over_two_bmw_charges_gets_their_sum(order) -> None:
    live = _charge(0, 50, energy_kwh=51.0)
    merged, added, updated = merge_cardata_sessions([live], _bmw_pair()[::order])
    assert (added, updated) == (0, 1)
    (whole,) = merged
    assert whole.grid_kwh == 55.0
    assert whole.energy_kwh == 51.0
    assert whole.cost["amount"] == 5.5
    assert (whole.soc_start, whole.soc_end) == (10, 65)
    assert [run.grid_kwh for run in whole.runs] == [30.0, 25.0]
    assert whole.paused_s == 600

    _, added, updated = merge_cardata_sessions(merged, _bmw_pair()[::order])
    assert (added, updated) == (0, 0)

    # A later fetch that begins between the two brings only the second.
    merged, _, _ = merge_cardata_sessions(merged, _bmw_pair()[1:])
    assert merged[0].grid_kwh == 55.0
    assert merged[0].cost["amount"] == 5.5


def test_a_sum_with_a_figure_missing_is_not_stored() -> None:
    first, second = _bmw_pair()
    second.grid_kwh = second.grid_source = None
    merged, _, _ = merge_cardata_sessions([_charge(0, 50, energy_kwh=51.0)], [first, second])
    assert merged[0].grid_kwh is None


def test_a_charge_bmw_lists_twice_is_one() -> None:
    merged, added, _ = merge_cardata_sessions([], [_bmw_pair()[0], _bmw_pair()[0]])
    assert added == 1
    assert _spans(merged) == [(0, 20, 30.0, None)]


def test_fetching_again_restores_a_charge_an_older_version_lost() -> None:
    damaged = _bmw_pair()[0]
    damaged.grid_kwh = 25.0
    merged, _, _ = merge_cardata_sessions([damaged], _bmw_pair())
    assert _spans(merged) == [(0, 20, 30.0, None), (30, 50, 25.0, None)]


def test_a_live_record_off_bmws_clock_is_not_added_twice() -> None:
    first = _bmw_pair()[0]
    merged, _, _ = merge_cardata_sessions([_charge(22, 30, energy_kwh=28.0)], [first])
    again, added, _ = merge_cardata_sessions(merged, [_bmw_pair()[0]])
    assert (len(again), added) == (1, 0)
