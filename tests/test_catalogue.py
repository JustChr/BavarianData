"""Consistency tests for the generated CarData catalogue and metadata.

These are Home Assistant-free: they validate the static data files and the
generators that produce them, so the field clustering/translation pipeline
cannot silently drift.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_PKG = _ROOT / "custom_components" / "bavariandata"
_TOOLS = _ROOT / "tools"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, _PKG / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CATALOGUE = json.loads((_PKG / "catalogue.json").read_text(encoding="utf-8"))
META = _load("descriptor_metadata", "descriptor_metadata.py").DESCRIPTOR_META
KEYS = _load("keys", "keys.py")
EN = json.loads((_PKG / "translations" / "en.json").read_text(encoding="utf-8"))
# Every full language the generator writes (a regional delta like en-GB only
# overlays en, so it is not one of them).
LANGUAGES = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in sorted((_PKG / "translations").glob("*.json"))
    if "-" not in path.stem
}

DESCRIPTORS = [e["descriptor"] for e in CATALOGUE["descriptors"]]

DERIVED = {
    platform: entries
    for platform, entries in json.loads(
        (_TOOLS / "derived_entities.json").read_text(encoding="utf-8")
    ).items()
    if not platform.startswith("_") and platform != "states"
}


def test_catalogue_has_descriptors():
    assert len(DESCRIPTORS) > 250
    assert len(DESCRIPTORS) == len(set(DESCRIPTORS)), "duplicate descriptors"


def test_every_descriptor_has_metadata():
    assert set(META) == set(DESCRIPTORS)


def test_translation_keys_are_unique_and_slugified():
    keys = [KEYS.translation_key(d) for d in DESCRIPTORS]
    assert len(keys) == len(set(keys)), "translation key collision"
    for key in keys:
        assert key and all(c.islower() or c.isdigit() or c == "_" for c in key)


def test_every_descriptor_is_translated_in_every_language():
    for descriptor in DESCRIPTORS:
        key = KEYS.translation_key(descriptor)
        for lang, doc in LANGUAGES.items():
            sensor = doc["entity"]["sensor"]
            assert key in sensor and sensor[key]["name"], f"{lang}: missing {key}"


def test_generator_writes_exactly_the_languages_on_disk():
    """A language file nothing regenerates would keep stale entity names."""

    gen = _load("generate_translations", str(_TOOLS / "generate_translations.py"))
    assert set(LANGUAGES) == {"en", *gen.LANGUAGES}


def test_bmw_names_every_descriptor_in_every_localized_export():
    """The localized catalogue exports are what name entities outside en/de.

    A descriptor missing from one falls back to English there, which is harmless
    once but silent -- so a fresh export that drops names shows up here.
    """

    gen = _load("generate_translations", str(_TOOLS / "generate_translations.py"))
    exports = {p.stem for p in (_TOOLS / "catalogue_i18n").glob("*.html")}
    assert exports == set(gen.LANGUAGES) - {"de"} - gen.NO_BMW_CATALOGUE
    for entry in CATALOGUE["descriptors"]:
        if entry["name_de"]:  # only in the English CSV otherwise
            assert set(entry["names_i18n"]) == exports, entry["descriptor"]


# "left" and "right" in every shipped language, as BMW's names spell them
# (Swedish "höger" also covers "högerstyrd"; Polish stems catch every case).
_SIDE_WORDS = re.compile(
    r"\b(left|right|links|rechts|gauche|droit|droite|sinistr\w*|destr\w*|izquierd\w*|"
    r"derech\w*|linker\w*|rechter\w*|lew\w*|praw\w*|esquerd\w*|direit\w*|vlevo|vpravo|"
    r"lev\w*|prav\w*|vänster|höger)\b",
    re.IGNORECASE,
)


def test_seat_keyed_names_do_not_assume_left_hand_drive():
    """A driver's door is not "front left" on a right-hand-drive car.

    BMW keys side doors, windows and seats by seat (``door.row1.driver``), but
    several of its translations name them by side -- backwards on a UK car.
    ``titles_i18n`` in curated_titles.json overrides those; a fresh BMW export
    that names another one by side turns up here.
    """

    for descriptor in DESCRIPTORS:
        if not re.search(r"\b(driver|passenger)(Side)?\b", descriptor.replace(".", " ")):
            continue
        key = KEYS.translation_key(descriptor)
        for lang, doc in LANGUAGES.items():
            name = doc["entity"]["sensor"][key]["name"]
            assert not _SIDE_WORDS.search(name), f"{lang}: {descriptor} is named {name!r}"


def test_curated_local_titles_name_real_descriptors_and_languages():
    gen = _load("generate_translations", str(_TOOLS / "generate_translations.py"))
    curated = json.loads((_TOOLS / "curated_titles.json").read_text(encoding="utf-8"))
    for descriptor, names in curated["titles_i18n"].items():
        assert descriptor in DESCRIPTORS, descriptor
        assert set(names) <= set(gen.LANGUAGES), descriptor
        assert all(names.values()), descriptor


def test_curated_state_labels_cover_every_language():
    gen = _load("generate_translations", str(_TOOLS / "generate_translations.py"))
    for raw, labels in gen.COMMON_STATES.items():
        assert set(labels) == {"en", *gen.LANGUAGES}, raw
        assert all(labels.values()), raw


def test_derived_keys_do_not_collide_with_descriptors():
    # A collision would let a derived entity silently take over a descriptor's
    # name (or vice versa) depending on generation order.
    descriptor_keys = {KEYS.translation_key(d) for d in DESCRIPTORS}
    for platform, entries in DERIVED.items():
        for key in entries:
            assert key not in descriptor_keys, f"{platform}.{key} collides"


def test_derived_entities_are_translated_in_every_language():
    for platform, entries in DERIVED.items():
        for key, names in entries.items():
            for lang, doc in LANGUAGES.items():
                assert names.get(lang), f"{platform}.{key} missing {lang} name"
                block = doc["entity"][platform]
                assert key in block and block[key]["name"], f"{lang}: missing {platform}.{key}"


def test_literal_translation_keys_are_declared_in_derived_entities():
    """Every hardcoded ``_attr_translation_key`` must have a name to resolve.

    Catalogue-backed entities compute their key at runtime, so a string literal
    in the package means a non-catalogue entity — it belongs in
    ``tools/derived_entities.json`` or it will show up unnamed. Text-level on
    purpose: these modules import Home Assistant and cannot be imported here.
    """

    declared = {key for entries in DERIVED.values() for key in entries}
    pattern = re.compile(r"_attr_translation_key\s*=\s*[\"']([a-z0-9_]+)[\"']")
    for path in sorted(_PKG.glob("*.py")):
        for key in pattern.findall(path.read_text(encoding="utf-8")):
            assert key in declared, f"{path.name}: '{key}' not in derived_entities.json"


def test_enum_options_have_english_state_labels():
    for descriptor, meta in META.items():
        options = meta.get("options") or []
        if not options:
            continue
        key = KEYS.translation_key(descriptor)
        states = EN["entity"]["sensor"][key].get("state", {})
        for option in options:
            assert option in states, f"{key} missing state label for {option}"


def test_the_charging_profile_mode_is_a_translated_state():
    """BMW points this field's values at an XML appendix; the i5 showed the raw
    IMMEDIATE_CHARGING. Its two modes come from profile.preference's description."""

    descriptor = "vehicle.drivetrain.electricEngine.charging.profile.mode"
    assert META[descriptor]["options"] == ["immediate_charging", "delayed_charging"]
    key = KEYS.translation_key(descriptor)
    assert LANGUAGES["de"]["entity"]["sensor"][key]["state"]["immediate_charging"] == "Sofortladen"


