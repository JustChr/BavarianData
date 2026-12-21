"""Showing a list-valued descriptor as a sensor.

A few BMW descriptors carry a structure rather than a scalar:
``vehicle.status.conditionBasedServices`` is a list of service items (brake
fluid, vehicle check, statutory inspection, each with a due date) and
``vehicle.status.checkControlMessages`` a list of the warnings the car raised.
Handed to Home Assistant as a state, the list is stringified, runs past the
255-character state limit, and Home Assistant logs an error and records
``unknown`` instead -- so the service dates and the warnings never reached Home
Assistant at all, on every install, on every message.

The state becomes the number of entries, which always fits and can drive an
automation ("a Check Control message appeared"); the structure itself rides
along as the ``items`` attribute, and is what gets restored after a restart --
the count alone could not give the list back, and these descriptors arrive
rarely.

The structure usually arrives as **JSON text**, not a decoded list: that is what
the live i5 delivered, and it is also what Home Assistant restores after a restart
from a run that stored the rejected string as the native value. Text that parses
to a list or mapping is treated as that structure; any other string is a plain
value.

**A cleared Check Control list arrives as null, not as ``[]``.** The car uploads
its messages at drive start, and once the last one is gone BMW's REST reply
carries the key with value, unit and timestamp all null -- measured on the i5 on
2026-09-27, a day after its washer fluid was topped up. Skipped like any other
null, it left the old warning showing for good; :data:`EMPTY_WHEN_NULL` names the
descriptors for which null means "none".

**The fault memory arrives as XML, not JSON** (issue #555, a 530d, 2026-12-21):
``<dtcData dtcCount="9" countEcuWithErrors="25"><dtc ecuAddress="48">4823FC</dtc>
...</dtcData>``, although BMW's catalogue calls it JSON. Nine codes are already
363 characters, so it went to ``unknown`` like the lists did. It is read as the
list of its codes (each with its ECU address); the two counts on the root ride
along as attributes (:func:`fault_memory_counts`). Read with a regular
expression, not an XML parser: the shape is flat, and nothing BMW sends can make
a pattern fetch or expand anything.

Messages that leave the list are kept for a while as the ``resolved`` attribute
(:class:`MessageHistory`), so the card can show what the car complained about
without showing it as current.

Home Assistant-free on purpose, so the rules are unit-tested; ``sensor.py`` and
the coordinator apply them.
"""

from __future__ import annotations

import json
import re
from typing import Any
from collections.abc import Mapping

ITEMS_ATTRIBUTE = "items"
RESOLVED_ATTRIBUTE = "resolved"

CHECK_CONTROL = "vehicle.status.checkControlMessages"

FAULT_MEMORY = "vehicle.electronicControlUnit.diagnosticTroubleCodes.raw"

# The root's counts, as attribute names: BMW's name -> ours.
FAULT_MEMORY_COUNTS = {"dtcCount": "dtc_count", "countEcuWithErrors": "count_ecu_with_errors"}

_DTC_ROOT = re.compile(r"\A<dtcData\b([^>]*?)/?>")
_DTC = re.compile(r"<dtc\b([^>]*)>([^<]*)</dtc>")
_XML_ATTR = re.compile(r'([A-Za-z_][\w.-]*)\s*=\s*"([^"]*)"')
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

# Descriptors whose null value is an empty list. Only Check Control: it is
# REST-only, so a null can only be BMW's answer, never a stream gap.
EMPTY_WHEN_NULL: frozenset[str] = frozenset({CHECK_CONTROL})

# How many resolved messages the attribute keeps, newest first.
RESOLVED_LIMIT = 10

Structure = list[Any] | dict[str, Any]


def structured_state(value: Any) -> tuple[Any, Structure | None]:
    """Return ``(state, items)`` for a descriptor value.

    A list is shown as its length and exposed whole. A mapping has no count
    worth showing, so its state is ``None`` (unknown) but it is still exposed
    rather than dropped. A string holding a JSON list or object counts as that
    structure, and the fault memory's ``<dtcData>`` XML as the list of its codes. Anything else is a plain value and passes through with no items.
    """

    value = _decoded(value)
    if isinstance(value, list):
        return len(value), value
    if isinstance(value, dict):
        return None, value
    return value, None


