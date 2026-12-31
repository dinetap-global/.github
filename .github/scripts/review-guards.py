#!/usr/bin/env python3
"""Warn when a review finding was answered as fixed and the answer names no guard, or names one that doesn't exist.

A fix comes with a guard that stops the same kind of mistake, and the reply on the thread names it in a line of its own:

    Guard: <kind> · <path>[:<test or rule name>]
    Guard: none · <why no script can catch it>

where the kind is type, lint, check, test, helper or agent-rule, and the path is a file in the pull request or on main.
A finding answered without a fix (rejected, or a question) needs no line. The replies of a reviewer's bot are no answers.

Reads the pull request's review comments, as the GitHub API lists them, from the JSON file at $COMMENTS, main's files (the
API's recursive git tree) from the one at $MAIN_TREE, and the pull request's files from the commit checked out. A reply
comes after the push it is about, so the next push or edit of the pull request is the first run that reads it.
"""

import json
import os
import re
import subprocess
import sys

# "error" makes a finding here fail the pull request.
LEVEL = "warning"

KINDS = ("type", "lint", "check", "test", "helper", "agent-rule")
# Whether a reply says the finding was fixed.
NO_FIX = re.compile(
    r"^\W*(no change|not |intentional|by design|won't|declined|false)", re.IGNORECASE
)
FIXED = re.compile(r"(^|[.:;!?]\s+)\W*(fixed|addressed|corrected|done)\b", re.IGNORECASE)
IN_COMMIT = re.compile(r"\b(in|by)\s+`?(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b", re.IGNORECASE)
# How a review posted from a person's account is signed.
SIGNED = re.compile(r"not a human review\.?\**$|_From .{1,60}_$", re.IGNORECASE)

HIDDEN = re.compile(r"<!--.*?-->", re.DOTALL)
GUARD = re.compile(r"(?:^|[.!?]\s+)[*_`]*Guard:[*_`]*[ \t]*(.*)$", re.MULTILINE)
NAMED = re.compile(rf"^`?({'|'.join(KINDS)})`?[ \t]*·[ \t]*`?([^`:]+)")


def says_fixed(body):
    lines = body.strip().split("\n")
    opening = lines[0][:300]
    return not NO_FIX.search(opening) and bool(FIXED.search(opening) or IN_COMMIT.search(opening))


def guard_problem(text, paths):
    """What is wrong with the text after `Guard:`, or None. `paths` is None when main's files aren't all known."""
    if re.match(r"none\b", text, re.IGNORECASE):
        return None if re.search(r"\w", text[4:]) else "gives no reason for `Guard: none`"
    named = NAMED.match(text)
    if not named:
        return (
            f"has a guard line that can't be read: {text[:80]!r}. "
            f"Write `Guard: <kind> · <path>`, with a kind of {', '.join(KINDS)}, or `Guard: none · <reason>`"
        )
    path = named.group(2).strip()
    if paths is not None and path not in paths:
        return (
            f"names a guard that isn't there: {path} is not a file in this pull request or on main"
        )
    return None


def problems(comments, paths):
    """One line for each thread whose finding was fixed without a guard that exists."""
    threads = {}
    for c in comments:
        if c.get("in_reply_to_id"):
            threads.setdefault(c["in_reply_to_id"], []).append(c)
    found = []
    for replies in threads.values():
        answers = []
        for c in sorted(replies, key=lambda c: c["id"]):
            body = HIDDEN.sub("", c.get("body") or "").strip()
            if (c.get("user") or {}).get("type") != "Bot" and not SIGNED.search(body):
                answers.append((c, body))
        fixes = [c for c, body in answers if says_fixed(body)]
        if not fixes:
            continue
        guards = [(c, text.strip()) for c, body in answers for text in GUARD.findall(body)]
        # The last guard line of the thread counts, so a later reply corrects an earlier one.
        at, problem = (
            fixes[-1],
            "says the finding is fixed and names no guard. "
            + ("End it with `Guard: <kind> · <path>`, or `Guard: none · <reason>`"),
        )
        if guards:
            at, problem = guards[-1][0], guard_problem(guards[-1][1], paths)
        if problem:
            found.append(f"{at.get('html_url', at['id'])} {problem}")
    return found


def main():
    with open(os.environ["COMMENTS"]) as f:
        comments = json.load(f)
    # `gh api --paginate --slurp` writes one JSON array per page.
    if comments and isinstance(comments[0], list):
        comments = [item for page in comments for item in page]
    with open(os.environ["MAIN_TREE"]) as f:
        tree = json.load(f)
    head = subprocess.run(
        ["git", "ls-tree", "-r", "-z", "--name-only", "HEAD"],
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout.split("\0")
    paths = None if tree["truncated"] else {*head, *(entry["path"] for entry in tree["tree"])}
    found = problems(comments, paths)
    for p in found:
        text = p.replace("%", "%25").replace("\r", "%0D")
        print(f"::{LEVEL}::{text}")
    return 1 if found and LEVEL == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
