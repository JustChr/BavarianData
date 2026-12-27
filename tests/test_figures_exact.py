"""The smaller figures of the history, to the last digit and at every limit.

Meter rate, lifetime counters, odometer log, weather bands, commute chains, held
energy, hourly statistics and the energy mix. Their stories are told elsewhere;
what is here are the limits and roundings mutation testing found unwatched.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, UTC

import pytest

from .conftest import load_module

classify = load_module("history.classify")
held_energy = load_module("history.held_energy")
meter_rate = load_module("history.meter_rate")
mix = load_module("history.energy_mix")
models = load_module("history.models")
obfcm = load_module("history.obfcm")
odometer = load_module("history.odometer")
pricing = load_module("history.pricing")
stats = load_module("history.stats")
trips = load_module("history.trips")
weather = load_module("history.weather_consumption")

START = datetime(2026, 9, 7, 20, 0, tzinfo=UTC)
MON = date(2026, 9, 7)


def _at(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


def _day(days: int) -> date:
    return MON + timedelta(days=days)


# --- what a wallbox kWh is worth ----------------------------------------------


def _metered(day, kwh, hours, points, **more):
    start = START + timedelta(days=day)
    return models.ChargingSession(
        vin="V", start=start, end=start + timedelta(hours=hours), grid_kwh=kwh,
        grid_source="meter", soc_start=20.0, soc_end=20.0 + points, **more,
    )  # fmt: skip


def _warmed(day, warm_kwh):
    """13 kWh in 5 hours, the first of them only warming the battery."""
    session = _metered(day, 13, 5, 16)
    first = models.ChargeRun(
        start=session.start, end=session.start + timedelta(hours=1), grid_kwh=warm_kwh,
        preconditioning_only=True,
    )  # fmt: skip
    session.runs = [first, models.ChargeRun(start=first.end, end=session.end, grid_kwh=10)]
    return session


# two points a kWh, half a kilowatt for the car itself
LEARNED = [(10, 2, 18), (12, 4, 20), (20, 3, 37), (8, 4, 12)]


def test_the_rate_is_learned_past_every_charge_that_cannot_teach():
    sessions = [
        _metered(0, 30, 2, 20, late_start=True),
        _warmed(1, None),
        _metered(2, 10, 2, 4.9),  # too small a rise
        _metered(3, 0, 2, 40),
        _metered(4, 30, 2, 20, location={"zone": "zone.work"}),
        _metered(5, 1, 2, 60),  # sixty points for one kWh
        *(_metered(6 + i, *row) for i, row in enumerate(LEARNED)),
        _warmed(20, 3),
    ]
    rate = meter_rate.meter_rate(sessions, "zone.home")
    assert rate == meter_rate.MeterRate(
        percent_per_kwh=2.0, overhead_kw=0.5, samples=5, fitted=True
    )
    assert rate.points(10, 2) == 18.0
    assert rate.points(10, 0) == 20.0
    assert rate.points(0, 2) == 0.0


def test_one_odd_charge_is_left_out_of_the_rate():
    odd = _metered(9, 11, 2, 32)
    good = [_metered(i, *row) for i, row in enumerate(LEARNED)]
    rate = meter_rate.meter_rate([*good, odd], None)
    assert (rate.percent_per_kwh, rate.overhead_kw, rate.samples) == (2.0, 0.5, 4)


def test_a_rate_without_enough_spread_is_the_median():
    sessions = [_metered(0, 7, 1, 10), _metered(1, 7.3, 1, 10), _metered(2, 7.7, 1, 10)]
    assert meter_rate.meter_rate(sessions, None) == meter_rate.MeterRate(
        percent_per_kwh=1.3699, overhead_kw=0.0, samples=3, fitted=False
    )


@pytest.mark.parametrize(
    ("kwh", "points", "teaches"),
    [
        (4.0, 5, True),  # the smallest rise
        (4.0, 4.9, False),
        (50.0, 20, True),  # a 250 kWh pack
        (50.5, 20, False),
        (2.4, 80, True),  # a 3 kWh one
        (2.39, 80, False),
    ],
)
def test_the_smallest_and_the_oddest_charges_that_still_teach(kwh, points, teaches):
    rate = meter_rate.meter_rate([_metered(day, kwh, 1, points) for day in range(3)], None)
    assert (rate is not None) is teaches
    if teaches:
        assert rate.samples == 3


def _sample(kwh, hours, points):
    return meter_rate._Sample(START, points, kwh, hours)


@pytest.mark.parametrize(
    ("samples", "fit"),
    [
        ([(10, 1, 18), (10, 2, 16), (20, 1, 38)], (2.0, 1.0)),  # a whole kilowatt, the most
        ([(10, 1, 17.6), (10, 2, 15.2), (20, 1, 37.6)], None),  # 1.2 kW is not the car
        ([(0.5, 0.25, 0.1875), (0.5, 0.5, 0.125), (0.25, 0.25, 0.0625)], (0.5, 0.5)),
        ([(10, 1, 19), (20, 2, 38), (30, 3.1, 56.9)], None),  # hours only follow the energy
    ],
)
def test_when_two_figures_can_be_told_apart(samples, fit):
    found = meter_rate._fit([_sample(*row) for row in samples])
    assert found == (None if fit is None else pytest.approx(fit))


@pytest.mark.parametrize(
    ("kwh", "points", "odd"),
    [
        (10, 9, False),
        (10, 11.5, False),  # exactly two and a half points off
        (10, 11.6, True),
        (10, 11, False),  # more than its share, but only two points
        (24, 20, False),  # exactly 15 %
        (111, 100, False),
    ],
)
def test_an_odd_charge_is_off_in_points_and_in_share(kwh, points, odd):
    assert meter_rate._outlier(_sample(kwh, 2, points), (1.0, 0.5)) is odd


# --- lifetime counters --------------------------------------------------------


def _lifetime(hybrid=True, **values):
    return obfcm.lifetime(
        lambda name: values.get(next((k for k in values if getattr(obfcm, k) == name), "")),
        hybrid=hybrid,
    )


def test_a_hybrids_lifetime_in_full():
    assert _lifetime(
        FUEL_OVERALL=512.34, DISTANCE_OVERALL=12345.67, GRID_ENGINE_OFF=1234.5,
        GRID_DISTANCE_ENGINE_OFF=6543.21, GRID_OVERALL=1500, GRID_DISTANCE_OVERALL=12000,
    ) == {
        "fuel_l_per_100km": 4.1,
        "distance_km": 12346.0,
        "electric_kwh_per_100km": 18.9,
        "electric_km": 6543.0,
        "grid_kwh_per_100km": 12.5,
        "electric_share_percent": 55.0,  # of the 12000 the grid counter saw
    }  # fmt: skip


def test_the_rounded_kilometres_stay_decimal_numbers():
    found = _lifetime(FUEL_OVERALL=50, DISTANCE_OVERALL=1000.4, GRID_DISTANCE_ENGINE_OFF=500)
    assert {name: type(value) for name, value in found.items()} == dict.fromkeys(found, float)
    assert "electric_km" not in found


def test_a_hybrid_that_never_burned_fuel_still_has_a_distance():
    assert _lifetime(GRID_OVERALL=7.5, GRID_DISTANCE_OVERALL=500.4) == {
        "grid_kwh_per_100km": 1.5,
        "distance_km": 500.0,
    }
    assert _lifetime(GRID_DISTANCE_OVERALL=500) == {"distance_km": 500.0}
    assert _lifetime(GRID_DISTANCE_OVERALL=499.9, GRID_DISTANCE_ENGINE_OFF=100) is None
    assert _lifetime(DISTANCE_OVERALL=700) == {"distance_km": 700.0}


@pytest.mark.parametrize(
    ("electric_km", "share"),
    [(0, 0.0), (5, 0.0), (10, 1.0), (506.6, 51.0), (1000, 100.0), (1005, None)],
)
def test_the_electric_share(electric_km, share):
    found = _lifetime(GRID_DISTANCE_OVERALL=1000, GRID_DISTANCE_ENGINE_OFF=electric_km)
    assert found.get("electric_share_percent") == share


@pytest.mark.parametrize(
    ("amount", "distance", "ratio"),
    [
        (5, 500, 1.0),  # every limit just met
        (150, 500, 30.0),
        (4.9, 500, None),
        (151, 500, None),
        (25, 499, None),
        (None, 600, None),
        (25, None, None),
    ],
)
def test_a_lifetime_ratio_must_be_plausible(amount, distance, ratio):
    assert obfcm._ratio(amount, distance, obfcm.FUEL_RANGE) == ratio


# --- the odometer log ---------------------------------------------------------


def _log(*rows):
    return {(_day(k).isoformat() if isinstance(k, int) else k): km for k, km in rows}


def _candidate(day):
    return f"candidate:{_day(day).isoformat()}"


SPIKE = 999999.0


@pytest.mark.parametrize(
    ("before", "day", "km", "noted", "after"),
    [
        # an ordinary day
        ([(0, 100.0)], 1, 150.26, True, [(0, 100.0), (1, 150.3)]),
        ([(0, 100.0)], 1, 100, True, [(0, 100.0), (1, 100.0)]),
        ([(0, 100.0)], 0, 90, False, [(0, 100.0)]),
        # a lower reading later on was wrong, an equal one was not
        ([(2, 120.0), (3, 90.0)], 1, 120, True, [(2, 120.0), (1, 120.0)]),
        # a spike between two readings that fit each other
        ([(0, 100.0), (1, SPIKE)], 2, 100, True, [(0, 100.0), (2, 100.0)]),
        ([(0, 100.0), (1, SPIKE)], 2, 6105, True, [(0, 100.0), (2, 6105.0)]),
        ([(0, 100.0), (1, SPIKE)], 2, 6106, False, [(0, 100.0), (1, SPIKE)]),
        # the very first reading was the spike: wait for a second opinion
        ([(0, SPIKE)], 1, 100.26, True, [(0, SPIKE), (_candidate(1), 100.3)]),
        ([(0, SPIKE)], 0, 100, False, [(0, SPIKE)]),
        ([(0, 4105.0)], 1, 100, False, [(0, 4105.0)]),
        ([(0, 4105.1)], 1, 100, True, [(0, 4105.1), (_candidate(1), 100.0)]),
        # and the second opinion
        (
            [(0, SPIKE), (_candidate(1), 100.26)], 2, 150.26, True,
            [(1, 100.3), (2, 150.3)],
        ),
        (
            [(0, SPIKE), (_candidate(1), 200.0)], 2, 100, True,
            [(0, SPIKE), (_candidate(2), 100.0)],
        ),
        (
            [(0, SPIKE), (_candidate(1), 200.5)], 1, 150, True,
            [(0, SPIKE), (_candidate(1), 200.5)],
        ),
        (
            [(0, SPIKE), (_candidate(1), 200.0)], 1, 210, True,
            [(0, SPIKE), (_candidate(1), 210.0)],
        ),
        (
            [(0, SPIKE), ("candidate:someday", 100.0)], 2, 150, True,
            [(0, SPIKE), (_candidate(2), 150.0)],
        ),
    ],
)  # fmt: skip
def test_what_a_reading_does_to_the_log(before, day, km, noted, after):
    log = _log(*before)
    assert odometer.note_reading(log, _day(day), km) is noted
    assert log == _log(*after)
    assert all(isinstance(value, float) for value in log.values())


def test_the_log_keeps_ten_years():
    log = {_day(i).isoformat(): float(i) for i in range(3659)}
    odometer.note_reading(log, _day(3659), 3659)
    assert len(log) == 3660
    odometer.note_reading(log, _day(3660), 3660)
    assert (len(log), min(log)) == (3660, _day(1).isoformat())


def test_the_log_is_read_past_what_is_not_a_day():
    log = {"candidate:x": 5.0, **_log((0, 100.0), (28, 114.0))}
    assert odometer.readings(log) == [(_day(0), 100.0), (_day(28), 114.0)]
    assert odometer.km_per_day(log, _day(28)) == 0.5
    assert odometer.km_per_day(_log((0, 100.0), (27, 114.0)), _day(28)) is None
    assert odometer.reading_on_or_before(log, _day(28)) == (_day(28), 114.0)
    assert odometer.reading_on_or_before(log, _day(27)) == (_day(0), 100.0)


# --- consumption and the weather ----------------------------------------------


def _drive(temp, km, kwh):
    return trips.Trip(
        vin="V", start=START, end=_at(1800), distance_km=km, energy_kwh=kwh,
        weather=None if temp is None else {"temp_c": temp},
    )  # fmt: skip


WEATHER = [
    _drive(None, 500, 100),
    _drive(-3, 40, 10),
    _drive(0, 30, 7),
    _drive(4.9, 30, 6.5),
    _drive(5, 30.04, 6),
    _drive(15, 50, 8),
    _drive(24.9, 50, 8.3),
    _drive(25, 29.9, 9),
    _drive(41, 0.04, 0.01),
]


def test_the_weather_bands_in_full():
    found = weather.consumption_by_temperature(WEATHER)
    bands = [tuple(band.values()) for band in found.pop("bands")]
    assert bands == [
        (None, 0, 1, 40.0, 25.0),
        (0, 5, 2, 60.0, 22.5),
        (5, 10, 1, 30.0, 20.0),
        (10, 15, 0, 0.0, None),
        (15, 20, 1, 50.0, 16.0),
        (20, 25, 1, 50.0, 16.6),
        (25, None, 2, 29.9, None),
    ]
    assert found == {
        "status": "ok",
        "cold_penalty_percent": 44,
        "cold_kwh_per_100km": 23.5,
        "mild_kwh_per_100km": 16.3,
        "trips": 8,
    }


def test_a_band_starts_at_exactly_thirty_kilometres():
    band = weather.consumption_by_temperature([_drive(12, 30, 6)])["bands"][3]
    assert (band["from_c"], band["km"], band["kwh_per_100km"]) == (10, 30, 20.0)


def test_the_cold_needs_a_hundred_kilometres():
    found = weather.consumption_by_temperature([_drive(1, 99.9, 20), _drive(20, 100, 17)])
    assert (found["cold_kwh_per_100km"], found["mild_kwh_per_100km"]) == (None, 17.0)
    assert found["cold_penalty_percent"] is None


def test_a_hybrid_has_no_weather_figure():
    assert weather.consumption_by_temperature(WEATHER, hybrid=True) == {
        "status": "plug_in_hybrid",
        "bands": [],
        "cold_penalty_percent": None,
        "cold_kwh_per_100km": None,
        "mild_kwh_per_100km": None,
        "trips": 0,
    }


@pytest.mark.parametrize(("km", "rate"), [(0, None), (0.5, 20.0)])
def test_a_rate_needs_a_distance(km, rate):
    assert weather._rate(0.1, km) == rate


# --- the way to work in several legs ------------------------------------------


def _leg(start, end, from_zone, to_zone, **more):
    return trips.Trip(
        vin="V", start=_at(start), end=None if end is None else _at(end),
        start_place={"zone": from_zone}, end_place={"zone": to_zone}, **more,
    )  # fmt: skip


def _chain(trip, previous, gap=600.0):
    return classify.commute_chain(trip, previous, home="Home", work="Office", gap_s=gap)


def test_a_commute_in_two_legs_with_the_longest_stop():
    first = _leg(0, 600, "Home", "Bakery")
    last = _leg(1200, 1800, "Bakery", "OFFICE")
    later = _leg(5000, 6000, "Office", "Gym")
    still_open = _leg(900, None, "Bakery", None)
    assert _chain(last, [later, last, still_open, first]) == [first]
    assert _chain(last, [first], gap=599) is None


@pytest.mark.parametrize(("gap", "found"), [(1, True), (0.5, False), (0, False), (-1, False)])
def test_the_stop_may_be_as_short_as_configured(gap, found):
    first = _leg(0, 600, "Home", "Bakery")
    assert (_chain(_leg(601, 900, "Bakery", "Office"), [first], gap=gap) is not None) is found


def test_no_stop_allowed_means_no_chain():
    first = _leg(0, 600, "Home", "Bakery")
    assert _chain(_leg(600, 900, "Bakery", "Office"), [first], gap=0) is None


def test_an_arrival_closes_the_chain_before_it():
    arrived = _leg(0, 600, "Home", "Office")
    assert _chain(_leg(700, 900, None, "Office"), [arrived]) is None


@pytest.mark.parametrize(("stops", "found"), [(3, True), (4, False)])
def test_a_chain_has_at_most_five_legs(stops, found):
    legs = [_leg(0, 60, "Home", "S0")]
    legs += [_leg(100 * i, 100 * i + 60, f"S{i - 1}", f"S{i}") for i in range(1, stops + 1)]
    last = _leg(100 * stops + 100, 100 * stops + 160, f"S{stops}", "Office")
    chain = _chain(last, legs)
    assert (chain is not None) is found
    if found:
        assert len(chain) == 4


def test_a_place_that_is_not_named_is_no_end_of_a_commute():
    assert classify.is_commute(None, {"zone": "Office"}, home=None, work="Office") is False
    assert classify.is_commute({"zone": 5}, {"zone": "Office"}, home="5", work="Office") is False


# --- energy held back until the battery shows it ------------------------------


def _held():
    held = held_energy.HeldEnergy(currency="EUR")
    held.hold(8.0, 10.0, {"grid": 1.0})
    held.cost = pricing.CostAccumulator("EUR", amount=2.0, priced_kwh=8.0, unpriced_kwh=2.0)
    return held


def test_a_quarter_released_takes_a_quarter_of_everything():
    held, totals = _held(), mix.MixAccumulator()
    cost = pricing.CostAccumulator("EUR", 1.0, 1.0, 1.0)
    held.release(0, totals, cost)
    assert totals.totals == {}
    held.release(2.0, totals, cost)
    assert cost == pricing.CostAccumulator("EUR", 1.5, 3.0, 1.5)
    assert held.cost == pricing.CostAccumulator("EUR", 1.5, 6.0, 1.5)
    assert (held.battery_kwh, totals.totals, held.mix.totals) == (6.0, {"grid": 2.5}, {"grid": 7.5})

    held.release_all(totals, cost)
    assert cost == pricing.CostAccumulator("EUR", 3.0, 9.0, 3.0)
    assert held == held_energy.HeldEnergy(currency="EUR")


def test_held_energy_after_a_restart():
    assert held_energy.HeldEnergy.from_dict(None, currency="SEK").currency == "SEK"
    restored = held_energy.HeldEnergy.from_dict(_held().to_dict(), currency="EUR")
    assert restored == _held()
    odd = held_energy.HeldEnergy.from_dict({"battery_kwh": 0.5}, currency="SEK")
    assert (odd.battery_kwh, odd.currency, odd.cost.currency) == (0.5, "SEK", "SEK")
    for bad in (None, "x", -1, 0):
        found = held_energy.HeldEnergy.from_dict({"battery_kwh": bad}, currency="EUR")
        assert found.battery_kwh == 0.0


# --- hourly statistics --------------------------------------------------------


def _rows(buckets):
    return [(int((hour - START).total_seconds()), round(v, 6)) for hour, v in buckets.items()]


def test_energy_is_spread_over_the_hours_it_took():
    assert _rows(stats.spread(_at(1800), _at(5400), 4)) == [(0, 2.0), (3600, 2.0)]
    assert _rows(stats.spread(_at(3599.5), _at(3600.5), 4)) == [(0, 2.0), (3600, 2.0)]
    assert _rows(stats.spread(_at(0), _at(0), 4)) == [(0, 4.0)]
    two_days = stats.spread(_at(0), _at(48 * 3600), 48)
    assert (len(two_days), set(two_days.values())) == (48, {1.0})
    assert _rows(stats.spread(_at(0), _at(48 * 3600 + 1), 48)) == [(0, 48.0)]
    assert stats.floor_hour(_at(1.000005)) == START


def _in_runs(*energies, total=9.0):
    runs = [
        models.ChargeRun(start=_at(3600 * 2 * i), end=_at(3600 * (2 * i + 1 + i)), energy_kwh=kwh)
        for i, kwh in enumerate(energies)
    ]
    return models.ChargingSession(
        vin="V", start=START, end=runs[-1].end, energy_kwh=total, runs=runs
    )


@pytest.mark.parametrize(
    ("energies", "hours"),
    [
        ((3, 6), [(0, 3.0), (7200, 3.0), (10800, 3.0)]),
        ((0, 6), [(7200, 4.5), (10800, 4.5)]),
        # without figures for each run, by their length: one hour and two
        ((None, 6), [(0, 3.0), (7200, 3.0), (10800, 3.0)]),
        ((0, 0), [(0, 3.0), (7200, 3.0), (10800, 3.0)]),
    ],
)
def test_energy_falls_into_the_hours_the_car_charged(energies, hours):
    found = [row for row in _rows(stats.hourly_energy([_in_runs(*energies)])) if row[1]]
    assert found == hours


def test_energy_without_runs_covers_the_whole_charge():
    whole = models.ChargingSession(vin="V", start=START, end=_at(7200), energy_kwh=5)
    assert _rows(stats.hourly_energy([whole])) == [(0, 2.5), (3600, 2.5)]


def test_costs_are_read_past_a_charge_without_one():
    free = models.ChargingSession(vin="V", start=START, end=_at(60))
    paid = models.ChargingSession(
        vin="V", start=START, end=_at(60), cost={"amount": 2, "currency": "EUR"}
    )
    buckets, currency = stats.hourly_cost([free, paid])
    assert (_rows(buckets), currency) == ([(0, 2.0)], "EUR")


def test_kilometres_fall_into_the_hours_of_the_drive():
    drive = trips.Trip(vin="V", start=_at(1800), end=_at(5400), distance_km=30)
    assert _rows(stats.hourly_distance([drive])) == [(0, 15.0), (3600, 15.0)]


def test_running_totals_have_three_decimals():
    rows = stats.cumulative({_at(3600): 1.00049, _at(0): 0.12345})
    assert rows == [
        {"start": _at(0), "state": 0.123, "sum": 0.123},
        {"start": _at(3600), "state": 1.124, "sum": 1.124},
    ]


# --- where the energy came from -----------------------------------------------


@pytest.mark.parametrize(
    ("pv", "grid", "battery", "shares"),
    [
        (3000, -1000, None, (1.0, 0.0, 0.0)),
        (3000, 1000, None, (0.75, 0.0, 0.25)),
        (3000, -1000, -1500, (1.0, 0.0, 0.0)),
        (3000, -1000, 2000, (0.5, 0.5, 0.0)),  # 2000 W of the sun stayed here
        (1000, -500, -600, None),  # nothing left for the house
        (0, 50, None, (0.0, 0.0, 1.0)),
        (0, 49.9, None, None),
        (0.5, 99.5, None, (0.005, 0.0, 0.995)),
    ],
)
def test_the_shares_of_sun_battery_and_grid(pv, grid, battery, shares):
    found = mix.supply_shares(pv_w=pv, grid_w=grid, battery_w=battery)
    assert (None if found is None else tuple(found.values())) == shares


@pytest.mark.parametrize("nothing", [None, 0, -1])
def test_no_energy_has_no_source(nothing):
    assert mix.split_energy(nothing, {"grid": 1.0}) == {}
    assert mix.split_energy(nothing, None) == {}


def test_a_mix_is_read_added_and_rounded():
    stored = {"totals": {"pv": "bad", "battery": 0.5, "grid": 1.23456, "unknown": 0}}
    found = mix.MixAccumulator.from_dict(stored)
    assert found.totals == {"battery": 0.5, "grid": 1.23456}
    assert found.as_record() == {"battery": 0.5, "grid": 1.235, "solar_percent": 0.0}
    assert mix.merge_mix([None, {"pv": 0.5, "grid": 0}, {"pv": 0.5, "grid": 2.0}]) == {
        "pv": 1.0,
        "grid": 2.0,
        "solar_percent": 33.3,
    }
    assert mix.merge_mix([{"pv": 0, "grid": 0}]) is None
