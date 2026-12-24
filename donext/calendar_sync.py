"""Brings today's meetings on doNext in line with Google Calendar.

Usage: calendar_sync.py <events.json> <day.json> <now HH:MM> [personal.json]

events.json is what the Calendar connector's list_events returned for today's
primary calendar; day.json is the data of days/<today>. Prints the fields to
merge into days/<today>, or {} when the page already matches the calendar.

Past blocks stay as they were. From now on, every meeting gets its own block,
a meeting that was cancelled or declined loses its block, and the planned
blocks a meeting runs into are cut around it (dropped when under 10 minutes).
personal.json, when given, holds the events of the owner's personal calendars:
each becomes a "Personal" block with its time only, work is cut around it the
same way, and a meeting that overlaps one is marked as a clash.
"""

import json
import sys
from typing import Any, Dict, List, Optional

MIN_BLOCK_MINUTES = 10


def minutes(hhmm: str) -> int:
    hours, mins = hhmm.split(":")
    return int(hours) * 60 + int(mins)


def hhmm(total: int) -> str:
    return f"{total // 60:02d}:{total % 60:02d}"


def local_time(when: Dict[str, Any]) -> Optional[str]:
    """Returns the HH:MM of a timed event's start or end; None for all-day events."""
    date_time = when.get("dateTime")
    return date_time[11:16] if date_time else None


def attends(event: Dict[str, Any]) -> bool:
    if event.get("status") == "cancelled" or event.get("eventType", "DEFAULT") != "DEFAULT":
        return False
    me = next((a for a in event.get("attendees", []) if a.get("self")), None)
    return me is None or me.get("responseStatus") != "declined"


def meetings_from(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    meetings = []
    for event in events:
        start, end = local_time(event.get("start", {})), local_time(event.get("end", {}))
        if not start or not end or not attends(event):
            continue
        meetings.append({
            "id": event["id"],
            "start": start,
            "end": end,
            "title": (event.get("summary") or "Meeting").strip(),
            "url": event.get("htmlLink"),
        })
    return sorted(meetings, key=lambda m: m["start"])


def personal_from(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keeps only when the owner is busy: no title, and nothing marked as free."""
    busy = []
    for event in events:
        start, end = local_time(event.get("start", {})), local_time(event.get("end", {}))
        if not start or not end or event.get("status") == "cancelled" or event.get("transparency") == "transparent":
            continue
        busy.append({"id": event["id"], "start": start, "end": end})
    return sorted(busy, key=lambda p: p["start"])


def overlaps(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return minutes(a["start"]) < minutes(b["end"]) and minutes(b["start"]) < minutes(a["end"])


def is_meeting_block(block: Dict[str, Any], old_meetings: List[Dict[str, Any]]) -> bool:
    """Tells meeting blocks apart from planned work. Blocks written before the
    sync existed carry no `meeting` field, so they match an old meeting by time."""
    if block.get("meeting"):
        return True
    return block.get("serves") == "any" and any(
        m["start"] == block["start"] and m["end"] == block["end"] for m in old_meetings
    )


def cut_around(block: Dict[str, Any], meetings: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    start, end = minutes(block["start"]), minutes(block["end"])
    for meeting in meetings:
        meeting_start, meeting_end = minutes(meeting["start"]), minutes(meeting["end"])
        if meeting_end <= start or meeting_start >= end:
            continue
        if meeting_start <= start:
            start = meeting_end
        else:
            end = meeting_start
    if end - start < MIN_BLOCK_MINUTES:
        return None
    return {**block, "start": hhmm(start), "end": hhmm(end)}


def sync(events: List[Dict[str, Any]], day: Dict[str, Any], now: str, personal_events: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    meetings = meetings_from(events)
    personal = personal_from(personal_events or [])
    old_meetings = day.get("meetings") or []
    old_blocks = day.get("blocks") or []
    now_minutes = minutes(now)

    past = [b for b in old_blocks if minutes(b["end"]) <= now_minutes]
    future = [b for b in old_blocks if minutes(b["end"]) > now_minutes]
    upcoming_meetings = [m for m in meetings if minutes(m["end"]) > now_minutes]

    upcoming_personal = [p for p in personal if minutes(p["end"]) > now_minutes]
    planned_work = [b for b in future if not is_meeting_block(b, old_meetings) and not b.get("personal")]
    kept_work = [b for b in (cut_around(b, upcoming_meetings + upcoming_personal) for b in planned_work) if b]
    meeting_blocks = [
        {"id": f"m-{m['id'][:24]}", "start": m["start"], "end": m["end"], "label": m["title"],
         "kind": "batch", "serves": "any", "meeting": m["id"],
         **({"clash": True} if any(overlaps(m, p) for p in personal) else {})}
        for m in upcoming_meetings
    ]
    personal_blocks = [
        {"id": f"p-{p['id'][:24]}", "start": p["start"], "end": p["end"], "label": "Personal",
         "kind": "personal", "serves": "rest", "personal": True}
        for p in upcoming_personal
    ]
    blocks = past + sorted(kept_work + meeting_blocks + personal_blocks, key=lambda b: (b["start"], b["end"]))

    page_meetings = [{k: m[k] for k in ("start", "end", "title", "url")} for m in meetings]
    unchanged = page_meetings == old_meetings and blocks == old_blocks
    return {} if unchanged else {"meetings": page_meetings, "blocks": blocks}


if __name__ == "__main__":
    events_file, day_file, now_arg = sys.argv[1:4]

    def events_in(path: str) -> List[Dict[str, Any]]:
        raw = json.load(open(path))
        return raw.get("events", []) if isinstance(raw, dict) else raw

    personal_events = events_in(sys.argv[4]) if len(sys.argv) > 4 else None
    print(json.dumps(sync(events_in(events_file), json.load(open(day_file)), now_arg, personal_events), ensure_ascii=False))
