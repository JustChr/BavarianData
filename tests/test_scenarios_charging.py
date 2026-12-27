"""Charging, the SoC estimate and restarts, run through the real coordinator.

Each scenario states the behaviour it is about in plain assertions, and pins
its whole timeline to a snapshot: the assertions say what matters, the snapshot
catches everything else that moves. A change that alters a timeline fails with
a readable diff -- approve an intended one with
``python -m pytest tests/test_scenarios_charging.py --snapshot-update`` and read
the diff, as with the card snapshots.

Times are minutes after 08:00 UTC. The car is a 75 kWh pack charging at
3.48 kW, which is the 4.64 %/h the maintainer's i5 showed on 26 September 2026.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from .conftest import load_module
from .harness import DESCRIPTORS, CoordinatorHarness, store_mod

usable_capacity = load_module("history.health").usable_capacity

RATE = 3.48 / 75 * 100  # %/h
ORDERS = ["descriptors-first", "derived-first"]


@pytest.fixture
def h():
    harness = CoordinatorHarness()
    yield harness
    harness.close()


def _start_charge(h: CoordinatorHarness, minute: float = 10, soc: float = 38) -> None:
    h.send(minute, target=100, step="target 100")
    h.send(minute, soc=soc, status="CHARGINGACTIVE", power=3480)


# --- the estimate -----------------------------------------------------------


def test_a_silent_charge_keeps_the_estimate_climbing(h, snapshot):
    """BMW went silent for two hours mid-charge; the estimate is the live SoC."""

    _start_charge(h)
    h.advance_to(142)

    expected = 38 + RATE * (142 - 10) / 60
    assert h.estimate() == pytest.approx(expected, abs=0.05)
    assert h.render() == snapshot


def test_a_real_reading_replaces_the_estimate(h, snapshot):
    _start_charge(h)
    h.advance_to(142)
    h.send(142.4, soc=47, status="CHARGINGACTIVE", power=3520, step="app wakes the car")

    # The power had it at 48.x: BMW's 47 wins, a quarter inside from above.
    assert h.estimate() == 47.75
    assert h.render() == snapshot


def test_the_estimate_stops_at_the_charge_target(h, snapshot):
    h.send(10, target=50, step="target 50")
    h.send(10, soc=45, status="CHARGINGACTIVE", power=3480)
    h.advance_to(300)

    assert h.estimate() == 50
    assert h.render() == snapshot


def test_the_estimate_never_passes_full(h):
    h.send(10, soc=97, status="CHARGINGACTIVE", power=11000)
    h.advance_to(300)

    assert h.estimate() == 100


def test_without_a_capacity_there_is_no_rate_to_extrapolate(snapshot):
    with CoordinatorHarness(capacity_kwh=None) as h:
        h.send(10, soc=38, status="CHARGINGACTIVE", power=3480)
        h.advance_to(100)

        assert h.rate() is None
        assert h.estimate() == 38
        assert h.render() == snapshot


def test_a_stopped_charge_freezes_the_estimate(h):
    _start_charge(h)
    h.send(40, status="NOCHARGING", power=0, step="unplugged")
    frozen = h.estimate()
    h.advance_to(200)

    assert h.estimate() == frozen
    assert h.rate() is None


# --- sessions -----------------------------------------------------------------


def test_an_unplug_files_the_session_after_the_debounce(h, snapshot):
    _start_charge(h)
    h.send(40, soc=40, status="CHARGINGACTIVE", power=3480)
    h.send(60, status="NOCHARGING", power=0, step="unplugged")
    assert h.has_open_session()  # the flap debounce holds it open...
    h.advance_to(63)

    sessions = h.sessions()
    assert len(sessions) == 1  # ...and then it is filed
    assert sessions[0].end_reason == "NOCHARGING"
    assert [name for name, _ in h.events()] == [
        "bavariandata_charging_started",
        "bavariandata_charging_stopped",
    ]
    assert h.render() == snapshot


def test_a_soc_that_settles_after_the_stop_is_not_the_records_end(h):
    """The i5 on a fast charger, 19 Dec 2026: 13 -> 42 %, filed as 41 %.

    The car read 42 % a second before it stopped. Inside the flap debounce,
    unplugged and settling, it reported 41 %, and the close took that as the
    charge's end. A reading after the stop may still carry the charge's last
    gain, so it can raise the end, never lower it.
    """

    h.send(10, target=100, step="target 100")
    h.send(10, soc=13, status="CHARGINGACTIVE", power=149000)
    h.send(19.6, soc=42, power=114000, step="last reading of the charge")
    h.send(19.62, status="NOCHARGING", power=0, step="unplugged")
    h.send(21, soc=41, step="the pack settles")
    h.advance_to(23)

    (session,) = h.sessions()
    assert session.soc_start == 13
    assert session.soc_end == 42
    stopped = dict(h.events())["bavariandata_charging_stopped"]
    assert stopped["soc"] == 42


def test_a_late_reading_after_the_stop_can_still_raise_the_end(h):
    """BMW's last SoC of a charge can arrive after the stop that ends it."""

    h.send(10, target=100, step="target 100")
    h.send(10, soc=13, status="CHARGINGACTIVE", power=149000)
    h.send(19.6, soc=41, power=114000)
    h.send(19.62, status="NOCHARGING", power=0, step="unplugged")
    h.send(20, soc=42, step="the charge's last step, late")
    h.advance_to(23)

    (session,) = h.sessions()
    assert session.soc_end == 42


