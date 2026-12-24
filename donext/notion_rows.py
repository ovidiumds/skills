"""Queries the owner's Notion databases through the notion-inbox Chrome extension (optional source).

Notion's connector shares one database-query quota across the whole workspace and every connected
app, and it runs out during planning. notion-inbox calls Notion's own web API from his logged-in
browser session, so these queries count like him clicking around in Notion, not against that quota.
It needs the notion-inbox daemon running and the extension connected (`notion-inbox status`).

Usage:
  python3 notion_rows.py check                 # is the extension connected, can each database be read
  python3 notion_rows.py missions|bugs|tasks   # his open rows, as JSON
"""

import json
import subprocess
import sys
from pathlib import Path

CLI = Path.home() / "workspace/notion-inbox/dist/cli/index.js"
SPACE = "5070baad-805a-4e6d-bec2-722b872d7d6f"
# The owner's Notion user id, from notionUserId in ~/.claude/donext.json (the Notion connector's notion-get-self gives it).
ME = json.loads((Path.home() / ".claude" / "donext.json").read_text()).get("notionUserId", "")

SOURCES = {
    "missions": {"collection": "257c0f26-3ebe-815c-abee-000b6e2b7f64", "view": "257c0f26-3ebe-814a-bdc1-000c06fb464f", "person": "Owner"},
    "bugs": {"collection": "246c0f26-3ebe-818f-a5d5-000b1164b320", "view": "246c0f26-3ebe-8175-8dc4-000c5d358de6", "person": "Assignee"},
    "tasks": {"collection": "40ec0f26-3ebe-808a-a38e-000b4ddb9300", "view": "40ec0f26-3ebe-8009-98a2-000ce0fd1c5e", "person": "Assignee"},
}
CLOSED = {"Done", "Won't do", "Monitoring", "QA - Testing Passed", "Solved", "Will Not Solve", "Not Reproducible"}


def call(endpoint: str, body: dict) -> dict:
    result = subprocess.run(["node", str(CLI), "raw", endpoint, json.dumps(body)], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"notion-inbox {endpoint} failed: {result.stderr.strip()[:300]}")
    return json.loads(result.stdout)


def record_value(record: dict) -> dict:
    """Notion wraps some records twice ({"value": {"value": ...}}), depending on the endpoint."""
    value = record.get("value", {})
    return value.get("value", value)


def schema(collection_id: str) -> dict:
    pointer = {"table": "collection", "id": collection_id, "spaceId": SPACE}
    response = call("syncRecordValuesMain", {"requests": [{"pointer": pointer, "version": -1}]})
    return record_value(response["recordMap"]["collection"][collection_id])["schema"]


def plain(value: list, kind: str):
    """Turns a property's rich-text value from Notion's web API into a plain value."""
    if kind == "person":
        return [part[1][0][1] for part in value if len(part) > 1 and part[1] and part[1][0][0] == "u"]
    if kind == "date":
        dates = [mark[1] for part in value if len(part) > 1 for mark in part[1] if mark[0] == "d"]
        return dates[0].get("start_date") if dates else None
    if kind == "relation":
        return [part[1][0][1] for part in value if len(part) > 1 and part[1] and part[1][0][0] == "p"]
    text = "".join(part[0] for part in value if part and part[0] != "‣")
    if kind == "multi_select":
        return [option for option in text.split(",") if option]
    return text


def open_rows(name: str) -> list[dict]:
    source = SOURCES[name]
    properties = schema(source["collection"])
    person_id = next(key for key, prop in properties.items() if prop["name"] == source["person"])
    status_id = next((key for key, prop in properties.items() if prop["name"] == "Status"), None)

    person_filter = {"operator": "person_contains", "value": [{"type": "exact", "value": {"table": "notion_user", "id": ME}}]}
    body = {
        "collection": {"id": source["collection"], "spaceId": SPACE},
        "collectionView": {"id": source["view"], "spaceId": SPACE},
        "loader": {
            "type": "reducer",
            "reducers": {"collection_group_results": {"type": "results", "limit": 500}},
            "filter": {"operator": "and", "filters": [{"property": person_id, "filter": person_filter}]},
            "searchQuery": "",
            "userTimeZone": "Europe/Bucharest",
        },
    }
    response = call("queryCollection", body)
    ids = response["result"]["reducerResults"]["collection_group_results"]["blockIds"]
    blocks = response["recordMap"].get("block", {})

    rows = []
    for block_id in ids:
        block = record_value(blocks.get(block_id, {}))
        values = block.get("properties", {})
        status = plain(values.get(status_id, []), "status") if status_id else None
        if status in CLOSED:
            continue
        props = {prop["name"]: plain(values[key], prop["type"]) for key, prop in properties.items() if key in values}
        rows.append({
            "id": block_id,
            "url": f"https://www.notion.so/{block_id.replace('-', '')}",
            "title": plain(values.get("title", []), "title"),
            "status": status,
            "properties": props,
        })
    return rows


def check() -> None:
    status = subprocess.run(["node", str(CLI), "status"], capture_output=True, text=True)
    connected = status.returncode == 0 and json.loads(status.stdout).get("extensionConnected")
    print(f"extension: {'connected' if connected else 'NOT connected (open Chrome, check the notion-inbox badge)'}")
    if not connected:
        sys.exit(1)
    for name, source in SOURCES.items():
        print(f"{name}: readable ({len(schema(source['collection']))} properties)")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    if command == "check":
        check()
    elif command in SOURCES:
        print(json.dumps(open_rows(command), indent=1, ensure_ascii=False))
    else:
        sys.exit(__doc__)
