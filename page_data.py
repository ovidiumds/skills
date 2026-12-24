"""Moves doNext's data between the page's database and local files for the 15-minute sync.

The artifact tools answer in the conversation, not in files, so `load` picks their answers
out of this session's own log. `writes` compares what the sync found with what the page
already has and prints only the changes, so a run never has to write out a whole list.

Usage:
  page_data.py load <dir>     write every answer read so far in this session to <dir>:
                              settings.json, status.json, items/<id>.json, current.json (sessions),
                              lists.json, day.json, requests.json, api.json (sessions), events.json
  page_data.py hours <dir>    print {"skip": bool, "setSchedule": null | {cron, start, end}}:
                              skip the run after the last refresh hour, and the schedule the
                              hours in Settings need when it differs from the one in place
  page_data.py writes <dir>   print the db_write ops, from gh.json and notion.json (patches and new cards), asks.json, sessions.json, calendar.json
                              and extra.json ({item id: fields}) when they exist
"""

import glob
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

import card_check

DOCUMENTS = re.compile(r"<(untrusted-document-\w+)>\n(.*?)\n</\1>", re.S)
ARTIFACT_DB = re.compile(r"=== BEGIN ARTIFACT DB (\w+)[^\n]*===\n(.*?)\n=== END ARTIFACT DB \1 ===", re.S)
SAVED_TO_FILE = re.compile(r"Full output saved to: (\S+)")
CLOCK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DELETE = {"__delete__": True}
LAST_REFRESH_GRACE_MINUTES = 14  # runs start a few minutes after their slot
JUST_REFRESHED_MINUTES = 20


def minutes(hhmm: str) -> int:
    hours, mins = hhmm.split(":")
    return int(hours) * 60 + int(mins)


def texts(content: Any) -> Iterator[str]:
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for part in content:
            yield from texts(part)
    elif isinstance(content, dict):
        yield from texts(content.get("text", content.get("content", "")))


