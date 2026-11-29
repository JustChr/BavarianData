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

from collections.abc import Iterable

try:  # normal case: imported as part of the package
    from .descriptor_metadata import DESCRIPTOR_META, SECTIONS
except ImportError:  # pragma: no cover - loaded standalone (tests / tools)
    from descriptor_metadata import DESCRIPTOR_META, SECTIONS  # type: ignore[import-not-found,no-redef]

# BMW expresses per-descriptor streaming entitlements as OAuth scopes of the
# form ``cardata:streaming:<descriptor>``. See
# docs/reference/bmw-cardata-streaming-guide.md ("dynamic scopes").
STREAMING_SCOPE_PREFIX = "cardata:streaming:"

# Scopes always requested regardless of the cluster selection: user auth, OpenID,
# the read side of the REST API and the coarse streaming scope. The granular
# per-descriptor streaming scopes are appended on top of these.
#
# ``cardata:streaming:read`` is kept even when granular scopes are added: BMW's
# device-code endpoint rejects a streaming authorization that omits it with a
# generic ``invalid_request`` (400). Keeping the base ordering identical to
# DEFAULT_SCOPE means an empty cluster selection reproduces DEFAULT_SCOPE exactly.
BASE_SCOPES: tuple[str, ...] = (
    "authenticate_user",
    "openid",
    "cardata:api:read",
    "cardata:streaming:read",
)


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
_LOCATION_PREFIX = "vehicle.cabin.infotainment.navigation.currentLocation."
OPT_IN_LOCATION_DESCRIPTORS: frozenset[str] = frozenset(
    {_LOCATION_PREFIX + "latitude", _LOCATION_PREFIX + "longitude"}
)
TRACKER_ONLY_LOCATION_DESCRIPTORS: frozenset[str] = frozenset({_LOCATION_PREFIX + "heading"})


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


def rest_as_streamed(descriptor: str, value: object) -> object:
    """A REST reading of a field the stream carries, in the stream's shape.

    REST answers a boolean as the text ``"true"``/``"false"`` and a door or
    lid as ``"OPEN"``/``"CLOSED"``, where the stream sends ``True``/``False``.
    Taken as they come, the first REST answer made a text sensor beside the
    field's binary sensor, which then failed on the stream's boolean (beta.8).
    A door's ``INVALID``/``UNKNOWN`` is no reading. Fields the stream never
    carries keep REST's shape: their entities were made from it.
    """

    if not isinstance(value, str):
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


def streaming_scope(descriptor: str) -> str:
    """Return the ``cardata:streaming:`` scope for a single descriptor."""

    return STREAMING_SCOPE_PREFIX + descriptor


def build_scope(
    sections: Iterable[str],
    *,
    include_diagnostic: bool = False,
    base_scopes: Iterable[str] = BASE_SCOPES,
) -> str:
    """Build the space-delimited OAuth scope string for a cluster selection.

    Combines the always-on :data:`BASE_SCOPES` with one streaming scope per
    descriptor in the selected clusters. Order is stable (base scopes first,
    then descriptors sorted) so the same selection always yields the same
    string — useful for change detection and idempotent re-auth.

    Note: BMW's device-code endpoint rejects the granular streaming scopes with
    ``400 invalid_request`` (see docs/reference/stream-scope-investigation.md), so
    this is retained for reference/tests only — the runtime activates fields in
    the portal with the in-browser activator (``onboarding.py``) instead.
    """

    scopes = list(base_scopes)
    scopes.extend(
        streaming_scope(descriptor)
        for descriptor in descriptors_for_sections(sections, include_diagnostic=include_diagnostic)
    )
    return " ".join(scopes)
