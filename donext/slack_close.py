"""Lists the Slack messages to mark solved because their item was ticked off on doNext.

Usage: slack_close.py <items dir> <settings.json>. Reads the items saved by `page_data.py load <dir>`
and prints JSON {"refs": [{item, kind, channel, ts, url}]} for every item that came from Slack, was ticked on
the page after the owner switched on sources.slack.closeOnTick (`closeOnTickSince`), and hasn't been closed
in Slack yet. `kind` is "message" for a permalink
(the sync adds a ✅ to it) or "list" for a Slack List row (the sync marks the row done).

Items that Slack itself closed (a ✅ the sync found) are left out, so nothing is closed twice.
"""

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

PERMALINK = re.compile(r"^https://[\w-]+\.slack\.com/archives/(\w+)/p(\d{10})(\d{6})")
LIST_ROW = re.compile(r"^https://[\w-]+\.slack\.com/lists/\w+/(\w+)\?(?:.*&)?record_id=(\w+)")
RECENT_DAYS = 3  # How many days back a tick still closes its Slack message


def slack_ref(item: dict) -> dict | None:
    """Returns the item's first Slack link: the ask it came from."""
    for link in item.get("links") or []:
        url = link.get("url", "")
        if match := PERMALINK.match(url):
            channel, seconds, micros = match.groups()
            return {"kind": "message", "channel": channel, "ts": f"{seconds}.{micros}", "url": url}
        if match := LIST_ROW.match(url):
            list_id, record_id = match.groups()
            return {"kind": "list", "list_id": list_id, "record_id": record_id, "url": url}
    return None


def main(items_dir: str, settings_file: str) -> None:
    slack = json.loads(Path(settings_file).read_text()).get("sources", {}).get("slack", {})
    if slack.get("enabled") is False or slack.get("closeOnTick") is False:
        print(json.dumps({"refs": []}))
        return
    switched_on = slack.get("closeOnTickSince") or ""
    since = (date.today() - timedelta(days=RECENT_DAYS)).isoformat()
    refs = []
    for path in sorted(Path(items_dir).glob("*.json")):
        item = json.loads(path.read_text())
        item = item.get("data", item)
        ticked_here = item.get("status") == "done" and item.get("doneBy") != "slack-check"
        ticked_after_switch_on = bool(item.get("doneAt")) and item["doneAt"] >= switched_on
        if not ticked_here or not ticked_after_switch_on or item.get("slackClosedAt") or (item.get("doneOn") or "") < since:
            continue
        ref = slack_ref(item)
        if ref:
            refs.append({"item": path.stem, **ref})
    print(json.dumps({"refs": refs}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
