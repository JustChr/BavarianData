"""REST answers landing on top of the stream, run through the real coordinator.

A REST fetch returns BMW's stored copy of each field: often the stream's last
reading, sometimes an older one, and a null with no timestamp for a field it
holds nothing for. None of that may undo what the stream has already said.
The restart catch-up and the daily refresh can land in the middle of a charge.

Times are minutes after 08:00 UTC.
"""

from __future__ import annotations

import pytest

from .harness import CoordinatorHarness

STATUS = "vehicle.drivetrain.electricEngine.charging.status"


@pytest.fixture
def h():
    harness = CoordinatorHarness()
    yield harness
    harness.close()


def _charging(h: CoordinatorHarness) -> None:
    h.send(10, target=100, step="target 100")
    h.send(10, soc=38, status="CHARGINGACTIVE", power=3480)


def test_an_older_rest_answer_does_not_end_a_running_charge(h, snapshot):
    """The catch-up hands back the car's last status from before the plug-in."""

    h.send(5, status="NOCHARGING", step="parked")
    _charging(h)
    h.send(40, stamped=5, status="NOCHARGING", rest=True, step="REST: status from 08:05")

    assert h.coordinator.has_open_session(h.vin)
    assert h.coordinator.get_state(h.vin, STATUS).value == "CHARGINGACTIVE"
    assert h.render() == snapshot


def test_a_rest_null_does_not_clear_the_live_power(h, snapshot):
    """REST holds no power for the car and answers it as an untimed null."""

    _charging(h)
    h.send(40, nulls=("power",), rest=True, step="REST: power null")
    # The car keeps reporting its charge level, but not its power: the power
    # it last sent is still what it charges at.
    h.send(70, soc=46, step="stream: SoC 46")
    h.send(100, soc=50, step="stream: SoC 50")

    assert h.coordinator.get_session_energy_kwh(h.vin) == pytest.approx(3.48 * 1.5, abs=0.1)
    assert h.render() == snapshot


def test_a_newer_rest_answer_still_lands(h, snapshot):
    """A car that doesn't stream a field (the X3 30e's charge level) gets it over REST."""

    h.send(5, soc=40, step="stream: SoC 40")
    h.send(60, stamped=55, soc=52, rest=True, step="REST: SoC 52 from 08:55")

    assert h.coordinator.get_state(h.vin, "vehicle.drivetrain.batteryManagement.header").value == 52
    assert h.render() == snapshot


def test_the_catch_up_replaying_the_last_status_resumes_a_restored_charge(h, snapshot):
    """BMW's copy of the status carries the stream's own timestamp.

    The same reading again is how a restart's catch-up says "still charging":
    dropping it as nothing new would let the grace timer end the charge.
    """

    h.send(10, target=100, step="target 100")
    h.send(10, soc=38, status="CHARGINGACTIVE", power=3480)
    h.send(25, soc=39, step="stream: SoC 39")
    h.restart(downtime_s=80)
    h.send(28, stamped=10, status="CHARGINGACTIVE", power=3480, rest=True, step="catch-up: replay")
    h.advance_to(120)
    h.send(120, status="NOCHARGING", power=0, step="unplugged")
    h.advance_to(125)

    sessions = h.sessions()
    assert len(sessions) == 1
    assert sessions[0].end_reason == "NOCHARGING"
    assert h.render() == snapshot


DOOR = "vehicle.cabin.door.row1.driver.isOpen"
ECT = "vehicle.drivetrain.internalCombustionEngine.engine.ect"


def test_a_rest_replay_of_a_streamed_door_is_not_read_again(h):
    """The wide container hands back the stream's last door state on every fetch."""

    h.send(20, door=True, step="stream: door open")
    h.send(60, stamped=20, door=True, rest=True, step="REST: same door reading")

    assert h.coordinator.descriptor_counts[h.vin][DOOR] == 1


def test_a_field_the_car_never_streams_arrives_over_rest(h):
    """D#388: the X3 30e streams no coolant temperature; BMW may still hold one."""

    h.send(60, stamped=50, rest=True, extra={ECT: 88}, step="REST: coolant 88")

    assert h.coordinator.get_state(h.vin, ECT).value == 88


AC_LIMIT = "vehicle.powertrain.electric.battery.charging.acLimit.isActive"
CARE = "vehicle.powertrain.electric.battery.charging.batteryCarePersisted.isActive"


def test_rest_spells_a_streamed_flag_the_way_the_stream_does(h):
    """Beta.8: REST's "CLOSED"/"true" made text sensors beside the binary ones."""

    h.send(
        60,
        stamped=50,
        rest=True,
        extra={DOOR: "CLOSED", AC_LIMIT: "true", CARE: "true"},
        step="REST: door CLOSED, AC limit true, battery care true",
    )

    assert h.coordinator.get_state(h.vin, DOOR).value is False
    assert h.coordinator.get_state(h.vin, AC_LIMIT).value is True
    # BMW never streams battery care: its sensor was made from REST's text.
    assert h.coordinator.get_state(h.vin, CARE).value == "true"


def test_a_door_rest_cannot_read_is_no_reading(h):
    h.send(20, door=False, step="stream: door closed")
    h.send(60, stamped=50, rest=True, extra={DOOR: "INVALID"}, step="REST: door INVALID")

    assert h.coordinator.get_state(h.vin, DOOR).value is False


@pytest.mark.solo
@pytest.mark.parametrize("rest_daily", [False, True])
def test_a_stream_that_never_delivers_is_said_even_with_the_daily_rest_answer(rest_daily):
    """Review C2: REST answers counted as stream messages.

    A never-activated stream (the commonest onboarding failure) looked alive
    as long as the daily refresh ran, so its "no data" repair never came, and
    the diagnostics counted REST's answers as stream arrivals.
    """

    h = CoordinatorHarness(capacity_kwh=None)
    try:
        h.coordinator.stream_started_at = h.at(0)
        h.connection("connected")
        day = 24 * 60
        for d in range(1, 6):
            if rest_daily:
                h.send(d * day, stamped=0, rest=True, soc=60)
            h.advance_to(d * day + 60)

        assert any(key.startswith("stream_no_data") for key in h.hass.issues)
        assert h.coordinator.last_message_at is None
        assert not h.coordinator.descriptor_counts.get(h.vin)
        if rest_daily:
            assert sum(h.coordinator.rest_descriptor_counts[h.vin].values()) == 5
    finally:
        h.close()
