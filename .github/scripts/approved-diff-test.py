#!/usr/bin/env python3
"""Fixtures for approved-diff.py: which approvals count. Run: python3 .github/scripts/approved-diff-test.py"""
import importlib.util
import pathlib
import sys

spec = importlib.util.spec_from_file_location("approved_diff", pathlib.Path(__file__).with_name("approved-diff.py"))
ad = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ad)

failed = []


def expect(name, got, want):
    if got != want:
        failed.append(f"{name}: got {got!r}, want {want!r}")


HEAD, OLD = "a" * 40, "b" * 40
PR = {"head": {"sha": HEAD}, "user": {"login": "ana"}}


def review(login, state="APPROVED", commit=HEAD, kind="User"):
    return {"user": {"login": login, "type": kind}, "state": state, "commit_id": commit}


rebased = {HEAD: {"p1"}, OLD: {"p0", "p1"}}.get
changed = {HEAD: {"p2"}, OLD: {"p0", "p1"}}.get
expect("a rebase keeps an approval", ad.same_change(PR, [review("ben", commit=OLD)], rebased), {HEAD, OLD})
expect("a changed line drops an approval", ad.same_change(PR, [review("ben", commit=OLD)], changed), {HEAD})
expect("no diff from GitHub drops an approval", ad.same_change(PR, [review("ben", commit=OLD)], lambda c: set()), {HEAD})
expect("no older approval asks for no diff", ad.same_change(PR, [review("ben")], lambda c: 1 / 0), {HEAD})

cases = {
    "approved on the head": ([review("ben")], {HEAD}, (), {"ben"}, "success"),
    "approved the same diff before a rebase": ([review("ben", commit=OLD)], {HEAD, OLD}, (), {"ben"}, "success"),
    "approved a different diff": ([review("ben", commit=OLD)], {HEAD}, (), {"ben"}, "pending"),
    "approval then dismissed": ([review("ben", commit=OLD), review("ben", "DISMISSED", commit=OLD)], {HEAD, OLD}, (), {"ben"}, "pending"),
    "approval then changes requested": ([review("ben"), review("ben", "CHANGES_REQUESTED")], {HEAD}, (), {"ben"}, "pending"),
    "approval then a comment": ([review("ben"), review("ben", "COMMENTED")], {HEAD}, (), {"ben"}, "success"),
    "the author's approval": ([review("ana")], {HEAD}, (), {"ana"}, "pending"),
    "the pusher's approval": ([review("ben")], {HEAD}, {"ben"}, {"ben"}, "pending"),
    "an approval beside the pusher's": ([review("ben"), review("cy")], {HEAD}, {"ben"}, {"ben", "cy"}, "success"),
    "no write access": ([review("ben")], {HEAD}, (), set(), "pending"),
    "a bot's approval": ([review("coderabbitai[bot]", kind="Bot")], {HEAD}, (), {"coderabbitai[bot]"}, "pending"),
    "no review": ([], {HEAD}, (), set(), "pending"),
}
for name, (reviews, same, pushers, writers, want) in cases.items():
    expect(name, ad.decide(PR, reviews, same, pushers, writers)["state"], want)

for line in failed:
    print(line)
print("approved-diff fixtures failed" if failed else f"approved-diff fixtures ok ({4 + len(cases)} cases)")
sys.exit(1 if failed else 0)
