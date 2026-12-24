---
name: donext
version: 3.27.0
maintainer: ovidiumds
description: doNext, a personal day page (a claude.ai artifact) that Claude fills with your day's work and plan. Use when someone says "plan my day", "daily planning", "prep my todo list", "set up doNext", "test doNext onboarding", "update doNext" (or the old "Today page" wording), when they start a new day, or when the page sends a request (full_refresh, replan_day, run_sync, refresh_source). Builds the page on first use, plans the day from the sources chosen in its Settings, keeps it fresh every 15 minutes, and updates it to new versions without touching its data.
---

# doNext

doNext is a claude.ai artifact that holds the owner's day: what waits on them, their PRs, reviews, a backlog and a timeline of the day. Its data lives in the artifact's own database. This skill builds the page, plans the day into it, and keeps it current.

Files in this folder:
- `today.html`: the page. It reads everything personal from the database (`config/settings`), never from the code.
- `PLANNING.md`: how to plan the day (collect every source, deduplicate, write items and the timeline).
- `SYNC_TASK.md`: the prompt of the 15-minute scheduled task `donext-sync`.
- `MIGRATIONS.md`: what changed in the data shape between versions, and how to move data forward.
- Scripts: `sync_prs.py`, `sync_sessions.py`, `slack_refs.py`, `slack_close.py` (marks Slack items solved after the owner ticks them), `pr_event.py` (puts a PR on the board the moment a session opens it), `card_check.py` (refuses a write that would put a PR or a Sentry issue on a second card), `calendar_sync.py`, `claude_sessions.py`, `avatars.py`, `slack_faces.py` (Slack profile pictures for `lists/faces`), `notion_rows.py` and `sync_notion.py` (open Notion rows on the board; only for owners who use the notion-inbox Chrome extension).

Local file: `~/.claude/donext.json` holds `{"artifactUrl": "...", "skillVersion": "...", "pageVersion": "...", "sessionId": "..."}` for this Mac: the skill and page versions installed here, and the doNext session, the Claude session where the page sends planning and replanning (the helper creates it on first use). Every flow below starts by reading it.

The page has no Claude of its own. It hands work to the Claude app on this Mac through the helper `runner_mcp.py`: a card goes to its own Claude session, or to a new session with the card filled in (ordinary work, wherever Claude starts new sessions); Plan my day and Replan open a new session with the request filled in, which the owner starts with Enter and watches; refreshes run in the background with `claude -p`. Planning, replanning and refreshes start in the doNext work folder, `~/doNext` (`workFolder` in `~/.claude/donext.json` to change it), which the helper sets up: a `.claude/settings.json` with bypass permissions, so planning doesn't stop to ask, and a `CLAUDE.md` pointing at this skill. It sits outside `.claude` because Claude asks before every edit in a folder inside it, even in bypass permissions. Run this skill's scripts from this folder (`cd ~/.claude/skills/donext`). The helper reloads itself when this skill is updated. Where the helper can't be reached (a browser), requests wait in the `requests` collection for the next sync.

Three versions matter, and they can differ:
- **Master**: `version` at the top of this file, the skill as its maintainer released it.
- **Page**: `PAGE_VERSION` in the published page (the Settings page shows it) and `config/meta.pageVersion` in its data.
- **Installed**: `skillVersion` and `pageVersion` in the local file.

Load the `claude-artifacts` tools (`get_artifact`, `publish_files`, `db_get`, `db_list`, `db_query`, `db_write`) with ToolSearch before the first call. Older sessions have `Artifact` and `ArtifactData` instead; they do the same.
Some sessions have the `claude-artifacts` server instead of those two tools. Use its `db_get` / `db_list` / `db_write` (with `ifVersion`) for the data, and `publish_files` with the page as `index.html` to publish. It takes a complete HTML document, so wrap `today.html` in the head the live page already has (read its first line with `read_artifact`, `limit: 2`) and close it with `</body></html>`. Capabilities change with `declare_capabilities`, before publishing a page that needs them.

## Which flow

