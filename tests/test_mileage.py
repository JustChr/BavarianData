"""The mileage overview and allowance: read off the daily odometer log.

The log keeps one reading a day; months are interpolated between readings, the
lease total is the yearly allowance times the contract's length, and a yearly
limit renews on its anniversary with the odometer the log had that day.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from .conftest import load_module

mileage = load_module("mileage")

TODAY = date(2026, 10, 14)


def _steady(first: date, last: date, km_per_day: float, start_km: float = 10000.0) -> dict:
    """A car driving the same distance every day; a reading each day."""

    log = {}
    day, km = first, start_km
    while day <= last:
        log[day.isoformat()] = km
        day += timedelta(days=1)
        km += km_per_day
    return log


def test_odometer_at_interpolates_between_readings():
    log = {"2026-10-01": 1000.0, "2026-10-11": 2000.0}
    # The 1 Oct reading stands for the start of 2 Oct.
    assert mileage.odometer_at(log, date(2026, 10, 2)) == 1000.0
    assert mileage.odometer_at(log, date(2026, 10, 7)) == 1500.0
    assert mileage.odometer_at(log, date(2026, 10, 20)) == 2000.0
    assert mileage.odometer_at(log, date(2026, 9, 1)) is None


def test_overview_of_a_steady_car():
    log = _steady(date(2025, 6, 1), TODAY, 40.0)
    report = mileage.mileage_report(log, TODAY)
    assert report["km_per_day"] == 40.0
    assert report["projected_year_km"] == 14600
    # 1 Oct start of day .. end of 14 Oct: 14 days.
    assert report["this_month"] == {"km": 560, "partial": False}
    assert report["this_year"]["km"] == 40 * (TODAY - date(2026, 1, 1)).days + 40
    months = report["months"]
    assert len(months) == 12 and months[-1]["month"] == "2026-10"
    assert months[-2] == {"month": "2026-09", "km": 1200, "partial": False}
    assert months[-1]["partial"]
    assert report["allowance"] is None


def test_a_young_log_marks_its_first_month_partial_and_leaves_older_ones_empty():
    log = _steady(date(2026, 9, 20), TODAY, 30.0)
    report = mileage.mileage_report(log, TODAY)
    months = {row["month"]: row for row in report["months"]}
    assert months["2026-08"]["km"] is None
    assert (
        months["2026-09"]["partial"] and months["2026-09"]["km"] == 300
    )  # from the end of the 20th
    assert report["this_year"]["partial"]
    assert report["km_per_day"] is None  # 24 days is no pace yet


def test_an_empty_log_gives_an_empty_overview():
    report = mileage.mileage_report({}, TODAY)
    assert report["odometer_km"] is None and report["this_month"] is None
    assert all(row["km"] is None for row in report["months"])


LEASE = {
    "mileage_kind": "lease",
    "mileage_start": "2025-10-14",
    "mileage_end": "2028-10-13",
    "mileage_allowance_km": 15000,
    "mileage_start_km": 10000,
}


def test_a_lease_under_plan():
    log = _steady(date(2025, 10, 14), TODAY, 35.0)  # 12,775 km a year against 15,000
    status = mileage.mileage_report(log, TODAY, LEASE)["allowance"]
    assert status["status"] == "ok"
    assert status["allowance_km"] == 45000  # 14 Oct 2025 to 13 Oct 2028: 36 months
    assert status["used_km"] == 35 * 365
    assert status["balance_km"] > 0
    assert status["projected_over_km"] < 0
    assert status["km_per_day_left"] > 35


# -- what km over or under cost at the return (#325) -------------------------


def test_extra_km_past_the_tolerance_cost_the_contracts_price():
    terms = {"extra_price": 0.08, "unused_refund": 0.05, "tolerance_km": 2500}
    cost = mileage.lease_cost(terms, 2800, "EUR")
    assert (cost["amount"], cost["extra_km"], cost["unused_km"]) == (24.0, 300, 0)
    assert cost["currency"] == "EUR" and cost["tolerance_km"] == 2500


def test_unused_km_past_the_tolerance_are_refunded_as_a_negative_amount():
    terms = {"extra_price": 0.08, "unused_refund": 0.05, "tolerance_km": 2500}
    cost = mileage.lease_cost(terms, -4500, "EUR")
    assert (cost["amount"], cost["unused_km"]) == (-100.0, 2000)


def test_within_the_tolerance_nothing_is_owed():
    terms = {"extra_price": 0.08, "unused_refund": None, "tolerance_km": 2500}
    assert mileage.lease_cost(terms, 2400, "EUR")["amount"] == 0.0
    assert mileage.lease_cost(terms, -2400, "EUR")["amount"] == 0.0


def test_a_side_without_a_price_says_nothing_rather_than_zero():
    # Heading under with no refund in the contract: not "nothing back", unknown.
    assert mileage.lease_cost({"extra_price": 0.08}, -900, "EUR") is None
    assert mileage.lease_cost({"unused_refund": 0.05}, 900, "EUR") is None
    assert mileage.lease_cost({}, 900, "EUR") is None


def test_the_lease_report_carries_its_cost_and_a_yearly_limit_none():
    log = _steady(date(2025, 10, 14), TODAY, 35.0)  # heading for ~6,700 km under
    lease = {**LEASE, "mileage_unused_refund": 0.05, "mileage_tolerance_km": 2500}
    status = mileage.mileage_report(log, TODAY, lease, "EUR")["allowance"]
    cost = status["lease_cost"]
    unused = -status["projected_over_km"] - 2500
    assert cost["amount"] == pytest.approx(-unused * 0.05, abs=0.06)
    assert cost["currency"] == "EUR"
    # Without the terms the lease says nothing about money.
    assert mileage.mileage_report(log, TODAY, LEASE)["allowance"]["lease_cost"] is None
    yearly = {**LEASE, "mileage_kind": "yearly", "mileage_extra_price": 0.08}
    assert "lease_cost" not in mileage.mileage_report(log, TODAY, yearly)["allowance"]


def test_a_lease_without_its_handover_reading_is_unknown_not_guessed():
    lease = {**LEASE, "mileage_start_km": None}
    status = mileage.mileage_report(_steady(date(2026, 1, 1), TODAY, 30.0), TODAY, lease)[
        "allowance"
    ]
    assert status["status"] == "unknown" and "used_km" not in status


def test_a_lease_that_has_not_started_or_has_ended():
    later = {**LEASE, "mileage_start": "2027-01-01", "mileage_end": "2030-01-01"}
    assert mileage.mileage_report({}, TODAY, later)["allowance"]["status"] == "not_started"
    ended = {**LEASE, "mileage_start": "2023-01-01", "mileage_end": "2026-01-01"}
    log = _steady(date(2023, 1, 1), TODAY, 30.0)
    status = mileage.mileage_report(log, TODAY, ended)["allowance"]
    assert status["status"] == "ended" and status["days_left"] == 0


def test_an_ended_lease_stops_counting_at_its_end():
    """Review H3: the car drove on, and the lease went on counting it.

    A year later it said +14,000 km "over" a lease that had already ended.
    """

    ended = {**LEASE, "mileage_start": "2023-01-01", "mileage_end": "2026-01-01"}
    log = _steady(date(2023, 1, 1), TODAY, 30.0)  # driving on after the end
    status = mileage.mileage_report(log, TODAY, ended)["allowance"]

    days = (date(2026, 1, 1) - date(2023, 1, 1)).days
    assert status["used_km"] == round(30.0 * days)
    assert status["projected_km"] == status["used_km"]


def test_a_yearly_limit_renews_and_reads_the_anniversary_from_the_log():
    yearly = {
        "mileage_kind": "yearly",
        "mileage_start": "2025-03-01",
        "mileage_allowance_km": 12000,
        "mileage_start_km": 5000,  # 1 Mar 2025, only for the first period
    }
    log = _steady(date(2025, 1, 1), TODAY, 30.0)
    status = mileage.mileage_report(log, TODAY, yearly)["allowance"]
    assert (status["start"], status["end"]) == ("2026-03-01", "2027-03-01")
    assert status["allowance_km"] == 12000
    assert status["used_km"] == 30 * (TODAY - date(2026, 3, 1)).days + 30


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"mileage_kind": "none"},
        {**LEASE, "mileage_end": "2020-01-01"},
        {**LEASE, "mileage_allowance_km": 0},
        {**LEASE, "mileage_start": "soon"},
    ],
)
def test_no_or_broken_allowance_is_none(values):
    assert mileage.allowance_settings(values) is None


def test_29_february_renews_on_the_28th():
    assert mileage.yearly_period(date(2024, 2, 29), date(2025, 6, 1)) == (
        date(2025, 2, 28),
        date(2026, 2, 28),
    )


def test_the_coordinator_reports_a_car_against_its_lease():
    from .harness import CoordinatorHarness

    with CoordinatorHarness() as h:
        day = h.at(0).date()
        # Two months of readings from the charging history, as a fresh upgrade has.
        h.coordinator.history.async_note_odometer(h.vin, day - timedelta(days=60), 10000.0)
        h.coordinator.mileage_allowances = {
            h.vin: {
                "mileage_kind": "lease",
                "mileage_start": (day - timedelta(days=60)).isoformat(),
                "mileage_end": (day + timedelta(days=305)).isoformat(),
                "mileage_allowance_km": 12000,
                "mileage_start_km": 10000,
            }
        }
        h.send(10, odometer=12400, step="drove")
        report = h.coordinator.mileage_report(h.vin)
        assert report["km_per_day"] == pytest.approx(40.0)
        allowance = report["allowance"]
        assert allowance["used_km"] == 2400
        assert allowance["status"] == "ok"
        assert allowance["balance_km"] < 0  # 40 km a day against ~33 planned
        # Another car on the account has no allowance.
        assert h.coordinator.mileage_report("WBA00000000000099")["allowance"] is None


def test_a_36_month_lease_is_three_years_of_allowance():
    # 1 Jul 2025 to 30 Jun 2028 is 36 months, so 3 x 15,000 -- found live: the
    # day count over 365.25 gave 44,969.
    lease = {**LEASE, "mileage_start": "2025-07-01", "mileage_end": "2028-06-30"}
    status = mileage.mileage_report({}, TODAY, lease)["allowance"]
    assert status["allowance_km"] == 45000
    half = {**LEASE, "mileage_start": "2025-07-01", "mileage_end": "2025-12-31"}
    assert mileage.mileage_report({}, TODAY, half)["allowance"]["allowance_km"] == 7500


def test_the_restored_odometer_lands_in_the_log():
    # Found live on beta.2: after a restart the odometer came back through the
    # entity restore, never through the stream, so the log stopped 70 km short
    # of the car's reading until it next drove.
    from .harness import CoordinatorHarness

    with CoordinatorHarness() as h:
        stamp = h.at(0).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        h.coordinator.restore_descriptor_state(
            h.vin, "vehicle.vehicle.travelledDistance", 20756, "km", stamp
        )
        assert h.coordinator.history.odometer_log(h.vin) == {h.at(0).date().isoformat(): 20756.0}


def test_a_lease_ending_on_its_anniversary_is_whole_years_too():
    # Found live: a lease entered as 16 Oct 2025 to 16 Oct 2029 (the hand-back
    # day, not the last day) came out at 48 months and a day: 120,081 km.
    lease = {
        **LEASE,
        "mileage_start": "2025-10-16",
        "mileage_end": "2029-10-16",
        "mileage_allowance_km": 30000,
    }
    assert mileage.mileage_report({}, TODAY, lease)["allowance"]["allowance_km"] == 120000


def test_a_year_begun_before_the_log_is_estimated_at_the_pace():
    # Chris, 2026-10-14: most people start mid-year, and "3,340 km since
    # recording began" doesn't answer "how far this year".
    log = _steady(date(2026, 7, 1), TODAY, 30.0)
    year = mileage.mileage_report(log, TODAY)["this_year"]
    assert year["partial"] and year["km"] == 30 * (TODAY - date(2026, 7, 1)).days
    # 1 Jan to the end of 1 Jul (the first reading) at 30 km a day.
    assert year["estimated_km"] == year["km"] + 30 * 182
    # No pace yet, no estimate; a full year needs none.
    assert (
        "estimated_km"
        not in mileage.mileage_report(_steady(date(2026, 9, 20), TODAY, 30.0), TODAY)["this_year"]
    )
    assert (
        "estimated_km"
        not in mileage.mileage_report(_steady(date(2025, 6, 1), TODAY, 30.0), TODAY)["this_year"]
    )


# --- the edges ---------------------------------------------------------------


def test_dates_and_numbers_are_read_leniently() -> None:
    assert mileage.parse_date(TODAY) is TODAY
    assert mileage.parse_date("2026-10-14") == TODAY
    assert mileage.parse_date("soon") is None
    assert mileage._number(True) is None
    assert mileage._number("12.5") == 12.5


def test_the_odometer_on_a_day_is_read_at_its_start() -> None:
    # A day's reading stands for its end, so it counts from the next morning.
    log = {"2026-10-01": 1000.0, "2026-10-11": 1100.0}
    assert mileage.odometer_at({}, TODAY) is None
    assert mileage.odometer_at(log, date(2026, 10, 1)) is None
    assert mileage.odometer_at(log, date(2026, 10, 6)) == 1040.0
    assert mileage.odometer_at(log, TODAY) == 1100.0


def test_a_contract_ending_short_of_a_whole_month() -> None:
    # 30 Jan to 26 Feb: the month's anniversary (28 Feb) lies past its end.
    assert mileage.contract_years(date(2026, 1, 30), date(2026, 2, 26)) < 1 / 12


def test_a_yearly_limit_starting_later_this_year_starts_on_its_day() -> None:
    begin, _end = mileage.yearly_period(date(2026, 12, 1), TODAY)
    assert begin == date(2026, 12, 1)


def test_a_young_log_is_paced_by_what_was_used_so_far() -> None:
    settings = {
        "kind": mileage.KIND_LEASE,
        "start": date(2026, 10, 1),
        "end": date(2029, 9, 30),
        "per_year_km": 15000,
        "start_km": 1000.0,
    }
    status = mileage.allowance_status(settings, {"2026-10-13": 1260.0}, TODAY)
    assert status["status"] == "ok" and status["used_km"] == 260
    assert status["projected_km"] > status["used_km"]


def test_a_restart_keeps_the_low_reading_kept_aside_after_a_charge():
    """H2's candidate outlives a restart: the load does not note old charges over it.

    The load seeded the odometer log from every charge's mileage, for a store
    written before the log existed. It did so over a kept log too, after the
    fact: a charge that ended the day a low reading was kept aside noted its
    mileage for that day, and the cleanup of "later days holding less" took
    the ``candidate:`` key for a later day. The same readings gave another log
    after a restart than before it.
    """

    from .harness import CoordinatorHarness

    models = load_module("history.models")
    with CoordinatorHarness() as h:
        history = h.coordinator.history
        day = h.at(0).date()
        history.async_note_odometer(h.vin, day, 24962.2)
        history.add_session(
            models.ChargingSession(
                vin=h.vin, start=h.at(23 * 60), end=h.at(24 * 60), mileage_km=24962.2
            )
        )
        history.async_note_odometer(h.vin, day + timedelta(days=1), 230.0)
        kept = history.odometer_log(h.vin)
        assert f"candidate:{day + timedelta(days=1)}" in kept

        h.restart()

        assert h.coordinator.history.odometer_log(h.vin) == kept


def test_a_store_from_before_the_log_starts_it_from_its_charges():
    """The seeding's purpose stays: no log yet, so the charges' readings start it."""

    from .harness import CoordinatorHarness

    models = load_module("history.models")
    with CoordinatorHarness() as h:
        history = h.coordinator.history
        for days, km in ((0, 10000.0), (20, 10800.0), (40, 11600.0)):
            history.add_session(
                models.ChargingSession(
                    vin=h.vin,
                    start=h.at(days * 1440),
                    end=h.at(days * 1440 + 60),
                    mileage_km=km,
                )
            )
        assert history.odometer_log(h.vin) == {}

        h.restart()

        log = h.coordinator.history.odometer_log(h.vin)
        assert sorted(log.values()) == [10000.0, 10800.0, 11600.0]
