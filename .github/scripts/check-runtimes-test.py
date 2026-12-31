#!/usr/bin/env python3
"""Fixtures for check-runtimes.py. Run: python3 .github/scripts/check-runtimes-test.py"""
import datetime
import importlib.util
import pathlib
import sys

import yaml

spec = importlib.util.spec_from_file_location("runtimes", pathlib.Path(__file__).with_name("check-runtimes.py"))
runtimes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtimes)

SCHEDULE = {"v20": {"end": "2026-04-30"}, "v22": {"end": "2027-04-30"}, "v24": {"end": "2028-04-30"}}
TODAY = datetime.date(2026, 12, 15)


def workflow(version, matrix=None):
    job = {"steps": [{"uses": "actions/checkout@x"}, {"uses": "actions/setup-node@x", "with": {"node-version": version}}]}
    if matrix is not None:
        job["strategy"] = {"matrix": matrix}
    return yaml.safe_dump({"jobs": {"a": job}})


# name: (file, text, today, [(level, words)])
cases = {
    "past its end of life": ("w.yml", workflow(20), TODAY, [("error", "2026-04-30")]),
    "supported, as a number": ("w.yml", workflow(24), TODAY, []),
    "supported, as text": ("w.yml", workflow("24"), TODAY, []),
    "supported, in full": ("w.yml", workflow("v24.3.0"), TODAY, []),
    "supported, any minor": ("w.yml", workflow("24.x"), TODAY, []),
    "the last day of support": ("w.yml", workflow(22), datetime.date(2027, 4, 29), [("warning", "in 1 days")]),
    "the day it ends": ("w.yml", workflow(22), datetime.date(2027, 4, 30), [("error", "2027-04-30")]),
    "90 days left": ("w.yml", workflow(22), datetime.date(2027, 1, 30), [("warning", "in 90 days")]),
    "91 days left": ("w.yml", workflow(22), datetime.date(2027, 1, 29), []),
    "a release nobody knows": ("w.yml", workflow(99), TODAY, [("error", "not a release")]),
    "no fixed release": ("w.yml", workflow("latest"), TODAY, [("error", "not a release")]),
    "a range": ("w.yml", workflow(">=20"), TODAY, [("error", "not a release")]),
    "a matrix": ("w.yml", workflow("${{ matrix.node }}", {"node": [20, 24]}), TODAY, [("error", "Node 20")]),
    "an input": ("w.yml", workflow("${{ inputs.node }}"), TODAY, [("error", "not a release")]),
    "a job that calls a workflow": ("w.yml", yaml.safe_dump({"jobs": {"a": {"uses": "x"}}}), TODAY, []),
    ".nvmrc past its end": (".nvmrc", "20\n", TODAY, [("error", "2026-04-30")]),
    ".nvmrc supported": (".nvmrc", "v24.1.0\n", TODAY, []),
}
failed = []
for name, (path, text, today, want) in cases.items():
    got = runtimes.problems({path: text}, SCHEDULE, today)
    if len(got) != len(want) or not all(g[0] == w[0] and w[1] in g[2] for w, g in zip(want, got)):
        failed.append(f"{name}: got {got!r}, want {want!r}")
for line in failed:
    print(line)
print("check-runtimes fixtures failed" if failed else f"check-runtimes fixtures ok ({len(cases)} cases)")
sys.exit(1 if failed else 0)
