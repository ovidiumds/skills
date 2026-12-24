"""Keeps the owner's open Notion missions, bugs and tasks on the doNext board between plans.

It reads the items saved by `page_data.py load <dir>`, asks Notion for the owner's open rows (through
`notion_rows.py`, so it doesn't use the connector's shared query quota) and prints JSON with:
- new_items: a card for each open row no card links to yet, so every one of them is on the board;
- patches: `notionRow` on a card that links exactly one open row, and cards whose row is no longer open
  for the owner ticked off, unless the card also links a PR that is still open: then the PR decides.

Usage: sync_notion.py <items dir>. Exits with an error, writing nothing, when Notion can't be read.
"""

import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import notion_rows

PAGE_ID = re.compile(r"([0-9a-f]{32})")
OPEN_PR_STATES = ("open", "draft")

# What each status asks of the owner; planning rewrites the step once it knows the mission better.
NEXT_STEP = {
    "Not started": "Decide whether it starts this cycle; if not, leave it in the backlog.",
    "In progress": "Ship the next piece of it.",
    "In review": "Get the review done and ship it.",
}


def page_ids(text: str) -> set[str]:
    return set(PAGE_ID.findall((text or "").replace("-", "")))


def card(row: dict, kind: str) -> dict:
    """A card for an open row the board doesn't show yet. Work already started goes to Ship, the rest to the backlog."""
    started = row["status"] in ("In progress", "In review")
    return {
        "title": row["title"],
        "action": NEXT_STEP.get(row["status"], "Take the next step on it."),
        "category": "ship",
        "lane": "ship" if started else "later",
        "links": [{"label": f"Notion {kind[:-1]}", "url": row["url"]}],
        "notionRow": row["id"].replace("-", ""),
        "status": "open",
        "firstSeen": date.today().isoformat(),
        "evidence": f"Open {kind[:-1]} of mine in Notion ({row['status']}) that no card showed yet",
    }


def main(items_dir: str) -> None:
    items = {path.stem: json.loads(path.read_text()) for path in Path(items_dir).glob("*.json")}
    items = {doc_id: body.get("data", body) for doc_id, body in items.items()}

    open_rows = {kind: notion_rows.open_rows(kind) for kind in notion_rows.SOURCES}
    open_ids = {row["id"].replace("-", "") for rows in open_rows.values() for row in rows}

    # Any card counts, whatever its status: a mission the owner dropped or ticked off stays as they left it.
    on_cards = {page_id for item in items.values() for link in item.get("links") or [] for page_id in page_ids(link.get("url"))}
    on_cards |= {item["notionRow"] for item in items.values() if item.get("notionRow")}

    new_items = {
        f"notion-{row['id'].replace('-', '')}": card(row, kind)
        for kind, rows in open_rows.items()
        for row in rows
        if row["id"].replace("-", "") not in on_cards
    }

    patches = {}
    # A card that already links an open row learns which row it carries, so it's ticked off when the row closes.
    for doc_id, item in items.items():
        if item.get("status") == "open" and not item.get("notionRow"):
            linked = [page_id for link in item.get("links") or [] for page_id in page_ids(link.get("url")) if page_id in open_ids]
            if len(linked) == 1:
                patches[doc_id] = {"notionRow": linked[0]}

    for doc_id, item in items.items():
        row_id = item.get("notionRow")
        if item.get("status") != "open" or item.get("keepOpen") or not row_id or row_id in open_ids:
            continue
        if any(link.get("state") in OPEN_PR_STATES for link in item.get("links") or []):
            continue
        patches[doc_id] = {"status": "done", "doneOn": date.today().isoformat(), "doneAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "doneBy": "sync", "evidence": "No longer open for me in Notion"}

    print(json.dumps({"new_items": new_items, "patches": patches}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
