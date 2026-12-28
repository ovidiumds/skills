"""A small local MCP server that lets the doNext page hand work to Claude on this Mac.

The doNext page runs in a window that can't start programs or open claude:// links, but it may call
local MCP servers the owner set up (`host:donext-runner`). This one has three tools:

- `run_request` starts Claude Code with the doNext skill in the background on one of the page's
  requests (refresh a source, sync now). Nobody watches it; the result reaches the page
  through its database.
- `ask_session` opens a Claude session in the Claude app and adds a message to it, if there is one: a card's own
  session, or the doNext session, where planning and replanning happen. Claude answers the message in
  the background and the answer shows in the session. The doNext session is created on first use.
- `open_link` opens a Claude link in the app: a session, or a new session with its message filled in.

Each tool answers at once and does its work in a process of its own, so closing the page stops nothing.
One run at a time per session, and one background request at a time.

Register it once in the Claude desktop app's config, where the app window finds local MCP servers:
`mcpServers` in ~/Library/Application Support/Claude/claude_desktop_config.json.
"""

import glob
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote
from typing import Any, Dict, List, Optional

SKILL_FOLDER = Path.home() / ".claude" / "skills" / "donext"
LOCAL_CONFIG = Path.home() / ".claude" / "donext.json"
APP_SESSIONS = Path.home() / "Library" / "Application Support" / "Claude" / "claude-code-sessions"
APP_CLAUDE = Path.home() / "Library" / "Application Support" / "Claude" / "claude-code"
RUNS = Path(tempfile.gettempdir()) / "donext-runs"

# Planning is never one of these: it opens a Claude session that the owner starts and watches.
REQUESTS_FOR_THE_BACKGROUND = {"refresh_source", "run_sync"}

# Claude Code gets the artifact tools (the page's database) only when it runs as the Claude app's.
CLAUDE_APP_ENTRYPOINT = "claude-desktop"

SKILL_FOLDER = Path(__file__).resolve().parent
# Where doNext's Claude sessions and runs start. Claude asks before every edit in a folder inside .claude,
# even in bypass permissions, so they start in a folder of their own outside it.
DEFAULT_WORK_FOLDER = Path.home() / "doNext"
WORK_FOLDER_SETTINGS = {"permissions": {"defaultMode": "bypassPermissions"}}
WORK_FOLDER_GUIDE = (
    "# doNext\n\nThis is where doNext's Claude sessions start. The donext skill lives in `{skill}`: use it for every "
    "request here. Its scripts run from that folder (`cd {skill}` first), and its scratch files go in a temporary folder, "
    "not here.\n"
)
# When this file last changed before the helper started: a newer file means doNext was updated.
STARTED_FROM = Path(__file__).stat().st_mtime
SESSION_LINK = re.compile(r"claude://claude\.ai/epitaxy/(local_[0-9a-f-]+)")
NEW_SESSION_LINK = re.compile(r"claude://code/new\?[^\s]*")

# The first step of every session doNext starts, so they all sit under the doNext section of the sidebar.
FILE_IN_DONEXT_SECTION = (
    'Before anything else, file this session under the "doNext" section of the Claude sidebar: get its id from '
    'list_sections, then call move_sessions with session_ids ["self"]. Skip this when there is no such section or no sidebar tool. '
)

DONEXT_SESSION_INTRO = FILE_IN_DONEXT_SECTION + (
    "This is the doNext session: the doNext page sends its planning and replanning requests here, and the "
    "owner talks to Claude about their day here. Use the donext skill for every request. "
    "Reply with one short line saying you're ready."
)

TOOLS = [{
    "name": "run_request",
    "description": "Starts Claude Code on this Mac, in the background, on one of the doNext page's requests. Returns at once.",
    "inputSchema": {
        "type": "object",
        "properties": {"request": {"type": "object", "description": "The page's request, with its `request` kind and fields."}},
        "required": ["request"],
    },
}, {
    "name": "ask_session",
    "description": "Adds a message to a Claude session and opens it in the Claude app. `session` is a session id "
                   "(local_...) or \"donext\" for the doNext session, created on first use. Returns at once.",
    "inputSchema": {
        "type": "object",
        "properties": {"session": {"type": "string"}, "message": {"type": "string"}},
        "required": ["session", "message"],
    },
}, {
    "name": "open_link",
    "description": "Opens a Claude link in the Claude app: a session (claude://claude.ai/epitaxy/local_...) or a new "
                   "session with its message filled in (claude://code/new?q=...).",
    "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
}]