def test_every_state_label_exists_in_every_language():
    """No enum state falls back to English outside English (issue #300).

    Home Assistant shows the English label when a language has none, so a
    missing row in ``_STATE_ROWS`` (or a derived entity's ``states``) reads as
    a half-translated dashboard -- 202 states did, before #300.
    """

    for platform in ("sensor", "binary_sensor"):
        for key, entry in EN["entity"][platform].items():
            for state in entry.get("state", {}):
                for lang, doc in LANGUAGES.items():
                    labels = doc["entity"][platform].get(key, {}).get("state", {})
                    assert labels.get(state), f"{lang}: {platform}.{key} state {state!r}"


def test_battery_health_learning_states_cover_every_sample_count():
    # The sensor reads learning_0 .. learning_<MIN_SAMPLES>; each needs a label.
    min_samples = int(
        re.search(
            r"^MIN_SAMPLES = (\d+)$",
            (_PKG / "history" / "health.py").read_text(encoding="utf-8"),
            re.M,
        ).group(1)
    )
    states = EN["entity"]["sensor"]["battery_health"]["state"]
    assert set(states) == {f"learning_{n}" for n in range(min_samples + 1)}
    for n in range(min_samples + 1):
        assert f"({n}/{min_samples})" in states[f"learning_{n}"]


