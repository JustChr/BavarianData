"""Values BMW sends that stand for "no reading".

``vehicle.trip.segment.end.drivetrain.batteryManagement.hvSoc`` is the
high-voltage battery's charge at the end of a trip. A petrol MINI Countryman
(issue #100) has no such battery, yet BMW sent it once, as ``0`` and stamped
days before. Shown as a battery sensor at 0 %, that reads as a flat battery
and trips every low-battery alert a user has. No car with a high-voltage
battery ends a trip at 0 % -- it would not have driven there -- so a zero here
is never a measurement.

``vehicle.drivetrain.batteryManagement.batterySizeMax`` is the battery's
as-new size. An i5 eDrive40 has sent it as ``0.0`` since delivery, shown as a
battery of 0.0 kWh. No battery has that size, so a zero there is the same
stand-in.

BMW's lifetime counters (the ``total_increasing`` descriptors: OBFCM fuel and
grid counters, the odometer) only ever grow. A BMW 120i with no hybrid
drivetrain gets the plug-in hybrid counters as ``-5`` (kvanbiesen#512), all
stamped the same old day; Home Assistant also warns about a negative
``total_increasing`` state. So a negative counter is the same stand-in. A zero
there stays a reading: a new car's counter starts at 0.

``vehicle.drivetrain.avgElectricRangeConsumption`` is the car's average
electric consumption. An iX4 50 (issue #521) sent it once over REST as
``-999.99976`` (BMW's ``-1000``, as a 32-bit float) and never streamed it. A
car does not average below zero, so a negative value there is the stand-in too.
After that fix the same car sent ``+1000``: BMW's marker comes in both signs.
A real average is some 12-35 kWh/100 km, or 2-6 mi/kWh (BMW sends either), so
from 500 up the value is the stand-in as well.

A placeholder clears the value rather than being skipped: an entity that
already holds the zero (restored, or from before this rule) must go to unknown,
not keep it for good.

Home Assistant-free on purpose, so the rule is unit-tested; ``sensor.py`` and
the coordinator apply it.
"""

from __future__ import annotations

from typing import Any

from .descriptor_metadata import DESCRIPTOR_META

TRIP_END_HV_SOC = "vehicle.trip.segment.end.drivetrain.batteryManagement.hvSoc"
BATTERY_SIZE_MAX = "vehicle.drivetrain.batteryManagement.batterySizeMax"
AVG_ELECTRIC_CONSUMPTION = "vehicle.drivetrain.avgElectricRangeConsumption"

# Descriptors whose zero means "no reading".
ZERO_MEANS_NONE: frozenset[str] = frozenset({TRIP_END_HV_SOC, BATTERY_SIZE_MAX})

# Lifetime counters and the average consumption, whose negative value means
# "no reading".
NEGATIVE_MEANS_NONE: frozenset[str] = frozenset(
    descriptor
    for descriptor, meta in DESCRIPTOR_META.items()
    if meta.get("state_class") == "total_increasing"
) | {AVG_ELECTRIC_CONSUMPTION}

# Descriptors with a ceiling: from this value up, BMW means "no reading".
CEILING: dict[str, float] = {AVG_ELECTRIC_CONSUMPTION: 500.0}


def is_placeholder(descriptor: str, value: Any) -> bool:
    """Whether ``value`` is BMW's stand-in for no reading of ``descriptor``.

    Restored states come back as text, so ``"0"`` counts as well as ``0``.
    """

    zero = descriptor in ZERO_MEANS_NONE
    negative = descriptor in NEGATIVE_MEANS_NONE
    ceiling = CEILING.get(descriptor)
    if not (zero or negative or ceiling) or isinstance(value, bool):
        return False
    try:
        number = float(value)
    except TypeError, ValueError:
        return False
    return (
        (zero and number == 0)
        or (negative and number < 0)
        or (ceiling is not None and number >= ceiling)
    )
