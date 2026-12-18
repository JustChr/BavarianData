"""The Assist tools' answers: what they say, and what they never say (``assist.py``)."""

from __future__ import annotations

import json
import pathlib

import yaml

from .conftest import load_module

assist = load_module("assist")

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_VIN = "WBA00000000000001"


def test_scrub_drops_identifiers_and_positions_at_any_depth():
    raw = {
        "vin": _VIN,
        "summary": {
            "best_trip": {"id": f"{_VIN}-123", "label": "Work", "distance_km": 34.0},
            "top_destinations": [{"label": "Home", "count": 3, "latitude": 48.1}],
        },
        "sessions": [{"power_curve": [1, 2, 3], "location": {"zone": "Home", "lon": 11.5}}],
    }
    clean = assist.scrub(raw)
    text = json.dumps(clean)
    assert _VIN not in text
    for key in ("vin", '"id"', "latitude", "power_curve", '"lon"'):
        assert key not in text
    assert clean["summary"]["best_trip"] == {"label": "Work", "distance_km": 34.0}
    assert clean["sessions"][0]["location"] == {"zone": "Home"}


def test_scrub_masks_a_vin_inside_any_string():
    assert assist.scrub({"note": f"trip {_VIN} done"}) == {"note": "trip (hidden) done"}


def test_in_unit_renames_and_converts_distance_fields_only():
    value = {
        "range_km": 160.9344,
        "km_per_day_left": 16.09344,
        "kwh_per_100km": 10.0,
        "cost_per_100km": 1.0,
        "this_month": {"km": 1609.344, "partial": True},
        "battery_percent": 80,
        "round_trip": True,
    }
    miles = assist.in_unit(value, "mi")
    assert miles == {
        "range_mi": 100.0,
        "mi_per_day_left": 10.0,
        "kwh_per_100mi": 16.1,
        "cost_per_100mi": 1.6,
        "this_month": {"mi": 1000.0, "partial": True},
        "battery_percent": 80,
        "round_trip": True,
    }
    assert assist.in_unit(value, "km") is value


def test_in_unit_turns_money_per_km_into_money_per_mile():
    """Review S2: divided instead of multiplied, and rounded to one decimal.

    0.10 €/km read 0.1 €/mi and 0.05 read 0.0; a trip's bare ``consumption``
    sat per 100 km beside a ``distance_mi``.
    """

    lease = {"lease_cost": {"price_per_km": 0.10, "refund_per_km": 0.05}}
    assert assist.in_unit(lease, "mi") == {
        "lease_cost": {"price_per_mi": 0.161, "refund_per_mi": 0.08}
    }
    best = {"best_trip": {"distance_km": 16.09344, "consumption": 10.0}}
    assert assist.in_unit(best, "mi") == {"best_trip": {"distance_mi": 10.0, "kwh_per_100mi": 16.1}}
    profile = {"consumption": {"kwh_per_100km": 10.0}}
    assert assist.in_unit(profile, "mi") == {"consumption": {"kwh_per_100mi": 16.1}}


def test_in_unit_turns_consumption_into_distance_per_kwh_when_chosen():
    """Configure -> Units -> Electric consumption (D#536): the model reads the
    figure the user reads, named so it can't mistake one for the other."""

    value = {
        "kwh_per_100km": 20.0,
        "grid_consumption_kwh_per_100km": 25.0,
        "recuperation_kwh_per_100km": 4.0,
        "cost_per_100km": 5.0,
        "range_km": 160.9344,
        "best_trip": {"distance_km": 16.09344, "consumption": 0},
    }
    assert assist.in_unit(value, "mi", "mi_kwh") == {
        "mi_per_kwh": 3.1,
        "grid_consumption_mi_per_kwh": 2.5,
        # Energy won back is not a distance per kWh: it stays per 100.
        "recuperation_kwh_per_100mi": 6.4,
        "cost_per_100mi": 8.0,
        "range_mi": 100.0,
        # No consumption at all has no distance per kWh.
        "best_trip": {"distance_mi": 10.0, "mi_per_kwh": None},
    }
    km = assist.in_unit({"consumption": {"kwh_per_100km": 20.0}, "range_km": 100}, "km", "km_kwh")
    assert km == {"consumption": {"km_per_kwh": 5.0}, "range_km": 100}
    # Automatic leaves the figures as they were.
    assert assist.in_unit(value, "km", "auto") is value