def test_every_event_names_the_car(h):
    """With two cars, "Charging complete" alone doesn't say which one."""

    h.coordinator.names[h.vin] = "i5 eDrive40"
    _start_charge(h)
    h.send(60, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(63)

    assert [data["vehicle"] for _name, data in h.events()] == ["i5 eDrive40"] * 2


def test_an_unnamed_car_is_never_named_by_its_vin(h):
    h.coordinator.names[h.vin] = h.vin  # what a car without basic data is called
    _start_charge(h)

    assert [data["vehicle"] for _name, data in h.events()] == [None]


def test_a_status_flap_inside_the_debounce_is_one_session(h, snapshot):
    _start_charge(h)
    h.send(30, status="NOCHARGING", step="flap off")
    h.send(31, status="CHARGINGACTIVE", step="flap on")
    h.send(60, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(65)

    assert len(h.sessions()) == 1
    assert h.render() == snapshot


def test_pauses_with_the_cable_in_are_one_charge(h, snapshot):
    """#180: a MINI on a portable charger paused for 2:39 and 2:03 by itself.

    Its status timeline on 22 Oct 2026, shifted to start at 08:10. Both pauses
    outlast the flap debounce; with the cable still in they are one charge.
    """

    h.send(10, plug="CONNECTED", step="plugged in")
    _start_charge(h)
    h.send(10 + 144 + 11 / 60, status="NOCHARGING", power=0, step="pause 1")
    h.send(10 + 146 + 50 / 60, status="CHARGINGACTIVE", power=3480, step="resume 1")
    h.send(10 + 232 + 53 / 60, status="NOCHARGING", power=0, step="pause 2")
    h.send(10 + 234 + 56 / 60, status="CHARGINGACTIVE", power=3480, step="resume 2")
    h.send(10 + 236 + 32 / 60, status="NOCHARGING", power=0, step="stopped")
    h.advance_to(10 + 238 + 32 / 60)
    assert h.has_open_session()  # past the debounce, the cable still in
    h.advance_to(300)

    sessions = h.sessions()
    assert len(sessions) == 1
    assert sessions[0].end == h.at(10 + 236 + 32 / 60)  # the stop, not the wait
    # Each pause is said when it outlasts the flap debounce, each resume too;
    # the last one runs into the plugged-in hold and ends the charge.
    assert [name for name, _ in h.events()] == [
        "bavariandata_charging_started",
        "bavariandata_charging_paused",
        "bavariandata_charging_resumed",
        "bavariandata_charging_paused",
        "bavariandata_charging_resumed",
        "bavariandata_charging_paused",
        "bavariandata_charging_stopped",
        "bavariandata_charging_interrupted",  # short of 100 %, cable in
    ]
    assert h.render() == snapshot


def test_a_finished_charge_is_said_at_once_with_the_cable_in(h, snapshot):
    """The i5 on 2 Nov 2026: CHARGINGENDED at its 80 % target, cable in.

    The end used to wait out the plugged-in hold, five minutes in which a
    notification or a lock-screen card still showed the charge running.
    """

    h.send(10, plug="CONNECTED", step="plugged in")
    h.send(10, target=80, step="target 80")
    h.send(10, soc=60, status="CHARGINGACTIVE", power=3990)
    h.send(60, soc=80, status="CHARGINGENDED", power=0, step="ended")
    h.settle()

    assert not h.has_open_session()
    assert [s.end for s in h.sessions()] == [h.at(60)]
    events = h.events()
    assert [name for name, _ in events] == [
        "bavariandata_charging_started",
        "bavariandata_charging_stopped",
        "bavariandata_charging_complete",
    ]
    assert events[1][1]["complete"] is True
    assert h.render() == snapshot


def test_a_target_lowered_mid_charge_is_the_records_target(h):
    """The i5 on 4 Dec 2026: started at a 100 % target, lowered to 80 % at 18:36 UTC.

    The record kept the 100 it read at the start, while the events said 80.
    A target that later goes unknown keeps the last one the car gave.
    """

    h.send(10, plug="CONNECTED", step="plugged in")
    h.send(10, target=100, step="target 100")
    h.send(10, soc=50, status="CHARGINGACTIVE", power=6100)
    h.send(120, target=80, step="target lowered to 80")
    h.send(200, soc=80, status="CHARGINGENDED", power=0, step="ended at 80")
    h.settle()

    sessions = h.sessions()
    assert [s.target_soc for s in sessions] == [80]
    stopped = dict(h.events())["bavariandata_charging_stopped"]
    assert stopped["target_soc"] == 80
    assert stopped["complete"] is True


def test_a_target_gone_unknown_mid_charge_keeps_the_last_one(h):
    h.send(10, plug="CONNECTED", step="plugged in")
    h.send(10, target=90, step="target 90")
    h.send(10, soc=50, status="CHARGINGACTIVE", power=6100)
    h.send(60, target=None, step="target unknown")
    h.send(120, soc=70, status="CHARGINGENDED", power=0, step="ended")
    h.settle()

    assert [s.target_soc for s in h.sessions()] == [90]


def test_stopped_at_the_target_is_done_after_the_flap_debounce(h):
    """NOCHARGING at the target is no pause: it closes once a blip is ruled out.

    Not at once -- a running estimate reaches the target as easily just before
    a blip -- but without the plugged-in hold, and without a pause event.
    """

    h.send(10, plug="CONNECTED", step="plugged in")
    h.send(10, target=80, step="target 80")
    h.send(10, soc=60, status="CHARGINGACTIVE", power=3990)
    h.send(60, soc=80, status="NOCHARGING", power=0, step="stopped at the target")
    assert h.has_open_session()  # a blip is still possible

    h.advance_to(62.1)
    assert not h.has_open_session()
    assert [name for name, _ in h.events()] == [
        "bavariandata_charging_started",
        "bavariandata_charging_stopped",
        "bavariandata_charging_complete",
    ]


def test_ended_short_of_the_target_is_said_at_once_too(h):
    """CHARGINGENDED is the car's word that this charge is over, wherever it stopped."""

    h.send(10, plug="CONNECTED", step="plugged in")
    h.send(10, target=80, step="target 80")
    h.send(10, soc=60, status="CHARGINGACTIVE", power=3990)
    h.send(40, soc=70, status="CHARGINGENDED", power=0, step="ended at 70")
    h.settle()

    assert not h.has_open_session()
    assert [name for name, _ in h.events()] == [
        "bavariandata_charging_started",
        "bavariandata_charging_stopped",
        "bavariandata_charging_interrupted",  # short of 80 %, cable in
    ]


def test_an_end_reason_sent_with_the_end_is_in_the_event(h):
    """BMW's reason, arriving in the batch that ends the charge, reaches the event."""

    h.send(10, plug="CONNECTED", step="plugged in")
    h.send(10, target=80, step="target 80")
    h.send(10, soc=60, status="CHARGINGACTIVE", power=3990)
    h.send(
        40,
        soc=70,
        status="CHARGINGENDED",
        power=0,
        extra={"vehicle.drivetrain.electricEngine.charging.reasonChargingEnd": "STOPPED_BY_USER"},
    )
    h.settle()

    (event,) = h.events("bavariandata_charging_interrupted")
    assert event[1]["reason"] == "STOPPED_BY_USER"


@pytest.mark.parametrize("before", ["CHARGINGPAUSED", "NOCHARGING"])
def test_ended_after_a_pause_closes_at_once_as_finished(h, before):
    """Review G5: CHARGINGENDED behind a pause or NOCHARGING was ignored.

    The close waited out its timer, filed the pause's word as the reason and
    announced a pause that was the end.
    """

    h.send(5, plug="CONNECTED", target=80, step="plugged in")
    h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
    h.send(60, soc=50)
    h.send(61, status=before, power=0, step="stops")
    h.send(62, status="CHARGINGENDED", step="ended")
    h.settle()

    assert not h.has_open_session()
    (session,) = h.sessions()
    assert session.end_reason == "CHARGINGENDED"
    assert session.end <= h.at(61.1)
    h.advance_to(80)
    assert "bavariandata_charging_paused" not in [name for name, _ in h.events()]


def test_a_pause_is_said_after_the_flap_debounce_and_its_resume_too(h):
    h.send(10, plug="CONNECTED", step="plugged in")
    _start_charge(h)
    h.send(60, status="NOCHARGING", power=0, step="paused")
    h.advance_to(61.9)
    assert [name for name, _ in h.events()] == ["bavariandata_charging_started"]

    h.advance_to(62.1)
    paused = h.events()[-1]
    assert paused[0] == "bavariandata_charging_paused"
    assert paused[1]["status"] == "NOCHARGING"
    assert paused[1]["vehicle"] is None or paused[1]["vin"] == h.vin

    h.send(64, status="CHARGINGACTIVE", power=3480, step="carries on")
    assert [name for name, _ in h.events()] == [
        "bavariandata_charging_started",
        "bavariandata_charging_paused",
        "bavariandata_charging_resumed",
    ]
    assert h.has_open_session()  # one charge, not two


def test_a_flap_says_nothing(h):
    """A few seconds out of CHARGINGACTIVE is the stream, not a pause."""

    h.send(10, plug="CONNECTED", step="plugged in")
    _start_charge(h)
    h.send(30, status="NOCHARGING", step="flap off")
    h.send(30.5, status="CHARGINGACTIVE", step="flap on")
    h.advance_to(40)

    assert [name for name, _ in h.events()] == ["bavariandata_charging_started"]


def test_an_unplug_ends_the_wait_for_the_cable(h):
    h.send(10, plug="CONNECTED", step="plugged in")
    _start_charge(h)
    h.send(60, status="NOCHARGING", power=0, step="stopped")
    h.advance_to(63)
    assert h.has_open_session()
    h.send(64, plug="DISCONNECTED", step="unplugged")

    assert not h.has_open_session()
    assert [s.end for s in h.sessions()] == [h.at(60)]


def _plug_in_and_wait_for_the_timer(h: CoordinatorHarness) -> None:
    """#369's evening: a short charge on plug-in, then the wait for 01:00.

    Plugged in at 18:20 with charging set to start at 01:00, the car charges
    for a minute or two, then says CHARGINGPAUSED until its start time. Shifted
    here to start at 08:10.
    """

    h.send(10, plug="CONNECTED", step="plugged in")
    h.send(10, target=80, step="target 80")
    h.send(10, soc=15, status="CHARGINGACTIVE", power=11000, step="charges on plug-in")
    h.send(12, soc=16, status="CHARGINGPAUSED", power=0, step="waits for its start time")


def test_a_charge_waiting_for_its_start_time_is_one_charge(h, snapshot):
    """#369: the burst at plug-in and the charge at the start time are one charge.

    The plugged-in hold closed the burst after five minutes and filed the
    night's charge as a second session. While the car says it is paused and
    the cable is in, the charge is waiting, not over.
    """

    _plug_in_and_wait_for_the_timer(h)
    h.advance_to(400)
    assert h.sessions() == []
    assert h.has_open_session()

    h.send(400, status="INITIALIZATION", step="start time")
    h.send(401, status="CHARGINGACTIVE", power=11000, step="charges")
    h.send(641, soc=80, status="CHARGINGENDED", power=0, step="done")
    h.settle()

    sessions = h.sessions()
    assert len(sessions) == 1
    session = sessions[0]
    assert (session.start, session.end) == (h.at(10), h.at(641))
    # The wait is not charging time: the average power is the charger's.
    assert session.paused_s == (401 - 12) * 60
    assert session.duration_s == (641 - 10) * 60 - session.paused_s
    assert [name for name, _ in h.events()] == [
        "bavariandata_charging_started",
        "bavariandata_charging_paused",
        "bavariandata_charging_resumed",
        "bavariandata_charging_stopped",
        "bavariandata_charging_complete",
    ]
    assert h.render() == snapshot


def test_an_unplug_while_waiting_for_the_start_time_ends_the_charge_at_its_stop(h):
    _plug_in_and_wait_for_the_timer(h)
    h.advance_to(200)
    h.send(200, plug="DISCONNECTED", step="unplugged before 01:00")

    assert not h.has_open_session()
    assert [s.end for s in h.sessions()] == [h.at(12)]


def test_a_pause_the_car_gives_up_on_ends_at_its_stop(h):
    """No longer paused, cable still in: the plain plugged-in hold takes over."""

    _plug_in_and_wait_for_the_timer(h)
    h.advance_to(200)
    h.send(200, status="NOCHARGING", step="timer cancelled in the app")
    h.advance_to(206)

    assert not h.has_open_session()
    assert [s.end for s in h.sessions()] == [h.at(12)]


def test_a_restart_while_waiting_for_the_start_time_keeps_one_charge(h):
    """The wait outlasts the restart grace, so the snapshot has to stay fresh."""

    _plug_in_and_wait_for_the_timer(h)
    h.advance_to(200)
    h.restart(downtime_s=120)
    h.advance_to(400)
    assert h.sessions() == []
    assert h.has_open_session()

    h.send(401, status="CHARGINGACTIVE", power=11000, step="charges")
    h.send(641, soc=80, status="CHARGINGENDED", power=0, step="done")
    h.settle()

    sessions = h.sessions()
    assert len(sessions) == 1
    assert sessions[0].start == h.at(10)


def test_a_pause_is_not_held_for_ever(h):
    """A car that never leaves CHARGINGPAUSED still gets its record after a day."""

    _plug_in_and_wait_for_the_timer(h)
    h.advance_to(12 + 24 * 60 + 6)

    assert not h.has_open_session()
    assert [s.end for s in h.sessions()] == [h.at(12)]


def test_the_same_batch_twice_changes_nothing(h):
    _start_charge(h)
    h.send(20, soc=39, status="CHARGINGACTIVE", power=3480, stamped=20)
    before = (h.estimate(), h.rate(), list(h.hass.events))
    h.send(20, soc=39, status="CHARGINGACTIVE", power=3480, stamped=20, step="duplicate")

    assert (h.estimate(), h.rate(), list(h.hass.events)) == before


def test_the_started_event_knows_what_arrived_alongside_the_status(h):
    """Found by this harness: the event fired mid-batch and missed the target.

    ``charging.status`` used to open the session and fire the event while the
    batch was still being read, so a target -- or the SoC -- later in the same
    batch was not known yet. Both are acted on once the batch is read now.
    """

    h.send(10, status="CHARGINGACTIVE", power=3480, target=80, soc=38)

    (_name, data), *_ = h.events()
    assert data["target_soc"] == 80
    assert data["soc"] == 38


# --- restarts -----------------------------------------------------------------


@pytest.mark.parametrize("order", ORDERS)
def test_a_restart_mid_charge_keeps_the_estimate_climbing(order, snapshot):
    """The 0.9.12 fix, end to end: entities restore in either order."""

    with CoordinatorHarness() as h:
        _start_charge(h)
        h.advance_to(27.7)
        before = h.estimate()
        h.restart(downtime_s=80, order=order)
        h.advance_to(60)

        assert h.estimate() > before + 1.5
        assert h.estimate() == pytest.approx(38 + RATE * 50 / 60, abs=0.1)
        assert h.render() == snapshot


def test_a_restart_mid_charge_that_the_catch_up_confirms_stays_one_session(h, snapshot):
    """What happened live on 0.9.13-beta.2: the REST answer resumes the charge."""

    _start_charge(h)
    h.send(12.8, power=3480)
    h.advance_to(27.7)
    h.restart(downtime_s=80)
    # Two minutes later the catch-up returns BMW's cached last message.
    h.send(31, stamped=12.8, soc=38, status="CHARGINGACTIVE", power=3480, step="catch-up")
    h.advance_to(120)
    h.send(120, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(125)

    sessions = h.sessions()
    assert len(sessions) == 1
    assert sessions[0].end_reason == "NOCHARGING"
    assert "bavariandata_charging_stopped" in [name for name, _ in h.events()][-1:]
    assert h.render() == snapshot


def test_a_stop_that_comes_straight_back_after_a_restart_keeps_one_session(h, snapshot):
    """9 Nov 2026, live: the wallbox paused for 10 s while Home Assistant started.

    The first word after the restart was NOCHARGING, and the restored charge
    was closed on it at once, so the charge that carried on 5 s later became a
    second session. A stop seen after a restart waits out the same debounce as
    one seen live.
    """

    _start_charge(h)
    h.advance_to(27.7)
    h.restart(downtime_s=80)
    h.send(30, status="NOCHARGING", power=0, step="wallbox pauses as HA starts")
    h.send(30.1, status="CHARGINGACTIVE", power=3480, step="and carries on")
    h.advance_to(40)

    assert h.sessions() == []
    assert h.has_open_session()

    h.send(60, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(65)

    sessions = h.sessions()
    assert len(sessions) == 1
    assert sessions[0].start == h.at(10)
    assert h.render() == snapshot


def test_a_repeated_stop_after_a_restart_does_not_put_off_the_close(h):
    """The debounce counts from the first stop, not from each repeat of it."""

    _start_charge(h)
    h.advance_to(27.7)
    h.restart(downtime_s=600)
    h.send(40, stamped=33, status="NOCHARGING", power=0, step="catch-up: it ended")
    h.send(41, status="NOCHARGING", power=0, step="said again")
    h.advance_to(42.1)

    assert len(h.sessions()) == 1


@pytest.mark.parametrize("order", ORDERS)
def test_what_the_stream_says_before_the_entities_restore_stands(order, snapshot):
    """Review C1: the stream connects before the platforms set up.

    The car was parked when Home Assistant stopped and was plugged in while it
    was down. On connect BMW sends the charge in progress; the status, power
    and SoC entities then hand back what they showed before the restart. That
    old "not charging" used to win: the charge stopped counting energy, and the
    next CHARGINGACTIVE fired ``charging_started`` a second time.
    """

    with CoordinatorHarness() as h:
        h.send(10, target=100, soc=38, status="NOCHARGING", power=0, step="parked")
        h.restart(
            downtime_s=600,
            order=order,
            live={"soc": 40, "status": "CHARGINGACTIVE", "power": 3480},
        )

        assert h.coordinator.charging_active(h.vin)
        assert h.coordinator.get_state(h.vin, DESCRIPTORS["soc"][0]).value == 40
        h.send(30, soc=41, status="CHARGINGACTIVE", power=3480)
        h.advance_to(40)

        started = [name for name, _ in h.events() if name.endswith("_started")]
        assert started == ["bavariandata_charging_started"]
        assert h.render() == snapshot


def test_a_charge_that_ended_during_the_restart_is_filed_where_it_was_last_seen(h, snapshot):
    _start_charge(h)
    h.send(20, soc=39, status="CHARGINGACTIVE", power=3480)
    h.advance_to(27.7)
    h.restart(downtime_s=600)
    h.send(40, stamped=33, status="NOCHARGING", power=0, step="catch-up: it ended")
    # A stop after a restart waits out the flap debounce, as a live one does.
    h.advance_to(41.9)
    assert h.sessions() == []
    h.advance_to(42.1)

    sessions = h.sessions()
    assert len(sessions) == 1
    assert sessions[0].end <= h.at(29)  # not stretched to when we found out
    assert h.render() == snapshot


def test_a_charge_that_reached_its_target_during_the_restart_is_complete(h):
    """Both stop paths judge "complete" by one rule and say so on the event.

    The blueprint used to judge it itself and called a charge complete that
    the integration, closing it after a restart, never fired complete for.
    """

    h.send(10, target=80, step="target 80")
    h.send(10, soc=78, status="CHARGINGACTIVE", power=3480)
    h.advance_to(27.7)
    h.restart(downtime_s=600)
    h.send(40, stamped=33, soc=80, status="CHARGINGENDED", power=0, step="catch-up: done")
    h.advance_to(45)

    events = h.events()
    assert [name for name, _ in events][-2:] == [
        "bavariandata_charging_stopped",
        "bavariandata_charging_complete",
    ]
    assert events[-2][1]["complete"] is True


def test_a_charge_stopped_short_of_its_target_is_not_complete(h):
    _start_charge(h)
    h.send(60, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(63)

    stopped = [data for name, data in h.events() if name.endswith("_stopped")]
    assert stopped and stopped[0]["complete"] is False


def test_a_restart_the_stream_never_answers_splits_the_charge(h, snapshot):
    """26 September before the catch-up existed: filed as ended, then reopened."""

    _start_charge(h)
    h.advance_to(27.7)
    h.restart(downtime_s=80)
    h.advance_to(142)
    h.send(142.4, soc=47, status="CHARGINGACTIVE", power=3520, step="app wakes the car")

    sessions = h.sessions()
    assert [s.end_reason for s in sessions] == ["restart"]
    assert h.has_open_session()  # the rest of the charge is a new session
    assert h.render() == snapshot


def test_a_restart_loop_mid_charge_never_duplicates_the_session(h):
    _start_charge(h)
    for minute in (20, 22, 24, 26):
        h.advance_to(minute)
        h.restart(downtime_s=30)
    h.send(30, stamped=10, soc=38, status="CHARGINGACTIVE", power=3480, step="catch-up")
    h.send(90, status="NOCHARGING", power=0)
    h.advance_to(95)

    assert len(h.sessions()) == 1


def test_a_restart_while_parked_changes_nothing(h):
    h.send(10, soc=60, status="NOCHARGING", power=0)
    h.restart(downtime_s=3600)
    h.advance_to(300)

    assert h.estimate() == 60
    assert h.rate() is None
    assert h.sessions() == []


def test_without_history_a_restart_does_not_extrapolate():
    """No restored session to vouch for the charge, so the estimate waits."""

    with CoordinatorHarness(history=False) as h:
        _start_charge(h)
        h.advance_to(27.7)
        held = h.estimate()
        h.restart(downtime_s=80)
        h.advance_to(100)

        assert h.estimate() == pytest.approx(held, abs=0.01)


def test_the_restart_paths_say_what_they_did_in_the_debug_log(caplog):
    """Each restart decision writes its debug line; none of them may break the charge."""

    import logging

    debug = load_module("debug")
    caplog.set_level(logging.DEBUG, logger="custom_components.bavariandata")
    debug.set_debug_enabled(True, entry_id="restart-debug")
    try:
        with CoordinatorHarness() as h:
            # Resumed: the catch-up confirms the charge, and the SoC rose meanwhile.
            _start_charge(h)
            h.advance_to(27.7)
            h.restart(downtime_s=80)
            h.send(31, stamped=30, soc=40, status="CHARGINGACTIVE", power=3480, step="catch-up")
            h.send(90, status="NOCHARGING", power=0, step="unplugged")
            h.advance_to(95)
            assert len(h.sessions()) == 1

            # Too old to resume: closed where it was last seen.
            _start_charge(h, minute=100, soc=45)
            h.advance_to(110)
            h.restart(downtime_s=6 * 3600)
            h.advance_to(500)
            assert len(h.sessions()) == 2
    finally:
        debug.forget_entry("restart-debug")

    for line in (
        "RESTORED open session",
        "RESUME restored session",
        "GAP credit",
        "RESTORED stale",
    ):
        assert line in caplog.text, line


def _charge_until_ha_stops(h: CoordinatorHarness, *, downtime_s: float) -> None:
    """7 kW from 40 %, SoC read up to 49 %, Home Assistant stops at minute 80."""

    h.send(5, plug="CONNECTED", target=80)
    h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
    h.send(40, soc=45)
    h.send(70, soc=49)
    h.advance_to(80, step="Home Assistant stops")
    h.restart(downtime_s=downtime_s)


def test_charges_found_stale_at_boot_end_where_they_were_last_seen():
    """A day and more down: each car's charge is filed at once, ended at its last sample."""

    with CoordinatorHarness(twin=0) as h:
        _charge_until_ha_stops(h, downtime_s=30 * 3600)

        history = h.coordinator.history
        sessions = [*history.sessions(h.vin), *history.sessions(h.twin_vin)]
        assert len(sessions) == 2, "the second car's is filed too"
        for session in sessions:
            assert (session.start, session.end) == (h.at(10), h.at(80))
            assert session.end_reason == "restart"
            assert session.interrupted
            assert (session.soc_start, session.soc_end) == (40, 49)
        assert not h.coordinator.has_open_session(h.twin_vin)


def test_a_last_soc_on_the_instant_ha_stops_is_the_records_end():
    """The last SoC lands at the same instant as the watchdog's tick, then HA stops.

    The tick sampled the run with the reading before it, and the batch had
    nothing left to integrate. The stop flush still has to file 49 %, not 45.
    """

    with CoordinatorHarness() as h:
        h.send(5, plug="CONNECTED", target=80)
        h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
        h.send(40, soc=45)
        h.send(80, soc=49, power=7000)
        h.advance_to(80, step="Home Assistant stops")
        h.restart(downtime_s=30 * 3600)

        (session,) = h.sessions()
        assert (session.soc_start, session.soc_end) == (40, 49)


@pytest.mark.parametrize("downtime_s", [120, 30 * 3600])
def test_the_last_soc_before_a_stop_releases_the_energy_it_proves(downtime_s):
    """The SoC lands seconds before HA stops, after the last integration step.

    Until then the run is held to the ceiling's bare margin (2 % of 75 kWh).
    Too old to resume, it was filed at that 1.5 kWh; after a short stop it was
    right. The lifetime total and the cost were short by the same.
    """

    pricing = {"mode": "fixed", "fixed_price": 0.30}
    with CoordinatorHarness(home=(48.1, 16.3), pricing=pricing) as h:
        h.hass.add_zone("Home", 48.1, 16.3, radius_m=150)
        h.send(5, plug="CONNECTED", target=80)
        h.send(10, soc=58, status="CHARGINGACTIVE", power=11000)
        h.send(30, soc=63)
        h.restart(downtime_s=downtime_s)
        h.advance_to(h.minute + 30)

        (session,) = h.sessions()
        assert (session.soc_start, session.soc_end) == (58, 63)
        assert session.energy_kwh == pytest.approx(11 / 3, abs=0.01)
        assert not session.energy_floored
        assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(11 / 3, abs=0.01)
        assert session.cost["amount"] == pytest.approx(1.10, abs=0.01)


def test_power_the_car_sent_during_the_outage_resumes_the_charge():
    """BMW hands back a power reading stamped while HA was down: still the same charge."""

    with CoordinatorHarness() as h:
        _charge_until_ha_stops(h, downtime_s=600)
        h.send(90, stamped=85, power=7000, step="the car's power, from the outage")
        h.advance_to(130, step="past the grace")

        assert h.sessions() == []
        assert h.has_open_session()


def test_a_resumed_charge_is_still_held_to_what_its_soc_proves():
    """The SoC the charge began at survives the restart, and bounds what it may count.

    11 kW for an hour while the SoC moves 1 %: the session may count 40 -> 51 %
    of 75 kWh and its margin, not the 20 kWh the power alone would make.
    """

    with CoordinatorHarness() as h:
        _charge_until_ha_stops(h, downtime_s=600)
        h.send(90, stamped=85, power=7000, step="the car's power, from the outage")
        h.send(100, soc=50, status="CHARGINGACTIVE", power=11000)
        h.send(160, soc=51)
        h.send(161, status="CHARGINGENDED", power=0)
        h.advance_to(200)

        (session,) = h.sessions()
        assert (session.soc_start, session.soc_end) == (40, 51)
        assert session.energy_kwh == pytest.approx(9.75, abs=0.01)


def test_a_finished_word_after_a_restart_closes_at_the_last_sample():
    """CHARGINGENDED is the car's own word: nothing to wait out, and it ended before we saw it."""

    with CoordinatorHarness() as h:
        _charge_until_ha_stops(h, downtime_s=600)
        h.send(91, soc=80, status="CHARGINGENDED", power=0, step="ended while HA was down")
        h.settle()

        (session,) = h.sessions()
        assert session.end == h.at(80)
        assert session.end_reason == "CHARGINGENDED"
        assert not h.has_open_session()


def test_a_finish_after_a_pending_stop_ends_at_the_stop():
    """NOCHARGING, then the car's CHARGINGENDED two minutes on: one record, ended at 70."""

    with CoordinatorHarness() as h:
        h.send(5, plug="CONNECTED", target=80)
        h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
        h.send(70, soc=49, status="NOCHARGING", power=0, step="stops")
        h.send(72, status="CHARGINGENDED", step="the car's word")
        h.settle()

        (session,) = h.sessions()
        assert (session.end, session.end_reason) == (h.at(70), "CHARGINGENDED")


def test_a_start_says_where_the_charge_began_and_zeroes_the_counter():
    """The started event carries the account and the SoC to a tenth; the next charge counts from zero."""

    with CoordinatorHarness() as h:
        h.send(5, plug="CONNECTED", target=80)
        h.send(10, soc=40.26, status="CHARGINGACTIVE", power=7000)
        h.send(70, soc=49, status="CHARGINGENDED", power=0)
        h.settle()
        assert h.coordinator.get_session_energy_kwh(h.vin) == pytest.approx(7.0)
        h.send(100, soc=50, status="CHARGINGACTIVE", power=7000, step="the next charge")

        started = [data for name, data in h.events() if name.endswith("_started")]
        assert started[0]["entry_id"] == h.coordinator.entry_id
        assert started[0]["status"] == "CHARGINGACTIVE"
        assert started[0]["soc"] == 40.3
        assert h.coordinator.get_session_energy_kwh(h.vin) == 0
        assert h.coordinator.get_session_start(h.vin) == h.at(100)


def test_a_garbled_stored_charge_is_restored_unseeded_or_dropped(h):
    """Open-session snapshots are JSON from older builds: untrusted on the way back in."""

    garbled_car, broken_car = "WBATEST0000000008", "WBATEST0000000009"
    _start_charge(h)
    h.advance_to(20)
    snapshot = dict(h.coordinator.history.open_sessions()[h.vin])
    h.coordinator.history.async_set_open_session(
        garbled_car,
        {**snapshot, "vin": garbled_car, "energy_wh": "lots", "saved_at": 12345},
    )
    h.coordinator.history.async_set_open_session(broken_car, {"not": "a session"})
    h.restart(downtime_s=80)

    open_now = h.coordinator.history.open_sessions()
    assert broken_car not in open_now
    assert garbled_car in open_now
    assert h.coordinator.get_session_energy_kwh(garbled_car) in (None, 0.0)


# --- efficiency -----------------------------------------------------------------

FUEL_LEVEL = "vehicle.drivetrain.fuelSystem.level"


def _two_charges_around_a_drive(h: CoordinatorHarness, *, fuel: bool) -> None:
    """Charge, drive 100 km, charge back to where it was.

    The charging ledger alone then brackets 100 km of driving -- enough for the
    efficiency balance -- with ~11 kWh put back into the pack. ``fuel`` adds the
    one thing that makes the car a plug-in hybrid: its tank reporting.
    """

    extra = {FUEL_LEVEL: 55} if fuel else None
    h.send(0, odometer=10000, soc=40, status="NOCHARGING", extra=extra, step="parked")
    _charge(h, 10, 190, soc_from=40, soc_to=80)
    h.send(300, odometer=10100, soc=25, step="back from 100 km")
    _charge(h, 400, 580, soc_from=25, soc_to=80)


def _charge(h: CoordinatorHarness, start: int, end: int, *, soc_from: float, soc_to: float) -> None:
    """A charge that reports power and SoC every ten minutes, as a car does.

    Both are needed: the integrated energy is held to what the SoC says the
    pack has absorbed so far (``_session_energy_ceiling_wh``).
    """

    h.send(start, soc=soc_from, status="CHARGINGACTIVE", power=3700, step=f"plug in {start}")
    for minute in range(start + 10, end, 10):
        soc = round(soc_from + (soc_to - soc_from) * (minute - start) / (end - start))
        h.send(minute, soc=soc, power=3700, step=f"charging {minute}")
    h.send(end, soc=soc_to, status="NOCHARGING", power=0, step=f"charge done {end}")
    h.advance_to(end + 5)


def test_the_ledger_measures_an_electric_cars_consumption():
    """The control for the hybrid case below: same charges, a real figure."""

    with CoordinatorHarness(capacity_kwh=19.7) as h:
        _two_charges_around_a_drive(h, fuel=False)
        profile = h.coordinator.efficiency(h.vin)

        assert len(h.sessions()) == 2
        assert profile["status"] == "ok"
        assert profile["consumption"]["kwh_per_100km"] > 5
        assert profile["range"]["full_km"] is not None


def test_a_plug_in_hybrid_gets_no_consumption_or_range(snapshot):
    """Issue #25: the odometer also counts what the engine drove.

    The same charges on a car whose tank reports: dividing them by the odometer
    would quote a frugal EV and a real range far past what the battery reaches,
    so the profile withholds both and says why -- and keeps the capacity, which
    describes the pack alone.
    """

    with CoordinatorHarness(capacity_kwh=19.7) as h:
        _two_charges_around_a_drive(h, fuel=True)
        profile = h.coordinator.efficiency(h.vin)

        assert len(h.sessions()) == 2
        assert profile["status"] == "plug_in_hybrid"
        assert profile["consumption"] is None
        assert profile["range"] is None
        assert profile["trend"] == []
        assert profile["capacity_kwh"] == 19.7
        assert h.render() == snapshot


# --- the house's sensors and tariff -------------------------------------------


def _house_harness(home: tuple[float, float]) -> CoordinatorHarness:
    pricing = load_module("history.pricing")
    harness = CoordinatorHarness(home=home)
    harness.hass.add_zone("Home", *home, radius_m=100)
    harness.coordinator.pricing = pricing.PricingConfig(
        mode=pricing.MODE_FIXED,
        fixed_price=0.30,
        pv_power_entity="sensor.pv",
        grid_power_entity="sensor.grid",
    )
    # Sunshine at home: 4 kW off the roof, 2 kW imported.
    harness.hass.set_state("sensor.pv", 4000, unit_of_measurement="W")
    harness.hass.set_state("sensor.grid", 2000, unit_of_measurement="W")
    return harness


def _charge_and_unplug(h: CoordinatorHarness) -> None:
    _start_charge(h)
    h.send(70, soc=42, status="CHARGINGACTIVE", power=3480)
    h.send(130, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(133)


def test_a_charge_elsewhere_gets_no_house_mix_and_no_home_tariff():
    """#97: at a public charger the house's meters say nothing about the car."""

    with _house_harness((48.1, 11.5)) as h:
        h.fix(5, 48.3, 11.9)  # a public charger, inside no zone
        _charge_and_unplug(h)

        (session,) = h.sessions()
        assert session.location == {"zone": None}
        assert session.energy_kwh  # the energy itself still counts
        assert session.energy_mix is None
        assert session.cost is None


METHOD = "vehicle.drivetrain.electricEngine.charging.method"


def _gpsless_house_harness() -> CoordinatorHarness:
    """The house's sensors and tariff, and a car that never sends a position."""

    pricing = load_module("history.pricing")
    harness = CoordinatorHarness()
    harness.hass.add_zone("Home", 48.1, 11.5, radius_m=100)
    harness.coordinator.pricing = pricing.PricingConfig(
        mode=pricing.MODE_FIXED,
        fixed_price=0.30,
        pv_power_entity="sensor.pv",
        grid_power_entity="sensor.grid",
    )
    harness.hass.set_state("sensor.pv", 4000, unit_of_measurement="W")
    harness.hass.set_state("sensor.grid", 2000, unit_of_measurement="W")
    return harness


def test_a_dc_charge_with_no_position_is_location_unknown():
    """D#180: Ben's MINI sends no position and fast-charged 38 -> 100 %.

    Without a position a charge is taken to be at home. For a DC charge that
    is wrong: it is filed *location unknown*, with no house mix and no home
    tariff, and its cost is the user's to enter.
    """

    with _gpsless_house_harness() as h:
        h.send(10, soc=38, target=100, status="CHARGINGACTIVE", extra={METHOD: "DC_DYNAMIC"})
        h.send(40, soc=80)
        h.send(71, soc=100, status="CHARGINGENDED")
        h.settle()

        (session,) = h.sessions()
        assert session.location == {"zone": None, "unknown": True}
        assert not session.location_assumed
        assert session.charge_method == "dc"
        assert session.energy_mix is None
        assert session.cost is None


def test_a_dc_method_sent_only_with_the_end_is_kept():
    """The car names its method only in the batch that ends the charge.

    The close reads the method once more, so it must see what arrived
    alongside the status that triggered it.
    """

    with _gpsless_house_harness() as h:
        h.send(10, soc=38, target=100, status="CHARGINGACTIVE")
        h.send(40, soc=60)
        h.send(55, soc=80, status="CHARGINGENDED", extra={METHOD: "DC_DYNAMIC"})
        h.settle()

        (session,) = h.sessions()
        assert session.charge_method == "dc"


def test_a_charge_too_fast_for_ac_with_no_position_is_location_unknown():
    """A car that streams neither its method nor a position: the rate says DC."""

    with _gpsless_house_harness() as h:
        h.send(10, soc=20, target=80, status="CHARGINGACTIVE")
        h.send(70, soc=80, status="CHARGINGENDED")  # 45 kWh of a 75 kWh pack in an hour
        h.settle()

        (session,) = h.sessions()
        assert session.location == {"zone": None, "unknown": True}
        assert session.cost is None


def test_a_short_home_run_whose_soc_ticks_is_not_dc():
    """A 1 % tick in a 2.5-minute run reads as 25 kW on a 105 kWh pack.

    SoC comes in whole percent, so a short run's rate says nothing: it stays
    home, keeps its meter and folds into its plug-in (#369's pausing wallbox).
    """

    with CoordinatorHarness(wallbox_meter=WALLBOX, capacity_kwh=105.0) as h:
        h.send(10, plug="CONNECTED", soc=50, target=80, step="plugged in")
        h.meter(10, 1000.0)
        h.send(20, soc=50, status="CHARGINGACTIVE", power=11000, step="charges")
        h.meter(22, 1000.4)
        h.send(22.5, soc=51, status="NOCHARGING", power=0, step="the wallbox pauses")
        h.advance_to(60)
        h.send(60, soc=51, status="CHARGINGACTIVE", power=11000, step="resumes")
        h.meter(180, 1022.4)
        h.send(180, soc=72, status="CHARGINGENDED", power=0, step="done")
        h.advance_to(200)
        h.send(200, plug="DISCONNECTED", step="unplugged")

        (session,) = h.sessions()
        assert session.location_assumed
        assert session.grid_kwh == pytest.approx(22.4, abs=0.01)


def test_an_ac_charge_with_no_position_stays_home_assumed():
    """The rule GPS-less cars rely on at home (#97) is untouched."""

    with _gpsless_house_harness() as h:
        h.send(
            10,
            soc=38,
            target=100,
            status="CHARGINGACTIVE",
            power=3480,
            extra={METHOD: "AC_TYPE2PLUG"},
        )
        h.send(70, soc=42, power=3480)
        h.send(130, status="NOCHARGING", power=0)
        h.advance_to(133)

        (session,) = h.sessions()
        assert session.location is None and session.location_assumed
        assert session.cost["source"] == "tariff"


def test_a_dc_charge_at_home_by_position_stays_home():
    """A DC wallbox at home exists: a known position decides, not the method."""

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, *home)
        h.send(
            10,
            soc=38,
            target=100,
            status="CHARGINGACTIVE",
            power=50000,
            extra={METHOD: "DC_DYNAMIC"},
        )
        h.send(40, soc=80, power=40000)
        h.send(71, soc=100, status="CHARGINGENDED", power=0)
        h.settle()

        (session,) = h.sessions()
        assert session.location == {"zone": "Home"}
        assert session.cost["source"] == "tariff"


def test_a_charge_at_home_keeps_the_house_mix_and_tariff():
    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, *home)
        _charge_and_unplug(h)

        (session,) = h.sessions()
        assert session.location == {"zone": "Home"}
        assert session.energy_mix["solar_percent"] > 0
        assert session.cost["source"] == "tariff"


def test_a_charge_at_home_tells_its_cost_and_sun_while_it_runs():
    """The card's charging tiles: what this charge has cost and drawn so far."""

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, *home)
        assert h.coordinator.session_progress(h.vin) is None, "no charge, nothing to tell"
        _start_charge(h)
        h.send(70, soc=42, status="CHARGINGACTIVE", power=3480)

        early = h.coordinator.session_progress(h.vin)
        assert early["soc_start"] == 38
        assert early["currency"] == "EUR"
        assert early["cost_so_far"] > 0
        # 4 kW off the roof and 2 kW imported while it charged.
        assert early["solar_percent"] == pytest.approx(66.7, abs=0.5)
        assert early["cost_partial"] is False

        h.send(100, soc=44, status="CHARGINGACTIVE", power=3480)
        later = h.coordinator.session_progress(h.vin)
        assert later["cost_so_far"] > early["cost_so_far"], "the cost climbs with the charge"

        h.send(130, status="NOCHARGING", power=0, step="unplugged")
        h.advance_to(133)
        assert h.coordinator.session_progress(h.vin) is None, "a finished charge is not running"
        (session,) = h.sessions()
        assert session.cost["amount"] >= later["cost_so_far"]


def test_a_finished_charge_takes_its_progress_off_the_session_sensor():
    """The maintainer's i5, 2026-11-10 00:03: BMW sent the power's 0 before
    CHARGINGENDED, so nothing re-rendered the session sensor after the close,
    and its start SoC and cost so far stayed on it all morning. The close itself
    has to tell the energy sensors, whatever order the last readings came in."""

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, *home)
        _start_charge(h)
        h.send(70, soc=42, status="CHARGINGACTIVE", power=3480)
        h.send(100, power=0, step="power first")
        before = len(h.hass.signals)
        h.send(100.1, status="CHARGINGENDED", step="then the end")
        h.settle()

        assert h.coordinator.session_progress(h.vin) is None
        told = [signal for signal, args in h.hass.signals[before:] if args[:1] == (h.vin,)]
        assert h.coordinator.signal_history in told, "the end closed the charge"
        assert h.coordinator.signal_energy in told, "and told the session sensor"


def test_a_charge_elsewhere_tells_no_cost_and_no_sun_while_it_runs():
    """Away the house's tariff and meters say nothing about this charge (#97)."""

    with _house_harness((48.1, 11.5)) as h:
        h.fix(5, 48.3, 11.9)  # a public charger, inside no zone
        _start_charge(h)
        h.send(70, soc=42, status="CHARGINGACTIVE", power=3480)

        progress = h.coordinator.session_progress(h.vin)
        assert progress == {
            "soc_start": 38,
            "cost_so_far": None,
            "currency": None,
            "cost_partial": False,
            "solar_percent": None,
        }


def test_a_night_charge_keeps_its_mix_when_the_inverter_sleeps():
    """The maintainer's i5, 2026-10-22: every night charge filed with no mix.

    The inverter drops off at dusk and its power sensor reads ``unknown`` until
    morning, so each increment was booked as unknown and the month's solar share
    counted only the daytime charges (31.6 % instead of about 14 %). With the
    sun down the roof makes nothing: the charge is all grid.
    """

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.hass.set_state("sun.sun", "below_horizon")
        h.hass.set_state("sensor.pv", "unknown", unit_of_measurement="W")
        h.fix(5, *home)
        _charge_and_unplug(h)

        (session,) = h.sessions()
        assert session.energy_mix == {"grid": session.energy_kwh, "solar_percent": 0.0}
        assert session.cost["source"] == "tariff"


def test_a_daytime_gap_in_the_pv_reading_stays_unknown():
    """Only the dark excuses a missing PV reading: by day it could be anything."""

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.hass.set_state("sun.sun", "above_horizon")
        h.hass.set_state("sensor.pv", "unavailable", unit_of_measurement="W")
        h.fix(5, *home)
        _charge_and_unplug(h)

        (session,) = h.sessions()
        assert session.energy_mix is None


def _asleep_through_the_charge(h: CoordinatorHarness, *, sunrise: float, restart_at=None) -> None:
    """#180's MINI: SoC at the start, then nothing until the batch that ends it.

    Grid-only until ``sunrise``, the roof alone after it.
    """

    h.hass.set_state("sensor.pv", 0, unit_of_measurement="W")
    h.hass.set_state("sensor.grid", 3600, unit_of_measurement="W")
    _start_charge(h)
    if restart_at is not None:
        h.advance_to(restart_at)
        pricing = h.coordinator.pricing
        h.restart(downtime_s=60)
        h.coordinator.pricing = pricing
        # The car is still asleep: the stream's first word is BMW's cached one.
        h.send(stamped=10, soc=38, status="CHARGINGACTIVE", power=3480, step="catch-up")
    h.advance_to(sunrise)
    h.hass.set_state("sensor.pv", 4000, unit_of_measurement="W")
    h.hass.set_state("sensor.grid", 0, unit_of_measurement="W")
    h.send(190, soc=52, status="FINISHEDFULLYCHARGED", power=0, step="woke, finished")
    h.advance_to(195)


def test_a_car_asleep_through_its_charge_files_the_whole_charge(h, snapshot):
    """#180: the final SoC rides in with the end of the charge, and still counts.

    Filed at the ceiling's bare margin before -- 2 % of the pack, 1.5 kWh here,
    0.6 kWh on the reporter's MINI -- because the batch that raised the ceiling
    was also the one that stopped the integration.
    """

    _start_charge(h)
    h.send(190, soc=52, status="FINISHEDFULLYCHARGED", power=0, step="woke, finished")
    h.advance_to(195)

    (session,) = h.sessions()
    assert (session.soc_start, session.soc_end) == (38, 52)
    assert session.energy_kwh == pytest.approx(3.48 * 3, abs=0.05)
    assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(session.energy_kwh)
    assert h.render() == snapshot


def test_a_finished_charge_waits_for_the_rest_of_its_snapshot(h, snapshot):
    """#552: an i3 94 sends its wake snapshot one field per message, one stamp.

    CHARGINGENDED came 40 ms before the 100 % it charged to. Filed on the
    status alone, the record read 33 -> 33 at the ceiling's 2 % margin
    (0.555 kWh) and battery health never got its sample.
    """

    _start_charge(h)
    h.send(190, status="CHARGINGENDED", power=0, step="ended, alone")
    assert h.has_open_session()
    h.send(190, soc=52, step="its SoC, 40 ms later")
    h.advance_to(191)

    (session,) = h.sessions()
    assert session.end == h.at(190)
    assert (session.soc_start, session.soc_end) == (38, 52)
    assert session.energy_kwh == pytest.approx(3.48 * 3, abs=0.05)
    assert not session.energy_floored
    assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(session.energy_kwh)
    stopped = dict(h.events())["bavariandata_charging_stopped"]
    assert stopped["soc"] == 52
    assert stopped["energy_kwh"] == session.energy_kwh
    assert h.render() == snapshot


def test_a_finished_charge_resumed_in_the_settle_stays_one_charge(h):
    _start_charge(h)
    h.send(190, status="CHARGINGENDED", power=0, step="ended")
    h.send(190.05, status="CHARGINGACTIVE", power=3480, step="straight back")
    h.send(250, soc=60, status="CHARGINGENDED", power=0, step="ended")
    h.advance_to(251)

    assert [(s.soc_start, s.soc_end) for s in h.sessions()] == [(38, 60)]


def test_a_late_soc_from_the_finishing_snapshot_raises_the_filed_record(h):
    """The rest of the snapshot after the settle: the record follows, the events don't."""

    _start_charge(h)
    h.send(190, status="CHARGINGENDED", power=0, step="ended, alone")
    h.advance_to(191)
    (filed,) = h.sessions()
    assert filed.soc_end == 38
    h.send(193, stamped=190, soc=52, step="its SoC, three minutes late")

    (session,) = h.sessions()
    assert (session.soc_start, session.soc_end) == (38, 52)
    assert session.energy_kwh == pytest.approx(3.48 * 3, abs=0.05)
    assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(session.energy_kwh)
    stopped = dict(h.events())["bavariandata_charging_stopped"]
    assert stopped["energy_kwh"] == filed.energy_kwh == pytest.approx(1.5)


def test_a_newer_soc_after_the_filing_leaves_the_record(h):
    """A reading from a later snapshot is the parked car's, not the charge's end."""

    _start_charge(h)
    h.send(190, status="CHARGINGENDED", power=0, step="ended, alone")
    h.advance_to(191)
    h.send(193, soc=52, step="a newer snapshot")

    (session,) = h.sessions()
    assert session.soc_end == 38


def _filed_without_its_soc(h: CoordinatorHarness, power: float = 3480) -> None:
    """Finished at 190 on the status alone: filed ten seconds later, SoC still 38."""

    h.send(10, target=100, step="target 100")
    h.send(10, soc=38, status="CHARGINGACTIVE", power=power)
    h.send(190, status="CHARGINGENDED", power=0, step="ended, alone")
    h.advance_to(191)
    (filed,) = h.sessions()
    assert filed.soc_end == 38


@pytest.mark.parametrize(("minute", "soc_end"), [(200, 52), (200.5, 38)])
def test_a_late_soc_counts_for_ten_minutes_after_the_filing(h, minute, soc_end):
    _filed_without_its_soc(h)
    h.send(minute, stamped=190, soc=52, step="its SoC, late")
    assert h.sessions()[0].soc_end == soc_end


def test_a_late_soc_never_lowers_the_record_and_can_raise_it_twice(h):
    _filed_without_its_soc(h)
    before = h.sessions()[0]
    h.send(192, stamped=188, soc=30, step="lower")
    assert h.sessions()[0] == before
    h.send(193, stamped=189, soc=45, step="higher")
    h.send(194, stamped=190, soc=52, step="higher still")

    (session,) = h.sessions()
    assert (session.soc_start, session.soc_end) == (38, 52)
    assert session.energy_kwh == pytest.approx(3.48 * 3, abs=0.05)
    assert not session.energy_floored
    assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(session.energy_kwh)


def test_a_late_soc_raises_a_short_charge_to_what_it_proves(h):
    """1 kW reported for three hours, 14 % gained: 13 % of 75 kWh is proven."""

    _filed_without_its_soc(h, power=1000)
    h.send(193, stamped=190, soc=52, step="its SoC, late")

    (session,) = h.sessions()
    assert session.energy_floored
    assert session.energy_kwh == pytest.approx(0.13 * 75, abs=0.001)
    assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(session.energy_kwh)


def test_a_late_soc_is_said_in_the_debug_log(h, caplog):
    import logging

    debug = load_module("debug")
    caplog.set_level(logging.DEBUG, logger="custom_components.bavariandata")
    _filed_without_its_soc(h)
    debug.set_debug_enabled(True, entry_id="late-soc")
    try:
        h.send(193, stamped=190, soc=52, step="its SoC, late")
    finally:
        debug.forget_entry("late-soc")
    line = next(r.getMessage() for r in caplog.records if "LATE END" in r.getMessage())
    energy = h.sessions()[0].energy_kwh
    assert line == f"[charge] {h.vin} LATE END soc 38.0 -> 52.0 energy 1.5 -> {energy} kWh"


def test_a_repeated_end_does_not_put_off_the_filing(h):
    _start_charge(h)
    h.send(190, soc=52, status="CHARGINGENDED", power=0, step="ended")
    h.send(190.1, status="CHARGINGENDED", power=0, step="ended, again")
    h.advance_to(190.2)
    (session,) = h.sessions()
    assert session.end == h.at(190)


def test_energy_released_at_the_end_keeps_the_mix_it_came_at():
    """The night's kWh stay grid when the release comes after sunrise (#180)."""

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, *home)
        _asleep_through_the_charge(h, sunrise=180)

        (session,) = h.sessions()
        mix = session.energy_mix
        assert session.energy_kwh == pytest.approx(3.48 * 3, abs=0.05)
        assert mix["grid"] + mix.get("pv", 0) == pytest.approx(session.energy_kwh, abs=0.05)
        assert mix["solar_percent"] == pytest.approx(10 / 180 * 100, abs=1)
        # No solar price set, so the roof is billed at the import price too.
        assert session.cost["amount"] == pytest.approx(0.30 * session.energy_kwh, abs=0.02)


def test_held_energy_survives_a_restart():
    """What the ceiling held before a restart is still released with its mix."""

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, *home)
        _asleep_through_the_charge(h, sunrise=180, restart_at=100)

        (session,) = h.sessions()
        mix = session.energy_mix
        assert session.energy_kwh > 10  # three hours at 3.48 kW, less the downtime
        assert mix["grid"] + mix.get("pv", 0) == pytest.approx(session.energy_kwh, abs=0.05)
        assert mix["solar_percent"] < 10


