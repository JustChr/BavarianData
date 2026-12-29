"""One plug-in, one record (#369): the fold, and what reads a folded record.

The fold itself runs through the coordinator in ``test_scenarios_charging.py``
(unplug, a pending close, a restart, a replug, a drive). Here: which records may
be folded, what the folded record holds, and the three readers that must leave
a plug-in's waits and warm-ups out -- the hourly statistics, battery health and
the meter model.
"""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

import pytest

from .conftest import load_module

models = load_module("history.models")
plug_in = load_module("history.plug_in")
stats = load_module("history.stats")
health = load_module("history.health")
meter_rate_mod = load_module("history.meter_rate")

VIN = "WBATEST0000000001"
EVENING = datetime(2026, 11, 25, 16, 0, tzinfo=UTC)


def _run(start_h: float, hours: float, kwh: float, **fields):
    start = EVENING + timedelta(hours=start_h)
    record = {
        "vin": VIN,
        "start": start,
        "end": start + timedelta(hours=hours),
        "energy_kwh": kwh,
        "grid_kwh": kwh,
        "grid_source": "meter",
        "cost": {"amount": round(kwh * 0.25, 2), "currency": "EUR", "source": "tariff"},
        "power_curve": [[0, kwh / hours]],
        "location": {"zone": "Home"},
    }
    record.update(fields)
    return models.ChargingSession(**record)


def _night():
    """Kars's plug-in: a burst at 16:00, the night's charge from 23:30, the warm-up at 04:48."""

    return [
        _run(0, 0.05, 0.5, soc_start=21, soc_end=22),
        _run(7.5, 5.0, 52.3, soc_start=22, soc_end=100),
        _run(12.8, 0.15, 1.3, soc_start=100, soc_end=100, preconditioning_only=True),
    ]


def _fold(sessions, **window):
    window.setdefault("plugged_at", EVENING)
    window.setdefault("unplugged_at", EVENING + timedelta(hours=14))
    return plug_in.fold_plug_in(sessions, **window)


def test_a_plug_in_folds_into_its_first_run():
    sessions = _night()
    first = sessions[0]
    kept, removed = _fold(sessions)

    assert kept is first
    assert len(removed) == 2
    assert kept.energy_kwh == kept.grid_kwh == pytest.approx(54.1)
    assert kept.cost == {"amount": 13.52, "currency": "EUR", "source": "tariff"}
    assert (kept.soc_start, kept.soc_end) == (21, 100)
    assert kept.end == EVENING + timedelta(hours=12.95)
    assert kept.paused_s == round((7.5 - 0.05) * 3600 + (12.8 - 12.5) * 3600)
    assert not kept.preconditioning_only
    assert [run.preconditioning_only for run in kept.runs] == [False, False, True]
    # Every run's id still finds the plug-in.
    assert kept.ids == [first.id, *(record.id for record in removed)]


def test_a_run_with_no_price_counts_whole_as_unpriced():
    """Review G9: only the priced runs' own gaps were counted as unpriced.

    The night's charge ran while the price was unknown: the plug-in's cost is
    partial, and its unpriced share is that run, not the burst's 0 kWh.
    """

    sessions = _night()
    sessions[1].cost = None
    kept, _removed = _fold(sessions)

    assert kept.cost["partial"] is True
    assert kept.cost["unpriced_kwh"] == pytest.approx(52.3)
    assert kept.cost["amount"] == round(0.5 * 0.25, 2) + round(1.3 * 0.25, 2)


def test_a_folded_plug_in_keeps_its_last_runs_target():
    """The target was lowered between runs: the plug-in ended at the later one."""

    sessions = _night()
    sessions[0].target_soc = 100
    sessions[1].target_soc = 80
    sessions[2].target_soc = None
    kept, _removed = _fold(sessions)

    assert kept.target_soc == 80


def test_a_folded_record_survives_the_store():
    kept, _removed = _fold(_night())
    again = models.ChargingSession.from_dict(kept.to_dict())

    assert again.runs == kept.runs
    assert models.ChargingSession.from_dict(_night()[0].to_dict()).runs == []


def test_a_stored_run_that_does_not_parse_drops_them_all():
    record = _fold(_night())[0].to_dict()
    record["runs"][1]["end"] = "soon"

    assert models.ChargingSession.from_dict(record).runs == []


def test_a_folded_record_folds_again():
    """A drive that was jitter ended the plug-in early; the real unplug takes it in."""

    sessions = _night()
    kept, removed = _fold(sessions, unplugged_at=EVENING + timedelta(hours=12.6))
    rest = [record for record in sessions if record not in removed]
    again, _ = _fold(rest)

    assert again is kept
    assert len(again.runs) == 3
    assert again.energy_kwh == pytest.approx(54.1)


