"""Cluster / descriptor / streaming-scope helpers.

Single source of truth for turning the catalogue's *clusters* (BMW's sections,
e.g. ``electric``, ``status``, ``tire``) into the set of descriptors they cover
and into the granular OAuth streaming scopes BMW uses to gate the MQTT stream.

Kept free of Home Assistant imports so the config flow, the token flow, the
generators in ``tools/`` and the unit tests can all share one derivation and can
never drift apart. The data comes from the generated
:mod:`descriptor_metadata` (``SECTIONS`` and ``DESCRIPTOR_META``).
"""

from __future__ import annotations

import re

from collections.abc import Iterable

try:  # normal case: imported as part of the package
    from .car_signals import DESC_GPS_HEADING, DESC_GPS_LAT, DESC_GPS_LON
    from .descriptor_metadata import DESCRIPTOR_META, SECTIONS
except ImportError:  # pragma: no cover - loaded standalone (tests / tools)
    from car_signals import DESC_GPS_HEADING, DESC_GPS_LAT, DESC_GPS_LON  # type: ignore[import-not-found,no-redef]
    from descriptor_metadata import DESCRIPTOR_META, SECTIONS  # type: ignore[import-not-found,no-redef]


def section_labels() -> dict[str, str]:
    """Return an ordered ``slug -> human label`` mapping of every cluster."""

    return dict(SECTIONS)


def default_sections() -> list[str]:
    """Clusters worth enabling by default.

    A cluster is "relevant" when it contains at least one descriptor that is
    enabled by default (i.e. not part of the diagnostic long tail) *and* that BMW
    can actually stream. This is the pre-checked set in the picker, so one
    confirmation yields a sensible stream.
    """

    relevant = {
        meta["section"]
        for meta in DESCRIPTOR_META.values()
        if meta.get("enabled_default") and meta.get("streamable", True)
    }
    # Preserve catalogue order from SECTIONS.
    return [slug for slug in SECTIONS if slug in relevant]


def descriptors_for_sections(
    sections: Iterable[str],
    *,
    include_diagnostic: bool = False,
    include_unstreamable: bool = False,
) -> list[str]:
    """Return the sorted *streamable* descriptors belonging to the given clusters.

    Every caller of this is about the MQTT stream — the cluster picker, the portal
    snippet, the stream activator and the coverage self-test — so descriptors BMW
    marks as not streaming-capable are excluded. They still get entities; some
    arrive over REST via a container instead. Asking for them would put fields on
    the wire that can never answer, and make the coverage report list them as
    permanently missing.

    By default the diagnostic long tail is excluded too — those entities are
    created disabled anyway, so streaming them only adds wire noise. Pass
    ``include_diagnostic=True`` to stream everything in the selected clusters, and
    ``include_unstreamable=True`` to get the raw cluster membership (used by the
    tests that assert the clusters partition the whole catalogue).
    """

    wanted = set(sections)
    result = [
        descriptor
        for descriptor, meta in DESCRIPTOR_META.items()
        if meta["section"] in wanted
        and (include_diagnostic or meta.get("enabled_default"))
        and (include_unstreamable or meta.get("streamable", True))
    ]
    return sorted(result)


# Descriptors BMW serves only from their own REST endpoint. Per the Integration
# Guide (3.3.2, 3.3.4) they may be *added* to a container, but GET /telematicData
# will never return them — so putting them in one only makes the request bigger.
DEDICATED_ENDPOINT_DESCRIPTORS: frozenset[str] = frozenset(
    {
        "vehicle.chassis.axle.wheel.tire.diagnosis",
        "vehicle.look.image",
        "vehicle.powertrain.electric.battery.charging.history.sessionsList",
        "vehicle.powertrain.electric.battery.charging.settingsList",
    }
)

# Keys BMW's catalogue lists but its container endpoint refuses outright: one of
# them in a container fails the whole creation with ``CU-402 "Telematic key is
# invalid"`` (found 2026-11-29, catalogue unchanged that day).
CONTAINER_REFUSED: frozenset[str] = frozenset({"vehicle.learningNavigation"})

# BMW's BASIC_DATA category is likewise excluded from /telematicData; those fields
# come from GET /basicData instead. Our catalogue calls that section "basic".
_BASIC_DATA_SECTION = "basic"


# The vehicle's position. The device tracker is the entity for it; these exist
# as plain sensors only for consumers that cannot read a tracker's attributes
# (anything whose entity picker is limited to ``sensor``). A sensor writes every
# fix to the recorder as a state, so the two coordinates are created *disabled*
# and the user switches them on. Heading stays tracker-only.
OPT_IN_LOCATION_DESCRIPTORS: frozenset[str] = frozenset({DESC_GPS_LAT, DESC_GPS_LON})
TRACKER_ONLY_LOCATION_DESCRIPTORS: frozenset[str] = frozenset({DESC_GPS_HEADING})