def test_a_remembered_charge_keeps_its_point():
    """*Remember charging locations* on: the charge keeps where it was made."""

    with _house_harness((48.1, 11.5)) as h:
        h.coordinator.history.remember_locations = True
        h.fix(5, 48.3, 11.9)
        _charge_and_unplug(h)

        (session,) = h.sessions()
        assert session.location == {"zone": None, "lat": 48.3, "lon": 11.9}


@pytest.mark.solo  # counts every car's stripped records
def test_turning_remembering_off_takes_the_points_with_it():
    """Off means gone: stored and still-open charges both lose their coordinates."""

    with _house_harness((48.1, 11.5)) as h:
        h.coordinator.history.remember_locations = True
        h.fix(5, 48.3, 11.9)
        _charge_and_unplug(h)
        h.send(140, soc=60, status="CHARGINGACTIVE", power=3480, step="second charge")
        assert h.coordinator.history.open_sessions()[h.vin]["location"]["lat"] == 48.3

        h.coordinator.history.remember_locations = False
        assert h.coordinator.history.forget_locations() == 2

        (session,) = h.sessions()
        assert session.location == {"zone": None}
        assert "lat" not in h.coordinator.history.open_sessions()[h.vin]["location"]


def test_a_connected_dc_socket_marks_the_charge_dc():
    """The car's own plug descriptor beats the peak-power guess."""

    with _house_harness((48.1, 11.5)) as h:
        h.fix(5, 48.3, 11.9)
        _start_charge(h)
        h.send(20, step="dc socket", extra={"vehicle.body.chargingPort.dcStatus": "CONNECTED"})
        h.send(70, soc=42, status="CHARGINGACTIVE", power=3480)
        h.send(130, status="NOCHARGING", power=0, step="unplugged")
        h.advance_to(133)

        (session,) = h.sessions()
        assert session.charge_method == "dc"


