#!/usr/bin/env python3
"""Check 02_plan of the software kit: the numbered steps under ## Steps of plan.md each name a file in backticks.

    python3 -I checks/02_plan.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Exits 0 on a pass, 1 on a fail.
Standard library only, so a copy works as a workspace kit.py.
"""
import os
import re
import sys

SECTION = "## Steps"
STEP = re.compile(r"^[0-9]+\. ")
CODE = re.compile(r"`([^`\s]+)`")
EXTENSION = re.compile(r"[^.]\.[A-Za-z0-9]+$")


FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")


OPENS, INSIDE, TEXT = "opens", "inside", "text"


def section(text, heading):
    """The lines under heading up to the next heading, each as (line, kind), or None without the
    heading. kind is OPENS for the line that opens a fenced code block, INSIDE for the lines in it
    and its closing line, TEXT for the rest; a fenced line is never a heading. A fence opens with
    at most three spaces of indent and three or more backticks or tildes, and closes on a line of
    only the same character, at least as many, with the same indent limit; an unclosed fence runs
    to the end."""
    found = None
    fence = ""
    for line in text.splitlines():
        kind = TEXT
        if fence:
            match = FENCE_CLOSE.match(line)
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                fence = ""
            kind = INSIDE
        else:
            match = FENCE_OPEN.match(line)
            if match:
                fence = match.group(1)
                kind = OPENS
        if found is None:
            if kind == TEXT and line.rstrip() == heading:
                found = []
            continue
        if kind == TEXT and line.startswith("#"):
            break
        found.append((line, kind))
    return found


def verdict(fact, line, code):
    print(fact)
    print(line)
    return code


def steps(lines):
    """The text of each numbered step: its item line and its continuation lines. A line right
    after the step continues it at any indent; after a blank line, only a line indented by at
    least three spaces or a tab does. Anything else ends the step. A fenced block whose opening
    line continues a step belongs to it, every line up to its closing fence; any other fenced
    block is left out and ends the step."""
    found = []
    open_step = False
    blank = False
    in_step = False  # the fenced block being read belongs to the open step
    for line, kind in lines:
        if kind == INSIDE:
            if in_step:
                found[-1] += "\n" + line
            continue
        if kind == OPENS:
            in_step = open_step and (not blank or line.startswith(("   ", "\t")))
            if in_step:
                found[-1] += "\n" + line
                blank = False
            else:
                open_step = False
            continue
        if STEP.match(line):
            found.append(line)
            open_step, blank = True, False
        elif not line.strip():
            blank = True
        elif open_step and (not blank or line.startswith(("   ", "\t"))):
            found[-1] += "\n" + line
        else:
            open_step = False
    return found


def names_file(step):
    return any("/" in word or EXTENSION.search(word) for word in CODE.findall(step))


def main():
    path = os.path.join(sys.argv[2], "plan.md")
    if not os.path.isfile(path):
        return verdict("plan.md: not found", "plan.md is missing", 1)
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = section(handle.read(), SECTION)
    if lines is None:
        return verdict("plan.md: no %s heading" % SECTION, "plan.md has no %s section" % SECTION, 1)
    found = steps(lines)
    fact = "plan.md: %d numbered steps under %s" % (len(found), SECTION)
    if not found:
        return verdict(fact, "plan.md lists no steps", 1)
    for number, step in enumerate(found, 1):
        if not names_file(step):
            return verdict(fact, "plan.md: step %d names no file" % number, 1)
    return verdict(fact, "plan.md: %d steps, each names a file" % len(found), 0)


if __name__ == "__main__":
    sys.exit(main())
