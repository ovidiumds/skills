# doNext

doNext is a page that Claude fills with your day. It shows what people are waiting on you for, the reviews you owe, your PRs by state, a backlog, and a timeline of the day with what to do now. A background sync keeps it fresh every 15 minutes. The page also hands work to the Claude desktop app: drop one or more cards on Claude to work on them in a session, and plan or replan the day from the page.

The page is a claude.ai artifact. You get your own copy, and only you can open it unless you share it. Your items, plans and settings live in that copy's database, never in this repo.

## What you need

- A Mac with the Claude desktop app (Code tab).
- The Claude connectors for the tools you work in: Slack, Gmail, Google Calendar, Notion, Sentry, or others such as a ticket desk. Set up finds the ones you have and switches on only those.
- Only if you work with code: the GitHub CLI, signed in (`gh auth login`), for your PRs and reviews.
- Optional: Apple Notes (an extension in the Claude desktop app). The Chrome tabs and Notion inbox sources need private Chrome extensions, so leave them off.

## Install

In the Claude desktop app's Code tab, say:

> install doNext from https://github.com/ovidiumds/skills

Claude downloads the latest release into `~/.claude/skills/donext` and sets it up with you. You need no GitHub account and no `git`. To download it yourself instead, run this in Terminal, then say **"set up doNext"**:

```bash
mkdir -p ~/.claude/skills && curl -fsSL https://github.com/ovidiumds/skills/releases/latest/download/donext.tar.gz | tar -xz -C ~/.claude/skills
```

## Updates

Updates are automatic. Each time Claude plans your day, it first checks for a new doNext release, installs it, and updates your page at the same link. Your items, plans and settings stay as they are; if a new version needs your data in another shape, Claude moves it forward. To update right away, say **"update doNext"**.

Only releases reach you, never work in progress in this repo.

Each release is listed in [MIGRATIONS.md](MIGRATIONS.md), newest first.

## For Claude: installing doNext

You are setting doNext up for a new owner. Work through these steps in order.

1. **Download the skill** when `~/.claude/skills/donext/SKILL.md` doesn't exist yet:

   ```bash
   mkdir -p ~/.claude/skills && curl -fsSL https://github.com/ovidiumds/skills/releases/latest/download/donext.tar.gz | tar -xz -C ~/.claude/skills
   ```

   If `~/.claude/skills/donext` is already there, ask the owner before you replace it.
2. **Don't ask what you can look up.** Set up starts by checking every connector and `gh` on its own, and asks the owner only to confirm. Many owners have no GitHub; that's normal.
3. **Run the set up.** Follow "Set up (first run)" in `SKILL.md`, step by step. It asks the owner a few questions, creates their copy of the page, registers the helper `runner_mcp.py` in the Claude desktop app, creates the doNext sidebar section and session, and schedules the 15-minute sync.
4. **Remember who owns the code.** The `maintainer` in `SKILL.md` is the original author, not this owner. Any change this owner makes to the skill is a fork, versioned as `SKILL.md` describes under "Changing the page or the skill". Updates are automatic: planning runs `self_update.py`, which installs the latest GitHub release. "Update the page" in `SKILL.md` covers an update on request.
5. **Finish with the owner.** Tell them to restart the Claude app, so it loads the helper. Then they open the page, switch on their sources in Settings (the gear) and press **Plan my day**.

Notes:
- The page reads everything personal from its own database (`config/settings`). Don't edit `today.html` to fit the owner: their name, logins, sources and sections all go into Settings.
- The Notion missions and bugs flow expects databases with an owner or assignee field. Ask the owner for their database links in Settings › Sources › Notion. If they don't track work in Notion, leave Notion off.
- `notion_rows.py`, `sync_notion.py` and the Chrome tabs source need private Chrome extensions. Leave those sources off.
