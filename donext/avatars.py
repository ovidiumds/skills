"""Builds doNext's `lists/authors` document: GitHub login to first name, plus avatars.

Artifacts can't load images from other hosts, so each GitHub avatar is embedded as a small
data URI. Run it when a new teammate shows up, as `avatars.py '{"login": "Name"}'`; it prints the document to write.
"""

import base64
import json
import subprocess
import sys

NAMES: dict[str, str] = {}  # GitHub login -> first name; pass more as a JSON object argument


def avatar_data_uri(login: str) -> str | None:
    result = subprocess.run(
        ["curl", "-sfL", f"https://avatars.githubusercontent.com/{login}?s=64"],
        capture_output=True,
    )
    if result.returncode != 0 or not result.stdout:
        return None
    mime = "image/png" if result.stdout[:4] == b"\x89PNG" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(result.stdout).decode()}"


def main() -> None:
    names = {**NAMES, **(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {})}
    avatars = {login: uri for login in names if (uri := avatar_data_uri(login))}
    print(json.dumps({"names": names, "avatars": avatars}))


if __name__ == "__main__":
    main()
