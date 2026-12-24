"""Refreshes everything doNext shows from GitHub, in a few GraphQL calls.

It reads the items saved by `page_data.py load <dir>` and prints JSON with:
- patches: per item, its PR links with fresh title, state, review decision and checks,
  plus status "done" for items GitHub shows are finished;
- open_pr_list: the owner's open PRs across their GitHub organizations, for the PR page;
- reviews: other people's PRs waiting on his review, for the Reviews section;
- new_items: a card for each of the owner's open PRs that no card links to yet, so every one of them is on the board.

Claude applies them with one `db_write`, pinning each write to the version it listed.

Usage: sync_prs.py <items dir> [<settings.json>]. The settings file is the page's config/settings document;
its you.githubLogin and you.githubOrgs say whose PRs these are and where to look.
"""

import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sync_sessions import SESSION_ID, sessions_by_own_pr

CODERABBIT = "coderabbitai"
ME = ""
ORGS: list[str] = []


def load_settings(path: str | None) -> None:
    """Reads the owner's GitHub login and organizations from the page's settings, or asks gh who is signed in."""
    global ME, ORGS
    you = json.loads(Path(path).read_text()).get("you", {}) if path else {}
    ME = you.get("githubLogin") or subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True).stdout.strip()
    ORGS = you.get("githubOrgs") or []


def org_filter() -> str:
    return " ".join(f"org:{org}" for org in ORGS)
PR_URL = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/pull/(\d+)")

PR_FIELDS = """
  number title url updatedAt isDraft state mergeable reviewDecision baseRefName headRefName
  repository { name owner { login } }
  author { login }
  commits(last: 1) { nodes { commit { committedDate statusCheckRollup { state contexts(first: 80) { nodes { __typename ... on CheckRun { name status conclusion } ... on StatusContext { context state } } } } } } }
  allReviews: reviews(last: 50) { nodes { state submittedAt author { login __typename } } }
  reviewRequests(first: 10) { nodes { requestedReviewer { ... on User { login } ... on Team { name } } } }
  baseChanges: timelineItems(last: 5, itemTypes: [BASE_REF_CHANGED_EVENT]) { nodes { ... on BaseRefChangedEvent { previousRefName } } }
"""
REVIEW_FIELDS = """
  reviews(last: 40) { nodes { author { login } state submittedAt } }
  timelineItems(last: 40, itemTypes: [REVIEW_REQUESTED_EVENT]) {
    nodes { ... on ReviewRequestedEvent { createdAt requestedReviewer { ... on User { login } } } }
  }
"""


def graphql(query: str, **variables: str) -> dict | None:
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for name, value in variables.items():
        args += ["-f", f"{name}={value}"]
    result = subprocess.run(args, capture_output=True, text=True)
    return json.loads(result.stdout)["data"] if result.returncode == 0 else None


def search(query: str, fields: str) -> list[dict] | None:
    data = graphql(
        f"query($q: String!) {{ search(query: $q, type: ISSUE, first: 100) {{ nodes {{ ... on PullRequest {{ {fields} }} }} }} }}",
        q=query,
    )
    return [node for node in data["search"]["nodes"] if node] if data else None


# "Backend approval" waits for a person's approval, which the review state already covers.
IGNORED_CHECKS = {"Backend approval"}
FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
RUNNING = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}


