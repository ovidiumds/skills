---
name: donext
version: 3.30.0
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
- Scripts: `self_update.py` (installs the latest GitHub release; planning runs it first), `sync_prs.py`, `sync_sessions.py`, `slack_refs.py`, `slack_close.py` (marks Slack items solved after the owner ticks them), `pr_event.py` (puts a PR on the board the moment a session opens it), `card_check.py` (refuses a write that would put a PR or a Sentry issue on a second card), `calendar_sync.py`, `claude_sessions.py`, `avatars.py`, `slack_faces.py` (Slack profile pictures for `lists/faces`), `notion_rows.py` and `sync_notion.py` (open Notion rows on the board; only for owners who use the notion-inbox Chrome extension).

Local file: `~/.claude/donext.json` holds `{"artifactUrl": "...", "skillVersion": "...", "pageVersion": "...", "sessionId": "..."}` for this Mac: the skill and page versions installed here, and the doNext session, the Claude session where the page sends planning and replanning (the helper creates it on first use). Every flow below starts by reading it.

The page has no Claude of its own. It hands work to the Claude app on this Mac through the helper `runner_mcp.py`: a card goes to its own Claude session, or to a new session with the card filled in (ordinary work, wherever Claude starts new sessions); Plan my day and Replan open a new session with the request filled in, which the owner starts with Enter and watches. Planning never runs in the background: when Claude can't be opened, the page says so, with the request to paste by hand and how to fix the button. Refreshes run in the background with `claude -p`. Planning, replanning and refreshes start in the doNext work folder, `~/doNext` (`workFolder` in `~/.claude/donext.json` to change it), which the helper sets up: a `.claude/settings.json` with bypass permissions, so planning doesn't stop to ask, and a `CLAUDE.md` pointing at this skill. It sits outside `.claude` because Claude asks before every edit in a folder inside it, even in bypass permissions. Run this skill's scripts from this folder (`cd ~/.claude/skills/donext`). The helper reloads itself when this skill is updated. Where the helper can't be reached (a browser), requests wait in the `requests` collection for the next sync.

Three versions matter, and they can differ:
- **Master**: `version` at the top of this file, the skill as its maintainer released it.
- **Page**: `PAGE_VERSION` in the published page (the Settings page shows it) and `config/meta.pageVersion` in its data.
- **Installed**: `skillVersion` and `pageVersion` in the local file.

Load the `claude-artifacts` tools (`get_artifact`, `publish_files`, `db_get`, `db_list`, `db_query`, `db_write`) with ToolSearch before the first call. Older sessions have `Artifact` and `ArtifactData` instead; they do the same.
Some sessions have the `claude-artifacts` server instead of those two tools. Use its `db_get` / `db_list` / `db_write` (with `ifVersion`) for the data, and `publish_files` with the page as `index.html` to publish. It takes a complete HTML document, so wrap `today.html`: start with the head below on one line, with nothing between its tags, then `today.html`, then `</body></html>`. The same head works for a new page and for an update.

```
<!doctype html><html><head><meta charset=utf8><meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><style>:root{color-scheme:light;box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}html{scroll-padding-top:env(safe-area-inset-top,0px)}body{margin:0;padding:0;font:14px -apple-system,BlinkMacSystemFont,sans-serif;background:#fff;color:#000}img{max-width:100%}[hidden]:not([hidden=until-found i]){display:none!important}</style></head><body>
```

`publish_files` takes no capabilities: set them with `declare_capabilities`, right after a new page is created, and before publishing a page that needs new ones.

## Which flow

