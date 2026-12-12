"""What the derived sensors show, without Home Assistant.

The attribute names are read by the dashboard card and by users' automations,
so each set is pinned here by name.
"""

from __future__ import annotations

import pytest

from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

from .conftest import load_module

values = load_module("sensor_values")
health_module = load_module("history.health")


# -- timestamps (D#433) -------------------------------------------------------

# The live i5's last trip, as BMW sends it: Unix seconds.
LAST_TRIP = 1796296721
LAST_TRIP_AT = datetime.fromtimestamp(LAST_TRIP, UTC)


@pytest.mark.parametrize(
    ("value", "shown"),
    [("INVALID", None), ("-", None), ("NULL", None), ("12.5", "12.5"), (12.5, 12.5), (None, None)],
)
def test_a_number_sensor_shows_text_that_is_no_number_as_unknown(value, shown) -> None:
    """Review C11: Home Assistant refused it, logged an error and kept the old value."""

    assert values.numeric_state(value) == shown


def test_the_last_trip_time_is_a_date_not_unix_seconds() -> None:
    assert values.timestamp_state(LAST_TRIP) == LAST_TRIP_AT
    assert values.timestamp_state(LAST_TRIP).tzinfo is not None


def test_a_restored_last_trip_time_comes_back_as_the_same_date() -> None:
    # HA's saved datetime, the old build's text, and the state as displayed.
    assert values.timestamp_state(LAST_TRIP_AT) == LAST_TRIP_AT
    assert values.timestamp_state(str(LAST_TRIP)) == LAST_TRIP_AT
    assert values.timestamp_state(LAST_TRIP_AT.isoformat()) == LAST_TRIP_AT
    local = LAST_TRIP_AT.astimezone(timezone(timedelta(hours=1)))
    assert values.timestamp_state(local.isoformat()) == LAST_TRIP_AT


def test_a_last_trip_time_in_milliseconds_is_read_too() -> None:
    assert values.timestamp_state(LAST_TRIP * 1000) == LAST_TRIP_AT


def test_a_naive_datetime_is_taken_as_utc() -> None:
    naive = LAST_TRIP_AT.replace(tzinfo=None)
    assert values.timestamp_state(naive) == LAST_TRIP_AT


def test_no_time_shows_unknown_instead_of_an_error() -> None:
    for value in (None, 0, "0", -5, "", "soon", True, float("nan"), 1e300, [1]):
        assert values.timestamp_state(value) is None, value


def test_the_coordinator_gets_back_the_seconds_bmw_sent() -> None:
    assert values.timestamp_reading(LAST_TRIP_AT) == LAST_TRIP
    assert values.timestamp_reading(LAST_TRIP_AT.replace(tzinfo=None)) == LAST_TRIP
    assert values.timestamp_reading(str(LAST_TRIP)) == LAST_TRIP
    assert values.timestamp_reading("soon") == "soon"


def test_the_last_trip_time_is_a_timestamp_sensor() -> None:
    meta = load_module("descriptor_metadata").DESCRIPTOR_META["vehicle.trip.segment.end.time"]
    classes = load_module("sensor_classes").sensor_classes(meta)
    assert (classes.device_class, classes.state_class, classes.unit) == ("timestamp", None, None)


# -- enums --------------------------------------------------------------------


def test_an_enum_reading_becomes_its_lowercase_option() -> None:
    assert values.enum_state("CHARGING", ["charging", "idle"]) == ("charging", ["charging", "idle"])


def test_an_undocumented_enum_value_extends_the_options() -> None:
    options = ["idle"]
    value, extended = values.enum_state("NEW_STATE", options)
    assert (value, extended) == ("new_state", ["idle", "new_state"])
    assert options == ["idle"]


def test_a_non_string_enum_reading_is_left_alone() -> None:
    assert values.enum_state(3, ["idle"]) == (3, ["idle"])


# -- the account --------------------------------------------------------------


def _quota(next_reset="2026-10-25T00:00:00+00:00"):
    return SimpleNamespace(used=12, remaining=38, next_reset_iso=next_reset)


def test_quota_attributes_name_the_account_sensors_contract() -> None:
    assert values.quota_attributes(None) == {}
    assert values.quota_attributes(_quota()) == {
        "api_quota_used": 12,
        "api_quota_remaining": 38,
        "api_quota_next_reset": "2026-10-25T00:00:00+00:00",
    }
    assert values.quota_attributes(_quota(None), prefix="") == {"used": 12, "remaining": 38}


def test_connection_attributes_carry_the_stream_quota_and_units() -> None:
    attrs = values.connection_attributes(
        {"connected": True}, "broker closed", _quota(None), {"distance": "mi"}
    )
    assert attrs == {
        "connected": True,
        "last_disconnect_reason": "broker closed",
        "api_quota_used": 12,
        "api_quota_remaining": 38,
        "display_units": {"distance": "mi"},
        "login_refused": False,
    }
    assert "last_disconnect_reason" not in values.connection_attributes({}, None, None, {})
    assert values.connection_attributes({}, None, None, {}, True)["login_refused"] is True