def test_the_evcc_bridge_knows_a_charge_elsewhere():
    """The bridge withholds evcc's status from a car charging away (#97 follow-up)."""

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, 48.3, 11.9)
        _start_charge(h)
        assert h.coordinator.bridge_snapshot(h.vin).away is True
        h.send(70, status="NOCHARGING", power=0, step="unplugged")
        h.advance_to(73)
        h.fix(90, *home)  # driven home
        assert h.coordinator.bridge_snapshot(h.vin).away is False


def test_with_the_history_off_the_bridge_still_knows_a_dc_charge_is_away():
    """Review G10: with no session open, the DC-without-position rule never ran.

    The bridge read the car's (absent) position as *Home, assumed* and told
    evcc a fast charge was at the house. With the history on, the open
    session already said *location unknown*.
    """

    with CoordinatorHarness(history=False) as h:
        h.send(10, soc=38, target=100, status="CHARGINGACTIVE", extra={METHOD: "DC_DYNAMIC"})
        assert h.coordinator.bridge_snapshot(h.vin).away is True

    with CoordinatorHarness(history=False) as h:
        h.send(10, soc=38, target=100, status="CHARGINGACTIVE", extra={METHOD: "AC_TYPE2PLUG"})
        assert h.coordinator.bridge_snapshot(h.vin).away is False


