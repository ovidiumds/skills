# doNext

doNext is a page that Claude fills with your day. It shows what people are waiting on you for, the reviews you owe, your PRs by state, a backlog, and a timeline of the day with what to do now. A background sync keeps it fresh every 15 minutes. The page also hands work to the Claude desktop app: drop one or more cards on Claude to work on them in a session, and plan or replan the day from the page.

The page is a claude.ai artifact. You get your own copy, and only you can open it unless you share it. Your items, plans and settings live in that copy's database, never in this repo.

## What you need

- A Mac with the Claude desktop app (Code tab).
- The GitHub CLI, signed in (`gh auth login`), for your PRs and reviews.
- The Claude connectors for the sources you want: Slack, Gmail, Google Calendar, Notion, Sentry. You can switch any source off later.
- Optional: Apple Notes (an extension in the Claude desktop app). The Chrome tabs and Notion inbox sources need private Chrome extensions, so leave them off.

## Install

Clone this repo into your skills folder, then ask Claude to set it up:

```bash
git clone https://github.com/ovidiumds/skills.git ~/.claude/skills/donext
```

Then, in the Claude desktop app's Code tab, say **"set up doNext"**.

## Updates

Pull the repo, then say **"update doNext"**:

```bash
git -C ~/.claude/skills/donext pull
```

Claude moves your data forward if the new version needs it, and updates the page at the same link. Your data stays as it is.

## For Claude: installing doNext

You are setting doNext up for a new owner. Work through these steps in order.

1. **Check the folder.** The skill must be at `~/.claude/skills/donext/` with `SKILL.md` at its top. If it is somewhere else, ask the owner before you move it.
2. **Check the prerequisites.** Run `gh auth status`. List the connected connectors, and tell the owner which sources will be off because their connector is missing. Don't stop for an optional source.
3. **Run the set up.** Follow "Set up (first run)" in `SKILL.md`, step by step. It asks the owner a few questions, creates their copy of the page, registers the helper `runner_mcp.py` in the Claude desktop app, creates the doNext sidebar section and session, and schedules the 15-minute sync.
4. **Remember who owns the code.** The `maintainer` in `SKILL.md` is the original author, not this owner. Any change this owner makes to the skill is a fork, versioned as `SKILL.md` describes under "Changing the page or the skill". Updates come from `git pull` in this folder, then the "Update the page" flow in `SKILL.md`.
5. **Finish with the owner.** Tell them to restart the Claude app, so it loads the helper. Then they open the page, switch on their sources in Settings (the gear) and press **Plan my day**.

Notes:
- The page reads everything personal from its own database (`config/settings`). Don't edit `today.html` to fit the owner: their name, logins, sources and sections all go into Settings.
- The Notion missions and bugs flow expects databases with an owner or assignee field. Ask the owner for their database links in Settings › Sources › Notion. If they don't track work in Notion, leave Notion off.
- `notion_rows.py`, `sync_notion.py` and the Chrome tabs source need private Chrome extensions. Leave those sources off.