@pytest.mark.parametrize(
    "spoil",
    [
        {"enriched": True},
        {"cost": {"amount": 5.0, "currency": "EUR", "source": "user"}},
        {"grid_kwh": None, "grid_source": None},
        {"location": {"zone": "Work"}},
    ],
    ids=["bmw-filled", "entered-cost", "unmetered-among-metered", "elsewhere"],
)
def test_runs_that_cannot_be_summed_stay_apart(spoil):
    sessions = _night()
    for key, value in spoil.items():
        setattr(sessions[1], key, value)

    assert _fold(sessions) is None


def test_a_drive_inside_the_window_starts_the_plug_in_after_it():
    sessions = _night()
    kept, removed = _fold(sessions, driven_at=EVENING + timedelta(hours=1))

    assert kept is sessions[1]
    assert removed == [sessions[2]]


def test_a_run_before_the_cable_went_in_is_not_this_plug_ins():
    sessions = _night()

    assert _fold(sessions, plugged_at=EVENING + timedelta(hours=1))[0] is sessions[1]


def test_one_run_is_nothing_to_fold():
    assert _fold(_night()[:1]) is None


def test_statistics_count_the_runs_not_the_waits():
    kept, _ = _fold(_night())
    energy = stats.hourly_energy([kept])

    # Nothing in the evening's or the night's waiting hours.
    for hour in (2, 5, 6):
        assert stats.floor_hour(EVENING + timedelta(hours=hour)) not in energy
    assert energy[stats.floor_hour(EVENING)] == pytest.approx(0.5)
    assert sum(energy.values()) == pytest.approx(54.1)
    cost, currency = stats.hourly_cost([kept])
    assert (round(sum(cost.values()), 2), currency) == (13.52, "EUR")
    # 04:00: the night charge's last half hour, and the warm-up.
    assert cost[stats.floor_hour(EVENING + timedelta(hours=12.8))] == pytest.approx(
        13.08 * 0.1 + 0.33, abs=0.02
    )


def test_statistics_spread_by_time_when_a_run_has_no_figure():
    kept, _ = _fold(_night())
    for run in kept.runs:
        run.grid_kwh = run.energy_kwh = None
    kept.grid_kwh = 54.1

    energy = stats.hourly_energy([kept])
    assert sum(energy.values()) == pytest.approx(54.1)
    assert stats.floor_hour(EVENING + timedelta(hours=5)) not in energy


def test_battery_health_leaves_the_warm_up_out():
    night = _night()
    alone = night[0], night[1]
    charge = _fold(list(alone))[0]
    with_warm_up = _fold(_night())[0]

    assert health._capacity_sample(with_warm_up) == pytest.approx(health._capacity_sample(charge))


def test_the_meter_model_leaves_the_warm_up_out():
    def plug_ins(warm_up: bool):
        out = []
        for day in range(4):
            night = _night() if warm_up else _night()[:2]
            hours = 2 + day  # charges at different powers, so the fit has two unknowns
            night[1].end = night[1].start + timedelta(hours=hours)
            for record in night:
                record.start += timedelta(days=day)
                record.end += timedelta(days=day)
            out.append(
                _fold(
                    night,
                    plugged_at=EVENING + timedelta(days=day),
                    unplugged_at=EVENING + timedelta(days=day, hours=14),
                )[0]
            )
        return out

    with_warm_up = meter_rate_mod.meter_rate(plug_ins(True), "Home")
    without = meter_rate_mod.meter_rate(plug_ins(False), "Home")
    assert with_warm_up is not None
    assert with_warm_up == without


def _interrupted(**fields):
    """A 75-point charge a reload cut into; the meter counted 7.89 kWh (#574)."""

    record = {"soc_start": 25, "soc_end": 100, "interrupted": True, "resumed": True}
    return _run(0, 2.6, 7.89, **{**record, **fields})


def test_an_interrupted_charge_the_meter_vouches_for_is_a_sample():
    """#574: the meter counted through the gap, so no assumed capacity is in it."""

    clean = _interrupted(interrupted=False, resumed=False)

    assert health._capacity_sample(_interrupted()) == health._capacity_sample(clean)
    assert health._capacity_sample(_interrupted(energy_kwh=7.89 * 0.985)) is not None