| The owner says or the page sends | Flow |
|---|---|
| `~/.claude/donext.json` is missing but `~/.claude/today-page.json` exists (an install from before 2.0.0, when this was the Today page) | [Move from the old name](#move-from-the-old-name), then [Update](#update-the-page) |
| `~/.claude/donext.json` is missing, or "set up doNext" | [Set up](#set-up-first-run) |
| "test doNext onboarding" | [Test onboarding](#test-onboarding) |
| "update doNext", or `skillVersion` in the local file is older than this skill's `version` | [Update](#update-the-page) |
| "plan my day", request `full_refresh` | `PLANNING.md` from the top |
| request `replan_day` | `PLANNING.md`, section "Replan" |
| request `run_sync` | run the scheduled task `donext-sync` now (`run_scheduled_task`); without that tool (a background run the page started), follow `SYNC_TASK.md` yourself, below its first line |
| request `set_sync_hours` with `start` and `end` (both `HH:MM`, start before end) | set the hours: `update_scheduled_task` on `donext-sync` with cron `*/15 <start hour>-<last hour> * * 1-5` (last hour = the hour of `end`, or the one before when `end` is on the hour), then write them to `config/status.sync` |
| request `refresh_source` with `source` | [Refresh one source](#refresh-one-source) |
| "fix the doNext helper" | [Fix the helper](#fix-the-helper) |
| a Claude session just opened a PR | [PR events](#pr-events) |

Before planning, check the update rule: if the page is behind this skill, update it first, then plan.

A planning or replanning session is titled after the day it plans, as `doNext for Tue, 22 Dec`: rename it right after filing it, with `set_session_title` (session_id `self`). Planning and replanning sessions, and doNext's own housekeeping (sync hours, background requests), start in the work folder, and their first step is to file themselves under the "doNext" section of the sidebar (`list_sections` for the id, then `move_sessions` with `["self"]`); the page and the runner put that step at the top of those prompts. A planning session that finds the step missing does it anyway. A session started from a card (Hand to Claude) is ordinary work: it starts where Claude starts new sessions, outside the doNext folder and section.

## Set up (first run)
1. **Find out everything you can before asking anything.** Owners aren't all engineers: many have no GitHub and some use tools this skill doesn't know. Check every source in parallel, each with one cheap call, and keep what it says about the owner. Load deferred connector tools with ToolSearch first.
   - **Slack:** the signed-in user's profile (`slack_read_user_profile` with no user id): display name, real name and user id. The profile has no workspace domain: take it from the permalink of one of their messages (`slack_search_public_and_private` with `from:<@their id>`, limit 1).
   - **Google Calendar:** `list_calendars`. The primary calendar's id is the owner's email; take the email from here, not from Gmail, which can show a `+` alias. Note on-call calendars, holiday calendars and personal calendars shared with this account for the Calendar source's fields.
   - **Gmail:** a search with page size 1 shows that it answers.
   - **GitHub:** `gh auth status`. Only when it is signed in: `gh api user --jq .login` and `gh api user/orgs --jq '.[].login'`. No `gh`, or not signed in, means the owner works without GitHub: that's normal, not an error.
   - **Notion:** `notion-get-self`. **Sentry:** `whoami`. **Claude sessions:** the sessions script runs. **Apple Notes:** `list_notes` with a limit of 1.
   - **Notion inbox** and **Chrome tabs:** each needs its Chrome extension. Check that its command answers (`node ~/workspace/notion-inbox/dist/cli/index.js inbox --limit 1`, `node ~/workspace/tab-bridge/dist/cli/index.js state`); a missing folder means the owner doesn't have it.
   - **Other connectors:** list the connectors this session has. One that holds the owner's work but has no source of its own here (a ticket desk such as Zendesk or Intercom, a tracker such as Jira or Linear) is a candidate custom source.
   - Name: take the first name from the Slack profile, else from the Google account, else from `notion-get-self`.
   - Pick the board: [Engineering](#board-presets) when GitHub answered, else [General](#board-presets), with a Tickets section when a ticket desk is connected.
2. **Confirm in one message.** Open with one line on why sources matter: doNext only knows what it can see, so it works best when every place where work reaches the owner is connected to Claude. Then show, as a short list:
   - their name and email
   - each source that answered, as on
   - each standard source that is missing (Slack, Gmail, Google Calendar, Notion): what they'd miss without it, in one line ("without Calendar, your day has no meetings in it"), and how to connect it. Leave out GitHub, Sentry, Claude sessions and the Chrome extensions for an owner without GitHub: those are for engineers.
   - each candidate custom source, offered
   - the board they'll start with: its sections, in one line
   Then ask where else work reaches them (a ticket desk, a tracker, a shared inbox, a chat app), and look up each answer with `search_mcp_registry`: say which connector to add, or that there is none yet. End with one question: "Is this right?" Ask only for what you couldn't find and need.
3. Publish the page: copy `today.html` to a scratch file, keep its `<title>` (doNext), and publish it with the Artifact tool as a new artifact, icon `calendar`, with capabilities `{"db": {"rules": [{"path": "", "read": "admin", "write": "admin"}]}, "desktop": {}, "mcp": {"servers": [{"server": "host:donext-runner", "tools": ["run_request", "ask_session", "open_link"]}]}}`. Add `mcp` servers for the optional extras the owner uses (tab-bridge: `{"server": "host:tab-bridge", "tools": ["tabs_open"]}`; Slack: `{"server": "Slack", "tools": ["slack_send_message_draft", "slack_send_message", "slack_search_users"]}`, for hand-off drafts and for finding Slack member IDs from names in Settings).
4. Write the first documents with one `db_write` to the new page:
   - `config/settings`: `you` from steps 1 and 2 (leave `githubLogin` and `githubOrgs` empty for an owner without GitHub); each source in the page's `SOURCES` list with `enabled: true` only when it answered in step 1 and the owner kept it, `enabled: false` otherwise; `customSources` for the ones the owner accepted, each with `name` and `instructions` that say what to collect with which connector tool (for example "Zendesk: tickets assigned to me that aren't solved, with `search_tickets`; one item per ticket, linked"); with GitHub off, `display.header.prs: false`; `sections` from the [board preset](#board-presets); empty `planning` (the page shows its defaults). Calendar fields are text, comma-separated: `onCall` and `holidays` hold calendar names, `personal` holds calendar ids.
   - `config/meta`: `{schemaVersion: <latest in MIGRATIONS.md>, pageVersion: <PAGE_VERSION in today.html>, skillVersion: <this skill's version>, updatedAt: <now>}`.
5. So the page can hand work to Claude on this Mac (cards, plan, replan, refreshes) and open Claude links: register the helper in the Claude desktop app's own config, which is where the app window finds local MCP servers: add `"donext-runner": {"command": "<full path to python3>", "args": ["<home>/.claude/skills/donext/runner_mcp.py"]}` under `mcpServers` in `~/Library/Application Support/Claude/claude_desktop_config.json` (keep everything else in the file; the owner restarts Claude after).
6. Make sure the Code tab sidebar has a section named "doNext": `list_sections`, and `create_section` with that name if it is missing. Planning sessions file themselves there.
7. Save `~/.claude/donext.json` with the URL and the skill version. Then create the doNext session: `python3 ~/.claude/skills/donext/runner_mcp.py --create-session` prints its id and saves it there. Switch that session to bypass permissions with `set_session_permission_mode` (the owner approves it in the app), so planning there runs without stopping to ask.
8. Create the scheduled task `donext-sync` with `create_scheduled_task`: prompt = `SYNC_TASK.md` below its first line, cron `*/15 10-19 * * 1-5` (the default refresh hours, 10:00 to 19:30; keep it in line with Settings › Sources, see `set_sync_hours`).
9. Tell the owner: open the page, check Settings (the gear) if they want to add a source later, then press Plan my day on the page (or say "plan my day"). The Claude button at the top opens the doNext session, where the planning happens. On a Mac with the Claude desktop app they can install the page as an app from its menu when that's available.

### Fix the helper
The page's buttons open Claude through the helper `runner_mcp.py`. When they don't:
1. Check the `donext-runner` entry in `~/Library/Application Support/Claude/claude_desktop_config.json` against step 5 above: it's there, its python3 path exists and runs, and the script path exists. Correct what's wrong and keep everything else in the file.
2. Check that the helper answers: `echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | <python3 path> ~/.claude/skills/donext/runner_mcp.py` prints its three tools.
3. Tell the owner to quit Claude (⌘Q) and reopen it, which loads the helper, then press the button again.

### Board presets
A preset is only the board a new owner starts with. It sets `sections` in `config/settings`, and the owner changes anything later on the board or in Settings. Custom sections have a `key`, a `title`, a `column` (1 to 5) and a `rule`: plain words that tell planning which cards go there.

- **Engineering**, for an owner with GitHub: empty `sections`. The page shows its built-in sections: captured, waiting on me, up next, PR reviews, merge train, PRs to refine, drafts and backlog.
- **General**, for everyone else: `hidden: ["prreviews", "train", "waiting", "ship"]`, and these custom sections:
  - `followups`, "Follow-ups", column 2: "Things I promised in a meeting, thread or email, and haven't done yet."
  - `waitingothers`, "Waiting on others", column 3: "Things I asked someone for and am still waiting on. Chase them when they're late."
  - With a ticket desk: `tickets`, "Tickets", column 4: "Open tickets assigned to me." Add other sections that fit the owner's tools the same way, for example "To test" for someone in QA.

## Test onboarding
The maintainer uses this to see setup the way a new owner would, on their own Mac and account, without touching their real doNext. Run it in a new session. Test mode changes only where things are written: everything else runs exactly as for a new owner. Don't ask the tester who they are or which tools they have, and don't assume anything you know about them; find it out as [Set up](#set-up-first-run) does.

1. **Switch to the test files.** In this session, every mention of `~/.claude/donext.json` in this skill and in `PLANNING.md` means `~/.claude/donext-test.json`, and planning collects into `/tmp/donext-test/<date>/` instead of `/tmp/donext/<date>/`. Never read or write `~/.claude/donext.json` or the real page here.
2. **Run [Set up](#set-up-first-run) as written.** Its discovery checks every source this skill ships with and every other connector the session has. Try each one for real and report what it gave: the test is as much about the sources as the questions. Publish the page with the title "doNext (test)". Skip only these steps, because they would collide with the real install, and say for each one what a new owner would have seen:
   - register the helper (it is already registered for the real page)
   - create the doNext session (the real one exists)
   - create the scheduled task `donext-sync` (there is one already)
   - create the sidebar section (it exists)
3. **Plan the first day** when the tester says "plan my day" in this session: follow `PLANNING.md` against the test page. The test page's own buttons (Plan my day, Hand to Claude, refreshes) go through the shared helper, which only knows the real page, so tell the tester to look at the test page, not to press them.
4. **Keep a log as you go.** Note every question you asked, every source and the call that checked it (answered, failed with what error, or not connected), every step that failed or needed the tester's help, and anything on the first board that made no sense.
5. **Report and clean up.** Give the tester the log, worst problem first, and the test page's link. Then ask whether to delete the test page (`delete_artifact`; they confirm it), `~/.claude/donext-test.json` and `/tmp/donext-test/`. Delete only what they agree to.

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
**Get the latest release first:** run `python3 ~/.claude/skills/donext/self_update.py`. It skips an install linked to a git clone (the maintainer's: `git pull` there instead) and one whose owner changed the skill (a `-fork-` version; step 0 handles it). If it printed `updated`, read this file again, because the rest of this flow may have changed. If it printed `current` and the page and `config/meta` already have this version, tell the owner they have the latest and stop.

0. **Check for a fork first.** Read the three versions (master, page, installed). If the page's version or the installed versions carry a `-fork-` suffix, this copy has diverged from the master: **stop and don't change anything.** Tell the owner which versions you found (for example "master 1.4.0, your page 1.3.5-fork-16-dec-26"), that their copy has local changes the update would overwrite, and that they decide how to proceed. Do the same if the page's version is newer than the master's.
1. Read `~/.claude/donext.json` and `config/meta` from the page.
2. Data first: for every migration in `MIGRATIONS.md` newer than `meta.schemaVersion`, in order, read the documents it names, apply its steps with pinned writes (`if_version`), and set `meta.schemaVersion` to that migration's number after each one. If a step can't be applied, stop and tell the owner; never delete their data to make a migration pass.
3. Then the page: read the live page once (`Artifact read`) so the publish is allowed, take `today.html` as it is, and publish it to the same URL. Omit `capabilities` unless this version's `MIGRATIONS.md` entry says to change them.
4. Update the scheduled task's prompt from `SYNC_TASK.md` if it changed.
5. Write `meta.pageVersion`, `meta.skillVersion`, `meta.updatedAt`, and the local file's `skillVersion` and `pageVersion`. Tell the owner in two lines what changed (from `MIGRATIONS.md` and the version notes).

## Changing the page or the skill: every change is versioned
Any change to how the page looks or works, or to this skill's files, gets a new version, whoever makes it and however (through this skill, by hand, or by asking Claude in any chat). There are two kinds of change:
- **A release** by the maintainer (`maintainer` above, a GitHub login), made in the master copy of this skill: bump `version` here and `PAGE_VERSION` in `today.html` (patch for fixes, minor for features), add a line to the version notes in `MIGRATIONS.md`, and publish. Then ship it as a GitHub release, because owners' installs only ever see releases, never plain pushes:
  1. Commit in the repo and push.
  2. `git tag v<version> && git push origin v<version>`
  3. `git archive --format=tar.gz -o /tmp/donext.tar.gz v<version> donext`
  4. `gh release create v<version> /tmp/donext.tar.gz --repo ovidiumds/skills --title "doNext <version>" --notes "<its MIGRATIONS.md line>"`
  Owners get it the next time they plan their day. A push without a release reaches nobody.
- **A fork**: any change made by someone else, or any local change that isn't going into the master skill. Keep the version it started from and add `-fork-<dd>-<mon>-<yy>` with the day it diverged, in lower case: `1.3.5` changed on 5 December 2027 becomes `1.3.5-fork-05-dec-27`. Write it to `PAGE_VERSION` in the page that's published, to `config/meta.pageVersion`, and to `pageVersion` (and `skillVersion`, if the skill files changed) in the local file. A fork that changes again keeps its suffix and its first date.

Before changing anything, check who is asking: compare the owner's GitHub login (`gh api user --jq .login`) with `maintainer`. When in doubt, it's a fork.

For both kinds:
- Any change to the shape of stored data gets a new numbered entry in `MIGRATIONS.md` and a bump of `SCHEMA_VERSION` in `today.html`. New fields must have defaults in the page (`DEFAULT_SETTINGS`) so an older database still works before it is migrated.
- Never rename or drop a collection or field without a migration that moves the data.

## Owner notes
If `~/.claude/donext-notes.md` exists, read it before planning: it holds the owner's own lessons from past runs. Add new feedback from the owner there, not to this skill.
