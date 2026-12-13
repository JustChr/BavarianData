"""Mutation testing of the integration's rules: do the tests notice a wrong answer?

Coverage says a line ran; it doesn't say a test would fail if the line were
wrong. mutmut makes small deliberate bugs (``<`` for ``<=``, ``+ 1`` for
``- 1``, a dropped call) one at a time and runs the tests that reach each one.
A mutant the tests catch is *killed*; one they don't is a gap -- either a test
that asserts too little, or code nothing depends on.

Only the code where a wrong answer looks plausible is mutated, in ``GROUPS``:
the history's records and arithmetic, the charging engine and SoC estimate,
the trip engine. Each group is one CI job (``.github/workflows/mutation.yml``,
weekly), small enough to finish well inside a runner's six hours.

The score per module is caught / (caught + missed), and it is a ratchet:
``scripts/mutation_baseline.json`` holds each module's score, a run fails when
one drops, and ``--update`` writes a better one down. Linux only (mutmut
forks); on Windows, ``bash scripts/mutation.sh <group>`` runs it in WSL.

    python scripts/mutation.py run charging            # mutate, test, score, check
    python scripts/mutation.py run charging --update   # ... and lower nothing, raise what rose
    python scripts/mutation.py groups                  # list the groups

``run`` rewrites ``pyproject.toml`` and fills ``mutants/``: run it in a
throwaway copy (CI's checkout, or the WSL copy ``mutation.sh`` makes), never in
your working tree.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "scripts" / "mutation_baseline.json"
_PKG = "custom_components/bavariandata"

# What is mutated, by CI job. Formatting (``history/export.py``), network
# (``history/geocoding.py``) and the two modules that import Home Assistant
# (``history/store.py``, ``history/backfill.py``) are left out: a mutated
# string there is noise, and the HA ones run only in tests_ha/.
GROUPS: dict[str, tuple[str, ...]] = {
    "charging-records": tuple(
        f"{_PKG}/history/{name}.py"
        for name in (
            "sessions",
            "plug_in",
            "held_energy",
            "silent_draw",
            "meter_reading",
            "meter_rate",
            "pricing",
            "energy_mix",
            "stations",
            "cardata_history",
        )
    ),
    "history": tuple(
        f"{_PKG}/history/{name}.py"
        for name in (
            "models",
            "health",
            "efficiency",
            "weather_consumption",
            "fuel",
            "obfcm",
            "odometer",
            "summary",
            "stats",
        )
    ),
    "charging": tuple(
        f"{_PKG}/{name}.py"
        for name in (
            "vehicle_charging",
            "charging_restart",
            "charging_plug_in",
            "charging_house",
            "soc_tracking",
        )
    ),
    "trips": (
        *(
            f"{_PKG}/history/{name}.py"
            for name in ("trips", "trip_builder", "classify", "impossible_trips")
        ),
        *(
            f"{_PKG}/{name}.py"
            for name in (
                "vehicle_trips",
                "trip_gps",
                "trip_readings",
                "trip_recorder",
                "trip_restart",
            )
        ),
    ),
}

# Tests that cannot pass on mutmut's copy of the tree: it measures the shipped
# files' size, and mutmut's rewritten copies are larger by design.
DESELECT = ("tests/test_review_guards.py::test_shipped_payload_stays_small",)

# Test files left out of mutation runs, for time. mutmut runs, for each mutant,
# every test that reached the mutated function, and the fuzzers reach nearly
# all of the engines: with them, one charging mutant took 13 s and the groups a
# day. They hunt crashes and broken invariants in random input, which a planted
# off-by-one rarely trips, and they still run on every change in CI. The others
# test tooling (traces, prove_fix) or code no group mutates (the configurator).
IGNORE = (
    "tests/test_coordinator_robustness.py",
    "tests/test_trace.py",
    "tests/test_prove_fix.py",
    "tests/test_configurator.py",
)

# mutmut copies only what it mutates and what it is told to; the tests read
# files from all over the repository, so it gets everything but these.
_NOT_COPIED = {
    ".git",
    "mutants",
    "tests",
    "node_modules",
    ".venv",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".coverage",
    "coverage.json",
}

# "  custom_components.bavariandata.history.pricing.x_fixed_cost__mutmut_3: killed"
# "  ....pricing.xǁCostAccumulatorǁadd__mutmut_1: survived"
_RESULT = re.compile(r"^\s*(?P<module>[\w.]+?)\.x(?:_|ǁ)\S*__mutmut_\d+: (?P<status>.+?)\s*$")
CAUGHT = frozenset({"killed", "timeout"})
MISSED = frozenset({"survived", "no tests"})


def config(paths: tuple[str, ...], root: Path = ROOT, also_deselect: tuple[str, ...] = ()) -> str:
    """The ``[tool.mutmut]`` table for one group."""

    copy = sorted(
        entry.name + ("/" if entry.is_dir() else "")
        for entry in root.iterdir()
        if entry.name not in _NOT_COPIED and not entry.name.startswith(".pytest")
    )
    pytest_args = [arg for test in (*DESELECT, *also_deselect) for arg in ("--deselect", test)]
    pytest_args += [f"--ignore={path}" for path in IGNORE]
    return "\n".join(
        (
            "",
            "[tool.mutmut]",
            # Each mutant forks from a clean process that has only imported the
            # tests. The default ("fork") forks from mutmut's main process after
            # its forced-fail pass, and the harness state that pass leaves
            # broken failed every engine mutant: vehicle_trips read 100 %, 49 %
            # in truth, and a mutant that only changed a log message "killed".
            'process_isolation = "forkserver"',
            f"source_paths = {json.dumps(list(paths))}",
            f"also_copy = {json.dumps(copy)}",
            'pytest_add_cli_args_test_selection = ["tests/"]',
            f"pytest_add_cli_args = {json.dumps([*pytest_args, '-p', 'no:cacheprovider'])}",
            "",
        )
    )


def scores(results: str) -> dict[str, dict[str, int]]:
    """Caught and total mutants per module, from ``mutmut results --all true``."""

    tally: dict[str, Counter[str]] = defaultdict(Counter)
    for line in results.splitlines():
        match = _RESULT.match(line)
        if match:
            tally[match["module"]][match["status"]] += 1
    out = {}
    for module, counts in sorted(tally.items()):
        caught = sum(counts[status] for status in CAUGHT)
        total = caught + sum(counts[status] for status in MISSED)
        if total:
            out[module] = {"caught": caught, "total": total}
    return out


def _broken_on_copy() -> tuple[str, ...]:
    """The tests that fail on mutmut's copy of the tree, with no mutant active."""

    args = [arg for test in DESELECT for arg in ("--deselect", test)]
    args += [f"--ignore={path}" for path in IGNORE]
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", *args],
        cwd=ROOT / "mutants",
        capture_output=True,
        text=True,
        check=False,
    )
    return failed_tests(run.stdout)


