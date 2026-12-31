#!/usr/bin/env python3
"""Fail on code kept inside a workflow file, where no test can reach it.

A step fails when its `run:` has more than 30 lines that aren't blank, or when it feeds a heredoc to a program that runs or
applies it (`python3 - <<EOF`, `git apply <<PATCH`), or writes one to a code file. Such code belongs in a script beside
the workflow, with fixtures of its own. Run: python3 .github/scripts/check-inline-code.py [workflow or action files]
"""
import pathlib
import re
import sys

import yaml

LIMIT = 30
# Steps that are over the limit already, as (file, step name). This list only shrinks: an entry nothing needs fails.
KNOWN = {(".github/workflows/openrabbit.yml", "Edit OpenRabbit's source")}

HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")
RUNS = re.compile(r"(?:^|[|;&(]\s*|\s)(?:python[\d.]*|node|ruby|perl|php|deno|bun|git\s+(?:\S+\s+)*apply|patch)(?=\s|$)")
CODE_FILE = re.compile(r">\s*[\"']?[^\s\"'|;&]*\.(?:py|[cm]?[jt]sx?|rb|pl|patch|diff)\b")


def commands(run):
    """The script's lines with each heredoc's body left out: a body that mentions a command isn't one."""
    out, ends = [], []
    for line in run.replace("\\\n", " ").split("\n"):
        if ends:
            if line.strip() == ends[0]:
                ends.pop(0)
            continue
        out.append(line)
        if not line.lstrip().startswith("#"):
            ends = [m.group(2) for m in HEREDOC.finditer(line)]
    return out


def reasons(run):
    found = []
    size = sum(1 for line in run.split("\n") if line.strip())
    if size > LIMIT:
        found.append(f"has {size} lines of script, over the limit of {LIMIT}")
    for line in commands(run):
        if line.lstrip().startswith("#") or not HEREDOC.search(line):
            continue
        if RUNS.search(line) or CODE_FILE.search(line):
            found.append(f"keeps code in a heredoc: {line.strip()[:80]}")
    return found


def steps(workflow):
    """Every step of a workflow's jobs, or of a composite action."""
    jobs = list((workflow.get("jobs") or {}).values()) + [workflow.get("runs") or {}]
    return [step for job in jobs for step in job.get("steps") or []]


def problems(files, known):
    """`files` is {path: text}. One line for each step that keeps code, and for each entry of `known` nothing needs."""
    found, used = [], set()
    for path, text in files.items():
        for i, step in enumerate(steps(yaml.safe_load(text)), 1):
            why = reasons(str(step.get("run") or ""))
            if not why:
                continue
            name = step.get("name")
            if (path, name) in known:
                used.add((path, name))
                continue
            found += [f"{path}: step {name or i} {w}. Move it to a script with fixtures" for w in why]
    for path, name in sorted(known - used):
        found.append(f"{path}: step {name} is within the limits; take it out of KNOWN in check-inline-code.py")
    return found


def main(args):
    root = pathlib.Path(".github")
    paths = [pathlib.Path(a) for a in args] or sorted([*root.glob("workflows/*.y*ml"), *root.glob("actions/*/action.y*ml")])
    if not paths:
        print("::error::check-inline-code.py: no workflow found; run it from the repository's root")
        return 1
    found = problems({p.as_posix(): p.read_text(encoding="utf-8") for p in paths}, set() if args else KNOWN)
    for line in found:
        print(f"::error::{line}")
    print(f"{len(paths)} workflows checked for inline code")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
