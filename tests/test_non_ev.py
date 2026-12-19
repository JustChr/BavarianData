"""Petrol, diesel, plug-in hybrid and motorcycle handling outside the card.

BavarianData grew up on one electric i5, so every derived sensor, the trip
consumption figure and the setup assumed a high-voltage battery. The only real
combustion data this project has is the F87 M2's diagnostics from issue #8
(fuel in ``l``, the EV charge *target* streamed anyway, no battery signal); the
fixtures below use its descriptors.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC
from types import SimpleNamespace

from .conftest import load_module

coverage = load_module("coverage")
repair = load_module("registry_repair")
trips = load_module("history.trips")
summary = load_module("history.summary")
trip_builder = load_module("history.trip_builder")
models = load_module("history.models")
efficiency = load_module("history.efficiency")
units = load_module("units")
support = load_module("vehicle_support")

HV_SOC = "vehicle.drivetrain.batteryManagement.header"
FUEL = "vehicle.drivetrain.fuelSystem.remainingFuel"
FUEL_LEVEL = "vehicle.drivetrain.fuelSystem.level"
EV_TARGET = "vehicle.powertrain.electric.battery.stateOfCharge.target"
DOOR = "vehicle.cabin.door.status"

M2_SEEN = {FUEL, EV_TARGET, DOOR}
I5_SEEN = {HV_SOC, EV_TARGET, DOOR}
PHEV_SEEN = {HV_SOC, FUEL_LEVEL, DOOR}

START = datetime(2026, 9, 1, 8, 0, tzinfo=UTC)
PETROL_VIN = "WBSPETROL00000001"
EV_VIN = "WBYELECTRIC000001"


# --- drivetrain evidence ---------------------------------------------------


def test_drivetrain_needs_positive_evidence():
    assert coverage.is_combustion_only(M2_SEEN)
    assert not coverage.is_plug_in_hybrid(M2_SEEN)

    assert not coverage.is_combustion_only(I5_SEEN)
    assert not coverage.is_plug_in_hybrid(I5_SEEN)

    assert coverage.is_plug_in_hybrid(PHEV_SEEN)
    assert not coverage.is_combustion_only(PHEV_SEEN)

    # Nothing seen yet is nothing -- neither a petrol car nor a hybrid.
    assert not coverage.is_combustion_only({DOOR})
    assert not coverage.is_plug_in_hybrid(set())


def test_basic_data_bev_outranks_a_streamed_tank_level():
    # Issue #53: an i4 eDrive35 is a BEV by BMW's own basic data and streams
    # fuelSystem.level anyway.
    assert coverage.is_plug_in_hybrid(PHEV_SEEN)
    assert not coverage.is_plug_in_hybrid(PHEV_SEEN, "BEV")
    assert not coverage.is_plug_in_hybrid(PHEV_SEEN, "bev")
    # Any other spelling, or none, leaves the descriptors to decide.
    assert coverage.is_plug_in_hybrid(PHEV_SEEN, "PHEV")
    assert coverage.is_plug_in_hybrid(PHEV_SEEN, None)
    assert coverage.is_plug_in_hybrid(PHEV_SEEN, "MHEV")


def test_the_m2s_ev_charge_target_is_not_a_battery():
    assert not coverage.has_high_voltage({EV_TARGET})


# --- registry: battery-only entities on a petrol car ----------------------


def _row(entity_id: str, unique_id: str) -> SimpleNamespace:
    return SimpleNamespace(entity_id=entity_id, unique_id=unique_id, disabled_by=None)


def test_petrol_car_loses_exactly_its_battery_only_entities():
    rows = [
        _row("sensor.m2_soc_estimate", f"{PETROL_VIN}_soc_estimate"),
        _row("sensor.m2_soc_rate", f"{PETROL_VIN}_soc_rate"),
        _row("sensor.m2_charged", f"{PETROL_VIN}_charged_energy_total"),
        _row("sensor.m2_month", f"{PETROL_VIN}_charging_energy_month"),
        # Kept: a real descriptor, the monthly distance, the diagnostics.
        _row("sensor.m2_fuel", f"{PETROL_VIN}_{FUEL}"),
        _row("sensor.m2_distance", f"{PETROL_VIN}_driving_distance_month"),
        _row("sensor.quota", "01ENTRY_diagnostics_api_quota_remaining"),
        # Another car on the same account, which does have a battery.
        _row("sensor.i5_soc_estimate", f"{EV_VIN}_soc_estimate"),
    ]
    removed = repair.ev_entities_to_remove(rows, lambda vin: vin == PETROL_VIN)
    assert removed == [
        "sensor.m2_soc_estimate",
        "sensor.m2_soc_rate",
        "sensor.m2_charged",
        "sensor.m2_month",
    ]


TRIP_END_SOC = "vehicle.trip.segment.end.drivetrain.batteryManagement.hvSoc"
ELECTRIC_SHARE = (
    "vehicle.trip.segment.accumulated.drivetrain.transmission.setting.fractionDriveElectric"
)


def test_petrol_car_loses_the_battery_fields_bmw_streams_it():
    # A G42 M240i streams the battery level at each trip's end and a share of
    # electric driving; an F87 M2 the EV charge target. Each became an entity.
    rows = [
        _row("sensor.m240i_trip_soc", f"{PETROL_VIN}_{TRIP_END_SOC}"),
        _row("sensor.m240i_electric", f"{PETROL_VIN}_{ELECTRIC_SHARE}"),
        _row("sensor.m2_target", f"{PETROL_VIN}_{EV_TARGET}"),
        # Kept: the tank, the doors, and the trip's own time.
        _row("sensor.m2_fuel", f"{PETROL_VIN}_{FUEL}"),
        _row("sensor.m2_doors", f"{PETROL_VIN}_{DOOR}"),
        _row("sensor.m2_trip_end", f"{PETROL_VIN}_vehicle.trip.segment.end.time"),
        # The same fields on the battery car next to it stay.
        _row("sensor.i5_trip_soc", f"{EV_VIN}_{TRIP_END_SOC}"),
    ]
    removed = repair.ev_entities_to_remove(rows, lambda vin: vin == PETROL_VIN)
    assert removed == ["sensor.m240i_trip_soc", "sensor.m240i_electric", "sensor.m2_target"]


def test_ev_only_descriptors_spare_what_any_car_has():
    for descriptor in (TRIP_END_SOC, ELECTRIC_SHARE, EV_TARGET, HV_SOC):
        assert coverage.is_ev_only_descriptor(descriptor), descriptor
    for descriptor in (
        FUEL,
        FUEL_LEVEL,
        DOOR,
        "vehicle.trip.segment.end.time",
        "vehicle.trip.segment.accumulated.acceleration.starsAverage",
        "vehicle.vehicle.avgSpeed",
        "vehicle.drivetrain.lastRemainingRange",
        "vehicle.drivetrain.fuelSystem.consumptionOverLifeTime.overall.fuel",
        "vehicle.drivetrain.fuelSystem.consumptionOverLifeTime.inChargeIncreasing.referenceDistance",
        "vehicle.electricalSystem.battery.voltage",
    ):
        assert not coverage.is_ev_only_descriptor(descriptor), descriptor


def test_basic_data_names_the_drivetrain():
    # Issue #100: a petrol MINI JCW Countryman streams no fuel system at all,
    # and its basic data says CONV.
    assert coverage.is_combustion_only({DOOR}, "CONV")
    assert coverage.is_combustion_only(set(), "conv")
    assert not coverage.is_plug_in_hybrid(PHEV_SEEN, "CONV")
    # PHEV and BEV are never combustion-only, whatever has arrived.
    assert not coverage.is_combustion_only(M2_SEEN, "PHEV")
    assert not coverage.is_combustion_only(M2_SEEN, "BEV")
    # A PHEV is one before its tank reports.
    assert coverage.is_plug_in_hybrid({HV_SOC}, "PHEV")
    # Unknown spellings leave the descriptors to decide.
    assert coverage.is_combustion_only(M2_SEEN, "MHEV")
    assert not coverage.is_combustion_only({DOOR}, None)


def test_a_conv_car_has_no_battery_clusters_to_miss():
    from datetime import datetime, timedelta

    now = datetime(2026, 10, 18, tzinfo=UTC)
    report = coverage.analyze_coverage(
        vin=PETROL_VIN,
        expected_by_section={"electric": [HV_SOC], "status": [DOOR]},
        labels={},
        seen={DOOR},
        monitoring_since=now - timedelta(days=60),
        now=now,
        drive_train="CONV",
    )
    assert "electric" in report.not_applicable


def test_nothing_is_removed_without_proof_of_a_petrol_car():
    rows = [_row("sensor.soc_estimate", f"{EV_VIN}_soc_estimate")]
    assert repair.ev_entities_to_remove(rows, lambda vin: False) == []


def test_every_battery_only_suffix_is_a_real_unique_id_suffix():
    # sensor.py passes each suffix as the descriptor its entity.py unique id is
    # built from (f"{vin}_{descriptor}"); a typo here would leave the stale
    # entity in place without anything failing.
    from .conftest import sensor_source

    source = sensor_source()
    for suffix in repair.EV_ONLY_SUFFIXES:
        assert f'"{suffix}"' in source, suffix


# --- plug-in hybrid trips --------------------------------------------------


def _trip(**overrides):
    data = {
        "vin": EV_VIN,
        "start": START,
        "end": START + timedelta(minutes=40),
        "distance_km": 40.0,
        "soc_start": 60.0,
        "soc_end": 50.0,
        "energy_kwh": 1.8,
    }
    data.update(overrides)
    return trips.Trip(**data)


def test_hybrid_trip_keeps_its_energy_but_withholds_the_ratio():
    electric = _trip()
    hybrid = _trip(hybrid=True)
    assert electric.consumption_kwh_per_100km == 4.5
    assert hybrid.consumption_kwh_per_100km is None
    assert hybrid.energy_kwh == 1.8
    assert hybrid.to_dict()["consumption_kwh_per_100km"] is None


def test_hybrid_flag_survives_the_store():
    restored = trips.Trip.from_dict(_trip(hybrid=True).to_dict())
    assert restored.hybrid is True
    assert restored.consumption_kwh_per_100km is None
    # Records written before the flag existed read as not hybrid.
    legacy = _trip().to_dict()
    legacy.pop("hybrid")
    assert trips.Trip.from_dict(legacy).hybrid is False


def test_hybrid_trips_stay_out_of_the_average():
    electric = _trip(distance_km=100.0, energy_kwh=18.0, soc_start=80.0, soc_end=57.0)
    hybrid = _trip(distance_km=100.0, energy_kwh=2.0, soc_start=40.0, soc_end=37.0, hybrid=True)
    assert summary.fleet_consumption_kwh_per_100km([electric, hybrid]) == 18.0


def test_builder_carries_the_flag_onto_the_record():
    builder = trip_builder.TripBuilder(EV_VIN, START, soc_start=60.0, mileage_start=1000.0)
    trip = builder.close(
        START + timedelta(minutes=40),
        soc_end=50.0,
        mileage_end=1040.0,
        energy_kwh=1.8,
        hybrid=True,
    )
    assert trip.hybrid is True
    assert trip.consumption_kwh_per_100km is None


# --- plug-in hybrid: the charging ledger -----------------------------------
#
# The ledger divides energy charged by odometer distance, and a hybrid's odometer
# also counts the kilometres the engine drove (issue #25, an X3 30e). These two
# charges bracket 100 km with 10.6 kWh put back: an honest 10.6 kWh/100 km on an
# electric car, and on a hybrid driven half on fuel, a figure half the truth
# that the plausibility floor lets through.

X3_CAPACITY = 19.7


def _session(hours: float, *, odo: float, kwh: float, cost: float) -> object:
    start = START + timedelta(hours=hours)
    return models.ChargingSession(
        vin=EV_VIN,
        start=start,
        end=start + timedelta(hours=3),
        mileage_km=odo,
        soc_end=80.0,
        energy_kwh=kwh,
        cost={"amount": cost, "currency": "EUR"},
    )


LEDGER = [
    _session(0, odo=10000.0, kwh=7.9, cost=2.4),
    _session(30, odo=10100.0, kwh=10.6, cost=3.2),
]


def test_the_ledger_balance_is_withheld_on_a_hybrid():
    assert summary.energy_balance(LEDGER, battery_capacity_kwh=X3_CAPACITY)["kwh_per_100km"] == 10.6
    assert summary.energy_balance(LEDGER, battery_capacity_kwh=X3_CAPACITY, hybrid=True) is None


def test_a_hybrid_keeps_its_charging_cost_but_not_the_cost_per_distance():
    electric = summary.summarise(LEDGER, battery_capacity_kwh=X3_CAPACITY)
    hybrid = summary.summarise(LEDGER, hybrid=True, battery_capacity_kwh=X3_CAPACITY)
    # The second charge's cost alone, as the balance above takes its energy
    # alone: the first one ended at the opening odometer reading.
    assert electric["cost_per_100km"] == 3.2
    assert hybrid["cost_per_100km"] is None
    # What was charged and what it cost are still true on any car.
    assert hybrid["cost"] == electric["cost"] == 5.6
    assert hybrid["energy_kwh"] == electric["energy_kwh"]
    assert hybrid["distance_km"] == 100.0


def test_the_month_review_withholds_the_balance_on_a_hybrid():
    kwargs = {"sessions": LEDGER, "battery_capacity_kwh": X3_CAPACITY}
    assert summary.driving_summary([], **kwargs)["energy_balance"] is not None
    assert summary.driving_summary([], hybrid=True, **kwargs)["energy_balance"] is None


def test_a_hybrids_efficiency_profile_says_why_it_is_empty():
    now = START + timedelta(days=2)
    electric = efficiency.efficiency_profile(LEDGER, battery_capacity_kwh=X3_CAPACITY, now=now)
    hybrid = efficiency.efficiency_profile(
        LEDGER, battery_capacity_kwh=X3_CAPACITY, now=now, hybrid=True
    )
    # The electric control: a 19.7 kWh pack "reaching" 186 km -- the very
    # number a hybrid would have been shown.
    assert electric["status"] == "ok"
    assert electric["range"]["full_km"] == 185.8
    assert hybrid["status"] == efficiency.STATUS_PLUG_IN_HYBRID == "plug_in_hybrid"
    assert hybrid["consumption"] is None
    assert hybrid["grid_consumption"] is None
    assert hybrid["range"] is None
    assert hybrid["trend"] == []
    assert hybrid["capacity_kwh"] == X3_CAPACITY


def test_a_hybrid_loses_exactly_its_odometer_ratio_entities():
    rows = [
        _row("sensor.x3_real_range", f"{EV_VIN}_real_range"),
        _row("sensor.x3_cost_per_100km", f"{EV_VIN}_charging_cost_per_100km"),
        # Kept: everything that describes the battery or the charging alone.
        _row("sensor.x3_soc_estimate", f"{EV_VIN}_soc_estimate"),
        _row("sensor.x3_battery_health", f"{EV_VIN}_battery_health"),
        _row("sensor.x3_cost_month", f"{EV_VIN}_charging_cost_month"),
        # Another car on the account that is not a hybrid.
        _row("sensor.i5_real_range", f"{PETROL_VIN}_real_range"),
    ]
    removed = repair.hybrid_entities_to_remove(rows, lambda vin: vin == EV_VIN)
    assert removed == ["sensor.x3_real_range", "sensor.x3_cost_per_100km"]
    assert repair.hybrid_entities_to_remove(rows, lambda vin: False) == []


def test_the_hybrid_suffixes_are_battery_only_suffixes():
    # So the existing unique-id check above covers them too.
    assert repair.HYBRID_INVALID_SUFFIXES <= repair.EV_ONLY_SUFFIXES


def _calls(source: str, name: str) -> list[str]:
    """The full text of every call to ``name(`` in ``source``."""

    found = []
    start = source.find(name + "(")
    while start != -1:
        depth = 0
        for end in range(start + len(name), len(source)):
            depth += {"(": 1, ")": -1}.get(source[end], 0)
            if depth == 0:
                break
        found.append(source[start : end + 1])
        start = source.find(name + "(", end)
    return found


def test_every_ledger_ratio_caller_says_whether_the_car_is_a_hybrid():
    """The flag is opt-in, so a caller that forgets it fails silently -- by
    quoting a hybrid a frugal EV's figures. Every call that hands charging
    sessions to one of these must pass it."""

    import pathlib

    package = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "bavariandata"
    checked = 0
    for filename in (
        "service_read.py",
        "service_history.py",
        "sensor.py",
        "coordinator.py",
        "car_reports.py",
    ):
        source = (package / filename).read_text(encoding="utf-8")
        for name in ("summarise", "efficiency_profile", "driving_summary", "energy_balance"):
            for call in _calls(source, name):
                if name == "driving_summary" and "sessions=" not in call:
                    continue  # trips only: no ledger balance to withhold
                assert "hybrid=" in call, f"{filename}: {call[:120]}"
                checked += 1
    assert checked >= 6


# --- fuel volume units -----------------------------------------------------


def test_gallons_are_a_known_unit():
    assert units.normalize_unit("gal") == "gal"
    assert units.normalize_unit("gallons") == "gal"
    assert units.normalize_unit("GALLON") == "gal"
    assert units.normalize_unit("l") == "L"
    assert units.is_known("gallons")


# --- motorcycles -----------------------------------------------------------


def test_motorrad_is_recognised_whatever_the_spelling():
    for brand in ("BMW Motorrad", "BMW_MOTORRAD", "MOTORRAD", "bmw motorrad"):
        assert support.is_motorcycle(brand), brand
    for brand in ("BMW", "MINI", "BMW_I", "", None, 42):
        assert not support.is_motorcycle(brand), brand


def test_motorcycle_issue_id_carries_no_vin():
    issue_id = support.motorcycle_issue_id("01ENTRY", PETROL_VIN)
    assert PETROL_VIN not in issue_id
    assert issue_id.startswith("motorcycle_unsupported_01ENTRY_")
    assert issue_id == support.motorcycle_issue_id("01ENTRY", PETROL_VIN)
    assert issue_id != support.motorcycle_issue_id("01ENTRY", EV_VIN)
