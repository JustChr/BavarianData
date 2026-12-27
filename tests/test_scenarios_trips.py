"""Trip detection, run through the real coordinator.

The detector works from what the i5 really streams (see the ``trip-detection``
notes): GPS fixes as separate latitude/longitude messages, a close debounced
over :data:`TRIP_CLOSE_DEBOUNCE_S`, and a *held* close when the stream goes
quiet mid-drive -- a tunnel must not split one drive into two. Each scenario
asserts its point and snapshots the recorded trips together with the timeline.

Positions step about 1.3 km per fix; Home is a 150 m zone at the start point. A
drive ends with a *stationary* fix, as a real parked car keeps reporting where
it stands: that is the stop evidence a close needs. Without it the close is held
(up to ``TRIP_SILENT_HOLD_MAX_S``), which has its own scenario below.

The fixture restores a parked position at Home, as the device tracker does on
a real install. Until 0.9.13-beta.3 that restored position was ignored: the
first fix of a drive only seeded the tracker, so the trip opened one fix late,
away from Home -- see ``test_a_drive_out_of_home_starts_at_home``.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from .conftest import load_module
from .harness import CoordinatorHarness

abrp = load_module("abrp")

HOME = (48.1000, 16.3000)
STEP = 0.01  # degrees per fix, ~1.3 km


@pytest.fixture
def h():
    harness = CoordinatorHarness(home=HOME)
    harness.hass.add_zone("Home", *HOME, radius_m=150)
    yield harness
    harness.close()


def _drive(
    h: CoordinatorHarness, start: float, fixes: int, *, every: float = 2, origin=HOME, step=STEP
):
    for i in range(1, fixes + 1):
        h.fix(start + i * every, origin[0] + i * step, origin[1] + i * step)
    return (origin[0] + fixes * step, origin[1] + fixes * step)


def _trips_text(h: CoordinatorHarness) -> str:
    lines = []
    for trip in h.trips():
        end = "open" if trip.end is None else trip.end.strftime("%H:%M:%S")
        lines.append(
            f"{trip.start:%H:%M:%S} -> {end}  {trip.distance_km} km  "
            f"{trip.start_place.get('label')} -> {trip.end_place.get('label')}"
        )
    return "\n".join(lines) or "(no trips)"


def _record(h: CoordinatorHarness) -> str:
    return f"{_trips_text(h)}\n--\n{h.render()}"


def test_a_drive_is_one_trip_ending_at_the_last_movement(h, snapshot):
    here = _drive(h, 5, 10)
    h.fix(27, *here)  # parked, still reporting its position
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.end < h.at(26)  # the last moving fix, not when the timer fired
    assert _record(h) == snapshot


def test_a_drive_out_of_home_starts_at_home(h):
    """The first fix after a restart is already movement from the parked spot."""

    _drive(h, 5, 5)
    h.fix(17, HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.start_place["label"] == "Home"
    assert trip.start <= h.at(7.1)  # the first moving fix, not the second


def test_a_close_without_stop_evidence_is_held_not_guessed(h, snapshot):
    """Fixes simply stop: the car may be in a tunnel, so the trip waits."""

    _drive(h, 5, 5)
    h.advance_to(40)  # well past the close debounce
    assert h.trips() == []  # held: silence is not evidence of a stop
    h.advance_to(5 * 60)  # past TRIP_SILENT_HOLD_MAX_S

    (trip,) = h.trips()
    assert trip.end < h.at(16)  # still backdated to the last movement
    assert _record(h) == snapshot


def test_a_tunnel_does_not_split_the_drive(h, snapshot):
    """Ten silent minutes mid-drive, then the fixes resume far away."""

    here = _drive(h, 5, 5)
    # Silence from minute 15 to 25: longer than the close debounce.
    there = _drive(h, 25, 5, origin=(here[0] + 5 * STEP, here[1] + 5 * STEP))
    h.fix(37, *there)
    h.advance_to(60)

    assert len(h.trips()) == 1
    assert _record(h) == snapshot


def test_a_garage_that_swallows_the_fix_closes_at_the_arrival(h, snapshot):
    """Silent after parking, then a fix at the same spot: the car stood."""

    here = _drive(h, 5, 5)
    h.fix(40, *here)  # the fix comes back where it left off
    h.advance_to(60)

    (trip,) = h.trips()
    assert trip.end <= h.at(16)  # backdated to the arrival, not to minute 40
    assert _record(h) == snapshot


def test_a_stop_in_a_garage_ends_where_the_car_stood_not_where_it_left_to(h):
    """Silent at the office for 20 minutes, then a fix 330 m down the road.

    Found reading a recorded day (``test_recorded_trip_days.py``): the drive
    *to* the office was filed as ending at the departing fix -- nowhere, so no
    commute and no "arrived" -- while the next one rightly starts at the office.
    """

    office = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.hass.add_zone("Office", *office, radius_m=150)
    here = _drive(h, 5, 5)
    h.fix(35, here[0] + 0.003, here[1])
    there = _drive(h, 35, 3, origin=here)
    h.fix(43, *there)
    h.advance_to(60)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert second.start_place["label"] == "Office"
    assert first.end_place["label"] == "Office"
    arrived = [data["zone"] for _, data in h.events("bavariandata_zone_arrived")]
    assert arrived == ["Office"]
    assert [data["to"] for _, data in h.events("bavariandata_trip_ended")][0] == "Office"


def test_a_short_hop_is_not_a_trip(h):
    h.fix(5, HOME[0] + 0.001, HOME[1] + 0.001)  # ~130 m
    h.advance_to(30)

    assert h.trips() == []


def test_two_drives_with_a_stop_between_are_two_trips(h, snapshot):
    here = _drive(h, 5, 5)
    h.fix(17, *here)  # parked
    h.advance_to(60)
    there = _drive(h, 60, 5, origin=here)
    h.fix(72, *there)
    h.advance_to(100)

    assert len(h.trips()) == 2
    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert first.end <= second.start
    assert _record(h) == snapshot


def _arrive_with_the_door_open(h: CoordinatorHarness, minute: float, origin) -> tuple:
    """The last moving fix, and the driver door opening right behind it.

    How the i5 arrives: the final position and the door land within the same
    second, so when the door opens the car has not yet been seen standing still
    -- and once parked, the stream goes quiet. The door closes ten seconds later.
    """

    here = (origin[0] + STEP, origin[1] + STEP)
    h.fix(minute, *here)
    h.send(minute + 2 / 60, door=True)
    h.send(minute + 12 / 60, door=False)
    return here


def test_a_quick_stop_ends_the_trip_at_the_arrival_not_the_departure(h, snapshot):
    """Parked three minutes on a silent stream, then back in and off again.

    Seen on the i5 (2026-10-20): the door opened with the last moving fix, too
    soon to count as an arrival, so nothing closed the trip until the driver
    opened the door again to leave -- and that close was dated "now", counting
    the three parked minutes as driving.
    """

    h.send(4, door=False)  # the driver got in
    here = _drive(h, 5, 10)
    here = _arrive_with_the_door_open(h, 27, here)
    h.send(30, door=True)  # back in, three silent minutes later
    h.send(30 + 5 / 60, door=False)
    there = _drive(h, 31, 5, origin=here)
    h.fix(43, *there)
    h.advance_to(70)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert first.end <= h.at(27.1)  # the arrival, not the departure at minute 30
    assert second.start >= h.at(30)
    assert _record(h) == snapshot


def test_a_door_opened_on_arrival_is_stop_evidence(h, snapshot):
    """The stream goes quiet once parked; the door already said the car stopped."""

    h.send(4, door=False)
    here = _drive(h, 5, 10)
    _arrive_with_the_door_open(h, 27, here)
    h.advance_to(35)  # one close debounce later, no stationary fix at all

    (trip,) = h.trips()  # closed, not held for TRIP_SILENT_HOLD_MAX_S
    assert trip.end <= h.at(27.1)
    assert _record(h) == snapshot


def test_a_door_opened_mid_drive_ends_nothing(h):
    """A door read with the car rolling on afterwards is no arrival."""

    h.send(4, door=False)
    here = _drive(h, 5, 10)
    here = _arrive_with_the_door_open(h, 27, here)
    there = _drive(h, 28, 5, origin=here)  # moving again within a minute
    h.advance_to(40)
    assert h.trips() == []  # silent after minute 38: held, no stop evidence
    h.fix(45, *there)
    h.advance_to(70)

    (trip,) = h.trips()
    assert trip.end >= h.at(38)


def test_a_restart_mid_drive_does_not_lose_the_trip(h, snapshot):
    here = _drive(h, 5, 5)
    h.restart(downtime_s=60)
    there = _drive(h, h.minute, 5, origin=here)
    h.fix(h.minute + 2, *there)
    h.advance_to(h.minute + 30)

    trips = h.trips()
    assert trips, "the drive was lost across the restart"
    # One drive, not the part before the restart and the part after it.
    (trip,) = trips
    assert abs(trip.start - h.at(7)) < timedelta(seconds=5)
    assert trip.start_place["label"] == "Home"
    assert trip.distance_km == 13.4
    assert not trip.cut_by_restart
    assert _record(h) == snapshot


def test_the_first_part_stays_stored_while_the_rest_is_driven(h):
    # Kept until the close writes the whole drive over it: a crash before then
    # (no stop flush) must still leave the part before the restart.
    here = _drive(h, 5, 5)
    h.restart(downtime_s=60)
    _drive(h, h.minute, 3, origin=here)

    progress = h.coordinator.open_trip_progress(h.vin)
    (first,) = h.trips()
    assert first.cut_by_restart
    assert progress is not None and progress["start"] == first.start.isoformat()


def test_a_car_that_had_parked_before_the_restart_starts_a_new_trip(h):
    here = _drive(h, 5, 5)
    h.fix(16, *here)  # standing: arrived
    h.restart(downtime_s=60)
    there = _drive(h, h.minute + 1, 3, origin=here)
    h.fix(h.minute + 2, *there)
    h.advance_to(h.minute + 30)

    assert len(h.trips()) == 2


def test_a_driver_door_opened_before_the_restart_starts_a_new_trip(h):
    h.send(4, door=False)
    here = _drive(h, 5, 4)
    here = _arrive_with_the_door_open(h, 15, here)
    h.restart(downtime_s=60)
    there = _drive(h, h.minute + 1, 3, origin=here)
    h.fix(h.minute + 2, *there)
    h.advance_to(h.minute + 30)

    assert len(h.trips()) == 2


def test_a_drive_long_after_the_restart_is_a_trip_of_its_own(h):
    here = _drive(h, 5, 5)
    h.restart(downtime_s=60)
    h.advance_to(h.minute + 15)  # past RESUME_AFTER_RESTART_S
    there = _drive(h, h.minute, 3, origin=here)
    h.fix(h.minute + 2, *there)
    h.advance_to(h.minute + 30)

    assert len(h.trips()) == 2


def test_an_arrival_just_before_the_restart_is_not_glued_to_the_next_errand(h):
    """Arrived a minute before the restart, seen standing after it, then off home.

    The stop flush marked the drive as cut, since no fix had shown the car
    standing yet. The standing fixes after the restart say it had arrived: a
    running Home Assistant would have closed the trip one close debounce after
    the last movement, so the errand back is a trip of its own (review T1).
    """

    here = _drive(h, 5, 5)  # the last moving fix at minute 15: just arrived
    h.advance_to(16)
    h.restart(downtime_s=60)
    m = h.minute
    h.fix(m + 1, *here)  # standing where it arrived
    h.fix(m + 3, *here)
    back = _drive(h, m + 4, 5, origin=here, step=-STEP)
    h.fix(h.minute + 2, *back)  # standing at home
    h.advance_to(h.minute + 30)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert first.end_place["label"] != "Home"
    assert second.start >= h.at(m + 3)
    assert second.end_place["label"] == "Home"


def test_a_fresh_install_pairs_its_gps_halves_correctly():
    """Found by this harness: without a restored position, pairing drifted.

    BMW sends a fix as latitude then longitude. With no position known yet (a
    fresh install, or a device tracker that never saved one), the first
    latitude was dropped before its arrival was registered -- the longitude
    check returned early -- so every later fix paired the new latitude with
    the previous longitude: the L-shaped track ``_gps_fix_ready`` exists to
    prevent.
    """

    with CoordinatorHarness() as fresh:
        for i in range(4):
            fresh.fix(5 + i * 2, HOME[0] + i * STEP, HOME[1] + i * STEP)
        assert fresh.coordinator.gps_halves_pending(fresh.vin) == set()


# What makes the harness car a plug-in hybrid: fuel data beside its battery.
FUEL = {"vehicle.drivetrain.fuelSystem.level": 95}


def test_a_hybrid_drive_without_a_soc_reading_records_no_soc_end(h):
    """Issue #25's X3 30e never streams its state of charge.

    The SoC arrives only with a REST catch-up, so the reading from before the
    drive was still the only one at its end, and every trip was stored as
    "38 → 38 %": a battery that apparently never moved. With nothing read after
    the trip started, there is no end to report.
    """

    h.send(1, soc=38.0, extra=FUEL)
    here = _drive(h, 5, 5)
    h.fix(17, *here)  # parked
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.soc_start == 38.0
    assert trip.soc_end is None
    assert trip.soc_drop is None


def test_a_hybrid_drive_with_a_soc_reading_keeps_its_soc_end(h):
    """The counterpart: a hybrid that does send its SoC keeps the whole delta."""

    h.send(1, soc=72.0, extra=FUEL)
    here = _drive(h, 5, 5)
    h.send(16, soc=68.0)
    h.fix(17, *here)  # parked
    h.advance_to(40)

    (trip,) = h.trips()
    assert (trip.soc_start, trip.soc_end) == (72.0, 68.0)


def test_a_battery_car_hop_without_a_soc_reading_keeps_its_soc_end(h):
    """A battery car streams its SoC on change: silence means it didn't drop.

    About half the i5's trips are short hops like this, stored as "47 → 47 %".
    That is true, and the hybrid rule above must not blank them.
    """

    h.send(1, soc=47.0)
    here = _drive(h, 5, 5)
    h.fix(17, *here)  # parked
    h.advance_to(40)

    (trip,) = h.trips()
    assert (trip.soc_start, trip.soc_end) == (47.0, 47.0)


# --- a car that streams in snapshots (issue #183, an i4 M50) -----------------
#
# The i5 sends a fix every few seconds. The i4 sends its whole state about every
# three minutes while driving, one message per field, in a fixed order: the
# door, the SoC, the odometer -- and the position last. So every reading in a
# snapshot is already the new one when its fix lands.


def _snapshot(h: CoordinatorHarness, minute: float, here, *, odometer: float, soc: float, **values):
    h.send(minute, stamped=minute, odometer=odometer, soc=soc, **values)
    h.fix(minute + 1 / 60, *here)


def test_a_snapshot_car_counts_its_drive_from_where_it_was_parked(h):
    """The first moving fix arrives with the odometer three km on.

    Jerry's outbound trip: the odometer read 18138 parked and 18141 in the
    snapshot whose fix first showed the car moving. The trip started counting
    there and stored 12 km of a 15 km drive (7.5 mi against My BMW's 9.4), and
    its SoC one percent late.
    """

    _snapshot(h, 1, HOME, odometer=100, soc=70)  # parked at Home
    h.send(2, door=False)  # the driver got in
    here = HOME
    for i in range(1, 6):
        here = (HOME[0] + i * 0.02, HOME[1])  # ~2.2 km per snapshot
        _snapshot(h, 2 + i * 3, here, odometer=100 + i * 3, soc=70 - i)
    _snapshot(h, 20, here, odometer=115, soc=65)  # parked
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.distance_km == 15
    assert trip.soc_start == 70


def test_a_snapshot_car_counts_its_first_drive_after_a_restart_from_where_it_parked(h):
    """The same drive, with Home Assistant restarted while the car stood.

    No standing fix comes after the restart -- the car sleeps -- so the parked
    readings are the restored ones. Without them the drive counted from the
    first snapshot, three kilometres on (review T2).
    """

    _snapshot(h, 1, HOME, odometer=100, soc=70)  # parked at Home
    h.restart(downtime_s=60)
    m = h.minute
    h.send(m + 1, door=False)  # the driver got in
    here = HOME
    for i in range(1, 6):
        here = (HOME[0] + i * 0.02, HOME[1])
        _snapshot(h, m + 2 + i * 3, here, odometer=100 + i * 3, soc=70 - i)
    _snapshot(h, m + 20, here, odometer=115, soc=65)  # parked
    h.advance_to(m + 40)

    (trip,) = h.trips()
    assert trip.distance_km == 15
    assert trip.soc_start == 70


def test_a_door_that_lands_before_the_final_fix_ends_nothing_early(h):
    """The arrival snapshot carries the door open *and* the last 2 km.

    Jerry's return journey: the door, sent before the position, was read as the
    driver getting out of a car that had last moved three minutes earlier, so
    the trip closed there -- and the fix one second later, 2 km on, opened a
    second trip. One drive was stored as 12 km and 2 km.
    """

    _snapshot(h, 1, HOME, odometer=100, soc=70)
    h.send(2, door=False)
    here = HOME
    for i in range(1, 6):
        here = (HOME[0] + i * 0.02, HOME[1])
        _snapshot(h, 2 + i * 3, here, odometer=100 + i * 3, soc=70 - i)
    there = (here[0] + 0.02, here[1])
    _snapshot(h, 20, there, odometer=117, soc=64, door=True)  # arrived
    _snapshot(h, 20 + 4 / 60, there, odometer=117, soc=64)  # standing
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.distance_km == 17
    assert trip.end <= h.at(20.1)


def test_jerrys_two_drives_replay_to_two_whole_trips():
    """The capture behind both tests above, end to end (issue #183).

    My BMW: 9.4 mi out, 8.4 mi back without a stop. The odometer says 15 km and
    14 km. Stored before the fix: 12 km, then 10 km + 2 km.
    """

    import json
    import pathlib
    from datetime import datetime

    path = pathlib.Path(__file__).parent / "replays" / "i4-two-drives.ndjson"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    start = datetime.fromisoformat(records[0]["at"])
    with CoordinatorHarness(capacity_kwh=None, start=start, vin=records[0]["vin"]) as i4:
        # Basic data says what the capture can't: a battery car, though it
        # streams a fuel level (see ``is_plug_in_hybrid``).
        i4.coordinator.device_metadata[i4.vin] = {"extra_attributes": {"drive_train": "BEV"}}
        i4.replay(records)
        i4.advance_to(i4.minute + 60)

        out, back = sorted(i4.trips(), key=lambda t: t.start)
    assert (out.distance_km, back.distance_km) == (15, 14)
    assert (out.soc_start, out.soc_end) == (67, 61)
    assert (back.soc_start, back.soc_end) == (61, 54)


# --- readings that land after the close ---------------------------------------


def _drive_with_odometer(h: CoordinatorHarness, start: float, fixes: int, *, odometer: float):
    """A drive at a fix a minute, the odometer one km on with every fix."""

    here = HOME
    for i in range(1, fixes + 1):
        here = (HOME[0] + i * 0.009, HOME[1])  # ~1 km
        h.send(start + i, odometer=odometer + i)
        h.fix(start + i + 2 / 60, *here)
    return here, odometer + fixes


def test_an_odometer_tick_after_the_close_still_counts(h):
    """The i5, 15 Oct: the last km arrived 52 s after the door ended the trip.

    The trip was already stored without it, and the next trip started from the
    new reading, so that kilometre belonged to no trip at all.
    """

    h.send(1, odometer=100, soc=70)
    h.fix(2, *HOME)  # parked
    h.send(3, door=False)
    here, odometer = _drive_with_odometer(h, 3, 10, odometer=100)
    h.send(14, door=True)  # arrived
    h.fix(14.5, *here)  # standing: the trip closes here
    h.send(15, odometer=odometer + 1, soc=63)  # the final km and SoC, late
    h.fix(15.5, *here)
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.distance_km == 11
    assert trip.soc_end == 63
    # The late km moves the stored end reading too (#367), or the log's
    # readings would disagree with its own distance.
    assert (trip.odometer_start_km, trip.odometer_end_km) == (100, 111)


def test_a_late_reading_does_not_bring_back_a_deleted_trip(h):
    """The trip just closed is held for a late reading, which stored it again."""

    h.send(1, odometer=100, soc=70)
    h.fix(2, *HOME)
    h.send(3, door=False)
    here, odometer = _drive_with_odometer(h, 3, 10, odometer=100)
    h.send(14, door=True)
    h.fix(14.5, *here)
    (trip,) = h.trips()
    h.coordinator.trips_edited(trip.vin, ["another"])
    assert h.coordinator._peek(trip.vin).trip.closed is not None
    h.coordinator.trips_edited(trip.vin, [trip.id])
    h.coordinator.history.async_replace_trips(trip.vin, [trip], [])

    h.send(15, odometer=odometer + 1, soc=63)
    h.fix(15.5, *here)
    h.advance_to(40)

    assert h.trips() == []


def test_a_trip_keeps_the_odometer_at_both_ends(h):
    """#367: the readings behind the distance, on the record and in the event."""

    h.send(1, odometer=100, soc=70)
    h.fix(2, *HOME)
    h.send(3, door=False)
    here, odometer = _drive_with_odometer(h, 3, 10, odometer=100)
    h.send(14, door=True)
    h.fix(14.5, *here)
    h.advance_to(40)

    (trip,) = h.trips()
    assert (trip.odometer_start_km, trip.odometer_end_km) == (100, 110)
    assert trip.to_dict()["odometer_end_km"] == 110
    ((_, ended),) = h.events("bavariandata_trip_ended")
    assert (ended["odometer_start_km"], ended["odometer_end_km"]) == (100, 110)


def test_a_late_tick_with_no_fix_after_it_still_counts(h):
    """A car that goes to sleep after its last odometer tick sends no fix."""

    h.send(1, odometer=100)
    h.fix(2, *HOME)
    h.send(3, door=False)
    here, odometer = _drive_with_odometer(h, 3, 10, odometer=100)
    h.send(14, door=True)
    h.fix(14.5, *here)
    h.send(15, odometer=odometer + 1)  # and then silence
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.distance_km == 11


def test_a_quick_departure_is_not_a_late_tick(h):
    """A snapshot car leaving again: the odometer lands ahead of the moving fix.

    Those km are the new drive's, not a late reading of the one just closed.
    """

    _snapshot(h, 1, HOME, odometer=100, soc=70)
    h.send(2, door=False)
    here = HOME
    for i in range(1, 4):
        here = (HOME[0] + i * 0.02, HOME[1])
        _snapshot(h, 2 + i * 3, here, odometer=100 + i * 3, soc=70 - i)
    _snapshot(h, 12, here, odometer=109, soc=67, door=True)  # arrived
    _snapshot(h, 12 + 4 / 60, here, odometer=109, soc=67, door=False)
    h.advance_to(20)  # closed
    there = (here[0] + 0.02, here[1])
    _snapshot(h, 21, there, odometer=112, soc=66)  # off again
    _snapshot(h, 24, (there[0] + 0.02, there[1]), odometer=115, soc=65)
    _snapshot(h, 27, (there[0] + 0.02, there[1]), odometer=115, soc=65)  # parked
    h.advance_to(50)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert first.distance_km == 9
    assert second.distance_km == 6


def _drive_closed_before_its_last_soc(h: CoordinatorHarness) -> tuple:
    """A drive that closes still at its starting 70 %: the drop comes late."""

    h.send(1, odometer=100, soc=70)
    h.fix(2, *HOME)
    h.send(3, door=False)
    here, odometer = _drive_with_odometer(h, 3, 10, odometer=100)
    h.send(14, door=True)
    h.fix(14.5, *here)  # standing: the trip closes here
    return here, odometer


def test_a_late_soc_reading_brings_the_trips_energy_with_it(h):
    """A SoC drop after the close is the trip's -- and so is the energy it means.

    Mutation testing found the energy unasserted: a late drop moved the trip's
    SoC but could have left its energy at "none".
    """

    here, _odometer = _drive_closed_before_its_last_soc(h)
    h.send(15, soc=64)
    h.fix(15.5, *here)
    h.advance_to(40)

    (trip,) = h.trips()
    assert (trip.soc_start, trip.soc_end) == (70, 64)
    assert trip.energy_kwh == 4.5  # 6 % of the 75 kWh pack


def test_a_second_late_reading_counts_as_well(h):
    """Two late readings a minute apart: the trip takes both, not only the first.

    The first one moves the closed trip's end; the second is late against that,
    so the end has to have moved with it.
    """

    here, odometer = _drive_closed_before_its_last_soc(h)
    h.send(15, odometer=odometer + 1, soc=64)
    h.fix(15.5, *here)
    h.send(16, odometer=odometer + 2, soc=63)
    h.fix(16.5, *here)
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.soc_end == 63
    assert (trip.distance_km, trip.odometer_end_km) == (12, 112)


def test_the_next_drive_starts_where_the_late_reading_left_the_car(h):
    """What a late reading gave the trip just closed, the next drive starts from.

    Otherwise the km and the SoC between the two belong to neither trip.
    """

    here, odometer = _drive_closed_before_its_last_soc(h)
    h.send(15, odometer=odometer + 1, soc=64)
    h.fix(15.5, *here)
    h.advance_to(40)
    h.send(41, door=False)
    there = here
    for i in range(1, 6):
        there = (here[0] + i * 0.009, here[1])
        h.send(41 + i, odometer=odometer + 1 + i, soc=64 - i)
        h.fix(41 + i + 2 / 60, *there)
    h.fix(48, *there)  # parked
    h.advance_to(80)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert (first.odometer_end_km, first.soc_end) == (111, 64)
    assert (second.odometer_start_km, second.soc_start) == (111, 64)
    assert second.distance_km == 5


def test_a_trip_into_a_zone_is_filed_there_with_its_energy(h):
    """Where it ended and what it used, on the record and in the event."""

    office = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.hass.add_zone("Office", *office, radius_m=150)
    h.send(1, soc=70)
    here = _drive(h, 5, 5)  # ends at the office
    h.send(16, soc=64)
    h.fix(17, *here)  # parked
    h.advance_to(40)

    (trip,) = h.trips()
    assert (trip.start_place["label"], trip.end_place["label"]) == ("Home", "Office")
    assert (trip.soc_end, trip.energy_kwh) == (64, 4.5)
    ((_, ended),) = h.events("bavariandata_trip_ended")
    assert (ended["zone"], ended["energy_kwh"], ended["soc"]) == ("Office", 4.5, 64)


def test_every_departure_from_home_says_it_left(h):
    """The second time the car leaves Home, the trigger fires again.

    "Left" fires once per departure; the trip's close is what re-arms it.
    """

    out = [(HOME[0] + i * STEP, HOME[1] + i * STEP) for i in range(1, 4)]
    back = [*reversed(out[:-1]), HOME]
    for start in (5, 60):
        for i, point in enumerate([*out, *back], 1):
            h.fix(start + i * 2, *point)
        h.fix(start + 14, *HOME)  # parked at Home again
        h.advance_to(start + 50)

    assert len(h.trips()) == 2
    assert len(h.events("bavariandata_zone_left")) == 2


def test_a_door_opened_at_a_barrier_does_not_split_the_drive(h):
    """The driver reaches out at a car park barrier, then drives on.

    The door opens seconds after the car stopped and a fix shows it standing,
    but nothing yet says the drive is over.
    """

    h.send(4, door=False)
    here = _drive(h, 5, 10)
    h.send(25 + 3 / 60, door=True)  # three seconds after the last move
    h.fix(25 + 8 / 60, *here)  # standing at the barrier
    h.send(25 + 20 / 60, door=False)
    there = _drive(h, 26, 5, origin=here)
    h.fix(38, *there)  # parked
    h.advance_to(60)

    (trip,) = h.trips()
    assert trip.end >= h.at(36)


SEGMENT_DISTANCE = "vehicle.trip.segment.end.travelledDistance"


def test_a_stale_segment_distance_is_not_this_trips(h):
    """BMW's last trip distance, stamped before this trip began, is another trip's.

    A short hop that doesn't tick the odometer falls back to BMW's own segment
    distance -- which, if BMW hasn't sent this trip's yet, is the previous one.
    """

    h.send(1, odometer=100, extra={SEGMENT_DISTANCE: 25.0})  # last week's drive
    here = _drive(h, 5, 2, step=0.003)  # ~0.8 km
    h.fix(10, *here)  # parked
    h.advance_to(30)

    (trip,) = h.trips()
    assert trip.distance_km is not None and trip.distance_km < 2


def test_a_segment_odometer_reading_is_not_a_trip_distance(h):
    """#342: BMW documents the segment field as the mileage *after* the drive.

    A short hop leaves the whole-km odometer where it was, so the trip falls
    back to the segment field -- which, read as an odometer, is how far the
    car had travelled in its life, not on this drive.
    """

    h.send(1, odometer=100)
    here = _drive(h, 5, 2, step=0.003)  # ~0.8 km, the odometer doesn't tick
    h.send(9.5, extra={SEGMENT_DISTANCE: 100.8})  # fresh, and an odometer reading
    h.fix(10, *here)  # parked
    h.advance_to(30)

    (trip,) = h.trips()
    assert trip.distance_km == 0.8


def test_a_segment_odometer_without_an_odometer_is_ignored(h):
    """#342: on a car that streams no odometer the reading has no start to subtract.

    Taken as a distance it would log 40,000 km for a few minutes' drive; the
    GPS track is the honest figure.
    """

    here = _drive(h, 5, 4)
    h.send(13.5, extra={SEGMENT_DISTANCE: 40000.0})
    h.fix(14, *here)  # parked
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.distance_km is not None and trip.distance_km < 10  # the GPS track's 5.3


def test_a_plausible_segment_distance_still_counts(h):
    """Should BMW mean a per-drive distance after all, a sensible one is kept."""

    here = _drive(h, 5, 2, step=0.003)  # no odometer streamed at all
    h.send(9.5, extra={SEGMENT_DISTANCE: 3.2})
    h.fix(10, *here)  # parked
    h.advance_to(30)

    (trip,) = h.trips()
    assert trip.distance_km == 3.2


class _Geocoder:
    """Names every place outside a zone by one street address."""

    async def resolve(self, latitude: float, longitude: float) -> str:
        return "Bakery Street 1"


class _SlowGeocoder:
    """Answers only after the next readings have come in, as a slow lookup does."""

    def __init__(self, h: CoordinatorHarness, **values) -> None:
        from .harness import DESCRIPTORS

        stamp = h.clock.now.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        self._h = h
        self._message: dict | None = {
            "vin": h.vin,
            "data": {
                DESCRIPTORS[short][0]: {
                    "value": value,
                    "unit": DESCRIPTORS[short][1],
                    "timestamp": stamp,
                }
                for short, value in values.items()
            },
        }

    async def resolve(self, latitude: float, longitude: float) -> str:
        message, self._message = self._message, None
        if message is not None:
            await self._h.coordinator.async_handle_message(message)
        return "Bakery Street 1"


def test_readings_that_arrive_during_the_address_lookup_are_not_the_trips():
    """Review T7: a timer's close read the odometer and SoC after the lookup.

    The geocoder took its time, the next drive's readings came in meanwhile,
    and the trip just ended was stored with them: 30 km and 10 % too many.
    """

    with CoordinatorHarness(home=HOME) as h:
        h.send(1, odometer=100, soc=70)
        h.fix(2, *HOME)
        here, odometer = _drive_with_odometer(h, 3, 10, odometer=100)
        h.send(14, soc=63)
        h.fix(14.5, *here)  # standing: the timer closes the trip
        h.coordinator.geocoder = _SlowGeocoder(h, odometer=odometer + 30, soc=53)
        h.advance_to(40)

        (trip,) = h.trips()
        assert trip.end_place["address"] == "Bakery Street 1"
        assert trip.distance_km == 10
        assert trip.soc_end == 63


def test_a_position_that_arrives_during_the_address_lookup_is_no_arrival():
    """The drive ended on the street; the next drive's fix lies in a zone."""

    with CoordinatorHarness(home=HOME) as h:
        here = _drive(h, 5, 5)
        h.fix(17, *here)  # standing: the timer closes the trip
        h.hass.add_zone("Gym", here[0] + 0.1, here[1] + 0.1, radius_m=150)
        h.coordinator.geocoder = _SlowGeocoder(h, lat=here[0] + 0.1, lon=here[1] + 0.1)
        h.advance_to(22)

        ((_, ended),) = h.events("bavariandata_trip_ended")
        assert (ended["to"], ended["zone"]) == ("Bakery Street 1", None)
        assert h.events("bavariandata_zone_arrived") == []


def test_a_drive_to_a_garage_at_work_is_a_commute(h):
    """No fix while parked: the one that leaves again settles the drive to work."""

    work = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    _work_zone(h, work)
    _drive(h, 5, 5)
    h.fix(35, work[0] + 0.003, work[1])  # 330 m down the road

    (trip,) = h.trips()
    assert (trip.end_place["label"], trip.classification) == ("Work", "commute")


def _work_zone(h: CoordinatorHarness, here, **settings) -> None:
    import types

    from .conftest import load_module

    h.hass.add_zone("Work", *here, radius_m=150)
    # What Home Assistant's state machine says the zone is called.
    h.hass.entity_states["zone.work"] = types.SimpleNamespace(
        entity_id="zone.work", state="0", attributes={}, name="Work"
    )
    h.coordinator.trip_settings = load_module("trip_settings").TripSettings(
        work_zone_entity="zone.work", **settings
    )


def test_a_stop_on_the_way_to_work_keeps_both_legs_a_commute(h):
    """Home -> bakery -> Work: two drives, and both of them the commute."""

    _work_zone(h, (HOME[0] + 10 * STEP, HOME[1] + 10 * STEP))
    h.coordinator.geocoder = _Geocoder()
    bakery = _drive(h, 5, 5)
    h.fix(17, *bakery)  # parked at the bakery
    h.advance_to(35)
    work = _drive(h, 35, 5, origin=bakery)
    h.fix(47, *work)
    h.advance_to(90)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert first.start_place["label"] == "Home"
    assert first.end_place["address"] == "Bakery Street 1"
    assert second.end_place["label"] == "Work"
    assert first.classification == second.classification == "commute"


def test_without_a_commute_gap_a_stop_breaks_the_commute(h):
    _work_zone(h, (HOME[0] + 10 * STEP, HOME[1] + 10 * STEP), commute_gap_s=0)
    bakery = _drive(h, 5, 5)
    h.fix(17, *bakery)
    h.advance_to(35)
    work = _drive(h, 35, 5, origin=bakery)
    h.fix(47, *work)
    h.advance_to(90)

    first, second = sorted(h.trips(), key=lambda t: t.start)
    assert first.classification != "commute"
    assert second.classification != "commute"


def test_a_drive_on_an_account_without_history_records_nothing():
    harness = CoordinatorHarness(home=HOME, history=False)
    try:
        here = _drive(harness, 5, 5)
        harness.fix(17, *here)
        harness.send(17.1, door=True)
        harness.send(17.3, door=False)
        harness.advance_to(60)
        assert harness.trips() == []
    finally:
        harness.close()


def test_a_latitude_delivered_twice_still_pairs_with_its_longitude(h):
    """BMW redelivers messages; a repeated half must not pair with itself."""

    here = HOME
    for i in range(1, 6):
        minute = 5 + 2 * i
        here = (HOME[0] + i * STEP, HOME[1] + i * STEP)
        h.send(minute, stamped=minute, lat=here[0])
        h.send(minute + 0.2 / 60, stamped=minute, lat=here[0])
        h.send(minute + 1 / 60, stamped=minute, lon=here[1])
    h.fix(17, *here)
    h.advance_to(60)

    (trip,) = h.trips()
    assert trip.start_place["label"] == "Home"
    assert trip.end.strftime("%H:%M") == h.at(15).strftime("%H:%M")


def test_fixes_without_bmw_s_timestamp_still_make_the_trip(h):
    from .harness import DESCRIPTORS

    lat, lon = DESCRIPTORS["lat"][0], DESCRIPTORS["lon"][0]
    records = []
    for i in range(1, 7):
        here = (HOME[0] + min(i, 5) * STEP, HOME[1] + min(i, 5) * STEP)
        at = h.at(5 + 2 * i)
        records.append({"at": at.isoformat(), "data": {lat: {"value": here[0]}}})
        records.append(
            {"at": (at + timedelta(seconds=1)).isoformat(), "data": {lon: {"value": here[1]}}}
        )
    h.replay(records)
    h.advance_to(60)

    (trip,) = h.trips()
    assert trip.start_place["label"] == "Home"


ARNHEM_LIKE = (HOME[0] + 0.5, HOME[1] + 0.9)  # ~85 km away


def test_one_wild_fix_while_parked_is_no_trip(h):
    """#407: a car moved 10 m to the wallbox got a 0-minute, 170 km trip.

    One fix landed ~85 km away and the next one back home. The odometer never
    moved, so the distance fell back to the GPS hops -- there and back, 170 km,
    in no time at all. A drive the odometer says didn't happen, and no car
    could have driven that fast, is not a drive.
    """

    h.send(1, odometer=100, soc=77)
    h.fix(2, *HOME)  # parked
    h.fix(10, *ARNHEM_LIKE)  # the wild fix
    h.fix(10 + 20 / 60, *HOME)  # and back where it stood
    h.send(11, odometer=100, soc=80)  # charging, still parked
    h.fix(12, *HOME)
    h.fix(14, *HOME)
    h.advance_to(40)

    assert h.trips() == []


def test_one_wild_fix_without_an_odometer_is_no_trip(h):
    """#407's sibling: a car that streams no odometer has only the GPS hops."""

    h.fix(2, *HOME)
    h.fix(10, *ARNHEM_LIKE)
    h.fix(10 + 20 / 60, *HOME)
    h.fix(12, *HOME)
    h.fix(14, *HOME)
    h.advance_to(40)

    assert h.trips() == []


def test_one_wild_fix_right_after_a_restart_is_no_trip(h):
    """The #407 gate needs the previous fix's stamp, which a restart lost.

    The restored position came back without its time, so the first fix after
    a restart had nothing to be judged against and was believed (review T6).
    """

    h.send(1, odometer=100, soc=77)
    h.fix(2, *HOME)  # parked
    h.restart(downtime_s=60)
    m = h.minute
    h.fix(m + 1, *ARNHEM_LIKE)  # the wild fix, first after the restart
    h.fix(m + 1 + 20 / 60, *HOME)  # and back where it stood
    h.fix(m + 3, *HOME)
    h.fix(m + 5, *HOME)
    h.advance_to(m + 40)

    assert h.trips() == []


def test_a_catch_up_after_a_silent_drive_is_no_trip(h):
    """#518: the stream was off while the car drove to work and parked.

    When it came back, the REST catch-up handed over BMW's stored copy: the car
    parked at work, stamped an hour before. Read as a live fix, the jump from
    home opened a trip at the catch-up, held open half an hour with nothing to
    close it, then stored as a 0-second crow-flight hop -- while the car sat
    at the charger. BMW's stored copy says where the car stands, not that it
    is moving.
    """

    work = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.send(1, odometer=100, soc=77)
    h.fix(2, *HOME)  # parked at home; then the stream goes quiet
    h.send(143, stamped=60, rest=True, lat=work[0], lon=work[1], odometer=107, soc=60)
    assert h.coordinator._peek(h.vin).trip.builder is None
    h.advance_to(240)

    assert h.trips() == []


def test_the_drive_after_a_catch_up_starts_where_the_catch_up_put_the_car(h):
    """#518's other half: the next real drive leaves from work, not from home."""

    work = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.send(1, odometer=100, soc=77)
    h.fix(2, *HOME)
    h.send(143, stamped=60, rest=True, lat=work[0], lon=work[1], odometer=107, soc=60)
    h.advance_to(200)
    _drive(h, 200, 3, origin=work)
    h.fix(208, work[0] + 3 * STEP, work[1] + 3 * STEP)
    h.advance_to(240)

    (trip,) = h.trips()
    assert trip.odometer_start_km == 107
    assert trip.distance_km < 5  # three ~1.3 km hops, not home -> work as well


def test_a_catch_up_parks_the_car_where_it_stands(h):
    """#518, what the stored fix leaves behind: the car parked at work, now.

    The tracker, the last position and its time, and the parked readings all
    move to the catch-up, so every later check starts from there.
    """

    work = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.send(1, odometer=100, soc=77)
    h.fix(2, *HOME)
    h.send(143, stamped=60, rest=True, lat=work[0], lon=work[1], odometer=107, soc=60)

    car = h.coordinator._peek(h.vin)
    assert car.trip.builder is None
    assert car.gps.last_position == work
    assert car.gps.last_fix_at == h.clock.now
    assert car.trip.parked_reading == (107, 60)
    assert car.gps.tracker is not None


def test_a_catch_up_can_be_the_first_position_a_car_ever_had():
    """After setup, the bootstrap's REST answer comes before any streamed fix."""

    h = CoordinatorHarness()  # nothing restored: no position yet
    try:
        work = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
        assert h.coordinator._peek(h.vin).gps.tracker is None
        h.send(1, stamped=0.5, rest=True, lat=work[0], lon=work[1], odometer=107, soc=60)

        car = h.coordinator._peek(h.vin)
        assert car.gps.tracker is not None
        assert car.gps.last_position == work
    finally:
        h.close()


def test_half_a_catch_up_fix_moves_nothing(h):
    """A REST answer with only the latitude is no position: the car stays put."""

    work = (HOME[0] + 5 * STEP, HOME[1] + 5 * STEP)
    h.send(1, odometer=100, soc=77)
    h.fix(2, *HOME)
    before = h.coordinator._peek(h.vin).gps.last_fix_at
    h.send(143, stamped=60, rest=True, lat=work[0], odometer=107, soc=60)

    car = h.coordinator._peek(h.vin)
    assert car.gps.last_position == HOME
    assert car.gps.last_fix_at == before


def test_a_catch_up_mid_drive_leaves_the_drive_alone(h):
    """A catch-up that lands mid-drive lags the live fixes: it moves nothing."""

    here = _drive(h, 5, 3)
    # BMW's stored copy, from where the car was two fixes ago.
    h.send(12, stamped=7, rest=True, lat=HOME[0] + STEP, lon=HOME[1] + STEP)
    there = _drive(h, 12, 2, origin=here)
    h.fix(20, *there)
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.start_place["label"] == "Home"
    assert 6 < trip.distance_km < 7.5  # five ~1.3 km hops, no detour back


def test_a_drive_after_an_unstamped_fix_is_still_a_trip(h):
    """The #407 gate judges a jump only by BMW's own stamps on both fixes.

    A fix without one kept the previous fix's stamp as "now", so the next
    real hop measured 0 s and every move was thrown away as a jump; arrival
    times can't stand in either, as BMW delivers fixes in bunches.
    """

    h.fix(2, *HOME)  # parked
    h.fix(4, HOME[0] + STEP, HOME[1] + STEP, unstamped=True)
    h.fix(6, HOME[0] + 2 * STEP, HOME[1] + 2 * STEP, unstamped=True)
    h.fix(6 + 5 / 60, HOME[0] + 3 * STEP, HOME[1] + 3 * STEP, unstamped=True)
    here = (HOME[0] + 4 * STEP, HOME[1] + 4 * STEP)
    h.fix(8, *here, unstamped=True)
    h.fix(10, *here, unstamped=True)  # parked
    h.advance_to(40)

    (trip,) = h.trips()
    assert trip.distance_km > 5


# --------------------------------------------------------------------------
# What ABRP is told about the level while the car drives
# --------------------------------------------------------------------------


def _abrp_point(h: CoordinatorHarness) -> dict | None:
    """The point ABRP would get now (``abrp.telemetry``), position switched off."""

    return abrp.telemetry(abrp.abrp_snapshot(h.coordinator, h.vin), now=h.clock.now, position=False)


def test_abrp_holds_back_a_level_the_car_keeps_while_driving(h):
    """A level the car doesn't update while it drives stops going to ABRP.

    An iX3 (25 Nov 2026) read 91 % before a 243 km drive, sent its odometer
    every ~3 km and no level at all, and read 12 % a minute after parking.
    ABRP was told 91 % throughout. Now the level goes for the first few km --
    still true then -- and is held back after; the odometer keeps flowing, and
    the reading on arrival goes out at once.
    """

    h.send(1, soc=91, odometer=77185)
    assert _abrp_point(h)["soc"] == 91.0

    with_level, without_level = [], []
    for i, km in enumerate(range(77188, 77429, 3)):
        h.send(2 + 1.5 * i, odometer=km)
        sent = _abrp_point(h)
        assert sent["odometer"] == km
        if "soc" in sent:
            assert sent["soc"] == 91.0
            with_level.append(km)
        else:
            without_level.append(km)
        # The integration's own figure is untouched: only ABRP is spared it.
        assert h.coordinator.current_soc(h.vin) == 91.0

    # 3, 6 and 9 km on the reading: still true. From 12 km on: held back.
    assert with_level == [77188, 77191, 77194]
    assert without_level == list(range(77197, 77429, 3))

    h.send(h.minute + 1, soc=12)
    assert _abrp_point(h)["soc"] == 12.0


def test_abrp_keeps_every_level_a_car_reads_while_driving(h):
    """A car that reads its level as it drives sends it to ABRP as before.

    One reading every 4 km, an odometer step between: the level is never more
    than a few km old, so every point carries it.
    """

    h.send(1, soc=80, odometer=10000)
    for step in range(1, 11):
        h.send(1 + 3 * step, odometer=10000 + 4 * step - 2)
        assert _abrp_point(h)["soc"] == 80 - (step - 1)
        h.send(2 + 3 * step, odometer=10000 + 4 * step, soc=80 - step)
        assert _abrp_point(h)["soc"] == 80 - step


# --------------------------------------------------------------------------
# A car that reports once parked, on live detection (#426)
# --------------------------------------------------------------------------

AWAY = (48.3000, 16.5000)  # ~27 km from HOME


def _bursts(h: CoordinatorHarness, *, odometer: bool) -> None:
    """Five drives, each told in one burst on arrival: fix and odometer at once."""

    km = 20_000.0
    h.fix(2, *HOME, **({"odometer": km} if odometer else {}))
    for leg in range(1, 6):
        km += 31.0
        h.fix(leg * 120, *(AWAY if leg % 2 else HOME), **({"odometer": km} if odometer else {}))
    h.advance_to(5 * 120 + 60)


@pytest.mark.parametrize("odometer", [True, False], ids=["odometer", "no-odometer"])
def test_trips_told_on_arrival_are_not_offered_as_impossible(h, odometer):
    """therealprof's i3 and 218d: every trip stored in 0 s, all offered for removal.

    A trip told in one burst has no duration, not an impossible speed: the
    odometer moved the whole distance, and a car whose trips all arrive that
    way says nothing about speed at all.
    """

    _bursts(h, odometer=odometer)

    trips = h.trips()
    assert len(trips) == 5
    assert all(trip.duration_s == 0 and trip.distance_km >= 10 for trip in trips)
    assert h.coordinator.history.impossible_trips() == []