UNITS = _load("units", "units.py")


def test_every_catalogue_unit_is_one_the_project_can_name():
    """A unit missing from ``units.py`` costs a device class, silently.

    ``generate_metadata.device_and_state_class`` matches the canonical string
    exactly, and an unrecognised unit is passed through unchanged -- so it
    matches nothing and the descriptor loses its device class *and* its state
    class, taking unit conversion and long-term statistics with it. Nothing in
    the generated output looks wrong afterwards, which is why this is checked
    against the raw catalogue rather than the metadata.
    """

    unknown = {
        entry["unit"]: entry["descriptor"]
        for entry in CATALOGUE["descriptors"]
        if not UNITS.is_known(entry.get("unit"))
    }
    assert not unknown, (
        f"catalogue.json uses unit(s) units.py does not recognise: {unknown}. "
        "Add them to UNIT_ALIASES/CANONICAL_UNITS and decide in "
        "tools/generate_metadata.py whether they classify."
    )


def test_generated_units_are_already_canonical():
    """The registry must never carry a pass-through spelling."""

    for descriptor, meta in META.items():
        unit = meta["unit"]
        if unit is None:
            continue
        assert unit in UNITS.CANONICAL_UNITS, f"{descriptor} has non-canonical unit {unit!r}"


# The device classes that carry a feature rather than a label: conversion,
# statistics, the Energy dashboard, the card's tyre view. Each is derived purely
# from the descriptor's unit string, so a unit spelling change silently drops
# it -- which reads to a user as "my sensors lost their history", with nothing
# to point at. Same failure shape as issue #6.
UNIT_CRITICAL_DEVICE_CLASSES = {
    "vehicle.chassis.axle.row1.wheel.left.tire.pressure": "pressure",
    "vehicle.chassis.axle.row2.wheel.right.tire.pressureTarget": "pressure",
    "vehicle.vehicle.travelledDistance": "distance",
    "vehicle.drivetrain.batteryManagement.header": "battery",
    "vehicle.drivetrain.batteryManagement.maxEnergy": "energy_storage",
    "vehicle.powertrain.electric.battery.charging.power": "power",
    "vehicle.drivetrain.electricEngine.charging.acVoltage": "voltage",
    "vehicle.drivetrain.electricEngine.charging.acAmpere": "current",
    "vehicle.drivetrain.fuelSystem.consumptionOverLifeTime.overall.fuel": "volume",
    "vehicle.drivetrain.fuelSystem.remainingFuel": "volume_storage",
    "vehicle.cabin.hvac.preconditioning.configuration.defaultSettings.targetTemperature": "temperature",
}


def test_unit_critical_device_classes_survive_regeneration():
    for descriptor, device_class in UNIT_CRITICAL_DEVICE_CLASSES.items():
        assert descriptor in META, f"{descriptor} vanished from the catalogue"
        assert META[descriptor]["device_class"] == device_class, (
            f"{descriptor} lost device_class {device_class!r} "
            f"(now {META[descriptor]['device_class']!r}) -- check its unit in "
            "catalogue.json against units.py."
        )


# The state classes Home Assistant accepts per device class, for the classes
# this catalogue uses (``homeassistant.components.sensor.const``,
# ``DEVICE_CLASS_STATE_CLASSES``). Anything else is refused with a warning on
# every start and the entity keeps no long-term statistics.
HA_STATE_CLASSES = {
    "battery": {"measurement"},
    "current": {"measurement"},
    "distance": {"measurement", "total", "total_increasing"},
    "duration": {"measurement", "total", "total_increasing"},
    "energy": {"total", "total_increasing"},
    "energy_storage": {"measurement"},
    "power": {"measurement"},
    "pressure": {"measurement"},
    "speed": {"measurement"},
    "temperature": {"measurement"},
    "voltage": {"measurement"},
    "volume": {"measurement", "total", "total_increasing"},
    "volume_storage": {"measurement"},
}


def test_every_state_class_is_one_home_assistant_accepts():
    for descriptor, meta in META.items():
        device_class, state_class = meta["device_class"], meta["state_class"]
        if device_class is None or state_class is None:
            continue
        assert device_class in HA_STATE_CLASSES, f"{descriptor}: unlisted {device_class}"
        assert state_class in HA_STATE_CLASSES[device_class], (
            f"{descriptor}: Home Assistant refuses {state_class} on {device_class}"
        )