def test_open_items_names_what_is_open_in_plain_words():
    readings = {
        "vehicle.cabin.door.status": "SELECTIVE-LOCKED",
        "vehicle.cabin.door.row1.driver.isOpen": True,
        "vehicle.cabin.door.row2.passenger.isOpen": False,
        "vehicle.cabin.window.row1.passenger.status": "INTERMEDIATE",
        "vehicle.cabin.window.row2.driver.status": "CLOSED",
        "vehicle.cabin.sunroof.overallStatus": "OPEN_TILT",
        "vehicle.body.trunk.window.isOpen": "true",
        "vehicle.body.hood.isOpen": False,
        "vehicle.body.trunk.isLocked": False,
    }
    assert assist.open_items(readings) == [
        "doors partly locked",
        "tailgate unlocked",
        "tailgate window open",
        "front driver door open",
        "sunroof tilted or partly open",
        "front passenger window partly open",
    ]


def test_open_items_leaves_out_what_is_open_on_every_charging_night():
    readings = {
        "vehicle.body.flap.isLocked": False,
        "vehicle.body.chargingPort.lockedStatus": "CHARGING_CABLE_NOT_LOCKED",
        "vehicle.powertrain.tractionBattery.charging.port.anyPosition.flap.isOpen": True,
        "vehicle.cabin.door.status": "SECURED",
        "vehicle.cabin.window.row1.driver.status": "unknown",
    }
    assert assist.open_items(readings) == []


def test_open_items_follows_the_blueprint_rule():
    """The tools and the "Car left open at night" blueprint check the same set."""

    class _Loader(yaml.SafeLoader):
        pass

    _Loader.add_constructor("!input", lambda loader, node: node.value)
    path = _ROOT / "blueprints" / "automation" / "bavariandata" / "car_left_open.yaml"
    blueprint = yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)
    assert blueprint["variables"]["checked"].strip() == assist.CHECKED.pattern


def test_status_answer_drops_unknowns_and_never_gives_a_position():
    answer = assist.status_answer(
        name="i5",
        soc=61.4,
        charging=False,
        plugged=None,
        target_soc=80,
        charge_power_kw=0.0,
        minutes_to_target=0,
        range_km=268.6,
        bmw_range_km=None,
        odometer_km=12345.6,
        zone=None,
        has_position=True,
        trip_in_progress=False,
        open_now=[],
        soc_updated=None,
    )
    assert answer == {
        "car": "i5",
        "battery_percent": 61,
        "charging": False,
        "charge_target_percent": 80,
        "range_km": 269,
        "odometer_km": 12346,
        "location": "not in any zone",
        "driving": False,
        "open_or_unlocked": [],
    }


def test_status_answer_reports_charging_details_only_while_charging():
    answer = assist.status_answer(
        name="i5",
        soc=40,
        charging=True,
        plugged=True,
        target_soc=80,
        charge_power_kw=10.96,
        minutes_to_target=95,
        range_km=None,
        bmw_range_km=None,
        odometer_km=None,
        zone="Home",
        has_position=True,
        trip_in_progress=False,
        open_now=["front driver window open"],
        soc_updated="2026-10-19T21:00:00+02:00",
    )
    assert answer["charging_power_kw"] == 11.0
    assert answer["minutes_to_charge_target"] == 95
    assert answer["location"] == "Home"
    assert answer["open_or_unlocked"] == ["front driver window open"]


