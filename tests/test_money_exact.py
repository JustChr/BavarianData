"""Prices, costs and the folding of a plug-in, to the last digit.

``test_history.py``, ``test_energy_mix.py`` and the scenarios say what these are
for. Here figures are uneven, whole records are compared and limits are tried on
both sides, because mutation testing showed those slipping through.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

const = load_module("const")
models = load_module("history.models")
plug_in = load_module("history.plug_in")
pricing = load_module("history.pricing")
silent = load_module("history.silent_draw")

START = datetime(2026, 9, 7, 20, 0, tzinfo=UTC)


def _at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


# --- what was configured ------------------------------------------------------


def test_every_price_option_reaches_its_setting():
    options = {
        const.OPTION_PRICE_MODE: "entity",
        const.OPTION_PRICE_CURRENCY: "SEK",
        const.OPTION_PRICE_FIXED: "0.31",
        const.OPTION_PRICE_ENTITY: "sensor.price",
        const.OPTION_GRID_ENERGY_ENTITY: "sensor.wallbox",
        const.OPTION_CHARGING_LOSS_PERCENT: 7.5,
        const.OPTION_GRID_POWER_ENTITY: "sensor.grid",
        const.OPTION_PV_POWER_ENTITY: "sensor.pv",
        const.OPTION_BATTERY_POWER_ENTITY: "sensor.battery",
        const.OPTION_BATTERY_POWER_INVERT: 1,
        const.OPTION_PRICE_SOLAR: 0.08,
        const.OPTION_PRICE_SOLAR_MODE: "entity",
        const.OPTION_PRICE_SOLAR_ENTITY: "sensor.solar_price",
    }
    assert pricing.PricingConfig.from_options(options) == pricing.PricingConfig(
        mode="entity",
        currency="SEK",
        fixed_price=0.31,
        price_entity="sensor.price",
        grid_energy_entity="sensor.wallbox",
        loss_percent=7.5,
        grid_power_entity="sensor.grid",
        pv_power_entity="sensor.pv",
        battery_power_entity="sensor.battery",
        battery_power_invert=True,
        solar_price=0.08,
        solar_mode="entity",
        solar_price_entity="sensor.solar_price",
    )


@pytest.mark.parametrize("empty", ["", None])
def test_an_emptied_form_is_no_setting(empty):
    options = dict.fromkeys((const.OPTION_PRICE_MODE, const.OPTION_PRICE_CURRENCY, const.OPTION_PRICE_FIXED, const.OPTION_PRICE_ENTITY, const.OPTION_GRID_ENERGY_ENTITY, const.OPTION_CHARGING_LOSS_PERCENT, const.OPTION_GRID_POWER_ENTITY, const.OPTION_PV_POWER_ENTITY, const.OPTION_BATTERY_POWER_ENTITY, const.OPTION_PRICE_SOLAR, const.OPTION_PRICE_SOLAR_ENTITY), empty)  # fmt: skip
    found = pricing.PricingConfig.from_options(options)
    assert found == pricing.PricingConfig()
    assert (found.currency, found.battery_power_invert) == ("EUR", False)


# --- adding up ----------------------------------------------------------------


def test_priced_and_unpriced_energy_add_up():
    cost = pricing.CostAccumulator(currency="EUR")
    for energy, price in ((1.5, 0.3), (2.5, 0.2), (0.7, None), (0.4567, None), (0, 1), (-1, None)):
        cost.add(energy, price)
    assert cost.to_dict() == {
        "currency": "EUR",
        "amount": pytest.approx(0.95),
        "priced_kwh": 4.0,
        "unpriced_kwh": pytest.approx(1.1567),
    }
    assert cost.as_cost() == {
        "amount": 0.95,
        "currency": "EUR",
        "source": "tariff",
        "partial": True,
        "unpriced_kwh": 1.157,
    }


@pytest.mark.parametrize(
    ("stored", "kept"),
    [
        # another currency: the energy stays, now without a price
        ({"currency": "SEK", "amount": 9, "priced_kwh": 2.5, "unpriced_kwh": 1.25}, (0, 0, 3.75)),
        ({"currency": "SEK"}, (0, 0, 0)),
        ({"currency": "SEK", "priced_kwh": "much"}, (0, 0, 0)),
        ({"currency": "EUR", "amount": 9, "priced_kwh": 2.5, "unpriced_kwh": 1.25}, (9, 2.5, 1.25)),
        ({"currency": "EUR"}, (0, 0, 0)),
        ({"currency": "EUR", "amount": 9, "priced_kwh": "much"}, (0, 0, 0)),
        (None, (0, 0, 0)),
    ],
)
def test_what_a_restart_keeps_of_the_cost(stored, kept):
    found = pricing.CostAccumulator.from_dict(stored, currency="EUR")
    assert found == pricing.CostAccumulator("EUR", *kept)
    assert isinstance(found.unpriced_kwh, float)


def test_bmws_own_cost_in_full():
    assert pricing.bmw_cost(
        {"calculatedChargingCost": "12.3456", "currency": "EUR", "calculatedSavings": 1.2345}
    ) == {"amount": 12.35, "currency": "EUR", "source": "bmw", "savings": 1.23}


@pytest.mark.parametrize(
    ("energy", "price", "amount"),
    [(0.5, 0.333, 0.17), (0, 0.3, None), (None, 0.3, None), (-1, 0.3, None), (5, None, None)],
)
def test_a_fixed_price(energy, price, amount):
    expected = None if amount is None else {"amount": amount, "currency": "EUR", "source": "tariff"}
    assert pricing.fixed_cost(energy, price, "EUR") == expected


def test_an_entered_amount_is_money():
    assert pricing.entered_cost(12.3456, "EUR", None, fees=1.239) == {
        "amount": 12.35,
        "currency": "EUR",
        "source": "user",
        "fees": 1.24,
    }


@pytest.mark.parametrize(
    ("battery", "loss", "billed"),
    [
        (9.0, 10, (10.0, "battery_adjusted")),
        (1.0, 95, (10.0, "battery_adjusted")),  # never more than nine tenths lost
        (0.5, 0, (0.5, "battery")),
        (0, 0, (None, "none")),
        (None, 5, (None, "none")),
    ],
)
def test_the_energy_that_is_billed(battery, loss, billed):
    energy, basis = pricing.billable_energy(battery_kwh=battery, loss_percent=loss)
    assert (energy if energy is None else pytest.approx(energy), basis) == billed


# --- a plug-in folded into one charge -----------------------------------------


def _charge(start, end, **more):
    return models.ChargingSession(vin="V", start=_at(start), end=_at(end), **more)


def _evening():
    """Three charges of one plug-in: metered, priced, and each with its own traits."""
    tariff = {"currency": "EUR", "source": "tariff"}
    return [
        _charge(
            0, 60, energy_kwh=5.1234, grid_kwh=5.6789, grid_source="meter", soc_start=40.0,
            soc_end=47.0, target_soc=70, peak_power_kw=7.2, paused_s=30, late_start=True,
            end_reason="paused", energy_mix={"grid": 4.0, "pv": 1.6789, "solar_percent": 29.6},
            cost={**tariff, "amount": 1.233}, power_curve=[[0, 7.2], [600, 7.0]],
        ),
        _charge(
            90, 120, energy_kwh=2.0004, grid_kwh=2.2222, grid_source="meter", soc_start=47.0,
            soc_end=50.0, peak_power_kw=11.0, resumed=True, end_reason="paused again",
            power_curve=[[60, 11.0]],
        ),
        _charge(
            150, 180, energy_kwh=3.0, grid_kwh=3.3333, grid_source="meter", soc_start=50.0,
            soc_end=54.0, target_soc=80, peak_power_kw=6.0, interrupted=True, end_reason="full",
            energy_mix={"grid": 3.3333, "solar_percent": 0},
            cost={**tariff, "amount": 1.111, "partial": True, "unpriced_kwh": 0.5555},
            power_curve=[[0, 6.0]],
        ),
    ]  # fmt: skip


def test_a_plug_in_is_one_charge_with_everything_added_up():
    first, *rest = _evening()
    plug_in.fold_runs(first, rest)

    record = first.to_dict()
    runs = record.pop("runs")
    assert [run["energy_kwh"] for run in runs] == [5.1234, 2.0004, 3.0]
    assert [run["cost"] for run in runs] == [1.233, None, 1.111]
    mix = record.pop("energy_mix")
    assert mix == {
        "grid": pytest.approx(7.333),
        "pv": pytest.approx(1.679),
        "unknown": pytest.approx(2.222),  # the charge nobody read the house for
        "solar_percent": mix["solar_percent"],
    }
    assert record == {
        "vin": "V",
        "start": "2026-09-07T20:00:00+00:00",
        "end": "2026-09-07T23:00:00+00:00",
        "soc_start": 40.0,
        "soc_end": 54.0,
        "target_soc": 80,
        "energy_kwh": 10.124,
        "grid_kwh": 11.234,
        "grid_source": "meter",
        "peak_power_kw": 11.0,
        "power_curve": [
            [0, 7.2], [600, 7.0], [3600, 0.0], [5460, 11.0], [7200, 0.0], [9000, 6.0],
        ],
        "location": None,
        "location_assumed": False,
        "cost": {
            "amount": 2.34,  # 2.344 to the cent
            "currency": "EUR",
            "source": "tariff",
            "partial": True,
            "unpriced_kwh": 2.778,
        },
        "end_reason": "full",
        "mileage_km": None,
        "enriched": False,
        "late_start": True,
        "interrupted": True,
        "charge_method": None,
        "preconditioned": None,
        "preconditioning_only": False,
        "energy_floored": False,
        "paused_s": 30 + 1800 + 1800,
    }  # fmt: skip
    assert first.resumed is False


def test_charges_that_touch_leave_no_pause():
    first = _charge(0, 60, energy_kwh=1.0)
    plug_in.fold_runs(first, [_charge(60, 90, energy_kwh=1.0)])
    assert first.paused_s == 0


def test_a_part_without_a_figure_leaves_the_kept_one():
    first = _charge(0, 60, energy_kwh=4.0, end_reason="paused", target_soc=80)
    plug_in.fold_runs(first, [_charge(70, 90)])
    assert (first.energy_kwh, first.end_reason, first.target_soc) == (4.0, "paused", 80)
    assert (first.soc_start, first.soc_end, first.peak_power_kw) == (None, None, None)


def test_an_open_part_ends_the_whole_where_it_is_known():
    first = _charge(0, 60)
    open_part = _charge(70, 90)
    open_part.end = None
    plug_in.fold_runs(first, [open_part])
    assert (first.end, first.paused_s) == (_at(60), 600)

    alone, other = _charge(0, 60), _charge(70, 90)
    alone.end = other.end = None
    plug_in.fold_runs(alone, [other])
    assert alone.end is None


def test_bmws_record_fills_in_what_the_wallbox_did_not_measure():
    first = _charge(0, 60, energy_kwh=5.0)
    whole = _charge(-5, 130, grid_kwh=9.5, soc_start=38.0, soc_end=62.0, peak_power_kw=12.5)
    plug_in.fold_runs(first, [_charge(90, 120, energy_kwh=2.0)], whole)
    assert (first.grid_kwh, first.grid_source) == (9.5, "bmw")
    assert (first.soc_start, first.soc_end, first.peak_power_kw) == (38.0, 62.0, 12.5)
    assert (first.start, first.end) == (_at(0), _at(130))
    assert first.paused_s == 1800 + 600

    named = _charge(0, 60)
    whole.grid_source = "meter"
    plug_in.fold_runs(named, [_charge(90, 120)], whole)
    assert named.grid_source == "meter"

    whole.grid_kwh = None
    bare = _charge(0, 60)
    plug_in.fold_runs(bare, [_charge(90, 120)], whole)
    assert (bare.grid_kwh, bare.grid_source) == (None, None)


def test_a_meter_reading_of_nothing_adds_nothing():
    parts = [_charge(0, 60, grid_kwh=5.0, grid_source="meter")]
    parts.append(_charge(90, 120, grid_kwh=0.0, grid_source="meter"))
    plug_in.fold_runs(parts[0], parts[1:])
    assert parts[0].grid_kwh == 5.0


@pytest.mark.parametrize(
    ("costs", "summed"),
    [
        # BMW's own price stays, whatever the others say
        (
            [{"source": "bmw", "amount": 9}, {"source": "tariff", "amount": 1, "currency": "EUR"}],
            {"source": "bmw", "amount": 9},
        ),
        # two currencies cannot be added
        (
            [
                {"source": "tariff", "amount": 1, "currency": "EUR"},
                {"source": "tariff", "amount": 1, "currency": "SEK"},
            ],
            {"source": "tariff", "amount": 1, "currency": "EUR"},
        ),
        (
            [
                {"source": "tariff", "currency": "EUR"},
                {"source": "tariff", "amount": 1.5, "currency": "EUR"},
            ],
            {"source": "tariff", "amount": 1.5, "currency": "EUR"},
        ),
        # a price BMW gave a later part is not the house's
        (
            [{"source": "tariff", "amount": 1, "currency": "EUR"}, {"source": "bmw", "amount": 9}],
            {"source": "tariff", "amount": 1, "currency": "EUR", "partial": True},
        ),
        ([None, None], None),
    ],
)
def test_what_a_folded_charge_costs(costs, summed):
    parts = [_charge(60 * i, 60 * i + 30, cost=cost) for i, cost in enumerate(costs)]
    plug_in.fold_runs(parts[0], parts[1:])
    assert parts[0].cost == summed


@pytest.mark.parametrize(("points", "kept"), [(119, 120), (120, 61), (239, 121), (240, 81)])
def test_a_long_curve_is_thinned_to_a_hundred_and_twenty_points(points, kept):
    """Every second or third point, and always the zero the first run ends on (#574)."""
    first = _charge(0, 600, power_curve=[[i, 7.0] for i in range(points)])
    plug_in.fold_runs(first, [_charge(601, 610)])  # its end adds one point
    assert len(first.power_curve) == kept
    assert first.power_curve[-1] == [36000, 0.0]


def test_which_charges_belong_to_a_plug_in():
    evening = _evening()

    def found(charges, plugged=15, unplugged=180, **more):
        return plug_in.plug_in_runs(
            charges, plugged_at=_at(plugged), unplugged_at=_at(unplugged), **more
        )

    assert found(evening) == evening  # a quarter of an hour early, and to the minute
    assert found(evening, plugged=16) == evening[1:]
    assert found(evening, unplugged=179) == evening[:2]
    assert found(evening, driven_at=_at(80)) == evening[1:]
    for place in ({"address": "A 1"}, {"zone": None, "address": "A 1"}):
        evening[0].location = place
        evening[1].location = {"address": "B 2"}
        assert found(evening) == []


def test_only_a_wallbox_reading_is_metered():
    assert plug_in.metered(_charge(0, 1, grid_kwh=5, grid_source="bmw")) is False
    assert plug_in.metered(_charge(0, 1, grid_source="meter")) is False
    assert plug_in.metered(_charge(0, 1, grid_kwh=0, grid_source="meter")) is True


def test_only_the_house_tariff_becomes_the_cost_of_a_run():
    paid = _charge(0, 1, cost={"source": "bmw", "amount": 9})
    assert plug_in.runs_of(paid)[0].cost is None


# --- energy that flows while the car is silent --------------------------------


def _bill(cost, step, _shares):
    cost.add(step, 0.5)


def _watch(readings, currency="EUR"):
    draw = silent.SilentDraw(currency=currency)
    runs = []
    for minute, meter, soc in readings:
        run = draw.observe(_at(minute), meter, soc=soc, shares={"grid": 1.0}, bill=_bill)
        runs.append(run)
    return draw, runs


def test_a_silent_draw_in_full_and_the_next_one_starts_clean():
    draw, runs = _watch(
        [
            (0, 10.0, 50), (10, 10.05, 50), (20, 10.5, 51), (30, 11.2342, None), (89, 11.24, 53),
            (90, 11.25, 53),
        ]
    )  # fmt: skip
    assert runs[:-1] == [None] * 5
    run = runs[-1]
    assert (run.start, run.end, run.kwh) == (_at(10), _at(30), 1.234)
    assert (run.soc_start, run.soc_end, run.gained) == (51, 51, False)
    assert run.cost.currency == "EUR"
    assert run.cost.amount == pytest.approx(0.6171)
    assert run.mix.totals == {"grid": pytest.approx(1.2342)}

    assert (draw.start, draw.moved_at, draw.cost, draw.kwh) == (None, None, None, 0.0)
    assert (draw.soc_start, draw.soc_end, draw.still_at) == (None, None, _at(30))
    assert draw.mix.totals == {}

    # the next draw starts where the meter last stood still
    assert draw.observe(_at(95), 13, soc=None, shares=None, bill=_bill) is None
    assert draw.start == _at(30)


@pytest.mark.parametrize(("drawn", "kept"), [(0.25, 0.25), (0.125, None)])
def test_a_silent_draw_worth_a_record(drawn, kept):
    draw, _ = _watch([(0, 10.0, 50), (10, 10.0 + drawn, 50)])
    run = draw.stop()
    assert (None if run is None else run.kwh) == kept
    assert (draw.cursor_kwh, draw.dip_kwh, draw.still_at, draw.start) == (None, None, None, None)


def test_a_step_of_a_tenth_is_a_draw():
    draw, _ = _watch([(0, 0.0, 50), (10, 0.1, 50)])
    assert draw.start == _at(0)


def test_the_draw_is_climbing_for_as_long_as_asked():
    draw, _ = _watch([(0, 10.0, 50), (10, 10.5, 50)])
    assert draw.climbing_since(_at(10), 600) is True
    assert draw.climbing_since(_at(10), 599) is False
    draw.start = _at(9)
    assert draw.climbing_since(_at(20), 660) is True
    assert draw.climbing_since(_at(20), 659) is False