def _decoded(value: Any) -> Any:
    """``value`` decoded when it is JSON text for a list or mapping, else as-is."""

    if not isinstance(value, str):
        return value
    text = value.strip()
    if (codes := _fault_codes(text)) is not None:
        return codes
    if not text or text[0] not in "[{":
        return value
    try:
        parsed = json.loads(text)
    except ValueError:
        return value
    return parsed if isinstance(parsed, (list, dict)) else value


def _xml_attributes(text: str) -> dict[str, str]:
    return dict(_XML_ATTR.findall(text))


def _fault_codes(text: str) -> list[dict[str, str]] | None:
    """The codes of a ``<dtcData>`` document, each with its own attributes.

    ``None`` when ``text`` is not one. An attribute name such as ``ecuAddress``
    becomes ``ecu_address``, the way Home Assistant attributes are spelled.
    """

    if not _DTC_ROOT.match(text):
        return None
    return [
        {
            **{_CAMEL.sub("_", name).lower(): v for name, v in _xml_attributes(attrs).items()},
            "code": code.strip(),
        }
        for attrs, code in _DTC.findall(text)
    ]


def fault_memory_counts(value: Any) -> dict[str, int]:
    """The counts on a ``<dtcData>`` root, under :data:`FAULT_MEMORY_COUNTS` names.

    Empty for anything else, including the decoded list a restart restores:
    the sensor keeps the saved counts for that case.
    """

    if not isinstance(value, str) or not (root := _DTC_ROOT.match(value.strip())):
        return {}
    counts: dict[str, int] = {}
    for name, raw in _xml_attributes(root.group(1)).items():
        if name in FAULT_MEMORY_COUNTS:
            try:
                counts[FAULT_MEMORY_COUNTS[name]] = int(raw)
            except ValueError:
                continue
    return counts


def saved_fault_memory_counts(attributes: Mapping[str, Any] | None) -> dict[str, int]:
    """The fault memory counts a previous run saved as attributes."""

    if not attributes:
        return {}
    return {
        name: attributes[name]
        for name in FAULT_MEMORY_COUNTS.values()
        if isinstance(attributes.get(name), int) and not isinstance(attributes[name], bool)
    }


def restored_items(attributes: Mapping[str, Any] | None) -> Structure | None:
    """The structure saved in a previous run's ``items`` attribute, if any."""

    if not attributes:
        return None
    items = attributes.get(ITEMS_ATTRIBUTE)
    return items if isinstance(items, (list, dict)) else None


def _message_key(item: Mapping[str, Any]) -> tuple[Any, ...]:
    """What makes two list entries the same message: its type and id, or text."""

    ident = item.get("id")
    return (item.get("messageType"), ident if ident is not None else item.get("text"))


def _messages(items: Any) -> list[dict[str, Any]]:
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


class MessageHistory:
    """The messages a list sensor showed, and the ones that have since gone.

    ``update`` is handed every list the sensor shows. A message in the previous
    list but not in the new one is resolved: it moves to :attr:`resolved` with
    ``last_reported`` (the timestamp of the last list that held it) and
    ``resolved_at`` (when the list without it reached us -- BMW gives a cleared
    list no timestamp of its own). A message that comes back leaves the history,
    so it is never shown as current and past at once.
    """

    def __init__(self) -> None:
        self._shown: list[dict[str, Any]] | None = None
        self._shown_at: str | None = None
        self.resolved: list[dict[str, Any]] = []

    def restore(self, attributes: Mapping[str, Any] | None) -> None:
        """Pick up where the previous run stopped: its list and its history."""

        if not attributes:
            return
        if isinstance(attributes.get(ITEMS_ATTRIBUTE), list):
            self._shown = _messages(attributes[ITEMS_ATTRIBUTE])
            self._shown_at = attributes.get("timestamp")
        self.resolved = _messages(attributes.get(RESOLVED_ATTRIBUTE))[:RESOLVED_LIMIT]

    def update(self, items: Any, reported_at: str | None, now: str) -> None:
        """Record the list now shown; ``items`` that are not a list are ignored."""

        if not isinstance(items, list):
            return
        current = _messages(items)
        if self._shown is not None:
            active = {_message_key(item) for item in current}
            gone = [item for item in self._shown if _message_key(item) not in active]
            kept = [item for item in self.resolved if _message_key(item) not in active]
            fresh = [{**item, "last_reported": self._shown_at, "resolved_at": now} for item in gone]
            self.resolved = (fresh + kept)[:RESOLVED_LIMIT]
        self._shown = current
        self._shown_at = reported_at