def test_range_check_verdicts():
    fits = assist.range_check(100, round_trip=False, range_km=250, full_range_km=400, soc=60)
    assert fits["verdict"] == "fits"
    assert fits["safety_margin_km"] == 40
    assert "charge_needed_percent" not in fits

    tight = assist.range_check(110, round_trip=True, range_km=250, full_range_km=400, soc=60)
    assert tight["verdict"] == "tight"
    assert tight["range_left_on_arrival_km"] == 30
    # 220 needed + 40 reserve - 250 left = 10 km short: 2.5 % of a full battery.
    assert tight["charge_needed_percent"] == 2

    short = assist.range_check(300, round_trip=True, range_km=100, full_range_km=400, soc=25)
    assert short["verdict"] == "does_not_fit"
    # More than a full battery's worth short: capped at what is left to fill.
    assert short["charge_needed_percent"] == 75


def _status(**overrides):
    fields = {
        "name": "530e",
        "soc": 55,
        "charging": False,
        "plugged": False,
        "target_soc": None,
        "charge_power_kw": None,
        "minutes_to_target": None,
        "range_km": 70,
        "bmw_range_km": 70,
        "odometer_km": None,
        "zone": None,
        "has_position": False,
        "trip_in_progress": False,
        "open_now": [],
        "soc_updated": None,
    }
    fields.update(overrides)
    return assist.status_answer(**fields)


def test_ranges_split_a_plug_in_hybrid_into_battery_and_tank():
    # #203: a 530e showing 70 km electric and 1,042 km in all has 972 km of fuel.
    split = {"hybrid": True, "combustion": False, "car_total_km": 1042}
    assert assist.ranges(**split, electric_km=70, car_electric_km=70) == (70, 972)
    # The tank comes from the car's own figures, whatever range the battery is quoted at.
    assert assist.ranges(**split, electric_km=64, car_electric_km=70) == (64, 972)
    # An empty battery reads 0, which still leaves the tank.
    assert assist.ranges(**split, electric_km=None, car_electric_km=0) == (0, 1042)


def test_ranges_never_guess_a_tank():
    hybrid = {"hybrid": True, "combustion": False, "electric_km": 70}
    assert assist.ranges(**hybrid, car_electric_km=None, car_total_km=1042) == (70, None)
    assert assist.ranges(**hybrid, car_electric_km=70, car_total_km=None) == (70, None)
    # An electric range above the total is a stale reading, not a negative tank.
    assert assist.ranges(**hybrid, car_electric_km=90, car_total_km=60) == (70, None)
    # A battery car has no tank, even when it streams a total range.
    battery = {"hybrid": False, "combustion": False, "electric_km": 300, "car_electric_km": 300}
    assert assist.ranges(**battery, car_total_km=300) == (300, None)
    # A fuel car has no battery range, only the tank.
    fuel = {"hybrid": False, "combustion": True, "electric_km": None, "car_electric_km": None}
    assert assist.ranges(**fuel, car_total_km=640) == (None, 640)


def test_status_answer_names_every_range_of_a_plug_in_hybrid():
    answer = _status(fuel_range_km=972, fuel_percent=81)
    assert "range_km" not in answer
    assert answer["electric_range_km"] == 70
    assert answer["electric_range_shown_by_car_km"] == 70
    assert answer["fuel_range_km"] == 972
    assert answer["total_range_km"] == 1042
    assert answer["fuel_percent"] == 81
    miles = assist.in_unit(answer, "mi")
    assert miles["fuel_range_mi"] == 604.0
    assert miles["total_range_mi"] == 647.5


def test_status_answer_of_a_fuel_car_has_only_the_tank():
    answer = _status(soc=None, range_km=None, bmw_range_km=None, fuel_range_km=640, fuel_percent=50)
    assert answer["fuel_range_km"] == 640
    for key in ("range_km", "electric_range_km", "total_range_km", "battery_percent"):
        assert key not in answer


def test_status_answer_of_a_battery_car_is_unchanged():
    answer = _status()
    assert answer["range_km"] == 70
    assert answer["range_shown_by_car_km"] == 70
    assert not any(key.startswith(("fuel", "electric", "total")) for key in answer)