def test_connection_attributes_never_name_the_account() -> None:
    """Review C3: the GCID, client ID and topic were readable by any HA user."""

    stream = {"client_id": "c-1", "gcid": "g-1", "topic": "g-1/+", "host": "broker", "port": 9000}
    attrs = values.connection_attributes(stream, None, None, {})
    assert not {"client_id", "gcid", "topic"} & attrs.keys()
    assert (attrs["host"], attrs["port"]) == ("broker", 9000)


# -- charging -----------------------------------------------------------------


def test_cost_month_attributes_default_to_no_sessions() -> None:
    assert values.cost_month_attributes({}) == {
        "sessions": 0,
        "energy_kwh": None,
        "partial": False,
    }


def _session(**overrides):
    data = {
        "energy_kwh": 30.0,
        "duration_s": 7200,
        "soc_start": 20,
        "soc_end": 80,
        "peak_power_kw": 11.0,
        "location": {"zone": "home", "address": "Somewhere 1"},
        "location_assumed": False,
        "cost": {"amount": 9.0, "source": "tariff", "partial": 0},
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def test_the_latest_session_cost_and_its_attributes() -> None:
    session = _session()
    assert values.session_cost(session) == 9.0
    assert values.session_cost_attributes(session) == {
        "energy_kwh": 30.0,
        "duration_s": 7200,
        "soc_start": 20,
        "soc_end": 80,
        "peak_power_kw": 11.0,
        "zone": "home",
        "address": "Somewhere 1",
        "location_assumed": False,
        "cost_source": "tariff",
        "partial": False,
    }


def test_a_session_without_cost_or_place_says_less() -> None:
    session = _session(cost=None, location={"zone": None})
    assert values.session_cost(session) is None
    attrs = values.session_cost_attributes(session)
    assert attrs["zone"] is None
    assert "address" not in attrs and "cost_source" not in attrs
    assert "zone" not in values.session_cost_attributes(_session(location=None))
    assert values.session_cost(None) is None
    assert values.session_cost_attributes(None) == {}


def test_the_energy_mix_is_absent_until_something_was_attributed() -> None:
    assert values.energy_month_attributes({}) == {}
    assert values.energy_month_attributes({"energy_mix": {"solar_kwh": 0.0}}) == {
        "energy_mix": {"solar_kwh": 0.0}
    }
    mix = {"solar_percent": 40.0}
    assert values.energy_month_attributes({"energy_mix": mix}) == {
        "energy_mix": mix,
        "solar_percent": 40.0,
    }


# -- battery health and range -------------------------------------------------


def _health(**overrides):
    data = {"usable_kwh": 79.5, "samples": 12, "confident": True}
    data.update(overrides)
    return health_module.BatteryHealth(**data)


def test_battery_health_shows_learning_until_confident() -> None:
    needed = health_module.MIN_SAMPLES
    assert values.battery_health_state(_health()) == 79.5
    # A slug the translations turn into "Learning (3/10)" in the user's language.
    assert values.battery_health_state(_health(confident=False, samples=3)) == "learning_3"
    assert values.battery_health_state(_health(confident=False, samples=99)) == (
        f"learning_{needed}"
    )


def test_tyre_status_is_a_lowercase_slug() -> None:
    assert values.tyre_status_state({"aggregated_status": "DATA_OK"}) == "data_ok"
    assert values.tyre_status_state({"aggregated_status": None}) is None
    assert values.tyre_status_state({}) is None


def test_battery_health_attributes_and_the_trend() -> None:
    attrs = values.battery_health_attributes(_health(), None)
    assert attrs["samples_needed"] == health_module.MIN_SAMPLES
    assert attrs["usable_capacity_kwh"] == 79.5
    assert "trend" not in attrs
    assert values.battery_health_attributes(_health(), [1])["trend"] == [1]
    assert set(attrs) == {
        "samples",
        "samples_needed",
        "confident",
        "usable_capacity_kwh",
        "nominal_capacity_kwh",
        "vs_new_percent",
        "suspicious",
    }


def test_real_range_reads_the_profile() -> None:
    profile = {
        "status": "ok",
        "range": {"now_km": 310, "full_km": 420, "bmw_km": 330},
        "consumption": {"kwh_per_100km": 18.1, "source": "battery"},
        "grid_consumption": {"kwh_per_100km": 20.0},
        "capacity_kwh": 81.2,
    }
    assert values.real_range_state(profile) == 310
    attrs = values.real_range_attributes(profile)
    assert attrs["range_now_km"] == 310
    assert attrs["bmw_range_km"] == 330
    assert attrs["consumption_source"] == "battery"
    assert attrs["grid_consumption_kwh_per_100km"] == 20.0
    assert values.real_range_state({}) is None
    empty = values.real_range_attributes({})
    assert len(empty) == 15 and set(empty.values()) == {None}


# -- driving and mileage ------------------------------------------------------


def test_driving_attributes_split_the_month() -> None:
    assert values.driving_month_attributes({"trip_count": 4, "split": {"private_km": 30}}) == {
        "trip_count": 4,
        "business_km": None,
        "private_km": 30,
        "commute_km": None,
        "unclassified_km": None,
    }
    assert values.driving_month_attributes({})["trip_count"] == 0


def test_mileage_attributes_carry_every_allowance_field() -> None:
    attrs = values.mileage_attributes({"kind": "lease", "used_km": 1200, "other": 1})
    assert list(attrs) == list(values.MILEAGE_ATTRIBUTES)
    assert attrs["kind"] == "lease" and attrs["used_km"] == 1200


def test_a_lease_with_terms_carries_its_projected_cost() -> None:
    attrs = values.mileage_attributes(
        {"kind": "lease", "lease_cost": {"amount": -20.0, "currency": "EUR"}}
    )
    assert attrs["projected_lease_cost"] == -20.0 and attrs["currency"] == "EUR"


# -- tyres --------------------------------------------------------------------


def test_every_tyre_sensor_declares_the_tire_cluster_and_its_fetch_time() -> None:
    attrs = values.tyre_attributes(
        {"descriptor": "tyre_status"}, {"fetched_at": "2026-10-24"}, "Tire data"
    )
    assert attrs == {
        "descriptor": "tyre_status",
        "cluster": "tire",
        "cluster_name": "Tire data",
        "fetched_at": "2026-10-24",
        "timestamp": "2026-10-24",
    }
    kept = values.tyre_attributes({"timestamp": "earlier"}, {"fetched_at": "2026-10-24"}, "x")
    assert kept["timestamp"] == "earlier"
    assert "fetched_at" not in values.tyre_attributes({}, {}, "x")


def test_a_wheel_lands_on_the_streamed_pressures_slot() -> None:
    diagnosis = {"wheels": {"rear_right": {"wear_status": "OK", "tread_mm": 6}}}
    wheel = values.wheel(diagnosis, "rear_right")
    assert values.wheel_state(wheel) == "OK"
    assert values.wheel_state({"wear_status_color": "green", "wear_status": "OK"}) == "green"
    assert values.wheel_attributes("rear_right", wheel) == {
        "tire_axle": "row2",
        "tire_side": "right",
        "tire_metric": "diagnosis",
        "wear_status": "OK",
        "tread_mm": 6,
    }
    assert values.wheel({}, "front_left") == {}


def test_the_tyre_status_surfaces_upstream_errors() -> None:
    assert values.tyre_status_attributes({"wheels": {"rear_left": {}, "front_left": {}}}) == {
        "label": None,
        "wheels_reported": ["front_left", "rear_left"],
    }
    assert values.tyre_status_attributes({"errors": ["outage"]})["errors"] == ["outage"]


# -- the charge in progress ---------------------------------------------------

pricing = load_module("history.pricing")
energy_mix = load_module("history.energy_mix")


def test_a_running_charge_names_its_cost_and_sun_so_far() -> None:
    cost = pricing.CostAccumulator(currency="EUR")
    cost.add(10.0, 0.30)
    mix = energy_mix.MixAccumulator()
    mix.add(10.0, {"pv": 0.6, "grid": 0.4})
    assert values.session_progress_attributes(41.0, cost, mix) == {
        "soc_start": 41.0,
        "cost_so_far": 3.0,
        "currency": "EUR",
        "cost_partial": False,
        "solar_percent": 60.0,
    }


def test_energy_charged_while_the_price_was_unknown_makes_the_cost_partial() -> None:
    cost = pricing.CostAccumulator(currency="EUR")
    cost.add(10.0, 0.30)
    cost.add(2.0, None)
    assert values.session_progress_attributes(41.0, cost, None)["cost_partial"] is True


def test_nothing_billed_reads_unknown_not_free() -> None:
    attrs = values.session_progress_attributes(41.0, pricing.CostAccumulator(currency="EUR"), None)
    assert (attrs["cost_so_far"], attrs["currency"], attrs["solar_percent"]) == (None, None, None)


def test_the_outside_temperature_rides_only_once_there_is_one() -> None:
    assert values.outside_attributes(None) == {}
    assert values.outside_attributes({"date": "2026-11-09", "temp_c": 5.1, "source": "car"}) == {
        "outside_temp_c": 5.1,
        "outside_temp_date": "2026-11-09",
    }


def test_a_month_total_resets_on_the_first_at_local_midnight() -> None:
    """Review E2: TOTAL without last_reset made the 1st a negative month."""

    from datetime import datetime, timedelta, timezone  # noqa: PLC0415
    from types import SimpleNamespace  # noqa: PLC0415

    vienna = timezone(timedelta(hours=1))
    now = datetime(2026, 12, 5, 17, 42, 9, 123, tzinfo=vienna)
    assert values.month_start(now) == datetime(2026, 12, 1, tzinfo=vienna)
    start = datetime(2026, 12, 4, 16, 43, tzinfo=UTC)
    assert values.session_reset(SimpleNamespace(start=start)) == start
    assert values.session_reset(None) is None
