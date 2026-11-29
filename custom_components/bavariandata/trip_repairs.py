"""The *Trips that can't be real* repair (#407): raise it, or clear it.

The fix flow itself is ``repairs.py``; what counts as impossible is
``history/impossible_trips.py``.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN
from .runtime import CardataRuntimeData

ISSUE_PREFIX = "impossible_trips_"
TRANSLATION_KEY = "impossible_trips"


def impossible_trips_issue_id(entry_id: str) -> str:
    return f"{ISSUE_PREFIX}{entry_id}"


@callback
def refresh_impossible_trips_issue(hass: HomeAssistant, entry_id: str) -> None:
    """Raise the repair while the history holds impossible trips; clear it once none are left."""

    entry = hass.config_entries.async_get_entry(entry_id)
    runtime: CardataRuntimeData | None = getattr(entry, "runtime_data", None) if entry else None
    history = runtime.history if runtime is not None else None
    issue_id = impossible_trips_issue_id(entry_id)
    if history is None or not history.impossible_trips():
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=TRANSLATION_KEY,
        data={"entry_id": entry_id},
    )