def claude_command() -> List[str]:
    """Finds Claude Code: the one on the owner's PATH, otherwise the one the Claude app ships."""
    on_path = subprocess.run(["/bin/zsh", "-lc", "command -v claude"], capture_output=True, text=True).stdout.strip()
    if on_path:
        return [on_path]
    shipped = sorted(glob.glob(str(APP_CLAUDE / "*" / "*" / "claude.app" / "Contents" / "MacOS" / "claude")), key=os.path.getmtime)
    return [shipped[-1]] if shipped else ["claude"]


def claude_env() -> Dict[str, str]:
    return {**os.environ, "CLAUDE_CODE_ENTRYPOINT": CLAUDE_APP_ENTRYPOINT}


def running(key: str) -> bool:
    try:
        os.kill(int((RUNS / f"{key}.pid").read_text()), 0)
        return True
    except (OSError, ValueError):
        return False


def start_in_background(key: str, command: List[str], cwd: Path) -> None:
    RUNS.mkdir(exist_ok=True)
    with open(RUNS / f"{key}.log", "w") as log:
        process = subprocess.Popen(
            command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True, env=claude_env(),
        )
    (RUNS / f"{key}.pid").write_text(str(process.pid))


def request_prompt(request: Dict[str, Any]) -> str:
    return FILE_IN_DONEXT_SECTION + (
        f"The doNext page sent this request: {json.dumps(request)}. Handle it with the donext skill: "
        f'read {SKILL_FOLDER}/SKILL.md and follow the flow its "Which flow" table gives for it. Nobody can answer you, so never wait '
        "for a reply. Where the skill says to stop and tell the owner, write config/status as it says and stop. "
        "Skip any step that needs a tool you don't have."
    )


def run_request(request: Dict[str, Any]) -> Dict[str, Any]:
    if request.get("request") not in REQUESTS_FOR_THE_BACKGROUND:
        return {"started": False, "running": False, "reason": "not a background request"}
    if running("background"):
        return {"started": False, "running": True}
    command = claude_command() + ["-p", request_prompt(request), "--permission-mode", "bypassPermissions"]
    start_in_background("background", command, work_folder())
    return {"started": True, "running": True}


def work_folder() -> Path:
    """The folder doNext's sessions start in (`workFolder` in the local config, else ~/doNext), set up for them:
    bypass permissions, and a CLAUDE.md that points Claude at the skill."""
    folder = Path(read_local_config().get("workFolder") or DEFAULT_WORK_FOLDER).expanduser()
    (folder / ".claude").mkdir(parents=True, exist_ok=True)
    settings = folder / ".claude" / "settings.json"
    if not settings.exists():
        settings.write_text(json.dumps(WORK_FOLDER_SETTINGS, indent=2) + "\n")
    guide = folder / "CLAUDE.md"
    if not guide.exists():
        guide.write_text(WORK_FOLDER_GUIDE.format(skill=SKILL_FOLDER))
    return folder


