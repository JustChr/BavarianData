"""The base of every sensor that comes back from Home Assistant's restore cache.

Restores in native units (``async_restored_native``), so a unit Home Assistant
converted for display is never fed back as BMW's. Its own module so the
descriptor sensors (``sensor.py``) and the charging sensors
(``sensor_charging.py``) share it.
"""

from __future__ import annotations


import logging
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
)

from .entity import CardataEntity
from .restore_units import restore_native


# String metadata values -> Home Assistant sensor enums.


_LOGGER = logging.getLogger(__name__)


class CardataRestoreSensor(CardataEntity, RestoreSensor):
    """A sensor that gets its own value back after a restart -- in native units.

    ``RestoreSensor`` (rather than plain ``RestoreEntity``) because Home
    Assistant's saved *state* is the value as displayed, and a display unit is
    not ours to choose: the unit system picks one for imperial installs, and any
    user can pick one per entity. Restoring that number as if it were native
    re-applies the conversion on every restart -- see ``restore_units``, which
    also carries the one-shot fallback for upgrading from a build that never
    saved native data.
    """

    async def async_restored_native(self) -> tuple[Any, str | None, Any]:
        """Return ``(value, unit, last_state)`` from the previous run.

        ``value`` is ``None`` when there is nothing trustworthy to restore --
        no saved state, or one whose unit says it has been converted. Callers
        get ``last_state`` regardless so they can read the attributes they
        stored alongside it (timestamps, ``last_reset``), but must only use
        those when ``value`` is not ``None``.
        """

        last_state = await self.async_get_last_state()
        native_unit = self.native_unit_of_measurement

        # Preferred: what this class saves for itself -- the native value and
        # the unit it was actually measured in, with nothing to infer.
        sensor_data = await self.async_get_last_sensor_data()
        if sensor_data is not None and sensor_data.native_value is not None:
            stored_value = sensor_data.native_value
            stored_unit = sensor_data.native_unit_of_measurement
        elif last_state is not None:
            # Upgrading from a build that saved no native data: all that exists
            # is the state as displayed, and its unit is the only evidence of
            # whether it was converted on the way out.
            stored_value = last_state.state
            stored_unit = last_state.attributes.get("unit_of_measurement")
        else:
            return None, None, None

        # Both sources go through the same rule. Saved native data is normally a
        # match, but the catalogue's unit for a descriptor can change under it --
        # and a value silently relabelled into a new unit is the same bug again.
        value, unit = restore_native(stored_value, stored_unit, native_unit)
        if value is None and str(stored_value) not in ("unknown", "unavailable"):
            _LOGGER.debug(
                "%s: not restoring %r -- stored as %s, native unit is %s; "
                "waiting for a fresh reading instead",
                self.descriptor,
                stored_value,
                stored_unit,
                native_unit,
            )
        return value, unit, last_state
