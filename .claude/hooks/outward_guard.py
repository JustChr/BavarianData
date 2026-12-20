"""Ask before a GraphQL mutation goes to GitHub.

Posting, closing and commenting are outward-facing: they ask first unless
Chris's request already includes them. The plain ``gh issue comment`` /
``gh pr comment`` / ``gh issue close`` / ``gh pr review`` commands are ``ask``
permission rules in ``.claude/settings.json``. Discussions have no such
command -- replies go through ``gh api graphql`` with ``addDiscussionComment``
-- and the same ``gh api graphql`` reads every thread, so a prefix rule would
ask on each read. This hook asks only when the query is a mutation.
"""

from __future__ import annotations

import re
import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

from _common import allow, ask, payload, shell_command  # noqa: E402

GRAPHQL_MUTATION = re.compile(r"\bgh\s+api\s+graphql\b.*\bmutation\b", re.IGNORECASE | re.DOTALL)


def main() -> None:
    if GRAPHQL_MUTATION.search(shell_command(payload())):
        ask(
            "This sends a GraphQL mutation to GitHub (a post, close or edit others will see). "
            "Outward-facing actions need Chris's go unless his request already included them."
        )
    allow()


if __name__ == "__main__":
    main()
