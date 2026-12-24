"""Builds doNext's `lists/faces` document: Slack profile pictures, small, for the people the page shows.

Usage: slack_faces.py <faces.json>. The input maps the name the page shows to the Slack member and the picture
URL from `slack_search_users` (detailed format): {"Sorin": {"slackId": "U0…", "url": "https://avatars.slack-edge.com/…"}}.
It prints {"byName": {name: data URI}, "slackIds": {name: slackId}} for the page to store. Pictures are fetched in
Slack's 72px size, cropped to a centred square and shrunk to 64px JPEGs with macOS `sips`, so each face is round
and a few KB.
"""

import base64
import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

SIZE = 64


def small_url(url: str) -> str:
    """Asks Slack's CDN for the 72px variant of an `_original` picture."""
    return url.replace("_original.", "_72.") if "_original." in url else url


def square_side(path: Path) -> int | None:
    """Returns the shorter side of a picture, so cropping to it keeps the centre and makes a square face."""
    output = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True, text=True).stdout.split()
    try:
        return min(int(output[-3]), int(output[-1]))
    except (IndexError, ValueError):
        return None


def face(url: str) -> str | None:
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "in", Path(folder) / "out.jpg"
        for candidate in (small_url(url), url):
            try:
                with urllib.request.urlopen(candidate, timeout=15) as response:
                    source.write_bytes(response.read())
                break
            except OSError:
                continue
        else:
            return None
        side = square_side(source)
        if not side:
            return None
        crop = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "80", "--cropToHeightWidth", str(side), str(side), str(source), "--out", str(target)]
        resize = ["sips", "-Z", str(SIZE), str(target)]
        if subprocess.run(crop, capture_output=True).returncode != 0 or subprocess.run(resize, capture_output=True).returncode != 0:
            return None
        return "data:image/jpeg;base64," + base64.b64encode(target.read_bytes()).decode()


def main(faces_file: str) -> None:
    people = json.loads(Path(faces_file).read_text())
    by_name, slack_ids = {}, {}
    for name, person in people.items():
        picture = face(person["url"])
        if picture:
            by_name[name] = picture
            slack_ids[name] = person.get("slackId", "")
    print(json.dumps({"byName": by_name, "slackIds": slack_ids}))


if __name__ == "__main__":
    main(sys.argv[1])
