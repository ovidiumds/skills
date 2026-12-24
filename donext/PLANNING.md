# Planning the day

The output is the owner's doNext page (the URL in `~/.claude/donext.json`), written through its database with the `claude-artifacts` tools. Get the date with `date`, never guess. "The owner" below is the person in `config/settings.you`.

Start by reading `config/settings` from the page and keep it at hand: it says which sources are on, their fields and filters, the people the owner hands work to (collection `people`), custom sections, and the owner's own planning instructions (`planning.initial`, `planning.replan`). The owner's instructions win over the defaults in this file.

## What a good list is
- Every item is an **action with an outcome** ("Approve #812", "Reply to Ana with the deadline"). Never "read thread X": reading is how you find the action.
- **Concise**: a title of a few words, one imperative `action`, links to every source that mentions it.
- **Only the owner's part.** Work often has several people on it: an author, a tester, a reviewer, someone who coordinates. The `action` is what the owner does, nothing that is someone else's job. Find their role from the evidence: who wrote the PR, who it's assigned to, who was asked, who said they'd do it. When the owner only coordinates or helps, the action is that step ("Tell Dana which apps get it today"), and the others' work stays out of it (not "…then enable log mode so George can test"). When nobody waits on the owner for anything, it's not an item.
- **Priority order**: unblock other people first (items in the `unblock` category); then reviews people wait for; then `enable` work that multiplies the team; then the owner's own work, critical path first; nice-to-have last.
- **Check every item for "already done"** before listing it (their reply exists, PR merged, Notion status done, ✅ reaction). Done items are written as done with the evidence, never silently dropped.
- **One home per item**: the same thing seen in Slack, a PR and a mission is one item with all the links.
- Say what is **unverified**. Never present a guess as a fact.

Labels, titles and actions use plain words, a verb first: "Move #4313 out of draft and ask for review", not "#4313 out of draft, reviewer asked".

## Sources
One subagent per enabled source collects it into `/tmp/donext/<date>/<file>`; the main agent never collects raw data itself. Sources switched off in Settings are skipped. Custom sources (`settings.customSources`) each get a subagent too, with their `instructions` as the brief and `<name>.json` as the file.