def checks_state(pull_request: dict) -> str | None:
    """Works out the checks from each run, leaving out the approval gate and cancelled or skipped runs.

    GitHub's rollup stays "pending" on every PR while "Backend approval" waits for a person, and a
    run cancelled by a newer push turns it red, so the rollup alone can't tell a green PR apart.
    """
    commits = pull_request["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    if not rollup:
        return None
    states = []
    for check in rollup["contexts"]["nodes"]:
        if (check.get("name") or check.get("context")) in IGNORED_CHECKS:
            continue
        states.append(check.get("conclusion") or check.get("status") or check.get("state"))
    if any(state in FAILED for state in states):
        return "failure"
    if any(state in RUNNING for state in states):
        return "pending"
    return "success" if states else None


def review_verdicts(pull_request: dict) -> tuple[str, str | None, list[str], list[str]]:
    """Works out approval from people only, plus CodeRabbit's own verdict.

    GitHub's reviewDecision counts bot approvals (CodeRabbit can approve), so it says
    "approved" on PRs no person has looked at. Each reviewer's last approve, request for
    changes or dismissal is their verdict; comments don't change it.
    """
    verdicts = {}
    for review in sorted(pull_request["allReviews"]["nodes"], key=lambda r: r["submittedAt"] or ""):
        author = review["author"] or {}
        if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED") and author.get("login"):
            verdicts[author["login"]] = (review["state"], author.get("__typename"))

    people = {login: state for login, (state, kind) in verdicts.items() if kind != "Bot"}
    approved_by = [login for login, state in people.items() if state == "APPROVED"]
    changes_by = [login for login, state in people.items() if state == "CHANGES_REQUESTED"]
    if changes_by:
        review = "changes"
    elif approved_by:
        review = "approved"
    else:
        review = "required"
    coderabbit = {"APPROVED": "approved", "CHANGES_REQUESTED": "changes"}.get(verdicts.get(CODERABBIT, ("", ""))[0])
    return review, coderabbit, approved_by, changes_by


def summary(pull_request: dict) -> dict:
    """The fields every PR chip needs: state, review by people, CodeRabbit's verdict and checks."""
    if pull_request["state"] == "OPEN":
        state = "draft" if pull_request["isDraft"] else "open"
    else:
        state = pull_request["state"].lower()
    review, coderabbit, approved_by, changes_by = review_verdicts(pull_request)
    return {
        "repo": pull_request["repository"]["name"],
        "owner": pull_request["repository"]["owner"]["login"],
        "number": pull_request["number"],
        "title": pull_request["title"],
        "url": pull_request["url"],
        "state": state,
        "review": review,
        "coderabbit": coderabbit,
        "approvedBy": approved_by,
        "requested": [r["requestedReviewer"]["login"] for r in pull_request["reviewRequests"]["nodes"] if (r.get("requestedReviewer") or {}).get("login")],
        "requestedTeams": [r["requestedReviewer"]["name"] for r in pull_request["reviewRequests"]["nodes"] if (r.get("requestedReviewer") or {}).get("name")],
        "changesBy": changes_by,
        "checks": checks_state(pull_request),
        "updatedAt": pull_request["updatedAt"],
        "author": (pull_request.get("author") or {}).get("login"),
        "base": pull_request.get("baseRefName"),
        "head": pull_request.get("headRefName"),
        "conflicts": pull_request.get("mergeable") == "CONFLICTING",
        "previousBases": [e["previousRefName"] for e in (pull_request.get("baseChanges") or {}).get("nodes") or [] if e],
    }


def fetch_linked_prs(numbers: set[tuple[str, str, str]]) -> dict[tuple, dict]:
    if not numbers:
        return {}
    keys = sorted(numbers)
    parts = [
        f'p{i}: repository(owner: "{owner}", name: "{repo}") {{ pullRequest(number: {number}) {{ {PR_FIELDS} }} }}'
        for i, (owner, repo, number) in enumerate(keys)
    ]
    data = graphql("query { " + " ".join(parts) + " }") or {}
    return {key: summary(data[f"p{i}"]["pullRequest"]) for i, key in enumerate(keys) if data.get(f"p{i}")}


def open_prs_of(owner: str, repo: str) -> list[dict]:
    data = graphql(
        f'query {{ repository(owner: "{owner}", name: "{repo}") {{ pullRequests(states: OPEN, first: 100, orderBy: {{field: UPDATED_AT, direction: DESC}}) {{ nodes {{ {PR_FIELDS} }} }} }} }}'
    )
    return data["repository"]["pullRequests"]["nodes"] if data else []


def review_stacks(reviews: list[dict]) -> list[dict]:
    """Groups the reviews that belong to a stack (each PR based on the branch of the one below it).

    Each stack lists every open PR in the chain from the one based on master up to the top, so he
    sees the whole stack in review order, including the PRs that don't wait on him.
    """
    waiting = {(r["repo"], r["number"]): r for r in reviews}
    stacks, seen = [], set()
    for owner, repo in sorted({(r.get("owner") or (ORGS[0] if ORGS else ""), r["repo"]) for r in reviews}):
        by_head = {pr["headRefName"]: pr for pr in open_prs_of(owner, repo)}
        children = {}
        for pr in by_head.values():
            children.setdefault(pr["baseRefName"], []).append(pr)
        for review in (r for r in reviews if r["repo"] == repo):
            if (repo, review["number"]) in seen or review.get("head") not in by_head:
                continue
            bottom = by_head[review["head"]]
            while bottom["baseRefName"] in by_head:
                bottom = by_head[bottom["baseRefName"]]
            chain, current = [bottom], bottom
            while children.get(current["headRefName"]):
                above = children[current["headRefName"]]
                current = next((pr for pr in above if (repo, pr["number"]) in waiting), above[0])
                chain.append(current)
            if len(chain) < 2:
                continue
            seen.update((repo, pr["number"]) for pr in chain)
            stacks.append({
                "repo": repo,
                "base": bottom["baseRefName"],
                "prs": [{**summary(pr), "kind": (waiting.get((repo, pr["number"])) or {}).get("kind"),
                         "since": (waiting.get((repo, pr["number"])) or {}).get("since")} for pr in chain],
            })
    return stacks


def waiting_review(pull_request: dict) -> dict | None:
    """Decides whether someone's PR waits on him, and since when.

    It waits when his review is requested and he hasn't reviewed since, or when he left
    comments or asked for changes and the author pushed after that (the author often says
    "please look again" in Slack without re-requesting on GitHub). A draft, a PR with conflicts or one
    with failing checks doesn't wait on him: the author has to move first.
    """
    pr = summary(pull_request)
    if pr["state"] == "draft" or pr["conflicts"] or pr["checks"] == "failure":
        return None

    my_reviews = [r for r in pull_request["reviews"]["nodes"] if (r["author"] or {}).get("login") == ME and r["state"] != "PENDING"]
    last_review = max(my_reviews, key=lambda r: r["submittedAt"]) if my_reviews else None
    requests = [
        e["createdAt"] for e in pull_request["timelineItems"]["nodes"]
        if e and (e.get("requestedReviewer") or {}).get("login") == ME
    ]
    last_request = max(requests) if requests else None
    commits = pull_request["commits"]["nodes"]
    last_commit = commits[0]["commit"]["committedDate"] if commits else None

    if last_review is None:
        if not last_request:
            return None
        kind, since = "requested", last_request
    elif last_request and last_request > last_review["submittedAt"]:
        kind, since = "rereview", last_request
    elif last_review["state"] != "APPROVED" and last_commit and last_commit > last_review["submittedAt"]:
        kind, since = "rereview", last_commit
    else:
        return None

    return {**pr, "author": pull_request["author"]["login"], "kind": kind, "since": since}


def item_status_after_sync(item: dict, pr_states: list[str]) -> str | None:
    """Ticks off items whose PRs are all finished: a card follows its PRs through draft, review and
    merge, and closes only once they are merged (or closed, next to at least one merged)."""
    if item.get("status") != "open" or item.get("keepOpen") or not pr_states:
        return None
    all_finished = all(state in ("merged", "closed") for state in pr_states)
    if item.get("lane") == "reviews" and all_finished:
        return "done"
    if all_finished and "merged" in pr_states:
        return "done"
    return None


def next_step(pr: dict) -> str:
    """The owner's next move on their own PR, from where it stands on GitHub."""
    if pr["checks"] == "failure":
        return "Fix the failing checks."
    if pr["state"] == "draft":
        return "Take it out of draft and ask for a review."
    if pr["review"] == "changes":
        return "Address the requested changes."
    if pr["review"] == "approved":
        return "Merge and deploy it."
    if not pr["requested"]:
        return "Ask for a review."
    return "Nudge the reviewers."


def pr_card(pr: dict) -> dict:
    """A card for an open PR of the owner's that the board doesn't show yet. Recent work goes to Ship, older to the backlog."""
    updated = datetime.fromisoformat(pr["updatedAt"].replace("Z", "+00:00"))
    recent = datetime.now(timezone.utc) - updated < timedelta(days=14)
    link_fields = ("title", "state", "review", "coderabbit", "approvedBy", "changesBy", "requested", "requestedTeams", "checks", "author", "url")
    return {
        "title": pr["title"],
        "action": next_step(pr),
        "category": "ship",
        "lane": "ship" if recent else "later",
        "links": [{"label": f"PR #{pr['number']}", **{key: pr[key] for key in link_fields}}],
        "status": "open",
        "firstSeen": date.today().isoformat(),
        "evidence": "Open PR of mine that no card showed yet",
    }


def pr_keys(item: dict) -> set:
    return {match.groups() for link in item.get("links") or [] if (match := PR_URL.match(link.get("url", "")))}


def work_keys(item: dict, own_sessions: dict) -> set:
    """Names the pieces of work a card is about: its PRs, the Claude sessions it links, and the sessions that
    opened its PRs. Two cards sharing any of them are the same work."""
    keys = set(pr_keys(item))
    for link in item.get("links") or []:
        url = link.get("url", "")
        if match := SESSION_ID.search(url):
            keys.add(("session", match.group(1)))
        keys |= {("session", session_id) for session_id in own_sessions.get(url.rstrip("/"), [])}
    return keys


def merge_cards_of_the_same_work(items: dict, own_sessions: dict) -> dict:
    """Folds open cards about the same work into one card: cards that link the same PR, or PRs and sessions of
    the same Claude session, whatever state each PR is in. The card the owner or planning made survives over
    one the sync added for a PR (`pr-...`), else the oldest. It takes the others' links and notes, and their
    lane and next step when it sat in Later. The others are archived with `mergedInto`."""
    patches: dict = {}
    open_cards = {doc_id: item for doc_id, item in items.items() if item.get("status") == "open"}
    merged_away: set = set()
    for doc_id, item in sorted(open_cards.items(), key=lambda pair: (pair[0].startswith("pr-"), pair[1].get("firstSeen") or "", pair[0])):
        if doc_id in merged_away:
            continue
        keys, twins = work_keys(item, own_sessions), []
        while grown := [other for other, card in open_cards.items()
                        if other != doc_id and other not in merged_away and other not in twins
                        and work_keys(card, own_sessions) & keys]:
            for other in grown:
                twins.append(other)
                keys |= work_keys(open_cards[other], own_sessions)
        if not twins:
            continue
        survivor = {**item, **patches.get(doc_id, {})}
        links = list(survivor.get("links") or [])
        for twin_id in twins:
            twin = open_cards[twin_id]
            urls = {link.get("url") for link in links}
            links += [link for link in twin.get("links") or [] if link.get("url") not in urls]
            if twin.get("notes", "").strip() and twin["notes"].strip() not in survivor.get("notes", ""):
                survivor["notes"] = "\n\n".join(filter(None, [survivor.get("notes", "").strip(), twin["notes"].strip()]))
            if survivor.get("lane") == "later" and twin.get("lane") not in (None, "later"):
                survivor["lane"], survivor["action"] = twin["lane"], twin.get("action") or survivor.get("action")
            for field in ("notionRow", "person", "blocked"):
                if twin.get(field) and not survivor.get(field):
                    survivor[field] = twin[field]
            same_pr = pr_keys(twin) & pr_keys(survivor)
            patches[twin_id] = {"status": "archived", "mergedInto": doc_id,
                                "evidence": f"Same {'PR' if same_pr else 'Claude session'} as the card {doc_id}"}
            merged_away.add(twin_id)
        survivor["links"] = links
        patches[doc_id] = {field: survivor[field] for field in ("links", "notes", "lane", "action", "notionRow", "person", "blocked")
                           if field in survivor and survivor[field] != item.get(field)}
    return patches


def main(items_dir: str) -> None:
    items = {path.stem: json.loads(path.read_text()) for path in Path(items_dir).glob("*.json")}
    items = {doc_id: body.get("data", body) for doc_id, body in items.items()}

    linked = {
        match.groups()
        for item in items.values()
        if item.get("status") not in ("done", "archived")
        for link in item.get("links") or []
        if (match := PR_URL.match(link.get("url", "")))
    }
    fresh_prs = fetch_linked_prs(linked)

    patches = {}
    for doc_id, item in items.items():
        links = item.get("links") or []
        merged_heads = {link.get("head") for link in links if link.get("head") and link.get("state") == "merged"}
        merged_heads |= {fresh["head"] for link in links
                         if (match := PR_URL.match(link.get("url", ""))) and (fresh := fresh_prs.get(match.groups())) and fresh["state"] == "merged"}
        new_links, item_pr_states = [], []
        for link in links:
            match = PR_URL.match(link.get("url", ""))
            fresh = fresh_prs.get(match.groups()) if match else None
            if fresh:
                stacked_on = next((base for base in [link.get("base"), *fresh.get("previousBases", [])] if base in merged_heads), None)
                link = {**link, **{k: fresh[k] for k in ("title", "state", "review", "coderabbit", "approvedBy", "changesBy", "requested", "requestedTeams", "checks", "author", "base", "head")}}
                if stacked_on:
                    # GitHub moves a PR onto master once the PR below it merges; the card keeps the stack's order.
                    link["base"] = stacked_on
                item_pr_states.append(fresh["state"])
            new_links.append(link)
        patch = {}
        if new_links != links:
            patch["links"] = new_links
        if item_status_after_sync(item, item_pr_states) == "done":
            merged = ", ".join(f"#{PR_URL.match(link['url']).group(3)}" for link in new_links
                               if PR_URL.match(link.get("url", "")) and link.get("state") == "merged")
            patch.update({"status": "done", "doneOn": date.today().isoformat(), "doneAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                          "doneBy": "sync", "evidence": f"{merged} merged" if merged else "Its PRs closed"})
        if patch:
            patches[doc_id] = patch

    synced = {doc_id: {**item, **patches.get(doc_id, {})} for doc_id, item in items.items()}
    for doc_id, patch in merge_cards_of_the_same_work(synced, sessions_by_own_pr()).items():
        patches.setdefault(doc_id, {}).update(patch)

    mine = search(f"is:pr is:open author:@me {org_filter()}", PR_FIELDS)
    open_pr_list = sorted((summary(pr) for pr in mine), key=lambda pr: pr["updatedAt"], reverse=True) if mine is not None else None

    # A card the owner archived, dropped or ticked off still counts: their choice stands, so the PR doesn't come back.
    on_cards = {
        match.groups()
        for item in items.values()
        for link in item.get("links") or []
        if (match := PR_URL.match(link.get("url", "")))
    }
    new_items = {
        f"pr-{pr['repo']}-{pr['number']}": pr_card(pr)
        for pr in open_pr_list or []
        if (pr["owner"], pr["repo"], str(pr["number"])) not in on_cards and f"pr-{pr['repo']}-{pr['number']}" not in items
    }

    candidates = {}
    for query in (f"is:pr is:open review-requested:@me {org_filter()}", f"is:pr is:open reviewed-by:@me -author:@me {org_filter()}"):
        for pull_request in search(query, PR_FIELDS + REVIEW_FIELDS) or []:
            candidates[pull_request["url"]] = pull_request
    reviews = sorted(filter(None, map(waiting_review, candidates.values())), key=lambda r: r["since"])

    print(json.dumps({
        "patches": patches,
        "new_items": new_items,
        "open_prs": len(open_pr_list) if open_pr_list is not None else None,
        "open_pr_list": open_pr_list,
        "reviews": reviews,
        "stacks": review_stacks(reviews),
        "unreachable": sorted(f"{repo}#{number}" for (_, repo, number) in linked if (_, repo, number) not in fresh_prs),
    }, indent=1))


if __name__ == "__main__":
    load_settings(sys.argv[2] if len(sys.argv) > 2 else None)
    main(sys.argv[1])
