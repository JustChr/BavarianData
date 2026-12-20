"""The Claude Code hooks in ``.claude/hooks/`` say what their rules say.

Each hook reads a tool call as JSON on stdin and answers on stdout; these tests
run them exactly that way, as Claude Code does, so a hook that stops firing
(as ``guard_generated`` did for ``en-GB.json``, its key spelled with capitals
against a lowercased path) fails here instead of in silence.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"
TRANSLATIONS = ROOT / "custom_components" / "bavariandata" / "translations"


def _run(hook: str, tool_input: dict) -> dict:
    done = subprocess.run(
        [sys.executable, str(HOOKS / hook)],
        input=json.dumps({"tool_input": tool_input}),
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else {}


def _decision(answer: dict) -> str | None:
    return (answer.get("hookSpecificOutput") or {}).get("permissionDecision")


def _module(name: str):
    sys.path.insert(0, str(HOOKS))
    try:
        spec = importlib.util.spec_from_file_location(f"hook_{name}", HOOKS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(HOOKS))


# --- guard_generated ---------------------------------------------------------


@pytest.mark.parametrize(
    "rel",
    [
        "custom_components/bavariandata/catalogue.json",
        "custom_components/bavariandata/descriptor_metadata.py",
        "custom_components/bavariandata/translations/en-GB.json",
        "docs/reference/telematics-fields.md",
    ],
)
def test_a_generated_file_is_refused(rel):
    assert _decision(_run("guard_generated.py", {"file_path": str(ROOT / rel)})) == "deny"


@pytest.mark.parametrize(
    "lang", sorted(p.stem for p in TRANSLATIONS.glob("*.json") if p.stem != "en-GB")
)
def test_every_full_language_file_warns(lang):
    answer = _run("guard_generated.py", {"file_path": str(TRANSLATIONS / f"{lang}.json")})
    assert _decision(answer) is None
    assert "entity" in answer.get("systemMessage", "")


def test_an_ordinary_file_passes_silently():
    path = ROOT / "custom_components" / "bavariandata" / "sensor.py"
    assert _run("guard_generated.py", {"file_path": str(path)}) == {}


# --- pr_body_guard -----------------------------------------------------------


@pytest.mark.parametrize(
    "body", ["Fixes #12", "closes #3", "Resolved: #9", "fix JustChr/BavarianData#5"]
)
def test_a_pr_that_would_close_its_issue_is_refused(body):
    cmd = f"gh pr create --title t --body-file - <<'EOF'\n{body}\nEOF"
    assert _decision(_run("pr_body_guard.py", {"command": cmd})) == "deny"


def test_refs_and_prose_pass():
    cmd = "gh pr create --title t --body 'Refs #12. This fixes the restore; closes the gap.'"
    assert _run("pr_body_guard.py", {"command": cmd}) == {}


def test_a_body_file_on_disk_is_read(tmp_path):
    body = tmp_path / "body.md"
    body.write_text("Fixes #7\n", encoding="utf-8")
    cmd = f'gh pr edit 1 --body-file "{body.as_posix()}"'
    assert _decision(_run("pr_body_guard.py", {"command": cmd})) == "deny"


def test_other_commands_are_not_pr_text():
    assert _run("pr_body_guard.py", {"command": "git commit -m 'Fixes #12'"}) == {}


# --- live_guard --------------------------------------------------------------


@pytest.mark.parametrize(
    "cmd",
    [
        'curl -X POST -H "$AUTH" "$HA_URL/api/services/homeassistant/restart"',
        "ha core restart",
        '{"type": "call_service", "domain": "homeassistant", "service": "restart"}',
    ],
)
def test_a_live_restart_asks(cmd):
    assert _decision(_run("live_guard.py", {"command": cmd})) == "ask"


@pytest.mark.parametrize(
    "cmd",
    [
        'curl -X DELETE "$HA_URL/api/config/config_entries/entry/01ABC"',
        'curl "$HA_URL/api/config/config_entries/entry/01ABC" -X DELETE',
        '{"type": "config_entries/delete", "entry_id": "01ABC"}',
    ],
)
def test_deleting_a_config_entry_is_refused(cmd):
    assert _decision(_run("live_guard.py", {"command": cmd})) == "deny"


def test_reading_the_live_instance_passes():
    cmd = 'curl -s -H "$AUTH" "$HA_URL/api/states/sensor.i5_battery"'
    assert _run("live_guard.py", {"command": cmd}) == {}


# --- outward_guard -----------------------------------------------------------


def test_a_graphql_mutation_asks():
    cmd = "gh api graphql -f query='mutation { addDiscussionComment(input: {}) { clientMutationId } }'"
    assert _decision(_run("outward_guard.py", {"command": cmd})) == "ask"


def test_a_graphql_read_passes():
    cmd = 'gh api graphql -f query=\'{ repository(owner:"o", name:"r") { id } }\''
    assert _run("outward_guard.py", {"command": cmd}) == {}


# --- wiki_publish_guard ------------------------------------------------------


def test_wiki_pages_are_held_only_while_a_beta_is_newest():
    held = _module("wiki_publish_guard").held_pages
    changed = ["docs/wiki/Home.md", "docs/wiki/de/DE-Home.md"]
    assert held("v1.2.0-beta.3", "v1.1.0", changed) == changed
    assert held("v1.2.0", "v1.2.0", changed) == []
    assert held("v1.2.0-beta.3", "v1.1.0", []) == []
    assert held("", "", changed) == []


def test_a_command_without_the_publish_script_passes():
    assert _run("wiki_publish_guard.py", {"command": "git status"}) == {}


# --- lint_touched ------------------------------------------------------------


def test_an_unformatted_test_file_is_flagged(tmp_path):
    # Written inside tests/ so it falls under CI's format check; removed after.
    path = ROOT / "tests" / "_hook_probe_unformatted.py"
    path.write_text("x = {  'a':1 }\n", encoding="utf-8")
    try:
        answer = _run("lint_touched.py", {"file_path": str(path)})
    finally:
        path.unlink()
    assert answer.get("decision") == "block"
    assert "ruff format" in answer.get("reason", "")


def test_the_generated_metadata_is_exempt_from_format():
    path = ROOT / "custom_components" / "bavariandata" / "descriptor_metadata.py"
    assert _run("lint_touched.py", {"file_path": str(path)}) == {}