| Source key | File | Model | Brief |
|---|---|---|---|
| slack | `slack.json` | sonnet | [Slack](#slack) |
| github | `github.json` | sonnet | [GitHub](#github) |
| gmail | `gmail.json` | haiku | [Gmail](#gmail) |
| calendar | `calendar.json` | haiku | [Calendar](#calendar) |
| notion | `notion.json` | haiku | [Notion](#notion) |
| sentry | `sentry.json` | haiku | [Sentry](#sentry-optional) |
| notionInbox | `notion-inbox.json` | haiku | [Notion inbox](#notion-inbox-optional) |
| sessions | `claude-sessions.json` | haiku | [Claude sessions](#claude-sessions) |
| appleNotes | `apple-notes.json` | sonnet | [Apple Notes](#apple-notes-optional) |
| chromeTabs | `chrome-tabs.json` | haiku | [Chrome tabs](#chrome-tabs-optional) |

### File contract
Every file is one JSON object: `{source, collectedAt, status: "ok"|"failed", error, items: [...], unverified: [...]}`. Each item: `key`, `kind` (`question | review | mission | task | meeting | mention | session | tab | alert | fyi`), `title`, `person`, `waitingSince`, `ask`, `state` (`open | done | unknown`), `evidence`, `links` [{label, url}], `related` (entity keys), `details`. Entity keys: `pr:<owner/repo>#<n>`, `notion:<page id>`, `slack:<channel>:<thread ts>`, `gmail:<thread id>`, `cal:<event id>`, `session:<uuid>`, `tab:<tab id>`, `note:<Apple Notes id>`, `sentry:<issue short id>`. Every source puts a Sentry issue it links (a Slack thread or Notion page that points at one) in its item's `links` as `{label: "Sentry", url}` and in `related` as `sentry:<short id>`, so it merges with the Sentry item and the card shows the Sentry icon. On any tool failure the file says `failed` with the exact error; never a partial `ok`. Links are real URLs, never invented.

### Brief template
Spawn every subagent in one message (Agent tool, `general-purpose`, the model from the table):

```
You collect the <source> input for <you.name>'s daily planning. Today is <date> (<weekday>), now is <ISO time>.
Cut-off: <the last planned day> (widen over weekends).
Write one JSON file to /tmp/donext/<date>/<file> following the file contract in
~/.claude/skills/donext/PLANNING.md ("File contract"). Record facts only: no priorities, no advice.
Include items that are already done, with the evidence. On any tool failure write status "failed" with the error.
Never delete, move or clear the folder or other files in it; other collectors write there at the same time.
Read-only: never post, react, archive, close, group or change anything. Do not use Claude Docs tools.
Your final reply is the file path and the item count, nothing else.

Owner: <you.name>, GitHub <you.githubLogin> in <you.githubOrgs>, Slack <you.slackUserId> on <you.slackDomain>.
This source's settings: <the source's fields from config/settings>.
What to keep or skip (the owner's words): <sources.<key>.filter>

<the brief for this source from this file>
```

### Slack
Slack connector tools (deferred).
- Look in six places, sorted by `timestamp`, newest first. Read every page of results (follow the cursor), not only the first:
  1. **Saved items and Slack to-dos** (`is:saved`, `is:todos`), whatever their age.
  2. **Mentions** since the cut-off: of `<@you.slackUserId>`, of each user group in the source's `groups` field (`<!subteam^ID>` when an ID is given, else the handle as a keyword), and `@here` / `@channel` in the channels of the `channels` field. A group or channel-wide mention is an item only when it asks something the owner is the one to answer (their area, their PR, their on-call shift).
  3. **The owner's last threads and DMs**: the 50 latest threads they took part in (`is:thread with:<@id>`) and recent DMs (`with:<@id>`, `channel_types: im,mpim`). Look for a question left after the owner's last reply, and for **promises the owner made** and hasn't kept ("I'll look this afternoon", "ma uit", "revin", "ma ocup").
  4. **The owner's reactions** of the last 7 days: `hasmy::eyes:`, `hasmy::pray:`, `hasmy::+1:`, and any emoji the source's `filter` names. One search per emoji: several in one search must all match, so it finds nothing.
  5. The channels in the source's `channels` field.
  6. **Slack Lists**: the lists in the source's `lists` field, and any list a message to the owner links. `slack_read_list` each; rows assigned to the owner and not done are items, `key` `slack-list:<list id>:<row id>`, link the row.
- **What a reaction means.** 👀 and 🙏 on a person's message are usually "I'll get to it": an item when the message asks the owner for something and nobody has answered or done it. 👍 is usually "noted": an item only when the message asks the owner, by name or in a DM, to do something. A reaction on a bot's alert means "seen": skip it, unless someone asks the owner about it in its thread. Never make an item from a reaction alone; `evidence` says what was asked and that it's still open.
- **Read** the threads and DMs to learn what is asked and whether it's answered, and check the PR or page the message links: it may be merged or done already. Search the owner's own messages (`from:<@id>`) before marking anything open.
- A ✅ reaction (`white_check_mark`, `heavy_check_mark`, `ballot_box_with_check`) on the ask, the thread's first message or its last reply means solved: `state: done`, `evidence: "✅ by <name>"`.
- Permalinks: `https://<you.slackDomain>/archives/<channel>/p<ts without the dot>`, for a thread add `?thread_ts=<parent ts>&cid=<channel>`.
- One item per thread or DM: `person` = who asked, `waitingSince` = their message time, `related` = PRs, pages and issues named.

### GitHub
`gh`, signed in as the owner; search in `you.githubOrgs` (`org:a org:b`), or only the `repos` field when set.
- The owner's open PRs (`author:@me`) with draft or ready, people's review decision (bots such as CodeRabbit don't count as people), checks, mergeable, requested reviewers, last activity.
- Review requests (`review-requested:@me`). For every PR of someone else, `details.waitingOn`: `him` when the owner is requested by name or asked live (Slack) and hasn't reviewed since, or when the author pushed, replied or re-requested after the owner's last review; `author` when the owner left feedback nobody addressed; `nobody` when the owner approved with nothing new since, or it's merged or closed. A team request alone is not a signal.
- The owner's PRs merged or closed since the cut-off, as `state: done`.
- **Mentions**: issues and PRs updated since the cut-off that mention the owner (`mentions:@me`). Read the comment that names them: an item when it asks them something and they haven't answered after it.
- **Questions on the owner's own PRs**: people's comments (not bots) after the owner's last comment or push, in `details.questions`; one that asks something makes the PR's item answer it first.
- **Issues assigned** to the owner (`assignee:@me`, open).

### Gmail
Gmail connector. Inbox since the cut-off, `-category:promotions -category:social`, summary view, every page (follow the page token), plus `is:starred` whatever its age. Keep people writing to the owner, invitations that need an answer and real alerts; skip newsletters and marketing (and whatever the filter says). Check `in:sent` for replies. Link with the thread's `viewUrl`.

### Calendar
Google Calendar connector, the owner's time zone. Primary calendar from today 00:00 to the end of the next working day, plus yesterday. Read every page of `list_calendars`. From the `onCall` and `holidays` fields' calendars: who is on call today, who is off. Tell people apart by their account (email or Slack ID), never by first name: colleagues can share a name with the owner, and a holiday or shift booked from someone else's account is theirs, not a task for the owner. Personal calendars (`sources.calendar.personal`, comma-separated ids): list today's events on each and keep only start and end of the timed ones that aren't marked free, as `kind: personal` items with no title or other details; they are never work. Invitations the owner hasn't answered (`responseStatus: needsAction`) from today through the next 14 days, each an item to accept or decline. One `meeting` item per event with start, end, the owner's `responseStatus`, attendees, `htmlLink`, agenda link; one `fyi` item with free blocks of 90 minutes or more, who's off and who's on call.

### Notion
Notion connector. The databases in the `databases` field: rows the owner owns or is assigned, not done. For active missions read the page: ETA, sub-missions, blocking and blocked-by. One item per mission, bug or task. When the Notion inbox source is off, also read the comments on those pages (`notion-get-comments`): an unanswered one that names the owner or replies to them is an item. If the filter names a script for queries (for example `notion_rows.py`), use it instead of the connector's query.

### Sentry (optional)
Sentry connector (load its tools with ToolSearch "sentry"). `search_issues` with query `is:unresolved assigned:me`, period `90d`, limit 100, per project in the `projects` field if set. One item per issue (`kind: alert`): the title says what to do about the error in plain words (for example "Fix User.DoesNotExist on the user endpoint"), never the issue's short id; link `{label: "Sentry", url}` with the URL `https://<org>.sentry.io/issues/<SHORT-ID>` (always this form, so the same issue is recognised on every card); `key` `sentry:<shortId>`; `waitingSince` the issue's first seen, `details` with project, events, users affected and last seen. An issue resolved or ignored since the cut-off (`is:resolved assigned:me`, then `is:ignored assigned:me`, period `7d`) is `state: done` with that as evidence. Read-only: never assign, resolve or comment.

### Notion inbox (optional)
Only with the notion-inbox Chrome extension: `node ~/workspace/notion-inbox/dist/cli/index.js inbox --limit 60`. Follow mentions and comments into Notion to see what's asked and whether the owner replied. Never archive or mark read.

### Claude sessions
`python3 -I ~/.claude/skills/donext/claude_sessions.py --prs`: every open session with its sidebar section, last activity, summary, what it needs and PR states. One item per session, link `claude://claude.ai/epitaxy/local_<uuid>`.

### Apple Notes (optional)
Only with the Apple Notes extension (`list_notes`, `get_note_content`; load them with ToolSearch "apple notes"). `list_notes` (per folder in the source's `folders` field, if set), paging with a larger limit until the notes are older than the cut-off; keep the notes changed since then, and read each with `get_note_content`. The owner jots work things here: ideas, follow-ups, things to tell someone, budgets to check. Keep only the work ones; skip personal notes (shopping, sport, trips, money between friends, family) without recording them. One item per thing to do, not per note: a note with three follow-ups is three items. Write the title in English as an action, even when the note is in another language; `person` is whoever the thing is for or about when the note names them; `key` is `note:<id>:<n>`, n counting the things in that note, so a replan recognises them; `waitingSince` is the note's change date; `evidence` names the note. No links (notes have no web address). Read-only: never edit, move or delete a note.

### Chrome tabs (optional)
Only with the tab-bridge Chrome extension: `node ~/workspace/tab-bridge/dist/cli/index.js state`. One item per tab (id, group, title, URL) plus one `fyi` with the groups and duplicate URLs. Read-only.

## Steps

### Update first
Run `python3 ~/.claude/skills/donext/self_update.py` before anything else. It installs the latest doNext release from GitHub when there is a newer one, and prints one line:
- `current …` or `skipped: …`: plan as usual.
- `updated A -> B`: the skill's files changed under you. Read `SKILL.md` again and run its "Update the page" flow from step 0, which moves the data and the page to the new version, then read this file again and plan with the new version. Tell the owner in one line which version they got.

### Preflight
Check every enabled source with one cheap call, in parallel (Slack user search, `gh auth status`, Gmail search with page size 1, `list_calendars`, `notion-get-self`, Sentry `whoami`, the sessions script, the extensions' status). Write the result to `config/status` on the page as `{<source key>: {ok, checkedAt, error}}`: the Settings page shows it. Fix only what's cheap (load deferred tools, restart an extension's daemon). If a source is still failing, stop and tell the owner which one and the one thing they have to do; don't plan around a broken source unless they switch it off in Settings.

Refresh hours: when `config/settings.sync` differs from `config/status.sync`, change the schedule as `set_sync_hours` in `SKILL.md` describes.

### 0. Reconcile what is still open
Read `items` (`db_list`; `python3 page_data.py load <dir>` saves what you read to files), the last planned day, and `notes`/`requests` with status `new`. For each open item check live state (PR merged or reviewed, the owner's reply exists, ✅, Notion done, invite answered) and mark the done ones `status: done`, `doneOn`, `doneAt` (now), `doneBy: "plan"`, `evidence` (why it's done, in one line: History shows it). Never reopen what the owner ticked, parked or dropped, nor an item with `keepOpen` (the owner brought it back), and never change an order they dragged. Handle every new note and set it `done` with a one-line `answer`. An item's own `notes` field is the owner's context on it: read it when deciding the item's action and placement, and never overwrite or clear it.

### 1. Collect
Create `/tmp/donext/<date>/` (remove leftovers from an earlier run that day). Spawn the subagents, wait for all, check every file parses and says `ok`. A failed source stops the plan as in Preflight. Write `config/status.<source>.collectedAt` = now for every source collected (the page's refresh menu shows it).

### 2. Aggregate
- Deduplicate on `key` and `related`; keep the union of links and the earliest `waitingSince`.
- **One piece of work, one card.** A Sentry error, the Slack thread about it, the Notion bug and the PR that fixes it are one card holding all their links. Cross-check every Sentry issue before giving it a card of its own:
  - Search for its short id and its error title in the owner's open PRs (`gh search prs --author @me --state open "<short id>"`, then the title, body and branch of each), in the Slack threads and Notion pages collected today, and in the open cards on the board (their titles, notes and links).
  - A match means the issue's link goes on that card. When the PR is on a card, that card is the home; otherwise the Slack or Notion card is.
  - Only an issue nothing else mentions gets its own card.
  - `card_check.py` refuses a second card for a PR or a Sentry issue, so a refusal means the match was missed: add the link to the card it names instead.
- An assigned Sentry issue with no ask and no recent events (last seen over 14 days ago) goes to `later`; one still firing is the owner's to fix or hand off, placed like other `ship` work.
- Find the work behind every ask: an ask often already has the owner's PR or session. Then it's one item whose action follows the PR's state (no reviewer: request one; waiting: nudge; changes requested: address them; approved: merge and deploy, then reply; merged: reply with what shipped).
- Validate every candidate at its source; done ones become done items with evidence.
- Give each item only the owner's part (see "Only the owner's part"). A PR by someone else is never the owner's to test, fix, merge or deploy unless they were asked to by name.
- Every open mission, bug and task of the owner's in Notion is on a card, with `notionRow` set to its page id (no dashes) so the sync ticks the card off when the row closes. A mission carried by a PR card goes on that card (add the Notion link); otherwise it gets its own. The 15-minute sync adds a card (`notion-<page id>`) for a row that shows up between plans.
- A card with `titleByMe: true` has a title the owner wrote: never rename it.
- A card the owner flagged `important: true` (for other people's PRs waiting on review, which have no card, the flag sits in `lists/important` as `byId: {"rv:<repo>-<number>": true}`) (the flag on the card) goes first within its tier and into today's plan before unflagged work of the same tier. Only the owner sets or clears the flag.
- Every open PR of the owner's is on a card. Related PRs (a stack, the DS and PD halves of one change) share one card; a PR no ask points at gets its own, placed by its state like any other `ship` work, and old untouched ones go to `later`. The 15-minute sync adds a card for a PR opened between plans (`pr-<repo>-<number>`); planning may merge it into a better card, keeping the PR link. One piece of work is on one card only: when two open cards link the same PR, or come from the same Claude session (a session link on the card, or a PR that session opened), whatever state each PR is in, merge them into the one planning or the owner made (it takes the other's links, notes and, if it sat in Later, its lane and next step) and archive the other with `mergedInto`. The sync does this too (`sync_prs.py`). A PR whose card the owner dropped, parked or ticked off stays as they left it. Before any `db_write` that creates a card or adds PR links to one, save the board (`db_query` on `items` with `as_file`) and the ops to a file, and run `python3 card_check.py <board file> <ops file>`. It fails, naming the card that already holds it, when a PR or a Sentry issue would land on a second card: put it on that card instead. The page enforces the same rule: if a PR or Sentry issue ever lands on two cards, it keeps it on one and takes it off the other.
- Other people's PRs are not written as items: the page lists them from `lists/reviews`. Reviews asked for live outside GitHub become items whose link is that PR.
- Place each item with `lane`: `unblock` (someone waits on the owner, no PR of theirs), `reviews` (a review asked outside GitHub), `ship` / `train` (the owner's own PR work; the page sorts these by PR state), `later`, or the `key` of a custom section whose `rule` fits it.

### 3. Sessions
`lists/prs`, `lists/reviews` and `lists/sessions` keep `items` as an object by id: write only the rows that change. Classify every open session in `lists/sessions` with `rec` (`keep`, `decide`, `archive`, `park`) and a `reason`. Never archive on your own; the owner picks on the page.

### 4. Chrome tabs (only with the extension)
Mirror the owner's PR groups (`groups` field): own PRs by state, reviews waiting on them in "To review". Close tabs of merged or closed PRs and of reviews the owner already approved; ask before any other close. Take a `snapshot_save` first.

### 5. Write the page
Read the current documents right before writing and pin every write with `if_version`; the owner edits the page all day, and their changes win.
- **Items** (`items/<short id>`): `lane`, `title` (what the work is, from the PR title when there is one), `action`, `person`, `urgency` (`urgent | normal | low`), `waitingSince` (when someone asked; leave it out when nobody is waiting, and the clock counts from `firstSeen`), `firstSeen` (the day it landed on the list; never moved), `links`, `status`, and for hand-off candidates `suggest: {to: <people id>, why}` with a ready `draft`.
- **Category** (`category`): what the item does for the team, independent of its section (a PR, a Slack ask or a captured note can be any of them). Set it on every open item you write, and leave an owner's choice alone (keep the stored value when it differs from yours):
  - `unblock`: unblocks the team to ship, fix or enable something. Someone is stuck until it's done: a review they wait on, an answer, a decision, a broken build or environment.
  - `enable`: multiplies the team's output over time: tooling, CI, docs, shared libraries, a process that removes a recurring cost.
  - `ship`: work shipped, the owner's regular delivery.
  - leave it out when it's unclear; the page shows the item untagged.
  Review rows aren't stored items: write their categories to `lists/categories` as `byId: {<row id, e.g. rv:django-4416>: <category>}` (read it first, keep existing entries, pin the write).
  For every `unblock` item also write `blocked`: who is held up until it's done, as first names the owner uses (`["Daniel"]`), or a team as `"team:<name>"` (`["team:Backend"]`). Review rows need nothing: their author is the one blocked.
  Unblock comes first when ordering and planning blocks, then enable, then ship.
- **Faces**: every name the page shows (`person`, `blocked`, review authors from `lists/authors`) should have a Slack picture in `lists/faces`. For a name missing from `byName`, find the person with the Slack connector's `slack_search_users` (`response_format: "detailed"` gives `Profile Pic`); when a first name matches several people, decide from the item's Slack thread (who wrote it) and skip the name if still unsure. Put `{name: {slackId, url}}` in a file, run `python3 ~/.claude/skills/donext/slack_faces.py <file>`, and merge its `byName` and `slackIds` into `lists/faces` (pinned write, keep existing entries).
- **Working hours**: `settings.you.workStart` and `settings.you.leaveAt` when set. Left empty, the day starts 30 minutes before its first plan and lasts 8h30: on the first run of a day write `firstPlannedAt` = now (never overwrite it later), start = that time − 30 minutes, end = start + 8h30. Write `leaveAt` on the day only when the owner names a time for that day (a replan's "leave at 17:30"); the page then uses it over the computed end.
- **The day** (`days/<date>`): `theme` (the one outcome that makes the day a win) and `focusItem`; `meetings` [{start, end, title, url}]; `onCall` [{name, role}]; `limits` from `settings.planning.limits`; `collectedAt`; `firstPlannedAt` (first run only); `blocks` [{id, start, end, label, kind: focus|batch|rest, serves: unblock|train|reviews|decide|focus|rest|any, item?, meeting?}] from now until the end of working hours; `planned` {item id: {block, order}}.
- **Up next** (`days/<date>.upNext`): rank every open card that would otherwise sit in the Backlog (no PR in the merge train, reviews or drafts, not in today's blocks), the whole backlog included, by the same rules as the day. Today's plan takes the top; the next five go here as `[{item, why}]`, best first. `why` is one short line a reader understands at a glance ("Dana asked twice", "blocks the identity rollout", "due Friday"). Keep the entries the owner added (`byMe: true`) where they are, never re-add an id in `upNextDismissed`, and don't pick cards that are in another section. A card that sat in Up next for days without being started stays there unless it no longer ranks; it doesn't jump into today's blocks by itself.
- **Personal time** is fixed like a meeting: one block per personal event, `{id: "p-<event id, first 24 chars>", start, end, label: "Personal", kind: "personal", serves: "rest", personal: true}`. Never plan work over it. A work meeting that overlaps one keeps its block and gets `clash: true`; name each clash in the report so the owner can move one of them.
- **Every block points somewhere.** A block is either a meeting from the calendar (`meeting: <event id>`, label = the event title), personal time, or holds at least one item on the board (`item`, and those items' `planned.<id>.block`). Only lunch and the end-of-day shutdown may stand alone. When a block needs work that isn't on the board yet, create the item first: for example "Prepare the 15:30 interview" (lane `unblock`, `links` to the calendar event and the agenda), or "Answer the open threads" with each thread as its own item. The page uses these links: clicking a block or the Now card pulses its items on the board.
- **A block holds one piece of work.** Cards share a block only when they belong together: the same mission, project, PR stack, thread or person, so working through them is one train of thought. A batch of the same quick action (answering the people who wait, a round of reviews) counts as one piece of work too. Never put unrelated cards in one block just to fill it: give each its own block, or leave it on the board for another day. A focus block holds one card, or the cards of one piece of work; a batch holds at most 4 cards. When more cards fit a batch, split it into two blocks or leave the rest on the board.
- **A block lasts as long as its next step takes, not as long as the gap.** Size it from what's left to do on each card, the PR's state included, and add the cards up:
  - merge and deploy an approved PR: 15 minutes; move a PR out of draft and ask for a review, or nudge a reviewer: 10 minutes;
  - answer someone or make a decision: 15 minutes;
  - review someone's PR: 15 minutes for a small diff, 30 for a medium one, 60 for a large one;
  - write or fix code, address review comments, write a plan or investigate: 60 to 90 minutes, longer only when the card says so.
  Round the block up to 15 minutes. Time a short block doesn't use goes to the next card in priority order or stays free; never stretch a block to fill a gap.
- Default block rules (the owner's `planning.initial` overrides them): the first block starts now with the most important open item; meetings are fixed blocks with `meeting: <event id>`; a 30-minute unblock batch early when people wait; a reviews batch when reviews wait; a short merge block when PRs are approved; focus blocks of 90 minutes or more in free gaps, for cards whose next step is building or investigating; lunch around midday; a 30-minute shutdown before the end of working hours.
- Finish by running the sync once (`SYNC_TASK.md` steps) so the lists are complete.

Before finishing, re-read every item against its source once more.

### Replan
The page sends `now`, `leaveAt`, an optional `mostImportant` item and a `note`. Don't re-collect. Rebuild `blocks` from now to the end of working hours (the page's `leaveAt` when sent) with the rules above and the owner's `planning.replan` instructions: the first block holds `mostImportant` (or your pick), which also becomes `focusItem`; keep past blocks; keep meeting blocks; update `planned`; rebuild `upNext` as "Up next" says. Write `replannedAt` = now on the day, so the app can say the plan is ready. Report the new plan in two lines.

### 6. Report
Short: what you ticked off as done, the goal and the shape of the day, what you couldn't verify, any decision you need from the owner. Link the page.
