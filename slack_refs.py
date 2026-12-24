"""Lists the Slack messages behind doNext's open items, so their ✅ reactions can be checked.

Reads the items saved by `page_data.py load <dir>` and prints a JSON array of
{item, channel, ts, thread_ts} for every open item with a Slack permalink. `ts` is the linked
message; `thread_ts` is the thread's first message when the link points inside a thread.
"""

import json
import re
import sys
from pathlib import Path

PERMALINK = re.compile(r"^https://[\w-]+\.slack\.com/archives/(\w+)/p(\d{10})(\d{6})")
THREAD = re.compile(r"[?&]thread_ts=([\d.]+)")

# Reactions that mean "solved" in his workspace.
SOLVED_REACTIONS = ["white_check_mark", "heavy_check_mark", "ballot_box_with_check", "white_tick", "done"]


def main(items_dir: str) -> None:
    refs = []
    for path in sorted(Path(items_dir).glob("*.json")):
        item = json.loads(path.read_text())
        item = item.get("data", item)
        if item.get("status") != "open" or item.get("keepOpen"):
            continue
        for link in item.get("links") or []:
            match = PERMALINK.match(link.get("url", ""))
            if not match:
                continue
            channel, seconds, micros = match.groups()
            thread = THREAD.search(link["url"])
            refs.append({
                "item": path.stem,
                "channel": channel,
                "ts": f"{seconds}.{micros}",
                "thread_ts": thread.group(1) if thread else None,
            })
    print(json.dumps({"refs": refs, "solved_reactions": SOLVED_REACTIONS}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
