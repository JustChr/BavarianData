"""``scripts/mutation.py``: what it mutates, and how it scores.

The mutation run itself needs Linux and hours (``.github/workflows/mutation.yml``,
weekly); these are the parts a mistake in would only show there, a week late:
a group naming a file that was renamed, a module in two groups, a results
line the scorer misreads, a baseline compared the wrong way round.
"""

from __future__ import annotations

import importlib.util
import pathlib

_ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("mutation", _ROOT / "scripts" / "mutation.py")
mutation = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mutation)


def test_every_group_names_existing_modules_once() -> None:
    paths = [path for group in mutation.GROUPS.values() for path in group]
    assert not [path for path in paths if not (_ROOT / path).is_file()]
    assert len(paths) == len(set(paths)), "a module is in two groups"


def test_the_ci_matrix_runs_every_group() -> None:
    workflow = (_ROOT / ".github" / "workflows" / "mutation.yml").read_text(encoding="utf-8")
    assert all(f"- {group}" in workflow for group in mutation.GROUPS)


def test_the_baseline_only_names_mutated_modules() -> None:
    import json

    mutated = {
        path.removesuffix(".py").replace("/", ".")
        for group in mutation.GROUPS.values()
        for path in group
    }
    baseline = json.loads(mutation.BASELINE.read_text(encoding="utf-8"))
    assert not set(baseline) - mutated


def test_results_are_scored_per_module() -> None:
    results = "\n".join(
        (
            "    custom_components.bavariandata.history.pricing.x_fixed_cost__mutmut_1: killed",
            "    custom_components.bavariandata.history.pricing.x_fixed_cost__mutmut_2: survived",
            "    custom_components.bavariandata.history.pricing.xǁCostAccumulatorǁadd__mutmut_3: timeout",
            "    custom_components.bavariandata.history.pricing.x_entered_cost__mutmut_4: no tests",
            "    custom_components.bavariandata.history.pricing.x_entered_cost__mutmut_5: not checked",
            "    custom_components.bavariandata.soc_tracking.xǁSocTrackingǁestimate__mutmut_1: killed",
            "a line mutmut prints that is not a result",
        )
    )
    assert mutation.scores(results) == {
        "custom_components.bavariandata.history.pricing": {"caught": 2, "total": 4},
        "custom_components.bavariandata.soc_tracking": {"caught": 1, "total": 1},
    }


def test_a_drop_fails_and_a_rise_is_offered() -> None:
    now = {
        "a": {"caught": 7, "total": 10},
        "b": {"caught": 9, "total": 10},
        "c": {"caught": 1, "total": 2},
    }
    worse, better = mutation.compare(now, {"a": 0.8, "b": 0.8})
    assert [line.split(":")[0] for line in worse] == ["a"]
    assert sorted(line.split(":")[0] for line in better) == ["b", "c"]


def test_the_config_copies_the_repository_and_skips_the_size_guard() -> None:
    text = mutation.config(mutation.GROUPS["charging"])
    copied = next(line for line in text.splitlines() if line.startswith("also_copy"))
    # tests/ is mutmut's own to copy; the rest of the repository is what they read.
    assert '"custom_components/"' in copied and '"docs/"' in copied
    assert '".git/"' not in copied and '"tests/"' not in copied
    assert "test_shipped_payload_stays_small" in text
    assert 'process_isolation = "forkserver"' in text
    assert all(f"--ignore={path}" in text for path in mutation.IGNORE)
    assert all((_ROOT / path).is_file() for path in mutation.IGNORE)


def test_tests_broken_on_the_copy_are_read_from_pytests_summary() -> None:
    output = "\n".join(
        (
            "....F.",
            "=========================== short test summary info ============================",
            "FAILED tests/test_callbacks.py::test_every_handler_can_be_checked - AssertionError",
            "ERROR tests/test_icons.py - FileNotFoundError: no such file",
            "FAILED tests/test_callbacks.py::test_every_handler_can_be_checked - AssertionError",
            "1 failed, 196 passed in 12.63s",
        )
    )
    assert mutation.failed_tests(output) == (
        "tests/test_callbacks.py::test_every_handler_can_be_checked",
        "tests/test_icons.py",
    )


def test_a_rerun_deselects_the_broken_tests() -> None:
    text = mutation.config(mutation.GROUPS["trips"], also_deselect=("tests/test_icons.py",))
    assert '"--deselect", "tests/test_icons.py"' in text
