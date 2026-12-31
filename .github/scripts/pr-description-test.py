#!/usr/bin/env python3
"""Fixtures for pr-description.py. Run: python3 .github/scripts/pr-description-test.py"""
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile

script = pathlib.Path(__file__).with_name("pr-description.py")
spec = importlib.util.spec_from_file_location("description", script)
description = importlib.util.module_from_spec(spec)
spec.loader.exec_module(description)

TEMPLATE = "<!-- Fill each section in place. -->\n\n## What\n\n<!-- The problem, in one paragraph. -->\n\n## Evidence\n\n<!-- Real output. -->\n"
GOOD = "## What\n\nThe bug.\n\n## Evidence\n\nTests pass.\n"

cases = {
    "filled": (GOOD, []),
    "filled, with Windows line ends": (GOOD.replace("\n", "\r\n"), []),
    "a section of its own": (GOOD + "\n## Notes\n\nMore.\n", []),
    "evidence in a code fence": ("## What\n\nx\n\n## Evidence\n\n```\nok\n```\n", []),
    "empty": ("", ['"## What" is missing', '"## Evidence" is missing']),
    "a missing section": ("## What\n\nThe bug.\n", ['"## Evidence" is missing']),
    "an empty section": ("## What\n\n## Evidence\n\nok\n", ['"## What" is empty']),
    "a section that holds only a comment": ("## What\n\n<!-- later -->\n\n## Evidence\n\nok\n", ['"## What" is empty']),
    "a section twice": (GOOD + "\n## Evidence\n\nMore.\n", ['"## Evidence" is there 2 times']),
    "a heading inside a fence": ("## What\n\nx\n\n~~~md\n## Evidence\n\nok\n~~~\n", ['"## Evidence" is missing']),
    "a fence shown inside a longer one": ("## What\n\n````\n```\n## What\n```\n````\n\n## Evidence\n\nok\n", []),
    "a heading inside details": (GOOD + "\n<details>\n\n## Evidence\n\n</details>\n", []),
    "a hint left": (GOOD + "<!-- The problem, in one paragraph. -->", ["hint of the template is left"]),
    "a hint cut short": (GOOD + "<!-- The problem, in -->", ["hint of the template is left"]),
    "a bot's marker": (GOOD + "<!-- reviewed: abc -->", []),
}
failed = []
for name, (body, want) in cases.items():
    got = description.problems(body, TEMPLATE)
    if len(got) != len(want) or not all(w in g for w, g in zip(want, got)):
        failed.append(f"{name}: got {got!r}, want {want!r}")

with tempfile.TemporaryDirectory() as d:
    own, shared = pathlib.Path(d, "own.md"), pathlib.Path(d, "shared.md")
    shared.write_text(TEMPLATE)

    def run(body):
        env = {**os.environ, "BODY": body}
        return subprocess.run([sys.executable, script, own, shared], env=env, capture_output=True, text=True).returncode

    if [run(GOOD), run("## Mine\n\nx\n")] != [0, 1]:
        failed.append("the organisation's template is used when the repository has none")
    own.write_text("## Mine\n")
    if [run(GOOD), run("## Mine\n\nx\n")] != [1, 0]:
        failed.append("the repository's own template comes first")
    own.unlink()
    shared.unlink()
    if run(GOOD) != 1:
        failed.append("no template at all fails")

for line in failed:
    print(line)
print("pr-description fixtures failed" if failed else f"pr-description fixtures ok ({len(cases) + 3} cases)")
sys.exit(1 if failed else 0)