def test_range_check_counts_battery_and_tank_on_a_plug_in_hybrid():
    # #203: Amsterdam to Munich is about 830 km; 70 km of battery would say no.
    long = assist.range_check(
        830, round_trip=False, range_km=70, full_range_km=None, soc=55, fuel_range_km=972
    )
    assert long["verdict"] == "fits"
    assert long["total_range_km"] == 1042
    assert long["fits_on_electric_alone"] is False
    assert "charge_needed_percent" not in long

    # #203: an agent read "reserve_km" as the range left and answered "with a
    # reserve of 20 km" for a drive that leaves 142 km.
    rob = assist.range_check(
        900, round_trip=False, range_km=70, full_range_km=None, soc=55, fuel_range_km=972
    )
    assert rob["range_left_on_arrival_km"] == 142
    assert rob["safety_margin_km"] == 20
    assert "reserve_km" not in rob

    short = assist.range_check(
        25, round_trip=True, range_km=70, full_range_km=None, soc=55, fuel_range_km=972
    )
    assert short["fits_on_electric_alone"] is True

    too_far = assist.range_check(
        600, round_trip=True, range_km=70, full_range_km=None, soc=55, fuel_range_km=972
    )
    assert too_far["verdict"] == "does_not_fit"
    assert "charge_needed_percent" not in too_far


def test_range_check_of_a_fuel_car_uses_the_tank():
    answer = assist.range_check(
        300, round_trip=False, range_km=None, full_range_km=None, soc=None, fuel_range_km=310
    )
    assert answer["fuel_range_km"] == 310
    assert answer["verdict"] == "tight"
    assert "fits_on_electric_alone" not in answer


def test_range_check_without_a_range_says_so():
    answer = assist.range_check(50, round_trip=False, range_km=None, full_range_km=None, soc=None)
    assert answer["verdict"] == "unknown"


def test_charging_answer_totals_everything_and_lists_the_newest():
    sessions = [
        {
            "start": f"2026-10-{day:02d}T20:00:00+00:00",
            "energy_kwh": 10.0,
            "grid_kwh": 11.0,
            "cost": {"amount": 2.5, "currency": "EUR"},
            "location": {"zone": "Home"},
            "power_curve": [1, 2],
        }
        for day in range(1, 26)
    ]
    sessions.append({"start": "2026-10-26T09:00:00+00:00", "energy_kwh": 30.0, "cost": None})
    answer = assist.charging_answer(sessions, days=30)
    assert answer["session_count"] == 26
    assert answer["kwh_into_battery"] == 280.0
    assert answer["kwh_from_grid"] == 275.0
    assert answer["cost"] == {"EUR": 62.5}
    assert len(answer["sessions"]) == assist.MAX_SESSIONS
    assert answer["sessions_not_listed"] == 6
    assert answer["sessions"][0]["start"].startswith("2026-10-26")
    assert "power_curve" not in json.dumps(answer)


def test_a_charge_that_waited_for_its_start_time_reports_only_the_charging():
    # #369: plugged in at 18:00, set to start at 01:00, done at 05:00. One record
    # from 18:00, but it charged for about four hours, not eleven.
    waited = 7 * 3600 - 60
    answer = assist.charging_answer(
        [
            {
                "start": "2026-11-24T18:00:00+00:00",
                "end": "2026-11-25T05:00:00+00:00",
                "paused_s": waited,
            },
            {"start": "2026-11-23T18:00:00+00:00", "end": "2026-11-23T19:30:00+00:00"},
            {"start": "2026-11-25T18:00:00+00:00", "end": None},
        ],
        days=7,
    )
    by_start = {s["start"][:10]: s for s in answer["sessions"]}
    assert by_start["2026-11-24"]["charging_minutes"] == 4 * 60 + 1
    assert by_start["2026-11-23"]["charging_minutes"] == 90
    assert "charging_minutes" not in by_start["2026-11-25"]
