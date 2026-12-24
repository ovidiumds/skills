"""Refuses new or changed cards that link a PR or a Sentry issue already on another open card.

A card can hold many PRs (a stack, the DS and PD halves of one change) and many Sentry issues, but a
given PR or Sentry issue lives on one card only, so the board never shows the same work twice. Run
this before any db_write that creates a card or adds links to one. It exits 1 and explains which card
already holds each one; add it to that card instead.

Usage:
  card_check.py <items> <ops.json>
    <items>     the board's cards: a folder of items/<id>.json (the sync's), or the file db_query
                with as_file saved for the items collection
    <ops.json>  the db_write ops about to be sent (only "set", "merge" and "update" on items/ count)
"""

import json
import re
import sys
from pathlib import Path

PR_URL = re.compile(r"^https://github\.com/[^/]+/[^/]+/pull/\d+")
SENTRY_ISSUE_URL = re.compile(r"^https://[a-z0-9-]+\.sentry\.io/issues/([^/?#]+)", re.IGNORECASE)
CLOSED = ("done", "archived", "dropped")


def read_cards(source: Path) -> dict[str, dict]:
    if source.is_dir():
        cards = {}
        for path in source.glob("*.json"):
            body = json.loads(path.read_text())
            cards[path.stem] = body.get("data", body)
        return cards
    cards = {}
    for line in source.read_text().splitlines():
        start = line.find("{")
        if start < 0:
            continue
        try:
            row = json.loads(line[start:])
        except json.JSONDecodeError:
            continue
        if "id" in row and isinstance(row.get("data"), dict):
            cards[row["id"]] = row["data"]
    return cards


def anchor(url: str) -> str | None:
    """Returns what a link is about when it must live on one card: a PR's URL, or a Sentry issue's id."""
    if match := PR_URL.match(url):
        return match.group(0)
    if match := SENTRY_ISSUE_URL.match(url):
        return f"Sentry issue {match.group(1).upper()}"
    return None


def anchors(card: dict) -> set[str]:
    return {found for link in card.get("links") or [] if (found := anchor(link.get("url") or ""))}


def conflicts(cards: dict[str, dict], ops: list[dict]) -> list[str]:
    board = {card_id: card for card_id, card in cards.items() if card.get("status") not in CLOSED and not card.get("mergedInto")}
    written = set()
    for op in ops:
        if op.get("op") in ("set", "merge", "update") and op.get("path", "").startswith("items/"):
            card_id = op["path"].split("/", 1)[1]
            written.add(card_id)
            board[card_id] = op["data"] if op["op"] == "set" else {**board.get(card_id, {}), **op["data"]}

    holders: dict[str, str] = {}
    problems = []
    for card_id, card in board.items():
        if card.get("status") in CLOSED or card.get("mergedInto"):
            continue
        for found in sorted(anchors(card)):
            other = holders.setdefault(found, card_id)
            if other != card_id and written & {card_id, other}:
                title = board[other].get("title") or other
                what = found if found.startswith("Sentry") else f"PR {found}"
                problems.append(f"{what} is already on the card \"{title}\" ({other}), so {card_id} can't link it too. "
                                f"A PR or Sentry issue lives on one card: add what you wanted to {other} instead, or take it off that card first.")
    return problems


def main() -> None:
    cards = read_cards(Path(sys.argv[1]))
    ops = json.loads(Path(sys.argv[2]).read_text())
    problems = conflicts(cards, ops if isinstance(ops, list) else ops.get("ops", []))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        sys.exit(1)
    print("OK: every PR and Sentry issue is on one card.")


if __name__ == "__main__":
    main()
