#!/usr/bin/env python3
"""Fixtures for check-inline-code.py. Run: python3 .github/scripts/check-inline-code-test.py"""
import importlib.util
import pathlib
import sys

import yaml

spec = importlib.util.spec_from_file_location("inline", pathlib.Path(__file__).with_name("check-inline-code.py"))
inline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inline)


def workflow(run, name="Build"):
    return yaml.safe_dump({"on": "push", "jobs": {"a": {"steps": [{"uses": "x"}, {"name": name, "run": run}]}}})


# name: (script, the words of each problem)
cases = {
    "one line": ("make", []),
    "30 lines, blank ones aside": ("echo\n\n" * 30, []),
    "31 lines": ("echo\n" * 31, ["has 31 lines"]),
    "a patch for git apply": ("git apply <<'PATCH'\n--- a/x\n+++ b/x\nPATCH", ["git apply"]),
    "a patch for git with an option": ("git -C dir apply <<PATCH\nx\nPATCH", ["git -C dir apply"]),
    "Python on standard input": ("python3 - <<'EOF'\nprint(1)\nEOF", ["python3"]),
    "Node after a pipe's end": ("x=$(node --input-type=module <<EOF\n1\nEOF\n)", ["node"]),
    "a heredoc written to a code file": ('cat > "$D/run.mjs" <<EOF\n1\nEOF', ["run.mjs"]),
    "a program and its heredoc on two lines": ("python3 - \\\n  <<EOF\n1\nEOF", ["python3"]),
    "two in one step": ("python3 <<A\n1\nA\nnode <<B\n1\nB", ["python3", "node"]),
    "a heredoc of text": ("cat > notes.md <<EOF\nRun python3 x <<Y here\nEOF", []),
    "a heredoc for a service": ("curl -d @- http://localhost <<EOF\n{}\nEOF", []),
    "a comment that shows one": ("# python3 - <<EOF\nmake", []),
    "a here-string": ("jq . <<<\"$X\"", []),
    "a script file": ("python3 check.py", []),
}
failed = []
for name, (run, want) in cases.items():
    got = inline.problems({"w.yml": workflow(run)}, set())
    if len(got) != len(want) or not all(w in g for w, g in zip(want, got)):
        failed.append(f"{name}: got {got!r}, want {want!r}")

long = "echo\n" * 31
composite = yaml.safe_dump({"runs": {"using": "composite", "steps": [{"run": long}]}})
called = yaml.safe_dump({"on": "push", "jobs": {"a": {"uses": "x/y/.github/workflows/z.yml@main"}}})
for name, files, known, want in [
    ("a composite action", {"action.yml": composite}, set(), ["step 1 has 31"]),
    ("a job that calls a workflow", {"w.yml": called}, set(), []),
    ("a known step", {"w.yml": workflow(long)}, {("w.yml", "Build")}, []),
    ("a known step in another file", {"w.yml": workflow(long)}, {("v.yml", "Build")}, ["has 31", "v.yml"]),
    ("a known step that is short now", {"w.yml": workflow("make")}, {("w.yml", "Build")}, ["take it out of KNOWN"]),
]:
    got = inline.problems(files, known)
    if len(got) != len(want) or not all(w in g for w, g in zip(want, got)):
        failed.append(f"{name}: got {got!r}, want {want!r}")

for line in failed:
    print(line)
print("check-inline-code fixtures failed" if failed else f"check-inline-code fixtures ok ({len(cases) + 5} cases)")
sys.exit(1 if failed else 0)