@pytest.mark.parametrize(
    "spoil",
    [
        {"resumed": False},  # it ended while nobody watched
        {"grid_source": "bmw"},
        {"grid_source": None, "grid_kwh": None},
        {"grid_kwh": 0.0},
        {"energy_kwh": None},
        {"energy_kwh": 7.89 * 0.97},  # part of the gap is missing
        {"energy_kwh": 7.89 * 1.03},
        {"late_start": True},
        {"energy_floored": True},
    ],
)
def test_an_interrupted_charge_without_that_proof_is_not(spoil):
    assert health._capacity_sample(_interrupted(**spoil)) is None


def test_resumed_survives_the_store_and_is_absent_from_every_other_record():
    record = _interrupted().to_dict()

    assert record["resumed"] is True
    assert models.ChargingSession.from_dict(record).resumed is True
    assert "resumed" not in _run(0, 1, 5).to_dict()
    assert models.ChargingSession.from_dict(_run(0, 1, 5).to_dict()).resumed is False


def test_a_fold_judges_an_interrupted_run_by_itself():
    """One vouched-for run counts, one that ended unwatched doesn't, in one plug-in."""

    good = _interrupted(soc_end=70)
    lost = _run(4, 1, 3.0, soc_start=70, soc_end=100, interrupted=True)
    folded = _fold([good, lost])[0]

    assert [run.measured for run in folded.runs] == [True, False]
    assert folded.interrupted and not folded.resumed
    alone = health._capacity_sample(_interrupted(soc_end=70))
    assert health._capacity_sample(folded) == pytest.approx(alone, rel=0.01)


@pytest.mark.parametrize(
    ("first_at", "fields", "measured"),
    [
        (468, {"energy_kwh": 7.3}, True),  # exactly 5 % of 2.6 h
        (469, {"energy_kwh": 7.3}, False),
        (469, {"energy_kwh": 7.8}, True),  # the meter vouches for the start
        (469, {"energy_kwh": 7.8, "grid_source": "bmw"}, False),
    ],
)
def test_a_charge_heard_late_counts_only_if_the_meter_agrees(first_at, fields, measured):
    """#574: a stored 320e charge lacks what flowed before its first power reading."""

    record = _interrupted(interrupted=False, resumed=False, **fields)
    record.power_curve = [[float(first_at), 3.0]]
    assert record.energy_measured is measured


def test_one_unmeasured_run_does_not_pass_for_a_measured_plug_in():
    """The fold keeps no gap of a later run, so the run's own verdict decides."""

    heard = _run(0, 2.6, 7.89, soc_start=10, soc_end=60)
    late = _run(3, 2.6, 7.89, soc_start=60, soc_end=100, energy_kwh=6.9)
    late.power_curve = [[1300.0, 3.0]]
    plug_in.fold_runs(heard, [late])
    assert [run.measured for run in heard.runs] == [True, False]
    assert not heard.energy_measured


def _scheduled_320e():
    """#574: two minutes at plug-in, a 3.6 h wait for the start time, 31 -> 100 %."""

    burst = _run(0, 118 / 3600, 0.045, grid_kwh=0.1, soc_start=29, soc_end=29)
    burst.power_curve = [[0, 1.38], [60, 1.38], [117, 1.38]]
    night = _run(13138 / 3600, 8406 / 3600, 7.28, soc_start=31, soc_end=100)
    night.power_curve = [[at, 3.68] for at in range(0, 8406, 60)]
    return [burst, night]


def test_thinning_a_folded_curve_keeps_the_wait():
    """The zero sits on an odd index here, where taking every second point lost it."""

    curve = _fold(_scheduled_320e())[0].power_curve
    assert len(curve) < 120
    assert [118, 0.0] in curve
    assert curve[curve.index([118, 0.0]) + 1] == [13138, 3.68]


def test_a_scheduled_wait_is_not_charging_time_for_battery_health():
    kept = _fold(_scheduled_320e())[0]
    assert health.charging_hours(kept) == pytest.approx(2.367, abs=0.01)
    assert health._capacity_sample(kept) == pytest.approx(9.32, abs=0.01)


def test_a_record_folded_without_its_zero_is_read_right():
    """The record as 0.9.43 stored it: it counts again with no repair of the store."""

    kept = _fold(_scheduled_320e())[0]
    kept.power_curve = [point for point in kept.power_curve if point[1] > 0]
    stored = models.ChargingSession.from_dict(kept.to_dict())
    assert health._capacity_sample(stored) == pytest.approx(9.32, abs=0.01)
    # 0.05 kWh in the burst, 8.6 in the night; nothing for the wait.
    assert health._curve_kwh(stored) == pytest.approx(8.64, abs=0.02)


def test_a_pause_inside_one_run_is_not_charging_time():
    session = _run(0, 5.0, 20.0, soc_start=20, soc_end=60, paused_s=7200)
    assert health.charging_hours(session) == pytest.approx(3.0)
