#!/usr/bin/env python3
"""Sets the commit status `approved-diff` on a pull request's head commit: success once someone with write access, other
than the author and the head commit's author and committer, has approved the head commit or an older commit whose diff is
the head's. A rebase that changes no line keeps the approval, as Gerrit's trivial rebase does; a push that changes a line
needs a new one. The ruleset doesn't dismiss approvals on push, so the older approval is still there to count.

Two diffs are compared with `git patch-id --stable`: the head's against the pull request's base, and the approved
commit's against the base and against its own base then (as many commits back as the pull request has now), so a layer
of a stack whose parent layer was rebased under it still matches. A diff GitHub won't give (too large) never matches.
core's review-severity check counts approvals the same way (docs/engineering/reference/review-severity.md in core). Every
repository that requires the `approved-diff` status runs this copy, through .github/workflows/approved-diff.yml here.
"""
import json
import os
import subprocess
import sys


def same_change(pr, reviews, patches):
    """The head commit and every approved commit whose change is the head's; `patches(commit)` gives a commit's
    patch-ids, an empty set when GitHub can't give its diff."""
    head = pr["head"]["sha"]
    approved = {r.get("commit_id") for r in reviews if r.get("state") == "APPROVED"} - {head, None}
    if not approved:
        return {head}
    want = patches(head)
    return {head} | {c for c in approved if want & patches(c)}


def approvers(pr, reviews, same, pushers=(), writers=None):
    """Logins whose latest deciding review approves a commit in `same`, other than the author, the head commit's author
    and committer (`pushers`) and bots; with `writers`, only those with write access."""
    latest = {}
    for r in reviews:
        if r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[r["user"]["login"]] = r
    return [
        login
        for login, r in latest.items()
        if r["state"] == "APPROVED" and r.get("commit_id") in same and login != pr["user"]["login"]
        and login not in pushers and r["user"].get("type") != "Bot" and (writers is None or login in writers)
    ]


def decide(pr, reviews, same, pushers, writers):
    head = pr["head"]["sha"][:7]
    who = approvers(pr, reviews, same, pushers, writers)
    if who:
        older = "" if same == {pr["head"]["sha"]} else " (or the same diff before a rebase)"
        return {"state": "success", "description": f"{head}{older} approved by {', '.join(sorted(who))}"[:140]}
    # Pending, not failure: the pull request is waiting on a review, not broken. A required status blocks a merge either way.
    return {"state": "pending",
            "description": f"needs an approval of {head}'s diff from someone with write access who didn't push it"[:140]}


def gh(*args):
    run = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
    if run.returncode != 0:
        sys.exit(f"::error::gh api {args[0]} failed: {run.stderr.strip()}")
    out = json.loads(run.stdout or "null")
    # --paginate --slurp writes one array per page.
    return [item for page in out for item in page] if "--slurp" in args and out and isinstance(out[0], list) else out


def patch_id(repo, base, commit):
    """git's stable patch-id of `commit`'s diff against its merge base with `base`; None when GitHub won't give it."""
    diff = subprocess.run(["gh", "api", f"repos/{repo}/compare/{base}...{commit}", "-H", "Accept: application/vnd.github.diff"],
                          capture_output=True, text=True)
    if diff.returncode != 0 or not diff.stdout.strip():
        return None
    out = subprocess.run(["git", "patch-id", "--stable"], input=diff.stdout, capture_output=True, text=True).stdout.split()
    return out[0] if out else None


def patches(repo, pr, commit):
    ids = {patch_id(repo, pr["base"]["sha"], commit)}
    if commit != pr["head"]["sha"]:
        ids.add(patch_id(repo, f"{commit}~{pr['commits']}", commit))
    return ids - {None}


def main():
    repo, number = os.environ["REPO"], os.environ["PR"]
    pr = gh(f"repos/{repo}/pulls/{number}")
    if pr["state"] != "open":
        print(f"Pull request #{number} is {pr['state']}; nothing to decide.")
        return
    head = pr["head"]["sha"]
    reviews = gh(f"repos/{repo}/pulls/{number}/reviews", "--paginate", "--slurp")
    commit = gh(f"repos/{repo}/commits/{head}")
    pushers = {(commit.get(k) or {}).get("login") for k in ("author", "committer")} - {None}
    same = same_change(pr, reviews, lambda c: patches(repo, pr, c))
    writers = {
        login for login in approvers(pr, reviews, same, pushers)
        if gh(f"repos/{repo}/collaborators/{login}/permission")["permission"] in ("admin", "write", "maintain")
    }
    result = decide(pr, reviews, same, pushers, writers)
    run_url = f"{os.environ.get('GITHUB_SERVER_URL')}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID')}"
    gh(f"repos/{repo}/statuses/{head}", "-f", f"state={result['state']}", "-f", "context=approved-diff",
       "-f", f"description={result['description']}", "-f", f"target_url={run_url}")
    print(f"#{number} {head[:7]}: {result['state']}: {result['description']}")


if __name__ == "__main__":
    main()