def answers(session_log: str) -> Iterator[tuple]:
    """Every tool call in the session with its answer, in order: (tool name, input, text)."""
    calls = {}
    for line in open(session_log):
        content = (json.loads(line).get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                calls[block["id"]] = (block["name"], block["input"])
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in calls:
                text = "\n".join(texts(block.get("content")))
                saved = SAVED_TO_FILE.search(text)
                if saved and Path(saved.group(1)).exists():
                    text = "\n".join(texts(json.loads(raw) if (raw := Path(saved.group(1)).read_text()).startswith('[{"type"') else raw))
                yield (*calls[block["tool_use_id"]], text)


def documents(text: str) -> List[Dict[str, Any]]:
    blocks = [*DOCUMENTS.finditer(text), *ARTIFACT_DB.finditer(text)]
    return [json.loads(line) for block in blocks for line in block.group(2).split("\n") if line.strip()]


def rows(items: Any) -> List[Dict[str, Any]]:
    return items if isinstance(items, list) else list((items or {}).values())


def load(folder: Path) -> None:
    session_log = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{os.environ['CLAUDE_CODE_SESSION_ID']}.jsonl"))[0]
    collections: Dict[str, Dict[str, Dict[str, Any]]] = {}

    for tool, asked, text in answers(session_log):
        name = tool.split("__")[-1]
        # Command-line runs (the doNext app's Plan my day) have one ArtifactData tool, whose get answers with the document itself.
        if name == "ArtifactData":
            name = "db_" + asked.get("action", "")
            if name == "db_get":
                found = documents(text)
                if found:
                    collections.setdefault(asked["collection"], {})[asked["doc_id"]] = found[0]
                continue
        if name in ("db_list", "db_query"):
            found = collections.setdefault(asked["collection"], {})
            if name == "db_query":
                found.clear()
            found.update({doc["id"]: doc for doc in documents(text)})
        elif name == "db_get" and '"exists":true' in text.replace(" ", ""):
            collection, doc_id = asked["path"].split("/", 1)
            summary = json.loads(text[text.index("{"):text.index("\n", text.index("{"))])
            data = documents(text)[0]
            collections.setdefault(collection, {})[doc_id] = {"id": doc_id, "version": summary["version"], "data": data}
        elif name == "list_sessions" and "[" in text:
            (folder / "api.json").write_text(text[text.index("["):text.rindex("]") + 1])
        elif name == "list_events" and "calendarId" in asked and '"events"' in text:
            (folder / "events.json").write_text(text[text.index("{"):text.rindex("}") + 1])

    config, lists = collections.get("config", {}), collections.get("lists", {})
    data = lambda doc: (doc or {}).get("data", {})
    save = lambda name, value: (folder / name).write_text(json.dumps(value))
    save("settings.json", data(config.get("settings")))
    save("status.json", {"version": config.get("status", {}).get("version"), "data": data(config.get("status"))})
    save("lists.json", {key: lists.get(key) for key in ("prs", "reviews", "sessions")})
    save("current.json", {"items": rows(data(lists.get("sessions")).get("items"))})
    save("requests.json", list(collections.get("requests", {}).values()))
    (folder / "items").mkdir(exist_ok=True)
    for doc_id, doc in collections.get("items", {}).items():
        save(f"items/{doc_id}.json", doc)
    today = collections.get("days", {}).get(date.today().isoformat())
    if today:
        save("today.json", today)
        save("day.json", today["data"])
    print(json.dumps({
        "items": len(collections.get("items", {})), "lists": sorted(lists), "today": bool(today), "settings": "settings" in config,
        "newRequests": [doc for doc in collections.get("requests", {}).values()],
        "calendarDue": calendar_due(today["data"]) if today else False,
        **asks_due(data(config.get("status"))),
    }))


def age_minutes(moment: Optional[str]) -> float:
    if not moment:
        return float("inf")
    return (datetime.now(timezone.utc) - datetime.fromisoformat(moment.replace("Z", "+00:00"))).total_seconds() / 60


def asks_due(status: Dict[str, Any]) -> Dict[str, Any]:
    """Whether the hourly look for new asks is due, and since when to look: the last look, else the last full collect."""
    last = (status.get("asks") or {}).get("checkedAt")
    collected = [(status.get(source) or {}).get("collectedAt") for source in ("slack", "gmail", "notionInbox")]
    since = last or min((moment for moment in collected if moment), default=None) or datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    return {"asksDue": age_minutes(last) > 55, "asksSince": since}


def calendar_due(day: Dict[str, Any]) -> bool:
    return age_minutes(day.get("calendarSyncedAt")) > 25


def hours(folder: Path) -> None:
    wanted = {"start": "10:00", "end": "19:30", **(read(folder, "settings.json").get("sync") or {})}
    wanted = {"start": wanted["start"], "end": wanted["end"]}
    applied = read(folder, "status.json")["data"].get("sync")
    valid = all(CLOCK.match(str(clock)) for clock in wanted.values()) and minutes(wanted["start"]) < minutes(wanted["end"])
    if not valid:
        return print(json.dumps({"skip": False, "setSchedule": None}))

    last_hour = (minutes(wanted["end"]) - 1) // 60 if wanted["end"].endswith(":00") else minutes(wanted["end"]) // 60
    cron = f"*/15 {minutes(wanted['start']) // 60}-{last_hour} * * 1-5"
    prs = (read(folder, "lists.json").get("prs") or {}).get("data", {})
    now = datetime.now().hour * 60 + datetime.now().minute
    after_last_refresh = now > minutes(wanted["end"]) + LAST_REFRESH_GRACE_MINUTES
    print(json.dumps({
        "skip": after_last_refresh and age_minutes(prs.get("syncedAt")) < JUST_REFRESHED_MINUTES,
        "setSchedule": None if applied == wanted else {"cron": cron, **wanted},
    }))


def read(folder: Path, name: str) -> Any:
    path = folder / name
    return json.loads(path.read_text()) if path.exists() and path.stat().st_size else {}


def changes(old: Any, new: Dict[str, Any]) -> Dict[str, Any]:
    """The fields to merge into `old` to get `new`, with a delete for each field that went away."""
    if not isinstance(old, dict):
        return new
    patch = {key: DELETE for key in old if key not in new}
    for key, value in new.items():
        if key in old and old[key] == value:
            continue
        patch[key] = changes(old[key], value) if isinstance(value, dict) and isinstance(old.get(key), dict) else value
    return patch


def row_key(list_name: str, row: Dict[str, Any]) -> str:
    return row["id"] if list_name == "sessions" else f"{row['repo']}-{row['number']}"


def list_write(list_name: str, page_doc: Optional[Dict[str, Any]], found: Dict[str, Any]) -> Dict[str, Any]:
    path = f"lists/{list_name}"
    document = {**found, "items": {row_key(list_name, row): row for row in found["items"]}}
    stored_by_id = page_doc and isinstance(page_doc["data"].get("items"), dict)
    if not stored_by_id:  # a list from before 2.16.0, or none yet
        return {"op": "set", "path": path, "data": document, **({"ifVersion": page_doc["version"]} if page_doc else {})}
    return {"op": "update", "path": path, "ifVersion": page_doc["version"], "data": changes(page_doc["data"], document)}


def writes(folder: Path) -> None:
    github, sessions, notion = read(folder, "gh.json"), read(folder, "sessions.json"), read(folder, "notion.json")
    lists, now = read(folder, "lists.json"), datetime.now().astimezone().isoformat(timespec="seconds")
    ops = []

    patches: Dict[str, Dict[str, Any]] = {}
    for source in (github.get("patches", {}), notion.get("patches", {}), read(folder, "extra.json"), sessions.get("patches", {})):
        for item_id, fields in source.items():
            patches.setdefault(item_id, {}).update(fields)
    for item_id, fields in patches.items():
        version = read(folder, f"items/{item_id}.json")["version"]
        ops.append({"op": "update", "path": f"items/{item_id}", "ifVersion": version, "data": fields})

    new_cards = {**github.get("new_items", {}), **notion.get("new_items", {}), **read(folder, "asks.json").get("new_items", {})}
    board = card_check.read_cards(folder / "items")
    for item_id, card in new_cards.items():
        op = {"op": "set", "path": f"items/{item_id}", "data": card}
        refused = card_check.conflicts(board, [op])
        if refused:
            print("\n".join(refused), file=sys.stderr)
            continue
        ops.append(op)

    if (folder / "asks.json").exists():
        status = read(folder, "status.json")
        ops.append({"op": "update", "path": "config/status", "ifVersion": status["version"], "data": {"asks": {"checkedAt": now}}})

    if sessions:
        ops.append(list_write("sessions", lists.get("sessions"), sessions["list"]))
    if github.get("open_pr_list") is not None:
        ops.append(list_write("prs", lists.get("prs"), {"items": github["open_pr_list"], "syncedAt": now}))
    if "reviews" in github:
        ops.append(list_write("reviews", lists.get("reviews"), {"items": github["reviews"], "stacks": github["stacks"], "syncedAt": now}))

    today = read(folder, "today.json")
    if today:
        counts = {"prs": github.get("open_prs"), "sessions": len(sessions["list"]["items"]) if sessions else None}
        fields = {"syncedAt": now, "limits": {name: {"now": count} for name, count in counts.items() if count is not None}}
        if (folder / "calendar.json").exists():
            fields.update({"calendarSyncedAt": now, **read(folder, "calendar.json")})
        ops.append({"op": "update", "path": f"days/{today['id']}", "ifVersion": today["version"], "data": fields})

    print(json.dumps(ops, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    {"load": load, "hours": hours, "writes": writes}[sys.argv[1]](Path(sys.argv[2]))