def container_retrievable(descriptor: str) -> bool:
    """Whether ``GET /telematicData`` can actually return this descriptor."""

    meta = DESCRIPTOR_META.get(descriptor)
    if meta is None:
        return False
    return (
        meta["section"] != _BASIC_DATA_SECTION
        and descriptor not in DEDICATED_ENDPOINT_DESCRIPTORS
        and descriptor not in CONTAINER_REFUSED
    )


def container_descriptors(
    seed: Iterable[str] = (), sections: Iterable[str] | None = None
) -> list[str]:
    """The descriptor set worth holding in the REST container.

    Everything BMW cannot stream — those fields have no other route into Home
    Assistant — plus any ``seed`` descriptors the caller wants fetched eagerly
    (the battery keys, so a fresh install shows values before the first stream
    message). With ``sections``, also every field of those data groups the
    stream could carry, diagnostic ones included: a car that never streams one
    (an X3 30e's coolant temperature, D#388) may still have it at BMW, and a
    group the user left out stays out. Descriptors the container endpoint can't
    serve are dropped either way, so the daily call never carries dead weight.

    One call returns the whole set, which is what makes a daily refresh affordable
    against BMW's 50-requests-per-day quota.
    """

    candidates = set(seed) | {
        descriptor
        for descriptor, meta in DESCRIPTOR_META.items()
        if not meta.get("streamable", True)
    }
    if sections is not None:
        wanted = set(sections)
        candidates |= {
            descriptor
            for descriptor, meta in DESCRIPTOR_META.items()
            if meta.get("streamable", True) and meta["section"] in wanted
        }
    return sorted(d for d in candidates if container_retrievable(d))


# Flags the stream sends as booleans but REST spells as BMW's catalogue words.
OPEN_CLOSED_FLAGS: frozenset[str] = frozenset(
    {
        "vehicle.body.hood.isOpen",
        "vehicle.body.trunk.isOpen",
        "vehicle.body.trunk.window.isOpen",
        "vehicle.cabin.door.row1.driver.isOpen",
        "vehicle.cabin.door.row1.passenger.isOpen",
        "vehicle.cabin.door.row2.driver.isOpen",
        "vehicle.cabin.door.row2.passenger.isOpen",
    }
)
_OPEN_CLOSED = {"OPEN": True, "CLOSED": False}


# A plain decimal number as BMW writes it in a REST answer: no ``inf``/``nan``,
# no ``1_000`` or ``0x10``, which Python would read as numbers too.
_DECIMAL = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def is_numeric(descriptor: str) -> bool:
    """Whether the catalogue makes ``descriptor`` a number: a unit or a state
    class, and no list of options (an enum's tokens stay text)."""

    meta = DESCRIPTOR_META.get(descriptor)
    if meta is None or meta.get("options"):
        return False
    return bool(meta.get("unit") or meta.get("state_class"))


def _as_number(text: str) -> int | float | None:
    word = text.strip()
    if not _DECIMAL.fullmatch(word):
        return None
    if word.lstrip("+-").isdigit():
        return int(word)
    return float(word)


def rest_as_streamed(descriptor: str, value: object) -> object:
    """A REST reading in the stream's shape.

    REST answers a boolean as the text ``"true"``/``"false"`` and a door or
    lid as ``"OPEN"``/``"CLOSED"``, where the stream sends ``True``/``False``.
    Taken as they come, the first REST answer made a text sensor beside the
    field's binary sensor, which then failed on the stream's boolean (beta.8).
    A door's ``INVALID``/``UNKNOWN`` is no reading. Fields the stream never
    carries keep REST's words: their entities were made from them.

    REST also sends every number as text (``"21295.0"``). A field the catalogue
    makes a number (:func:`is_numeric`) is stored as one, streamed or not, so a
    reading is the same value whichever way it came (#549). Text that is no
    plain number (``"-"``, ``"INVALID"``) stays as it is: the placeholder and
    sensor rules read it.
    """

    if not isinstance(value, str):
        return value
    meta = DESCRIPTOR_META.get(descriptor)
    if meta is None:
        return value
    if is_numeric(descriptor):
        number = _as_number(value)
        return value if number is None else number
    if not meta.get("streamable", True):
        return value
    word = value.strip()
    if word.lower() in ("true", "false"):
        return word.lower() == "true"
    if descriptor in OPEN_CLOSED_FLAGS:
        return _OPEN_CLOSED.get(word.upper())
    return value
    meta = DESCRIPTOR_META.get(descriptor)
    if meta is None or not meta.get("streamable", True):
        return value
    word = value.strip()
    if word.lower() in ("true", "false"):
        return word.lower() == "true"
    if descriptor in OPEN_CLOSED_FLAGS:
        return _OPEN_CLOSED.get(word.upper())
    return value
