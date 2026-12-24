"""Turns something that happened to a PR into the write that puts it on the doNext board right away,
instead of waiting for the next 15-minute sync.

Today it knows one event: a Claude session opened a PR. It prints the artifact's slug and the
db_write ops that create the PR's card, linked to the session that opened it. The caller sends the
ops in one db_write. The write only creates the card: if a card for this PR exists already, the
write is refused, and that means the PR is on the board. The next sync takes the card from there,
and folds it into the session's own card when that session already has one.

Usage:
  pr_event.py opened <pr-url> [--session local_<uuid>] [--session-title <title>]
"""

import argparse
import json
from pathlib import Path

import sync_prs

CONFIG = Path.home() / ".claude" / "donext.json"


def opened_card(pr_url: str, session_id: str | None, session_title: str | None) -> tuple[str, dict]:
    match = sync_prs.PR_URL.match(pr_url)
    if not match:
        raise SystemExit(f"Not a GitHub PR link: {pr_url}")
    pr = sync_prs.fetch_linked_prs({match.groups()}).get(match.groups())
    if not pr:
        raise SystemExit(f"GitHub didn't return {pr_url}")

    card = sync_prs.pr_card(pr)
    card["evidence"] = "Opened by Claude in a session"
    if session_id:
        card["links"].append({"label": session_title or "Claude session", "url": f"claude://claude.ai/epitaxy/{session_id}"})
    return f"pr-{pr['repo']}-{pr['number']}", card


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("event", choices=["opened"])
    parser.add_argument("pr_url")
    parser.add_argument("--session")
    parser.add_argument("--session-title")
    args = parser.parse_args()

    sync_prs.load_settings(None)
    card_id, card = opened_card(args.pr_url.rstrip("/"), args.session, args.session_title)
    artifact_url = json.loads(CONFIG.read_text())["artifactUrl"]
    print(json.dumps({"slug": artifact_url, "ops": [{"op": "set", "path": f"items/{card_id}", "data": card}]}, indent=1))


if __name__ == "__main__":
    main()