def test_a_deleted_car_leaves_the_other_cars_history_alone(h):
    """Deleting a sold car's device empties its records, and only its."""

    _start_charge(h)
    h.send(60, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(63)
    store = h.coordinator.history
    other = store_mod.ChargingSession(
        vin="WBATEST0000000002", start=h.clock.now, end=h.clock.now, soc_start=40.0, soc_end=50.0
    )
    store.add_session(other)
    store.forget_vehicle(h.vin)
    h._run(store.async_save_now())
    h.restart()

    assert h.sessions() == []
    assert [s.vin for s in h.coordinator.history.sessions("WBATEST0000000002")] == [
        "WBATEST0000000002"
    ]


def test_house_meters_in_kilowatts_or_megawatts_give_the_same_mix():
    """The units a power sensor may state are converted, a reversed battery turned round."""

    pricing = load_module("history.pricing")
    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.fix(5, *home)
        _charge_and_unplug(h)
        (in_watts,) = h.sessions()

    with _house_harness(home) as h:
        h.coordinator.pricing = pricing.PricingConfig(
            mode=pricing.MODE_FIXED,
            fixed_price=0.30,
            pv_power_entity="sensor.pv",
            grid_power_entity="sensor.grid",
            battery_power_entity="sensor.battery",
            battery_power_invert=True,
        )
        h.hass.set_state("sensor.pv", 4, unit_of_measurement="kW")
        h.hass.set_state("sensor.grid", 0.002, unit_of_measurement="MW")
        # Idle, which an inverted sensor must still read as idle.
        h.hass.set_state("sensor.battery", 0, unit_of_measurement="W")
        h.fix(5, *home)
        _charge_and_unplug(h)
        (converted,) = h.sessions()

    assert converted.energy_mix == in_watts.energy_mix
    assert converted.energy_mix["solar_percent"] > 0


def test_a_garbled_solar_reading_is_not_read_as_no_sun():
    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.hass.set_state("sensor.pv", "garbage", unit_of_measurement="W")
        h.fix(5, *home)
        _charge_and_unplug(h)
        (session,) = h.sessions()

    # Unknown, not 0 % solar; the tariff still bills the energy.
    assert session.energy_mix is None
    assert session.cost["source"] == "tariff"


# --- a late batch and a silent car (#332) -----------------------------------


def test_a_late_batch_still_bounds_the_session_by_its_own_soc(snapshot):
    """An X3 30e's batch arrived 76 minutes late, then the car fell silent.

    The session opened on our clock, its SoC carried BMW's, so the session
    rejected its own reading, had no ceiling, and held 2.35 kW through fifteen
    silent hours: 36 kWh in a 10.9 kWh pack. BMW's time against BMW's time
    keeps the reading, and with it the ceiling.
    """

    with CoordinatorHarness(capacity_kwh=10.9) as h:
        h.send(5, soc=21, status="NOCHARGING", step="parked")
        h.send(112, stamped=36, soc=86, status="CHARGINGACTIVE", power=2350, step="late batch")
        h.advance_to(112 + 15 * 60)

        # 86 -> 86 % plus the 2-point margin, until a newer reading arrives.
        assert h.coordinator.get_session_energy_kwh(h.vin) == pytest.approx(0.218, abs=0.01)
        assert h.render() == snapshot


def test_a_session_without_its_own_soc_cannot_outgrow_the_pack(snapshot):
    """No SoC from the session means no SoC ceiling, never an unbounded total.

    The status came alone and the car went silent, still saying it charged:
    the last power reading must not run past what fills the pack from the SoC
    the session started at.
    """

    with CoordinatorHarness(capacity_kwh=10.9) as h:
        h.send(5, soc=21, status="NOCHARGING", step="parked")
        h.send(20, status="CHARGINGACTIVE", power=2350, step="charging, no SoC")
        h.advance_to(20 + 15 * 60)

        room = (100 - 21 + 2) / 100 * 10.9
        assert h.coordinator.get_session_energy_kwh(h.vin) == pytest.approx(room, abs=0.01)
        assert h.coordinator.get_lifetime_energy_kwh(h.vin) <= room + 0.01
        assert h.render() == snapshot


# --- preconditioning (#369) ---------------------------------------------------

PRECON = "vehicle.vehicle.preConditioning.activity"


def test_heating_at_a_full_battery_is_a_preconditioning_session(h, snapshot):
    """Kars's car: charged to 100, then hours later heats on the cable and says "charging"."""

    h.send(10, target=100, soc=99, status="CHARGINGACTIVE", power=10500, step="night charge")
    h.send(20, soc=100, status="CHARGINGENDED", power=0, step="full")
    h.send(110, extra={PRECON: "STANDBY"}, step="preconditioning standby")
    h.send(114, extra={PRECON: "HEATING"}, step="preconditioning heating")
    h.send(115, soc=100, status="CHARGINGACTIVE", power=10480, step="car says charging")
    h.send(119, soc=100, power=8380)
    h.send(123, soc=100, status="CHARGINGENDED", power=0, step="heating done")
    h.settle()

    night, precon = sorted(h.sessions(), key=lambda s: s.start)
    assert not night.preconditioning_only
    assert precon.preconditioning_only
    # Still a session: its energy and cost count, only labelled.
    assert precon.energy_kwh and precon.energy_kwh > 0.5
    ended = [data for name, data in h.events() if name == "bavariandata_charging_stopped"]
    assert [data.get("preconditioning_only") for data in ended] == [False, True]
    assert h.render() == snapshot


def test_a_charge_that_also_heats_stays_a_charge(h):
    """Winter: preconditioning on, but the battery gains."""

    h.send(10, target=80, soc=40, extra={PRECON: "HEATING"}, step="heating")
    h.send(10, soc=40, status="CHARGINGACTIVE", power=11000, step="charging")
    h.send(70, soc=55, power=11000)
    h.send(75, soc=55, status="CHARGINGENDED", power=0)
    h.settle()

    (session,) = h.sessions()
    assert not session.preconditioning_only


def test_a_standby_precon_does_not_label_a_top_up(h):
    h.send(10, target=100, soc=99, extra={PRECON: "STANDBY"}, step="standby")
    h.send(10, soc=99, status="CHARGINGACTIVE", power=3480)
    h.send(30, soc=99, status="CHARGINGENDED", power=0)
    h.settle()

    (session,) = h.sessions()
    assert not session.preconditioning_only


# --- one plug-in, one record (#369) -------------------------------------------


def _kars_night(h: CoordinatorHarness) -> None:
    """Kars's plug-in: a burst, the wait for 01:00, the night's charge, the warm-up.

    BMW's charging history keeps all of it as one record, from plug-in to
    unplug. Live it is two runs: the charge (the wait held inside it) and the
    preconditioning hours later.
    """

    _plug_in_and_wait_for_the_timer(h)
    h.send(400, status="INITIALIZATION", step="start time")
    h.send(401, status="CHARGINGACTIVE", power=11000, step="charges")
    h.send(641, soc=80, status="CHARGINGENDED", power=0, step="done")
    h.send(730, extra={PRECON: "HEATING"}, step="preconditioning heating")
    h.send(731, soc=80, status="CHARGINGACTIVE", power=10480, step="car says charging")
    h.send(739, soc=80, status="CHARGINGENDED", power=0, step="heating done")
    h.settle()


def test_the_runs_of_one_plug_in_become_one_charge_at_the_unplug(h, snapshot):
    _kars_night(h)
    charge, warm_up = sorted(h.sessions(), key=lambda s: s.start)
    figures = (charge.energy_kwh, warm_up.energy_kwh)
    run_ids = [charge.id, warm_up.id]
    assert warm_up.preconditioning_only

    h.send(800, plug="DISCONNECTED", step="unplugged, drives off")

    (session,) = h.sessions()
    assert (session.start, session.end) == (h.at(10), h.at(739))
    assert session.energy_kwh == pytest.approx(sum(figures), abs=0.002)
    assert session.paused_s == (401 - 12) * 60 + (731 - 641) * 60
    assert not session.preconditioning_only
    assert [run.preconditioning_only for run in session.runs] == [False, True]
    # Each run's id went out on its charging_stopped; both still find it.
    store = h.coordinator.history
    assert all(store.find_session(h.vin, run_id) is session for run_id in run_ids)
    ended = [data["session_id"] for name, data in h.events() if name.endswith("_stopped")]
    assert ended == run_ids
    assert store.plugged_at(h.vin) is None
    assert h.render() == snapshot


def test_a_run_the_house_could_not_read_leaves_its_energy_unknown_in_the_plug_in():
    """A plug-in whose one run had no mix keeps the others' mix.

    One run the house's meters could not read (here the PV reading gone by
    day) made the whole plug-in's mix vanish, though the other runs knew
    theirs. Its energy is now the plug-in's ``unknown`` share, as a gap inside
    one run always was.
    """

    home = (48.1, 11.5)
    with _house_harness(home) as h:
        h.hass.set_state("sun.sun", "above_horizon")
        h.fix(5, *home)
        _plug_in_and_wait_for_the_timer(h)
        h.send(401, status="CHARGINGACTIVE", power=11000, step="charges")
        h.send(641, soc=80, status="CHARGINGENDED", power=0, step="done")
        h.settle()
        h.hass.set_state("sensor.pv", "unavailable", unit_of_measurement="W")
        h.send(730, extra={PRECON: "HEATING"}, step="preconditioning heating")
        h.send(731, soc=80, status="CHARGINGACTIVE", power=10480, step="car says charging")
        h.send(739, soc=80, status="CHARGINGENDED", power=0, step="heating done")
        h.settle()
        charge, warm_up = sorted(h.sessions(), key=lambda s: s.start)
        known = dict(charge.energy_mix)
        assert warm_up.energy_mix is None

        h.send(800, plug="DISCONNECTED", step="unplugged, drives off")

        (session,) = h.sessions()
        mix = session.energy_mix
        assert mix is not None
        assert mix["pv"] == pytest.approx(known["pv"], abs=0.002)
        assert mix["grid"] == pytest.approx(known["grid"], abs=0.002)
        assert mix["unknown"] == pytest.approx(warm_up.effective_energy_kwh, abs=0.002)
        # The sun's share of what could be told, not of the whole plug-in.
        assert mix["solar_percent"] == known["solar_percent"]


WALLBOX = "sensor.wallbox_energy"


def _night_then_silence(h: CoordinatorHarness) -> None:
    """Kars's 2 Dec 2026: the night's charge, then a warm-up the car never announced.

    The charge ends on the car's word. Hours later preconditioning started from
    the app draws 0.79 kWh from the wallbox, and the car never says it charges.
    """

    h.send(10, plug="CONNECTED", target=80, step="plugged in")
    h.meter(10, 1000.0)
    h.send(10, soc=40, status="CHARGINGACTIVE", power=11000, step="charges")
    h.meter(130, 1031.0)
    h.send(130, soc=80, status="CHARGINGENDED", power=0, step="done")
    h.advance_to(300, step="parked on the cable")
    h.meter(301, 1031.3)
    h.meter(311, 1031.6)
    h.meter(321, 1031.79)
    h.advance_to(340, step="warm-up over")


def test_a_warm_up_the_car_never_announced_is_a_run_of_its_plug_in():
    """#369: the meter counted what the car never said; the plug-in keeps it."""

    with CoordinatorHarness(wallbox_meter=WALLBOX) as h:
        _night_then_silence(h)
        (charge,) = h.sessions()  # the warm-up is still open: it may go on
        assert charge.grid_kwh == pytest.approx(31.0)
        # The car never said it charged: nothing was announced for it.
        started = [name for name, _ in h.events() if name.endswith("_started")]
        assert len(started) == 1

        h.send(400, plug="DISCONNECTED", step="unplugged, drives off")

        (session,) = h.sessions()
        assert session.grid_kwh == pytest.approx(31.0 + 0.79, abs=0.01)
        night, warm_up = session.runs
        assert (night.preconditioning_only, warm_up.preconditioning_only) == (False, True)
        assert warm_up.grid_kwh == pytest.approx(0.79, abs=0.005)
        assert h.at(300) <= warm_up.start <= h.at(301)
        assert h.at(321) <= warm_up.end <= h.at(321.5)  # read on the 30 s heartbeat


def test_a_warm_up_left_on_the_cable_is_filed_after_an_hour_still():
    """No unplug comes: an hour without a step ends the silent run."""

    with CoordinatorHarness(wallbox_meter=WALLBOX) as h:
        _night_then_silence(h)
        h.advance_to(321 + 61, step="an hour still")

        _charge, warm_up = sorted(h.sessions(), key=lambda s: s.start)
        assert warm_up.preconditioning_only
        assert warm_up.grid_kwh == pytest.approx(0.79, abs=0.005)


def test_a_warm_up_filed_on_its_own_is_a_whole_record():
    """The silent run's record carries what any charge's does: place, cost, mix, odometer."""

    home = (48.1, 11.5)
    with CoordinatorHarness(wallbox_meter=WALLBOX, home=home) as h:
        h.hass.add_zone("Home", *home, radius_m=100)
        h.coordinator.pricing = load_module("history.pricing").PricingConfig(
            mode="fixed",
            fixed_price=0.30,
            grid_energy_entity=WALLBOX,
            pv_power_entity="sensor.pv",
            grid_power_entity="sensor.grid",
        )
        h.hass.set_state("sensor.pv", 0, unit_of_measurement="W")
        h.hass.set_state("sensor.grid", 2000, unit_of_measurement="W")
        h.fix(5, *home)
        h.send(6, odometer=12345, step="parks at home")
        _night_then_silence(h)
        told = len(h.hass.signals)
        h.advance_to(321 + 61, step="an hour still")

        _charge, warm_up = sorted(h.sessions(), key=lambda s: s.start)
        assert (warm_up.soc_start, warm_up.soc_end) == (80, 80)
        assert warm_up.energy_kwh == pytest.approx(0.79, abs=0.005)
        assert warm_up.location == {"zone": "Home"}
        assert warm_up.location_assumed is False
        assert warm_up.cost == {"amount": 0.24, "currency": "EUR", "source": "tariff"}
        assert warm_up.energy_mix is not None
        assert warm_up.energy_mix["grid"] == pytest.approx(0.79, abs=0.005)
        assert warm_up.mileage_km == 12345
        history = h.coordinator.signal_history
        assert (history, (h.vin,)) in h.hass.signals[told:], "the record was announced"


def test_a_climb_the_car_then_announces_is_that_runs_start():
    """The meter moves a tick before the car's word: one run, not a silent one too."""

    with CoordinatorHarness(wallbox_meter=WALLBOX) as h:
        h.send(10, plug="CONNECTED", soc=40, target=80, step="plugged in, waits")
        h.meter(10, 1000.0)
        h.advance_to(60)
        h.meter(61, 1000.4)
        h.advance_to(62)
        h.send(62, soc=40, status="CHARGINGACTIVE", power=11000, step="the car's word")
        h.meter(120, 1011.0)
        h.send(120, soc=55, status="CHARGINGENDED", power=0, step="done")
        h.advance_to(140)

        (session,) = h.sessions()
        assert not session.preconditioning_only


def test_a_warm_up_that_rolls_into_a_charge_keeps_its_energy():
    """An app warm-up for half an hour, then the timer charge, the meter never still.

    Only the climb's last tick belongs to the run the car announces; the
    warm-up before it is a run of its own and stays in the plug-in.
    """

    with CoordinatorHarness(wallbox_meter=WALLBOX) as h:
        h.send(10, plug="CONNECTED", soc=40, target=80, step="plugged in, waits")
        h.meter(10, 1000.0)
        h.advance_to(30)
        for minute in range(31, 61):  # a meter that reports every minute
            h.meter(minute, 1000.0 + 0.04 * (minute - 30))
            h.advance_to(minute + 0.6)
        h.send(60.7, soc=40, status="CHARGINGACTIVE", power=11000, step="the timer charge")
        h.meter(120, 1012.2)
        h.send(120, soc=55, status="CHARGINGENDED", power=0, step="done")
        h.send(130, plug="DISCONNECTED", step="unplugged")

        (session,) = h.sessions()
        assert session.grid_kwh == pytest.approx(12.2, abs=0.05)
        warm_up, charge = session.runs
        assert warm_up.preconditioning_only and not charge.preconditioning_only


def test_a_climb_away_from_home_is_no_silent_run():
    """The house's meter says nothing about a car charging elsewhere."""

    home = (48.1, 11.5)
    with CoordinatorHarness(wallbox_meter=WALLBOX, home=home) as h:
        h.hass.add_zone("Home", *home, radius_m=100)
        h.fix(5, 48.3, 11.9)
        h.send(10, plug="CONNECTED", soc=60, step="plugged in at a friend's")
        h.meter(10, 1000.0)
        h.advance_to(60)
        h.meter(61, 1003.0)  # someone at home charges something else
        h.advance_to(120)

        assert h.sessions() == []


def test_two_cars_on_the_cable_leave_a_climb_to_neither():
    """Two cars plugged in on one meter: a silent climb could be either's."""

    pricing = load_module("history.pricing")
    with CoordinatorHarness(wallbox_meter=WALLBOX, twin=0) as h:
        h.coordinator.vehicle_pricing[h.twin_vin] = pricing.PricingConfig(
            grid_energy_entity=WALLBOX
        )
        h.send(10, plug="CONNECTED", soc=60, step="both plugged in")
        h.meter(10, 1000.0)
        h.advance_to(60)
        h.meter(61, 1001.0)
        h.advance_to(120)

        assert h.sessions() == []


def test_an_unplug_inside_the_last_runs_close_folds_once_it_has_closed(h):
    """The cable came out a minute after the warm-up stopped: its close was still pending."""

    _plug_in_and_wait_for_the_timer(h)
    h.send(100, status="CHARGINGACTIVE", power=11000, step="charges")
    h.send(200, soc=80, status="CHARGINGENDED", power=0, step="done")
    h.send(300, soc=80, status="CHARGINGACTIVE", power=3000, step="tops up")
    h.send(310, soc=80, status="NOCHARGING", power=0, step="stops")
    h.send(311, plug="DISCONNECTED", step="unplugged")
    assert len(h.sessions()) == 1  # the first run; the top-up still closing

    h.advance_to(320)

    (session,) = h.sessions()
    assert (session.start, session.end) == (h.at(10), h.at(310))
    assert len(session.runs) == 2


def test_an_unplug_after_one_run_tells_the_history_listeners(h):
    """The i5, 9 Dec 2026: one charge, then the cable out ten minutes later.

    A record due "once the cable is out" (Spritmonitor) is looked for on
    ``signal_history``. Only a fold of two runs sent it, so a plain single
    charge waited for the hourly retry: 44 minutes on the first live one.
    """

    h.send(0, plug="CONNECTED", step="plugged in")
    _start_charge(h, 1, soc=63)
    h.send(127, soc=85, status="CHARGINGENDED", power=0, step="done")
    h.advance_to(130)
    history = h.coordinator.signal_history
    # This car's only: the refactoring gate's twin car sends its own.
    mine = (h.vin,)
    before = len([1 for signal, args in h.hass.signals if signal == history and args == mine])

    h.send(137, plug="DISCONNECTED", status="NOCHARGING", step="unplugged")

    after = [args for signal, args in h.hass.signals if signal == history and args == mine]
    assert after[before:] == [mine]
    assert h.coordinator.history.plugged_at(h.vin) is None
    assert len(h.sessions()) == 1


def _unplug_while_the_top_up_closes(h: CoordinatorHarness) -> None:
    _plug_in_and_wait_for_the_timer(h)
    h.send(100, status="CHARGINGACTIVE", power=11000, step="charges")
    h.send(200, soc=80, status="CHARGINGENDED", power=0, step="done")
    h.send(300, soc=80, status="CHARGINGACTIVE", power=3000, step="tops up")
    h.send(310, soc=80, status="NOCHARGING", power=0, step="stops")
    h.send(311, plug="DISCONNECTED", step="unplugged")


def test_the_plug_in_stays_on_record_until_its_last_run_has_folded(h):
    """Cleared at the unplug, the first run was due alone while the top-up closed.

    Spritmonitor holds a record back only while a plug-in is on record, and a
    record it has sent is never sent again: a look in that window filed 48.0
    of the plug-in's 48.5 kWh, and the fold that followed kept the same id.
    """

    _unplug_while_the_top_up_closes(h)
    assert h.coordinator.history.plugged_at(h.vin) == h.at(10), "held until the fold"

    h.advance_to(320)

    assert h.coordinator.history.plugged_at(h.vin) is None
    (session,) = h.sessions()
    assert len(session.runs) == 2


def test_a_replug_before_the_fold_starts_a_plug_in_of_its_own(h):
    _unplug_while_the_top_up_closes(h)
    h.send(311.5, plug="CONNECTED", step="plugged back in")
    h.advance_to(320)

    assert h.coordinator.history.plugged_at(h.vin) == h.at(311)
    (session,) = h.sessions()
    assert len(session.runs) == 2


def test_a_restart_on_the_cable_keeps_the_plug_in(h):
    _kars_night(h)
    h.advance_to(760)
    h.restart()
    h.send(800, plug="DISCONNECTED", step="unplugged")

    (session,) = h.sessions()
    assert len(session.runs) == 2


def test_a_replug_starts_a_new_plug_in(h):
    """Unplugged and plugged back in: two plug-ins, two records."""

    _plug_in_and_wait_for_the_timer(h)
    h.send(100, status="CHARGINGACTIVE", power=11000, step="charges")
    h.send(200, soc=80, status="CHARGINGENDED", power=0, step="done")
    h.send(210, plug="DISCONNECTED", step="unplugged")
    h.send(220, plug="CONNECTED", step="plugged back in")
    h.send(221, target=100, soc=80, status="CHARGINGACTIVE", power=11000, step="charges on")
    h.send(240, soc=83, status="CHARGINGENDED", power=0, step="done")
    h.send(250, soc=83, status="CHARGINGACTIVE", power=11000, step="tops up")
    h.send(260, soc=85, status="CHARGINGENDED", power=0, step="done")
    h.send(300, plug="DISCONNECTED", step="unplugged")

    first, second = sorted(h.sessions(), key=lambda s: s.start)
    assert first.runs == []
    assert (second.start, len(second.runs)) == (h.at(221), 2)


def test_a_car_that_never_says_it_is_plugged_in_keeps_its_runs():
    with CoordinatorHarness() as h:
        h.send(10, target=100, soc=50, status="CHARGINGACTIVE", power=11000)
        h.send(60, soc=70, status="CHARGINGENDED", power=0)
        h.send(200, soc=70, status="CHARGINGACTIVE", power=11000)
        h.send(220, soc=74, status="CHARGINGENDED", power=0)
        h.advance_to(300)

        assert len(h.sessions()) == 2


def test_a_drive_ends_a_plug_in_whose_unplug_never_came():
    """The plug still reads connected: the stream never sent the unplug."""

    home = (48.1000, 16.3000)
    with CoordinatorHarness(home=home) as h:
        h.hass.add_zone("Home", *home, radius_m=150)
        _kars_night(h)
        for i in range(1, 11):
            h.fix(800 + i * 2, home[0] + i * 0.01, home[1] + i * 0.01)
        h.advance_to(830)

        (session,) = h.sessions()
        assert len(session.runs) == 2


# --- a car whose power reading goes stale (D#395, D#371) ----------------------


def test_a_stale_phase_count_files_what_the_battery_gained():
    """D#395: a MINI Cooper SE charged 28 -> 100 % on three phases in 2:36.

    Its phase count comes over REST only and still said one phase, so the
    power read 230 V x 16 A = 3.7 kW, and the car slept until the batch that
    ended the charge. The session was filed at 9.5 kWh; the battery's rise
    alone proves about 20 kWh, and the station counted 23.4.
    """

    with CoordinatorHarness(capacity_kwh=29.0) as h:
        h.send(10, target=100, step="target 100")
        h.send(10, soc=28, status="CHARGINGACTIVE", ac_volt=230, ac_amp=16, phases="1-PHASES")
        h.send(166, soc=100, status="FINISHEDFULLYCHARGED", step="woke, finished")
        h.advance_to(170)

        (session,) = h.sessions()
        assert (session.soc_start, session.soc_end) == (28, 100)
        # (100 - 28 - 1) % of 29 kWh: one whole percent below the rise.
        assert session.energy_kwh == pytest.approx(20.59, abs=0.05)
        # Worked out from the capacity, so battery health leaves it out.
        assert session.energy_floored
        assert h.coordinator.get_lifetime_energy_kwh(h.vin) == pytest.approx(session.energy_kwh)


PHASES, AC_VOLT, AC_AMP = (DESCRIPTORS[key][0] for key in ("phases", "ac_volt", "ac_amp"))


def test_a_phase_count_ahead_of_its_voltage_makes_no_peak():
    """#574: a 320e says "3 phases" as it stops, its voltage and current after.

    One message each, on one stamp. The count times the old 230 V and 16 A was
    11.04 kW, the peak of a 3.68 kW charge.
    """

    with CoordinatorHarness(capacity_kwh=9.8) as h:
        h.send(10, soc=20, status="CHARGINGACTIVE", ac_volt=230, ac_amp=16, phases="1-PHASES")
        h.advance_to(40)
        for short, value in (("phases", "3-PHASES"), ("ac_volt", 0), ("ac_amp", 0)):
            h.send(40.2, **{short: value})
            assert h.coordinator._peek(h.vin).charge.charging_power_w <= 3680
        h.send(40.2, soc=38, status="CHARGINGENDED")
        h.settle()

        (session,) = h.sessions()
        assert session.peak_power_kw == 3.68
        assert max(power for _at, power in session.power_curve) == 3.68


def test_a_phase_count_sent_alone_counts_once_it_has_settled():
    """A car that sends only what changed still gets its new power."""

    with CoordinatorHarness(capacity_kwh=75.0) as h:
        h.send(10, soc=20, status="CHARGINGACTIVE", ac_volt=230, ac_amp=16, phases="1-PHASES")
        h.send(20, phases="3-PHASES")
        assert h.coordinator._peek(h.vin).charge.charging_power_w == 3680
        h.advance_to(21)
        assert h.coordinator._peek(h.vin).charge.charging_power_w == 11040


def test_a_floored_run_does_not_take_the_clean_one_out_of_battery_health():
    """#574: the sample that counted while plugged in is still one after the unplug."""

    with CoordinatorHarness(capacity_kwh=9.8) as h:
        h.send(5, plug="CONNECTED", soc=20)
        # Reads 6 A while the car takes more: raised to what the SoC proves.
        h.send(10, status="CHARGINGACTIVE", ac_volt=230, ac_amp=6, phases="1-PHASES")
        h.send(40, soc=35, status="CHARGINGENDED", ac_volt=0, ac_amp=0)
        h.settle()
        begin = h.clock.now
        minute = (begin - h.start).total_seconds() / 60 + 5
        h.send(minute, status="CHARGINGACTIVE", ac_volt=230, ac_amp=16, phases="1-PHASES")
        h.send(minute + 108, soc=100, status="CHARGINGENDED", ac_volt=0, ac_amp=0)
        h.settle()
        first, second = sorted(h.sessions(), key=lambda s: s.start)
        assert first.energy_floored
        assert not second.energy_floored
        assert not second.late_start, "it began where the first run ended"
        before = usable_capacity(h.sessions())
        assert before.samples == 1

        h.send(minute + 200, plug="DISCONNECTED")
        (session,) = h.sessions()
        assert session.energy_floored
        after = usable_capacity([type(session).from_dict(session.to_dict())])
        assert after.samples == 1
        assert after.usable_kwh == pytest.approx(before.usable_kwh, abs=0.1)


def test_an_old_start_level_proves_nothing():
    """The floor starts only from a level read when the charge began.

    A level from hours before may predate a charge nobody saw, and would
    credit the session with it.
    """

    with CoordinatorHarness(capacity_kwh=29.0) as h:
        h.send(10, soc=28, step="parked")
        h.send(400, target=100, step="target 100")
        h.send(400, status="CHARGINGACTIVE", ac_volt=230, ac_amp=16, phases="1-PHASES")
        h.send(556, soc=100, status="FINISHEDFULLYCHARGED", step="woke, finished")
        h.advance_to(560)

        (session,) = h.sessions()
        assert session.energy_kwh == pytest.approx(3.68 * 156 / 60, abs=0.05)
        assert not session.energy_floored


def _stale_phases_charge(h: CoordinatorHarness, *, starts: float) -> None:
    """D#395's MINI, its level read at minute 10 and the charge starting later."""

    h.send(10, soc=28, step="parked")
    h.send(starts, target=100, step="target 100")
    h.send(starts, status="CHARGINGACTIVE", ac_volt=230, ac_amp=16, phases="1-PHASES")
    h.send(starts + 156, soc=100, status="FINISHEDFULLYCHARGED", step="woke, finished")
    h.advance_to(starts + 160)


@pytest.mark.parametrize(("starts", "floored"), [(60, True), (80, False)])
def test_a_start_level_read_within_the_hour_still_proves_the_charge(starts, floored):
    """50 minutes before the charge is fresh enough; 70 are not."""

    with CoordinatorHarness(capacity_kwh=29.0) as h:
        _stale_phases_charge(h, starts=starts)

        (session,) = h.sessions()
        assert session.energy_floored is floored
        assert session.energy_kwh == pytest.approx(20.59 if floored else 9.57, abs=0.01)


def test_what_the_floor_adds_at_home_is_counted_unpriced():
    """The tariff priced the 9.57 kWh it saw; the 11 kWh the battery proves have no price.

    The cost says it is partial rather than quietly short. Away from home the
    house's tariff prices nothing at all.
    """

    home = (48.1, 11.5)
    tariff = {"mode": "fixed", "fixed_price": 0.30}
    with CoordinatorHarness(capacity_kwh=29.0, home=home, pricing=tariff) as h:
        h.hass.add_zone("Home", *home, radius_m=100)
        h.fix(5, *home)
        _stale_phases_charge(h, starts=10)

        (session,) = h.sessions()
        assert session.energy_floored
        assert session.cost["amount"] == pytest.approx(9.568 * 0.30, abs=0.01)
        assert session.cost["partial"] is True
        assert session.cost["unpriced_kwh"] == pytest.approx(20.59 - 9.568, abs=0.01)


def test_the_meter_is_believed_once_the_battery_proves_the_charge():
    """D#371: a MINI said 1.4 kW once and slept; the wallbox counted 7.6 kWh.

    The meter was checked against the session's 4.2 kWh, built from that one
    stale reading, and refused as too much. The battery's rise (50 -> 74 % of
    29 kWh) proves the charge was bigger, and the meter fits it.
    """

    with CoordinatorHarness(capacity_kwh=29.0, wallbox_meter="sensor.wallbox_energy") as h:
        h.send(10, target=100, step="target 100")
        h.meter(10, 1000.0)
        h.send(10, soc=50, status="CHARGINGACTIVE", power=1400)
        h.meter(70, 1002.5)
        h.meter(130, 1005.0)
        h.meter(190, 1007.6)
        h.send(190, soc=74, status="FINISHEDFULLYCHARGED", step="woke, finished")
        h.advance_to(195)

        (session,) = h.sessions()
        assert session.grid_kwh == pytest.approx(7.6, abs=0.01)
        assert session.grid_source == "meter"
        # (74 - 50 - 1) % of 29 kWh at least.
        assert session.energy_kwh >= 6.67 - 0.01


# --- the value of own solar from a feed-in price entity (D#400) ----------------


def _feed_in_harness(home):
    pricing = load_module("history.pricing")
    h = _house_harness(home)
    h.coordinator.pricing = pricing.PricingConfig(
        mode=pricing.MODE_FIXED,
        fixed_price=0.30,
        pv_power_entity="sensor.pv",
        grid_power_entity="sensor.grid",
        solar_mode=pricing.MODE_ENTITY,
        solar_price_entity="sensor.feed_in",
    )
    return h


def test_own_solar_is_billed_at_the_live_feed_in_price():
    """D#400: a Dutch dynamic contract's feed-in price is neither fixed nor the import price."""

    home = (48.1, 11.5)
    with _feed_in_harness(home) as h:
        h.hass.set_state("sensor.feed_in", 0.07)
        h.fix(5, *home)
        _charge_and_unplug(h)

        (session,) = h.sessions()
        pv, grid = session.energy_mix["pv"], session.energy_mix["grid"]
        assert session.cost["amount"] == pytest.approx(pv * 0.07 + grid * 0.30, abs=0.01)
        assert "partial" not in session.cost


def test_an_unreadable_feed_in_price_leaves_the_solar_part_unpriced():
    """Not quietly billed at the import price: the cost says it is partial."""

    home = (48.1, 11.5)
    with _feed_in_harness(home) as h:
        h.hass.set_state("sensor.feed_in", "unavailable")
        h.fix(5, *home)
        _charge_and_unplug(h)

        (session,) = h.sessions()
        assert session.cost["amount"] == pytest.approx(session.energy_mix["grid"] * 0.30, abs=0.01)
        assert session.cost["partial"] is True


def test_a_session_stamped_in_the_future_keeps_the_history(h):
    """Review H1, the sessions' side: the store's window counts back from now."""

    models = load_module("history.models")
    _start_charge(h)
    h.send(60, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(65)
    assert len(h.sessions()) == 1

    ahead = h.at(3 * 365 * 24 * 60)
    h.coordinator.history.add_session(
        models.ChargingSession(vin=h.vin, start=ahead, end=ahead + timedelta(hours=1))
    )

    assert len(h.sessions()) == 2


def test_the_estimate_is_announced_while_it_moves_and_not_while_it_stands(h):
    """Every heartbeat of a charge tells the sensor; a parked car's heartbeats tell it nothing.

    The estimate sensor listens on ``signal_soc_estimate``: a signal on every
    tick of every parked car would write an unchanged state twice a minute.
    """

    signal = h.coordinator.signal_soc_estimate

    def told() -> int:
        return sum(1 for name, args in h.hass.signals if (name, args) == (signal, (h.vin,)))

    h.send(5, plug="CONNECTED", target=80)
    h.send(10, soc=40, status="CHARGINGACTIVE", power=7000)
    before = told()
    h.advance_to(20, step="ten minutes of charge")
    assert told() - before == 20, "one per 30 s heartbeat"

    h.send(30, soc=42, status="CHARGINGENDED", power=0)
    h.advance_to(40)
    before = told()
    h.advance_to(60, step="parked")
    assert told() == before
