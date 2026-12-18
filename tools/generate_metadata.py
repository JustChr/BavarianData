#!/usr/bin/env python3
"""Generate the descriptor metadata registry from the canonical catalogue.

Reads ``catalogue.json`` and emits ``descriptor_metadata.py`` — a plain-data
registry (no Home Assistant imports) describing, per descriptor:

* ``section`` / ``category`` — BMW's grouping used for clustering,
* ``device_class`` / ``state_class`` / ``unit`` — Home Assistant hints so
  numeric sensors get statistics, unit conversion and proper history,
* ``options`` — raw enum values (for ENUM sensors / state translations),
* ``entity_category`` — ``"diagnostic"`` for the technical long tail,
* ``enabled_default`` — whether the entity is created enabled,
* ``streamable`` — BMW's own flag for whether the MQTT stream can carry it. A
  non-streamable descriptor still gets an entity (several arrive over REST via a
  container), it is just never asked for on the stream.

``sensor.py`` maps the string values here onto the Home Assistant enums, so
this file stays framework-agnostic and unit-testable.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PKG = REPO_ROOT / "custom_components" / "bavariandata"
CATALOGUE_FILE = PKG / "catalogue.json"
OUTPUT_FILE = PKG / "descriptor_metadata.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Shared with tools/generate_translations.py and the tests so metadata options
# and translation state labels are derived identically (see catalogue_enums.py).
enum_options = _load("catalogue_enums", PKG / "catalogue_enums.py").enum_options

# Unit canonicalisation is shared with the runtime (custom_components/.../units.py)
# rather than duplicated here: two tables drift, and the drift is invisible --
# the pipeline's had 24 entries and the runtime's had one.
_units = _load("units", PKG / "units.py")
canonical_unit = _units.normalize_unit
unit_is_known = _units.is_known

# Descriptors whose min/h unit denotes a clock component (hour/minute of day),
# not a duration.
_CLOCK_SUFFIX = re.compile(r"\.(hour|minute)$")

# Fields that belong in the collapsed "Diagnostic" section and are created
# disabled by default. Matched as substrings against the descriptor.
#
# Every pattern here costs more than a collapsed entity: ``enabled_default`` is
# what ``descriptors.descriptors_for_sections`` streams, so a descriptor matched
# here is left out of the portal snippet, the stream activator, the onboarding
# default set *and* the coverage self-test -- it is never ticked in Data
# Selection, never arrives, and nothing notices. Match on meaning, never on a
# word that happens to appear in a name: ``.header`` once matched exactly one
# descriptor in the whole catalogue, ``vehicle.drivetrain.batteryManagement.header``,
# which despite the name is the high-voltage **state of charge** the charging
# history is built on (issue #6).
_DIAGNOSTIC_PATTERNS = (
    ".raw",
    "sessionid",
    "isosessionid",
    "plugeventid",
    "plausibility",
    "obfcm",
    "channel.ista",
    "channel.ngtp",
    "diagnostictroublecodes",
    "cablecheckvoltage",
    "isrcpconfigcomplete",
    "referencedistance",
    "hvpmfinishreason",
    "smeenergydelta",
    "deepsleepmodeactive",
    "timesetting",
    "timevehicle",
    "sim.status",
    "learningnavigation",
)

# Sections whose fields are informational/administrative -> diagnostic+disabled.
_DIAGNOSTIC_SECTIONS = {"metadata", "contract"}

# Explicit overrides for descriptors whose catalogue unit is missing/unreliable
# but whose semantics are well known. (device_class, state_class, unit)
_OVERRIDES: dict[str, tuple[str | None, str | None, str | None]] = {
    # Odometer: catalogue lists unit "null" though the value range is km/mi.
    "vehicle.vehicle.travelledDistance": ("distance", "total_increasing", "km"),
    # The high-voltage state of charge, which BMW named like a protocol field.
    # The generic heuristic keys off "stateofcharge"/"soc"/".level" in the
    # descriptor and this has none of them, so it would come out with no device
    # class at all -- leaving the card's gauge to fall back to the *trip-end*
    # SoC, which only moves when a drive finishes (issue #6).
    "vehicle.drivetrain.batteryManagement.header": ("battery", "measurement", "%"),
    # The remaining range on the car's own display -- the one range figure worth
    # showing, and the one BMW ships with an empty unit ("Remaining electric
    # range in km or mi"). Without this it comes out with no unit and no device
    # class, so the card's range pick -- which filters on device class distance
    # -- cannot see it at all, and picks one of the two impostors beside it: the
    # estimate *during charging* or the range at the *target* state of charge.
    # On this instance it was only classified at all because a restored state
    # happened to carry "km".
    "vehicle.drivetrain.electricEngine.kombiRemainingElectricRange": (
        "distance",
        "measurement",
        "km",
    ),
    # The fuel tank, in percent. The heuristic reads ".level" as a battery, so
    # Home Assistant showed the tank as one and the card's state-of-charge gauge
    # could pick it -- on a plug-in hybrid, in place of the real HV state of
    # charge. Home Assistant has no fuel device class; the unit and state class
    # stay so the entity keeps its statistics, and icons.json supplies the icon.
    "vehicle.drivetrain.fuelSystem.level": (None, "measurement", "%"),
    # The fuel in the tank, by volume. The catalogue gives no unit ("0 L to 100 L
    # or 0 gal to 26.5 gal"), so it came out unclassified and without long-term
    # statistics. The class is set but the unit deliberately is not: pinning L
    # would label a US car's gallons as litres. The entity takes the unit the car
    # streams (an F87 M2 sends ``l``), and Home Assistant converts from there.
    "vehicle.drivetrain.fuelSystem.remainingFuel": (
        "volume_storage",
        "measurement",
        None,
    ),
    # When the last drive ended. The catalogue describes a date ("15.05.2017
    # 15:51:00 UTC") but types it int32, and the car sends Unix seconds, so the
    # entity showed a bare 1796296721 (D#433). As a timestamp Home Assistant
    # shows a date; sensor_values.timestamp_state turns the seconds into one.
    # The other "...Time" fields are strings in the catalogue and stay as sent.
    "vehicle.trip.segment.end.time": ("timestamp", None, None),
    # The car's average electric consumption. The catalogue gives no unit; the
    # stream sends ``kWh/100km`` (an i4 M60), Home Assistant's own symbol. As
    # energy distance, HA can show it in km/kWh or mi/kWh (Configure -> Units ->
    # Electric consumption, display only). The unit is deliberately not pinned,
    # as with the fuel volume: a car that sends mi/kWh must not be labelled
    # kWh/100 km. No state class, as before, so no statistics to split.
    "vehicle.drivetrain.avgElectricRangeConsumption": ("energy_distance", None, None),
}


def parse_options(descriptor: str, value_range: str, data_type: str = "") -> tuple[str, ...]:
    """Return enum option slugs for a descriptor, else empty.

    Enum detection lives in :func:`catalogue_enums.enum_options` (shared with the
    translation generator, and honouring the per-descriptor overrides). Home
    Assistant requires ``options`` / translation state keys to be lowercase
    slugs, so the tokens are lower-cased here; the runtime lower-cases the
    incoming value to match (see sensor.py).
    """

    return tuple(t.lower() for t in enum_options(descriptor, value_range, data_type))


def device_and_state_class(
    descriptor: str, unit: str | None, data_type: str
) -> tuple[str | None, str | None]:
    d = descriptor.lower()
    # A lifetime counter says so. "consumption" alone also matched a trip's
    # energy (``trip.segment.accumulated...energyConsumptionComfort``), which
    # falls back with every trip and made Home Assistant log a reset each
    # time (E3).
    lifetime = "overlifetime" in d

    if unit == "°C":
        return "temperature", "measurement"
    if unit == "V":
        return "voltage", "measurement"
    if unit == "A":
        return "current", "measurement"
    if unit == "W":
        return "power", "measurement"
    if unit == "kW":
        return "power", "measurement"
    if unit == "kWh":
        if "size" in d or "maxenergy" in d or "capacity" in d:
            return "energy_storage", "measurement"
        # HA forbids state_class "measurement" on the energy device class; a
        # non-cumulative energy reading (e.g. delta-to-full) must be None.
        return "energy", ("total_increasing" if lifetime else None)
    if unit == "kPa":
        return "pressure", "measurement"
    if unit == "km/h":
        return "speed", "measurement"
    if unit == "km":
        if "travelleddistance" in d or lifetime:
            return "distance", "total_increasing"
        return "distance", "measurement"
    if unit == "L":
        # Fuel burnt over the car's life is a consumed volume, which Home
        # Assistant calls ``volume``; ``volume_storage`` (what is in a tank)
        # allows only ``measurement``, so the lifetime counters were refused a
        # state class and logged a warning on every start.
        if lifetime:
            return "volume", "total_increasing"
        return "volume_storage", "measurement"
    if unit in ("min", "s", "h") and not _CLOCK_SUFFIX.search(descriptor):
        return "duration", None
    if unit == "%":
        # A charge target or limit is a setting, not the battery's level (E3).
        if "target" in d:
            return None, "measurement"
        if "stateofcharge" in d or "soc" in d or ".level" in d:
            return "battery", "measurement"
        return None, "measurement"
    return None, None


def classify(entry: dict) -> dict:
    descriptor = entry["descriptor"]
    d = descriptor.lower()
    unit = canonical_unit(entry["unit"])
    data_type = entry["data_type"]
    options = parse_options(
        descriptor, entry["value_range_en"] or entry["value_range_de"], data_type
    )

    if descriptor in _OVERRIDES:
        device_class, state_class, unit = _OVERRIDES[descriptor]
    else:
        device_class, state_class = device_and_state_class(descriptor, unit, data_type)

    diagnostic = entry["section"] in _DIAGNOSTIC_SECTIONS or any(
        p in d for p in _DIAGNOSTIC_PATTERNS
    )
    entity_category = "diagnostic" if diagnostic else None
    enabled_default = not diagnostic

    return {
        "section": entry["section"],
        "category": entry["category"],
        "device_class": device_class,
        "state_class": state_class,
        "unit": unit,
        "options": options,
        "entity_category": entity_category,
        "enabled_default": enabled_default,
        "streamable": bool(entry.get("streamable", True)),
    }


def check_units(descriptors: list[dict]) -> None:
    """Refuse to generate metadata from a unit this project cannot name.

    ``device_and_state_class`` matches the canonical unit exactly, and an
    unrecognised one is passed through unchanged -- so it matches nothing, and
    the descriptor silently loses its device class *and* its state class, which
    takes its unit conversion and its long-term statistics with it. That is a
    one-letter catalogue change away (``kpa`` for ``kPa``) and would look to a
    user like "my tyre pressure sensors lost their history", with nothing in the
    build to point at. So it stops here instead, and adding the unit to
    ``units.UNIT_ALIASES`` is the deliberate act of deciding what it means.
    """

    unknown: dict[str, list[str]] = {}
    for entry in descriptors:
        raw = entry.get("unit")
        if not unit_is_known(raw):
            unknown.setdefault(raw, []).append(entry["descriptor"])
    if not unknown:
        return
    report = "\n".join(
        f"  {raw!r} on {len(ds)} descriptor(s), e.g. {ds[0]}" for raw, ds in unknown.items()
    )
    raise SystemExit(
        "Unrecognised unit(s) in catalogue.json:\n"
        f"{report}\n"
        "Add each to UNIT_ALIASES (or CANONICAL_UNITS) in "
        "custom_components/bavariandata/units.py, and check whether "
        "device_and_state_class here should classify it."
    )


def main() -> None:
    data = json.loads(CATALOGUE_FILE.read_text(encoding="utf-8"))
    check_units(data["descriptors"])
    meta = {e["descriptor"]: classify(e) for e in data["descriptors"]}

    # Ordered slug -> human label for each cluster/section, in the catalogue's
    # own order (which follows BMW's grouping). Powers the cluster picker.
    sections: dict[str, str] = {}
    for entry in data["descriptors"]:
        sections.setdefault(entry["section"], entry.get("section_label") or entry["section"])

    lines = [
        '"""Descriptor metadata registry generated from catalogue.json.',
        "",
        "Generated by tools/generate_metadata.py — do not edit by hand.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "from typing import Any",
        "",
        "# Cluster/section slug -> human label, in BMW's catalogue order.",
        "SECTIONS: dict[str, str] = {",
    ]
    for slug, label in sections.items():
        lines.append(f"    {slug!r}: {label!r},")
    lines.append("}")
    lines.append("")
    lines.append("# descriptor -> metadata mapping. See tools/generate_metadata.py.")
    lines.append("DESCRIPTOR_META: dict[str, dict[str, Any]] = {")
    for descriptor in sorted(meta):
        m = meta[descriptor]
        lines.append(f"    {descriptor!r}: {{")
        lines.append(f'        "section": {m["section"]!r},')
        lines.append(f'        "category": {m["category"]!r},')
        lines.append(f'        "device_class": {m["device_class"]!r},')
        lines.append(f'        "state_class": {m["state_class"]!r},')
        lines.append(f'        "unit": {m["unit"]!r},')
        lines.append(f'        "options": {list(m["options"])!r},')
        lines.append(f'        "entity_category": {m["entity_category"]!r},')
        lines.append(f'        "enabled_default": {m["enabled_default"]!r},')
        lines.append(f'        "streamable": {m["streamable"]!r},')
        lines.append("    },")
    lines.append("}")
    lines.append("")
    OUTPUT_FILE.write_text("\n".join(lines), encoding="utf-8")

    from collections import Counter

    print(f"Wrote {len(meta)} entries to {OUTPUT_FILE.relative_to(REPO_ROOT)}")
    print("  device_class:", dict(Counter(m["device_class"] for m in meta.values())))
    print("  enabled_default True:", sum(m["enabled_default"] for m in meta.values()))
    print("  diagnostic:", sum(m["entity_category"] == "diagnostic" for m in meta.values()))
    print("  with options:", sum(1 for m in meta.values() if m["options"]))
    print("  streamable:", sum(m["streamable"] for m in meta.values()), "/", len(meta))


if __name__ == "__main__":
    main()
