#!/usr/bin/env python3
"""Fail when a pull request's description doesn't fill the repository's template.

The description becomes the squash commit's body on main, so each `## ` section of the template is there once and says
something, and none of the template's hints (HTML comments) is left. Text in a code fence or a <details> block is quoted,
so its headings and comments don't count. Reads the description from $BODY and the template from the first of the files
given that exists: a repository's own, else the organisation's.
Run: BODY=<text> python3 .github/scripts/pr-description.py <template>...
"""
import os
import pathlib
import re
import sys

HINT = re.compile(r"<!--(.*?)-->", re.DOTALL)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def unquoted(text):
    """The text with every line of a code fence or a <details> block emptied, so it still shows that a section has some."""
    out, fence, depth = [], "", 0
    for line in text.replace("\r\n", "\n").split("\n"):
        mark = FENCE.match(line)
        if fence:
            if mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
                fence = ""
            out.append("(quoted)")
        elif mark:
            fence = mark.group(1)
            out.append("(quoted)")
        else:
            opened = len(re.findall(r"<details\b", line, re.IGNORECASE))
            quoted = depth or opened
            depth = max(0, depth + opened - len(re.findall(r"</details>", line, re.IGNORECASE)))
            out.append("(quoted)" if quoted else line)
    return "\n".join(out)


def sections(text):
    """[(heading, its text)] for each `## ` heading."""
    parts = re.split(r"^## +(.+?)\s*$", text, flags=re.MULTILINE)
    return list(zip(parts[1::2], parts[2::2]))


def problems(body, template):
    body = unquoted(body)
    found = sections(HINT.sub("", body))
    names = [name for name, _ in found]
    errors = []
    for name, _ in sections(HINT.sub("", template)):
        if name not in names:
            errors.append(f'the section "## {name}" is missing')
        elif names.count(name) > 1:
            errors.append(f'the section "## {name}" is there {names.count(name)} times; keep one')
        elif not dict(found)[name].strip():
            errors.append(f'the section "## {name}" is empty')
    hints = [" ".join(h.split()) for h in HINT.findall(template)]
    for hint in HINT.findall(body):
        start = " ".join(hint.split())[:40]
        if len(start) >= 10 and any(h.startswith(start) for h in hints):
            errors.append(f"a hint of the template is left; delete it: <!-- {start}")
    return errors


def main(templates):
    template = next((p for p in map(pathlib.Path, templates) if p.is_file()), None)
    if not template:
        print(f"::error::pr-description.py: none of these templates exists: {', '.join(templates)}")
        return 1
    errors = problems(os.environ["BODY"], template.read_text(encoding="utf-8"))
    for e in errors:
        print(f"::error::Pull request description: {e}")
    print(f"Checked against {template}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