def test_fuel_tank_level_is_not_a_battery():
    """The tank level must not pose as a battery.

    ``device_and_state_class`` tags any ``%`` field whose name contains ``.level``
    as a battery, which caught ``fuelSystem.level``: Home Assistant showed the
    tank as a battery, and the card's state-of-charge gauge could pick it -- on a
    plug-in hybrid, over the real HV state of charge. Its unit and state class
    must survive the fix, or the entity loses its long-term statistics.
    """

    tank = META["vehicle.drivetrain.fuelSystem.level"]
    assert tank["device_class"] is None
    assert (tank["unit"], tank["state_class"]) == ("%", "measurement")
    for descriptor, meta in META.items():
        if ".fuelsystem." in descriptor.lower():
            assert meta["device_class"] != "battery", descriptor

    # Without a device class the entity loses its battery icon and would fall
    # back to Home Assistant's generic one, so icons.json names it a fuel gauge.
    icons = json.loads((_PKG / "icons.json").read_text(encoding="utf-8"))
    key = KEYS.translation_key("vehicle.drivetrain.fuelSystem.level")
    assert icons["entity"]["sensor"][key]["default"] == "mdi:gas-station"


def test_device_class_units_are_consistent():
    # A pinned device class must carry a unit (except duration which HA infers).
    unit_required = {
        "temperature",
        "voltage",
        "current",
        "power",
        "energy",
        "energy_storage",
        "distance",
        "speed",
        "pressure",
        "battery",
        "volume",
        "volume_storage",
    }
    # Classified on purpose with the unit left to the stream: BMW documents the
    # tank in "litres or gallons", and pinning L would mislabel a US car.
    unit_from_stream = {"vehicle.drivetrain.fuelSystem.remainingFuel"}
    for descriptor, meta in META.items():
        if meta["device_class"] in unit_required and descriptor not in unit_from_stream:
            assert meta["unit"], f"{descriptor}: {meta['device_class']} without unit"


def test_fuel_volume_is_classified_without_pinning_litres():
    meta = META["vehicle.drivetrain.fuelSystem.remainingFuel"]
    assert (meta["device_class"], meta["state_class"], meta["unit"]) == (
        "volume_storage",
        "measurement",
        None,
    )


def test_diagnostic_fields_are_disabled_by_default():
    for meta in META.values():
        if meta["entity_category"] == "diagnostic":
            assert meta["enabled_default"] is False


def test_generators_are_idempotent(tmp_path):
    # Regenerating from the committed sources must reproduce the committed files.
    build = _load("build_catalogue", str(_TOOLS / "build_catalogue.py"))
    meta_gen = _load("generate_metadata", str(_TOOLS / "generate_metadata.py"))
    trans_gen = _load("generate_translations", str(_TOOLS / "generate_translations.py"))
    en_gb_gen = _load("generate_en_gb", str(_TOOLS / "generate_en_gb.py"))

    before_cat = (_PKG / "catalogue.json").read_text(encoding="utf-8")
    before_meta = (_PKG / "descriptor_metadata.py").read_text(encoding="utf-8")
    before_trans = {
        name: (_PKG / "translations" / name).read_text(encoding="utf-8")
        for name in [*(f"{lang}.json" for lang in LANGUAGES), "en-GB.json"]
    }
    build.main()
    meta_gen.main()
    trans_gen.main()
    # Last, because it reads the en.json the step before it just wrote.
    en_gb_gen.main()
    assert (_PKG / "catalogue.json").read_text(encoding="utf-8") == before_cat
    assert (_PKG / "descriptor_metadata.py").read_text(encoding="utf-8") == before_meta
    for name, before in before_trans.items():
        # Catches an edit to derived_entities.json that was never regenerated,
        # and a hand-edit of the generated entity block.
        assert (_PKG / "translations" / name).read_text(encoding="utf-8") == before


def test_battery_health_soce_is_a_percentage_with_statistics():
    """BMW's catalogue gave SOCE a unit (`percent`) in its 2026-09 revision.

    Before that the entity already showed `%` -- the unit came with the value --
    but carried no state class, so it kept no long-term statistics. The live
    value is numeric (`100` on the i5), which a state class requires.
    """

    meta = META["vehicle.powertrain.electric.battery.stateOfHealth.displayed"]
    assert (meta["unit"], meta["state_class"], meta["device_class"]) == ("%", "measurement", None)


def test_charging_status_knows_every_state_bmw_documents():
    options = META["vehicle.drivetrain.electricEngine.charging.status"]["options"]
    for state in ("chargingactive", "chargingended", "charginginterrupted", "chargingdisrupted"):
        assert state in options