| The owner says or the page sends | Flow |
|---|---|
| `~/.claude/donext.json` is missing but `~/.claude/today-page.json` exists (an install from before 2.0.0, when this was the Today page) | [Move from the old name](#move-from-the-old-name), then [Update](#update-the-page) |
| `~/.claude/donext.json` is missing, or "set up doNext" | [Set up](#set-up-first-run) |
| "test doNext onboarding" (often with a persona: who they are and which tools they have) | [Test onboarding](#test-onboarding) |
| "update doNext", or `skillVersion` in the local file is older than this skill's `version` | [Update](#update-the-page) |
| "plan my day", request `full_refresh` | `PLANNING.md` from the top |
| request `replan_day` | `PLANNING.md`, section "Replan" |
| request `run_sync` | run the scheduled task `donext-sync` now (`run_scheduled_task`); without that tool (a background run the page started), follow `SYNC_TASK.md` yourself, below its first line |
| request `set_sync_hours` with `start` and `end` (both `HH:MM`, start before end) | set the hours: `update_scheduled_task` on `donext-sync` with cron `*/15 <start hour>-<last hour> * * 1-5` (last hour = the hour of `end`, or the one before when `end` is on the hour), then write them to `config/status.sync` |
| request `refresh_source` with `source` | [Refresh one source](#refresh-one-source) |
| a Claude session just opened a PR | [PR events](#pr-events) |

Before planning, check the update rule: if the page is behind this skill, update it first, then plan.

A planning or replanning session is titled after the day it plans, as `doNext for Tue, 22 Dec`: rename it right after filing it, with `set_session_title` (session_id `self`). Planning and replanning sessions, and doNext's own housekeeping (sync hours, background requests), start in the work folder, and their first step is to file themselves under the "doNext" section of the sidebar (`list_sections` for the id, then `move_sessions` with `["self"]`); the page and the runner put that step at the top of those prompts. A planning session that finds the step missing does it anyway. A session started from a card (Hand to Claude) is ordinary work: it starts where Claude starts new sessions, outside the doNext folder and section.

## Set up (first run)
1. **Find out everything you can before asking anything.** Owners aren't all engineers: many have no GitHub and some use tools this skill doesn't know. Check every source in parallel, each with one cheap call, and keep what it says about the owner. Load deferred connector tools with ToolSearch first.
   - **Slack:** the signed-in user's profile (`slack_read_user_profile` with no user id, or `slack_search_users` on their email): display name, real name, user id and the workspace domain.
   - **Gmail:** a search with page size 1 gives the account's email address.
   - **Google Calendar:** `list_calendars`: the primary calendar is the owner's email and time zone. Note on-call and holiday calendars for the Calendar source's fields.
   - **GitHub:** `gh auth status`. Only when it is signed in: `gh api user --jq .login` and `gh api user/orgs --jq '.[].login'`. No `gh`, or not signed in, means the owner works without GitHub: that's normal, not an error.
   - **Notion:** `notion-get-self`. **Sentry:** `whoami`. **Claude sessions:** the sessions script runs. **Apple Notes:** `list_notes` with a limit of 1.
   - **Other connectors:** list the connectors this session has. One that holds the owner's work but has no source of its own here (a ticket desk such as Zendesk or Intercom, a tracker such as Jira or Linear) is a candidate custom source.
   - Name: take the first name from the Slack profile, else from the Google account, else from `notion-get-self`.
2. **Confirm in one message.** Show what you found as a short list: their name and email, and each source as on (it answered) or off (not connected, with the one thing they'd do to connect it). Offer each candidate custom source in the same list. Ask only for what you couldn't find and need, then one question: "Is this right?" Don't ask for GitHub, Notion or anything else the owner doesn't use.
3. Publish the page: copy `today.html` to a scratch file, keep its `<title>` (doNext), and publish it with the Artifact tool as a new artifact, icon `calendar`, with capabilities `{"db": {"rules": [{"path": "", "read": "admin", "write": "admin"}]}, "desktop": {}, "mcp": {"servers": [{"server": "host:donext-runner", "tools": ["run_request", "ask_session", "open_link"]}]}}`. Add `mcp` servers for the optional extras the owner uses (tab-bridge: `{"server": "host:tab-bridge", "tools": ["tabs_open"]}`; Slack: `{"server": "Slack", "tools": ["slack_send_message_draft", "slack_send_message", "slack_search_users"]}`, for hand-off drafts and for finding Slack member IDs from names in Settings).
4. Write the first documents with one `db_write` to the new page:
   - `config/settings`: `you` from steps 1 and 2 (leave `githubLogin` and `githubOrgs` empty for an owner without GitHub); each source in the page's `SOURCES` list with `enabled: true` only when it answered in step 1 and the owner kept it, `enabled: false` otherwise; `customSources` for the ones the owner accepted, each with `name` and `instructions` that say what to collect with which connector tool (for example "Zendesk: tickets assigned to me that aren't solved, with `search_tickets`; one item per ticket, linked"); with GitHub off, `display.header.prs: false`; empty `sections` and `planning` (the page shows its defaults).
   - `config/meta`: `{schemaVersion: <latest in MIGRATIONS.md>, pageVersion: <PAGE_VERSION in today.html>, skillVersion: <this skill's version>, updatedAt: <now>}`.
5. So the page can hand work to Claude on this Mac (cards, plan, replan, refreshes) and open Claude links: register the helper in the Claude desktop app's own config, which is where the app window finds local MCP servers: add `"donext-runner": {"command": "<full path to python3>", "args": ["<home>/.claude/skills/donext/runner_mcp.py"]}` under `mcpServers` in `~/Library/Application Support/Claude/claude_desktop_config.json` (keep everything else in the file; the owner restarts Claude after).
6. Make sure the Code tab sidebar has a section named "doNext": `list_sections`, and `create_section` with that name if it is missing. Planning sessions file themselves there.
7. Save `~/.claude/donext.json` with the URL and the skill version. Then create the doNext session: `python3 ~/.claude/skills/donext/runner_mcp.py --create-session` prints its id and saves it there. Switch that session to bypass permissions with `set_session_permission_mode` (the owner approves it in the app), so planning there runs without stopping to ask.
8. Create the scheduled task `donext-sync` with `create_scheduled_task`: prompt = `SYNC_TASK.md` below its first line, cron `*/15 10-19 * * 1-5` (the default refresh hours, 10:00 to 19:30; keep it in line with Settings › Sources, see `set_sync_hours`).
9. Tell the owner: open the page, check Settings (the gear) if they want to add a source later, then press Plan my day on the page (or say "plan my day"). The Claude button at the top opens the doNext session, where the planning happens. On a Mac with the Claude desktop app they can install the page as an app from its menu when that's available.

## Test onboarding
The maintainer uses this to see setup the way a new owner would, on their own Mac and account, without touching their real doNext. Run it in a new session.

1. **Read the persona.** The tester names who they play and which tools that person has, for example "a support person with Slack, Gmail and Calendar, no GitHub". If they didn't say, ask once. Every tool they didn't list counts as missing, even when it is connected here: don't call it, and treat it the way a new owner without it would hit it. Write the persona down; you report against it at the end.
2. **Switch to the test files.** In this session, every mention of `~/.claude/donext.json` in this skill and in `PLANNING.md` means `~/.claude/donext-test.json`, and planning collects into `/tmp/donext-test/<date>/` instead of `/tmp/donext/<date>/`. Never read or write `~/.claude/donext.json` or the real page here.
3. **Run [Set up](#set-up-first-run) as written,** asking the tester the questions you would ask a new owner. They answer as the persona. Publish the page with the title "doNext (test)". Skip only these steps, because they would collide with the real install, and say for each one what a new owner would have seen:
   - register the helper (it is already registered for the real page)
   - create the doNext session (the real one exists)
   - create the scheduled task `donext-sync` (there is one already)
   - create the sidebar section (it exists)
   In step 1, a tool outside the persona answers as not connected, even when it does here.
   Run every other step for real: the questions, the checks, the page, its first documents.
4. **Plan the first day** when the tester says "plan my day" in this session: follow `PLANNING.md` against the test page. The test page's own buttons (Plan my day, Hand to Claude, refreshes) go through the shared helper, which only knows the real page, so tell the tester to look at the test page, not to press them.
5. **Keep a log as you go.** Note every question you asked, every step that failed or needed the tester's help, every source that didn't fit the persona, and anything on the first board that made no sense for them (empty or irrelevant sections, wrong wording).
6. **Report and clean up.** Give the tester the log, worst problem first, and the test page's link. Then ask whether to delete the test page (`delete_artifact`; they confirm it), `~/.claude/donext-test.json` and `/tmp/donext-test/`. Delete only what they agree to.

## Move from the old name
Before 2.0.0 this skill was `today-page`. Move an old install over once, keeping everything:
1. Rename `~/.claude/today-page.json` to `~/.claude/donext.json`, and `~/.claude/today-page-notes.md` to `~/.claude/donext-notes.md` if it exists. Remove an old `~/.claude/skills/today-page/` folder only after the owner confirms this one is in place.
2. If the scheduled task `today-page-sync` exists, create `donext-sync` with the same schedule and the prompt from `SYNC_TASK.md`, then delete `today-page-sync`.

## Refresh one source
The page's refresh menu asks for one source at a time. Don't replan.
- `github`, `sessions` or `calendar`: run the scheduled task `donext-sync` now; it covers all three.
- `page`: nothing to do (the page reloads itself).
- `plan`: run `PLANNING.md` from the top.
- Any other source (`slack`, `gmail`, `notion`, `notionInbox`, `appleNotes`, `chromeTabs`, `custom:<name>`): run that one collector as `PLANNING.md` describes, then apply only what changed: new asks become items, answered or ✅ ones become done, with pinned writes. Leave the timeline alone unless the owner asks.
- Always finish by writing `config/status.<source>.collectedAt` = now (update, pinned), so the menu shows the new time.

## PR events
Something that happens to a PR reaches the board through `pr_event.py`, without waiting for the sync. Today that's one event: a Claude session opened a PR.

1. `cd ~/.claude/skills/donext && python3 pr_event.py opened <pr-url> --session <this session's local_ id> --session-title "<its title>"`. The session id is in `list_sessions` (`self`) or the session's `claude://` link; leave both flags out when you don't have them.
2. Send its `ops` in one `db_write` on its `slug`. Load `db_write` with ToolSearch first.

The write only creates the card. If it is refused because the document exists, the PR is already on the board: you're done. The next sync keeps the card current, and folds it into the session's own card when that session already has one.

## Update the page
Updates ship as a new version of this skill. The page's data is never rebuilt: republishing the HTML to the same URL keeps the database as it is, and data only changes through the migrations below.
0. **Check for a fork first.** Read the three versions (master, page, installed). If the page's version or the installed versions carry a `-fork-` suffix, this copy has diverged from the master: **stop and don't change anything.** Tell the owner which versions you found (for example "master 1.4.0, your page 1.3.5-fork-16-dec-26"), that their copy has local changes the update would overwrite, and that they decide how to proceed. Do the same if the page's version is newer than the master's.
1. Read `~/.claude/donext.json` and `config/meta` from the page.
2. Data first: for every migration in `MIGRATIONS.md` newer than `meta.schemaVersion`, in order, read the documents it names, apply its steps with pinned writes (`if_version`), and set `meta.schemaVersion` to that migration's number after each one. If a step can't be applied, stop and tell the owner; never delete their data to make a migration pass.
3. Then the page: read the live page once (`Artifact read`) so the publish is allowed, take `today.html` as it is, and publish it to the same URL. Omit `capabilities` unless this version's `MIGRATIONS.md` entry says to change them.
4. Update the scheduled task's prompt from `SYNC_TASK.md` if it changed.
5. Write `meta.pageVersion`, `meta.skillVersion`, `meta.updatedAt`, and the local file's `skillVersion` and `pageVersion`. Tell the owner in two lines what changed (from `MIGRATIONS.md` and the version notes).

## Changing the page or the skill: every change is versioned
Any change to how the page looks or works, or to this skill's files, gets a new version, whoever makes it and however (through this skill, by hand, or by asking Claude in any chat). There are two kinds of change:
- **A release** by the maintainer (`maintainer` above, a GitHub login), made in the master copy of this skill: bump `version` here and `PAGE_VERSION` in `today.html` (patch for fixes, minor for features), add a line to the version notes in `MIGRATIONS.md`, and publish.
- **A fork**: any change made by someone else, or any local change that isn't going into the master skill. Keep the version it started from and add `-fork-<dd>-<mon>-<yy>` with the day it diverged, in lower case: `1.3.5` changed on 5 December 2027 becomes `1.3.5-fork-05-dec-27`. Write it to `PAGE_VERSION` in the page that's published, to `config/meta.pageVersion`, and to `pageVersion` (and `skillVersion`, if the skill files changed) in the local file. A fork that changes again keeps its suffix and its first date.

Before changing anything, check who is asking: compare the owner's GitHub login (`gh api user --jq .login`) with `maintainer`. When in doubt, it's a fork.

For both kinds:
- Any change to the shape of stored data gets a new numbered entry in `MIGRATIONS.md` and a bump of `SCHEMA_VERSION` in `today.html`. New fields must have defaults in the page (`DEFAULT_SETTINGS`) so an older database still works before it is migrated.
- Never rename or drop a collection or field without a migration that moves the data.

## Owner notes
If `~/.claude/donext-notes.md` exists, read it before planning: it holds the owner's own lessons from past runs. Add new feedback from the owner there, not to this skill.