def failed_tests(output: str) -> tuple[str, ...]:
    """Node ids of the tests pytest's short summary reports as failed or in error."""

    found = re.findall(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$", output, re.MULTILINE)
    return tuple(sorted(set(found)))


def score(entry: dict[str, int]) -> float:
    return round(entry["caught"] / entry["total"], 4)


def compare(
    now: dict[str, dict[str, int]], baseline: dict[str, float]
) -> tuple[list[str], list[str]]:
    """(modules whose score dropped, modules whose score rose), as report lines."""

    worse, better = [], []
    for module, entry in now.items():
        was = baseline.get(module)
        is_ = score(entry)
        line = f"{module}: {is_:.1%} ({entry['caught']}/{entry['total']}), baseline " + (
            "none" if was is None else f"{was:.1%}"
        )
        if was is not None and is_ < was:
            worse.append(line)
        elif was is None or is_ > was:
            better.append(line)
    return worse, better


def _run(group: str, update: bool, children: int) -> int:
    paths = GROUPS[group]
    if (ROOT / ".git").exists() and not os.environ.get("CI"):
        print("refusing to rewrite pyproject.toml in a git checkout; use scripts/mutation.sh")
        return 2
    pyproject = ROOT / "pyproject.toml"
    original = pyproject.read_text(encoding="utf-8").split("\n[tool.mutmut]")[0]
    pyproject.write_text(original + config(paths), encoding="utf-8")

    mutate = ["mutmut", "run", "--max-children", str(children)]
    if subprocess.run(mutate, cwd=ROOT, check=False).returncode != 0:
        # mutmut stops when a test fails on its copy with no mutant active.
        # The tests pass on the real tree, so such a test is reading the
        # source mutmut rewrote (static checks over the integration's files):
        # leave it out of this run, say so, and go again.
        broken = _broken_on_copy()
        if not broken:
            raise SystemExit("mutmut failed, and no test fails on its copy: see its output above")
        print("Left out, as they read the source mutmut rewrites:\n  " + "\n  ".join(broken))
        pyproject.write_text(original + config(paths, also_deselect=broken), encoding="utf-8")
        shutil.rmtree(ROOT / "mutants")  # start over, rather than from the failed run's state
        subprocess.run(mutate, cwd=ROOT, check=True)
    results = subprocess.run(
        ["mutmut", "results", "--all", "true"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    now = scores(results)
    (ROOT / f"mutation-{group}.json").write_text(json.dumps(now, indent=2) + "\n", encoding="utf-8")
    survivors = [line.strip() for line in results.splitlines() if line.endswith(": survived")]
    (ROOT / f"mutation-{group}-survivors.txt").write_text(
        "\n".join(survivors) + "\n", encoding="utf-8"
    )

    baseline: dict[str, float] = json.loads(BASELINE.read_text(encoding="utf-8"))
    worse, better = compare(now, baseline)
    for line in sorted(f"{m}: {score(e):.1%} ({e['caught']}/{e['total']})" for m, e in now.items()):
        print(line)
    if update and better:
        # Only upwards: a score that dropped stays as it was, and fails below.
        baseline.update(
            {
                module: score(entry)
                for module, entry in now.items()
                if module not in baseline or score(entry) > baseline[module]
            }
        )
        BASELINE.write_text(
            json.dumps(dict(sorted(baseline.items())), indent=2) + "\n", encoding="utf-8"
        )
        print(f"baseline written: {BASELINE}")
    if worse:
        print("\nScore dropped -- a test no longer notices a wrong answer:")
        print("\n".join(worse))
        print(f"See mutation-{group}-survivors.txt and `mutmut show <name>` for what survived.")
        return 1
    if better and not update:
        print("\nScore rose; lock it in with --update:\n" + "\n".join(better))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="mutate one group, test it, score it, check the baseline")
    run.add_argument("group", choices=sorted(GROUPS))
    run.add_argument("--update", action="store_true", help="write a risen score into the baseline")
    run.add_argument("--children", type=int, default=os.cpu_count() or 2)
    sub.add_parser("groups", help="list the groups and what each mutates")
    args = parser.parse_args(argv)
    if args.command == "groups":
        for name, paths in GROUPS.items():
            print(name)
            for path in paths:
                print(f"  {path}")
        return 0
    return _run(args.group, args.update, args.children)


if __name__ == "__main__":
    sys.exit(main())
