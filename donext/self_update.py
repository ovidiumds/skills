#!/usr/bin/env python3
"""Updates this skill to the latest doNext release on GitHub.

Only published releases count: a push to the repo reaches nobody until the maintainer
releases it. Planning runs this first, so owners get new versions without asking.

Prints one line: "current <version>", "updated <old> -> <new>", or "skipped: <why>".
Skipping never fails planning.
"""
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Optional, Tuple

REPO = "ovidiumds/skills"
SKILL = Path.home() / ".claude" / "skills" / "donext"


def installed_version() -> str:
    match = re.search(r"^version:\s*(\S+)", (SKILL / "SKILL.md").read_text(), re.M)
    return match.group(1) if match else "0"


def latest_release_tag() -> str:
    """GitHub redirects the latest-release page to the release's own page, which ends in its tag."""
    with urllib.request.urlopen(f"https://github.com/{REPO}/releases/latest", timeout=15) as response:
        return response.geturl().rstrip("/").rsplit("/", 1)[-1]


def parsed(version: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version.split("-")[0]))


def skip_reason(version: str) -> Optional[str]:
    if SKILL.is_symlink():
        return "linked to a git clone; pull it instead"
    if "-fork-" in version:
        return "this copy was changed by its owner"
    return None


def install(tag: str) -> None:
    with tempfile.TemporaryDirectory() as scratch:
        archive = Path(scratch) / "donext.tar.gz"
        urllib.request.urlretrieve(f"https://github.com/{REPO}/releases/download/{tag}/donext.tar.gz", archive)
        with tarfile.open(archive) as tar:
            tar.extractall(scratch)
        SKILL.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["rsync", "-a", "--delete", "--exclude", ".claude/", "--exclude", "__pycache__/", f"{scratch}/donext/", f"{SKILL}/"],
            check=True,
        )


def main() -> None:
    version = installed_version() if (SKILL / "SKILL.md").exists() else "0"
    reason = skip_reason(version)
    if reason:
        print(f"skipped: {reason}")
        return

    try:
        tag = latest_release_tag()
    except OSError as error:
        print(f"skipped: GitHub didn't answer ({error})")
        return

    if parsed(tag) <= parsed(version):
        print(f"current {version}")
        return

    install(tag)
    print(f"updated {version} -> {installed_version()}")


if __name__ == "__main__":
    sys.exit(main())
