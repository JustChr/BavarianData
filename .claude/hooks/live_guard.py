"""Guard the maintainer's live Home Assistant against two irreversible calls.

The live instance is the only real car anything is tested on, and it carries
its owner's history. Two rules hold there:

* **A restart needs Chris's explicit word in his latest message.** A restart
  mid-charge or mid-trip is itself a test event; it is his to schedule. So a
  call to ``homeassistant.restart`` (REST, websocket or the ``ha`` CLI) asks.
* **The live config entry is never removed** (and so never re-added): that
  throws away stored history the integration can't rebuild. A delete of a
  config entry is refused outright.

Only calls written into the command line are seen; a script file that makes
the call is not. The rules stay in memory for that reason too.
"""

from __future__ import annotations

import re
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

from _common import allow, ask, deny, payload, shell_command  # noqa: E402

RESTART = re.compile(
    r"services/homeassistant/restart"  # REST
    r"|[\"']service[\"']\s*:\s*[\"']restart[\"']"  # websocket call_service
    r"|homeassistant\.restart"
    r"|\bha\s+core\s+restart\b",
    re.IGNORECASE,
)
WS_ENTRY_DELETE = re.compile(r"config_entries/delete", re.IGNORECASE)
REST_ENTRY = re.compile(r"config/config_entries/entry/", re.IGNORECASE)
# curl -X DELETE / --request DELETE, requests.delete(, method="DELETE"
DELETE_METHOD = re.compile(r"\bDELETE\b|\.delete\(", re.IGNORECASE)


def verdict(command: str) -> str | None:
    """``"deny"``, ``"ask"`` or None for a command line."""

    if WS_ENTRY_DELETE.search(command) or (
        REST_ENTRY.search(command) and DELETE_METHOD.search(command)
    ):
        return "deny"
    if RESTART.search(command):
        return "ask"
    return None


def main() -> None:
    command = shell_command(payload())
    match verdict(command):
        case "deny":
            deny(
                "This deletes a Home Assistant config entry. The live BavarianData entry is never "
                "removed or re-added (its stored history can't be rebuilt). If Chris wants it "
                "gone, he does it himself."
            )
        case "ask":
            ask(
                "This restarts the live Home Assistant. A restart needs Chris's explicit word in "
                "his latest message; without it, stop and ask him."
            )
    allow()


if __name__ == "__main__":
    main()
