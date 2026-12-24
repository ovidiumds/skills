"""Refreshes the Claude sessions shown on doNext.

Takes the JSON array that `list_sessions` returns, the page's current `lists/sessions`
document, and the items saved by `page_data.py load <dir>`. Prints the new
`lists/sessions` document plus patches for items whose session links changed, so every
session shows the exact title and deep link Claude Desktop uses.

Recommendations (archive, park, decide, keep) are judgment calls, so they carry over from
the current list; a session seen for the first time starts as "keep".
"""

import glob
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SESSION_ID = re.compile(r"(local_[0-9a-f-]{36})")
SESSION_STORE = os.path.expanduser("~/Library/Application Support/Claude/claude-code-sessions")
BACKGROUND_TITLES = {"doNext: sync PR state", "Today page: sync PR state", "doNext sync"}  # the 15-minute sync's own runs, not his work


def session_entry(session: dict, previous: dict) -> dict:
    return {
        "id": session["sessionId"],
        "title": session["title"],
        "link": session.get("link") or f"claude://claude.ai/epitaxy/{session['sessionId']}",
        "lastActivityAt": session.get("lastActivityAt"),
        "group": (session.get("group") or {}).get("name"),
        "pinned": bool(session.get("pinned")),
        "prNumber": previous.get("prNumber", session.get("prNumber")),
        "prState": previous.get("prState", session.get("prState")),
        "rec": previous.get("rec", "keep"),
        "reason": previous.get("reason", ""),
    }


def own_prs_by_session() -> dict[str, dict[str, str]]:
    """Maps each session to the PRs it opened, with the state the Claude app last saw them in."""
    by_session: dict[str, dict[str, str]] = {}
    for path in glob.glob(SESSION_STORE + "/*/*/local_*.json"):
        session = json.loads(Path(path).read_text())
        for pr in session.get("prs") or []:
            if pr.get("own") and pr.get("url"):
                by_session.setdefault(session["sessionId"], {})[pr["url"].rstrip("/")] = (pr.get("state") or "").lower()
    return by_session


def sessions_to_archive(api_sessions: list[dict], items: list[dict]) -> list[dict]:
    """Picks the sessions whose work is finished: every card that links one is done, and every PR
    it opened or its cards show is merged or closed, with at least one merged.

    A session stays open while it is working, waits on the owner, failed or is pinned, while it
    still has an open PR, and when the owner used it after the day its cards closed."""
    pr_states: dict[str, str] = {}
    cards_by_session: dict[str, list[dict]] = {}
    for item in items:
        if item.get("status") == "archived":
            continue
        for link in item.get("links") or []:
            url = link.get("url", "").rstrip("/")
            if "/pull/" in url and link.get("state"):
                pr_states[url] = link["state"]
            if match := SESSION_ID.search(url):
                cards_by_session.setdefault(match.group(1), []).append(item)

    own_prs = own_prs_by_session()
    picked = []
    for session in api_sessions:
        session_id = session["sessionId"]
        cards = cards_by_session.get(session_id, [])
        is_idle = not session.get("isRunning") and session.get("state") in ("idle", "unread") and not session.get("pinned")
        if not cards or not is_idle or any(card.get("status") != "done" for card in cards):
            continue
        has_open_pr = session.get("prState") == "OPEN"
        used_after_done = (session.get("lastActivityAt") or "")[:10] > max(card.get("doneOn") or "" for card in cards)
        if has_open_pr or used_after_done:
            continue

        prs = {url: pr_states.get(url, state) for url, state in own_prs.get(session_id, {}).items()}
        for card in cards:
            prs.update({url: state for url, state in pr_states.items() if any(l.get("url", "").rstrip("/") == url for l in card.get("links") or [])})
        is_shipped = prs and all(state in ("merged", "closed") for state in prs.values()) and "merged" in prs.values()
        if is_shipped:
            picked.append({"id": session_id, "title": session["title"], "cards": [card["id"] for card in cards]})
    return picked


def sessions_by_own_pr() -> dict[str, list[str]]:
    """Maps each PR url to the sessions that opened it, as the Claude app records them.

    `own` marks the PRs a session opened, not the ones it only read or mentioned."""
    by_pr: dict[str, list[str]] = {}
    for path in glob.glob(SESSION_STORE + "/*/*/local_*.json"):
        session = json.loads(Path(path).read_text())
        for pr in session.get("prs") or []:
            if pr.get("own") and pr.get("url"):
                by_pr.setdefault(pr["url"].rstrip("/"), []).append(session["sessionId"])
    return by_pr


def main(api_path: str, current_list_path: str, items_dir: str) -> None:
    api_sessions = [
        s for s in json.loads(Path(api_path).read_text())
        if not s.get("isArchived") and s.get("title") not in BACKGROUND_TITLES
    ]
    current = json.loads(Path(current_list_path).read_text()) if Path(current_list_path).exists() else {}
    previous_by_id = {entry["id"]: entry for entry in current.get("items", [])}

    entries = [session_entry(s, previous_by_id.get(s["sessionId"], {})) for s in api_sessions]
    by_id = {entry["id"]: entry for entry in entries}

    own_sessions = sessions_by_own_pr()

    patches = {}
    items = []
    for path in Path(items_dir).glob("*.json"):
        item = json.loads(path.read_text())
        item = {"id": path.stem, **item.get("data", item)}
        items.append(item)
        links = item.get("links") or []
        new_links = []
        for link in links:
            match = SESSION_ID.search(link.get("url", "")) if link.get("url", "").startswith("claude://") else None
            session = by_id.get(match.group(1)) if match else None
            if session:
                link = {**link, "url": session["link"], "label": session["title"]}
            new_links.append(link)

        if item.get("status") not in ("archived", "dropped"):
            linked = {m.group(1) for link in new_links if (m := SESSION_ID.search(link.get("url", "")))}
            for link in list(new_links):
                for session_id in own_sessions.get(link.get("url", "").rstrip("/"), []):
                    session = by_id.get(session_id)
                    if session and session_id not in linked:
                        new_links.append({"label": session["title"], "url": session["link"]})
                        linked.add(session_id)
        if new_links != links:
            patches[path.stem] = {"links": new_links}

    document = {"items": entries, "syncedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    print(json.dumps({"list": document, "patches": patches, "archive": sessions_to_archive(api_sessions, items)}, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
