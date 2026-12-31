#!/usr/bin/env python3
"""Fail when a workflow runs a Node release that gets no more security fixes, and warn 90 days before.

Reads each `node-version` of the workflows and composite actions, and .nvmrc, and compares it with the end date in the
schedule.json of nodejs/Release, given as the JSON file at $SCHEDULE. A version it can't tell the release of (`latest`, a
range, an expression that isn't a matrix value) fails too, because its end date is unknown.
Run: SCHEDULE=<file> python3 .github/scripts/check-runtimes.py
"""
import datetime
import json
import os
import pathlib
import re
import sys

import yaml

WARN_DAYS = 90
EXACT = re.compile(r"^v?(\d+)(\.(\d+|x)){0,2}$")
MATRIX = re.compile(r"^\$\{\{\s*matrix\.([\w-]+)\s*\}\}$")


def versions(workflow):
    """Every node-version the steps give, with a matrix value replaced by each of its values."""
    out = []
    jobs = list((workflow.get("jobs") or {}).values()) + [workflow.get("runs") or {}]
    for job in jobs:
        matrix = (job.get("strategy") or {}).get("matrix") or {}
        for step in job.get("steps") or []:
            value = (step.get("with") or {}).get("node-version")
            if value is None:
                continue
            name = MATRIX.match(str(value))
            values = matrix.get(name.group(1)) if name and isinstance(matrix, dict) else None
            out += values if isinstance(values, list) else [value]
    return [str(v) for v in out]


def verdict(version, schedule, today):
    """(level, what is wrong) for one version, or None when its release is supported for WARN_DAYS more."""
    m = EXACT.match(version.strip())
    release = schedule.get(f"v{m.group(1)}") if m else None
    if not release:
        return "error", f"Node {version!r} is not a release in nodejs/Release's schedule; name its major version"
    end = datetime.date.fromisoformat(release["end"])
    left = (end - today).days
    if left <= 0:
        return "error", f"Node {version} reached its end of life on {end}; move to a supported release"
    if left <= WARN_DAYS:
        return "warning", f"Node {version} reaches its end of life on {end}, in {left} days"
    return None


def problems(files, schedule, today):
    """`files` is {path: text}: workflows, actions and .nvmrc. One (level, path, message) per version with a problem."""
    found = []
    for path, text in files.items():
        used = [text.strip()] if path.endswith(".nvmrc") else versions(yaml.safe_load(text))
        for version in used:
            got = verdict(version, schedule, today)
            if got:
                found.append((got[0], path, got[1]))
    return found


def main():
    schedule = json.loads(pathlib.Path(os.environ["SCHEDULE"]).read_text(encoding="utf-8"))
    root = pathlib.Path(".github")
    paths = sorted([*root.glob("workflows/*.y*ml"), *root.glob("actions/*/action.y*ml"), *pathlib.Path(".").glob(".nvmrc")])
    found = problems({p.as_posix(): p.read_text(encoding="utf-8") for p in paths}, schedule, datetime.date.today())
    for level, path, message in found:
        print(f"::{level} file={path}::{message}")
    print(f"{len(paths)} files checked for the Node release they run")
    return 1 if any(level == "error" for level, _, _ in found) else 0


if __name__ == "__main__":
    sys.exit(main())