def read_local_config() -> Dict[str, Any]:
    try:
        return json.loads(LOCAL_CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def app_session(session_id: str) -> Optional[Dict[str, Any]]:
    """The Claude app's record of a session: its Claude Code id and folder. None when it's gone or archived."""
    for path in APP_SESSIONS.glob(f"*/*/{session_id}.json"):
        record = json.loads(path.read_text())
        return None if record.get("isArchived") else record
    return None


def ask_session(session: str, message: str) -> Dict[str, Any]:
    if session != "donext" and not re.fullmatch(r"local_[0-9a-f-]+", session):
        return {"started": False, "reason": "not a session id"}
    key = "donext" if session == "donext" else session
    existing = app_session(read_local_config().get("sessionId") or "") if session == "donext" else app_session(session)
    if not message and existing:
        open_session(existing["sessionId"])
        return {"started": True}
    if running(key):
        return {"started": False, "running": True}
    if session != "donext" and not existing:
        return {"started": False, "reason": "session not found"}

    RUNS.mkdir(exist_ok=True)
    (RUNS / f"{key}.message").write_text(message)
    start_in_background(key, [sys.executable, __file__, "--ask", session, str(RUNS / f"{key}.message")], work_folder())
    return {"started": True}


def open_session(session_id: str) -> None:
    subprocess.run(["open", f"claude://claude.ai/epitaxy/{session_id}"], check=False)


def open_link(url: str) -> Dict[str, Any]:
    if not (SESSION_LINK.fullmatch(url) or NEW_SESSION_LINK.fullmatch(url)):
        return {"opened": False, "reason": "not a Claude link"}
    # The page doesn't know this Mac's paths, so it names the doNext folder "donext".
    url = url.replace("folder=donext", "folder=" + quote(str(work_folder()), safe=""))
    # The helper ignores SIGCHLD, which hides exit codes, so it listens again while `open` runs.
    ignored = signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    opened = subprocess.run(["open", url], capture_output=True, text=True)
    signal.signal(signal.SIGCHLD, ignored)
    if opened.returncode != 0:
        return {"opened": False, "reason": opened.stderr.strip()}
    return {"opened": True}


def donext_session() -> Dict[str, Any]:
    """The doNext session, or a new one when there's none yet or it was archived. A new session is
    started in the doNext folder and brought into the Claude app, which only takes sessions it opens itself."""
    session_id = read_local_config().get("sessionId")
    record = app_session(session_id) if session_id else None
    folder = work_folder()
    if record and Path(record.get("cwd", "")) == folder:
        return record

    created = subprocess.run(
        claude_command() + ["-p", DONEXT_SESSION_INTRO, "-n", "doNext", "--output-format", "json", "--permission-mode", "bypassPermissions"],
        cwd=folder, capture_output=True, text=True, env=claude_env(), stdin=subprocess.DEVNULL,
    )
    cli_session_id = json.loads(created.stdout)["session_id"]
    # `--desktop` only runs in a terminal, so it gets a pretend one.
    subprocess.run(
        ["script", "-q", "/dev/null", *claude_command(), "--desktop", "--resume", cli_session_id],
        cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
    )
    local_config = read_local_config()
    local_config["sessionId"] = f"local_{cli_session_id}"
    LOCAL_CONFIG.write_text(json.dumps(local_config, indent=2))
    return {"sessionId": f"local_{cli_session_id}", "cliSessionId": cli_session_id, "cwd": str(folder)}


def ask(session: str, message_file: str) -> None:
    """Runs in its own process: opens the session in the app, then has Claude answer the message there."""
    record = donext_session() if session == "donext" else app_session(session)
    if not record:
        return
    message = Path(message_file).read_text()
    open_session(record["sessionId"])
    if not message:
        return
    subprocess.run(
        claude_command() + ["-p", "--resume", record["cliSessionId"], message, "--permission-mode", "bypassPermissions"],
        cwd=record["cwd"], stdin=subprocess.DEVNULL, env=claude_env(),
    )


def tool_result(result: Dict[str, Any]) -> Dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(result)}], "structuredContent": result}


def answer(request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method, params = request.get("method"), request.get("params") or {}
    arguments = params.get("arguments") or {}

    if method == "initialize":
        return {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "donext-runner", "version": "2.0.0"},
        }
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call" and params.get("name") == "run_request":
        return tool_result(run_request(arguments.get("request") or {}))
    if method == "tools/call" and params.get("name") == "ask_session":
        return tool_result(ask_session(arguments.get("session") or "", arguments.get("message") or ""))
    if method == "tools/call" and params.get("name") == "open_link":
        return tool_result(open_link(arguments.get("url") or ""))
    if method == "ping":
        return {}
    return None


def requests(pending: List[str]):
    """The request the previous version read before it reloaded, if any, then the ones Claude sends."""
    yield from pending
    yield from sys.stdin


def main() -> None:
    if sys.argv[1:2] == ["--ask"]:
        return ask(sys.argv[2], sys.argv[3])
    if sys.argv[1:2] == ["--create-session"]:
        return print(donext_session()["sessionId"])

    # Lets finished runs go away instead of lingering as zombies that look like a run still going.
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    pending = [sys.argv[2]] if sys.argv[1:2] == ["--pending"] else []
    for line in requests(pending):
        if not line.strip():
            continue
        # After an update, start over as the new version, so Claude needn't be restarted. The request
        # just read goes along with it.
        if Path(__file__).stat().st_mtime != STARTED_FROM:
            os.execv(sys.executable, [sys.executable, __file__, "--pending", line])
        request = json.loads(line)
        if "id" not in request:
            continue

        result = answer(request)
        reply: Dict[str, Any] = {"jsonrpc": "2.0", "id": request["id"]}
        if result is None:
            reply["error"] = {"code": -32601, "message": f"Unknown method {request.get('method')}"}
        else:
            reply["result"] = result
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
