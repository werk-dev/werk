#!/usr/bin/env python3
"""Check 01_spec of the software kit: the acceptance criteria of spec.md, each "- AC<n>: <text>", numbers unique.

    python3 -I checks/01_spec.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Exits 0 on a pass, 1 on a fail.
Standard library only, so a copy works as a workspace kit.py.
"""
import os
import re
import sys

SECTION = "## Acceptance criteria"
CRITERION = re.compile(r"^- AC([0-9]+): \S")
ITEM = re.compile(r"^\s*([-*+]|[0-9]+[.)])\s")


FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")


def section(text, heading):
    """The lines under heading up to the next heading, or None without the heading. Fenced code
    blocks, fences included, are left out: a fence opens with at most three spaces of indent and
    three or more backticks or tildes, and closes on a line of only the same character, at least
    as many, with the same indent limit; an unclosed fence runs to the end."""
    found = None
    fence = ""
    for line in text.splitlines():
        if fence:
            match = FENCE_CLOSE.match(line)
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                fence = ""
            continue
        match = FENCE_OPEN.match(line)
        if match:
            fence = match.group(1)
            continue
        if found is None:
            if line.rstrip() == heading:
                found = []
            continue
        if line.startswith("#"):
            break
        found.append(line)
    return found


def verdict(fact, line, code):
    print(fact)
    print(line)
    return code


def main():
    path = os.path.join(sys.argv[2], "spec.md")
    if not os.path.isfile(path):
        return verdict("spec.md: not found", "spec.md is missing", 1)
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = section(handle.read(), SECTION)
    if lines is None:
        return verdict("spec.md: no %s heading" % SECTION, "spec.md has no %s section" % SECTION, 1)
    items = [line for line in lines if ITEM.match(line)]
    fact = "spec.md: %d list items under %s" % (len(items), SECTION)
    numbers = []
    for line in items:
        match = CRITERION.match(line)
        if not match:
            return verdict(fact, "spec.md: a criterion is not written as - AC<n>: <text>", 1)
        number = int(match.group(1))
        if number in numbers:
            return verdict(fact, "spec.md: AC%d appears twice" % number, 1)
        numbers.append(number)
    if not numbers:
        return verdict(fact, "spec.md lists no acceptance criteria", 1)
    return verdict(fact, "spec.md: %d acceptance criteria (%s)"
                   % (len(numbers), ", ".join("AC%d" % n for n in numbers)), 0)


if __name__ == "__main__":
    sys.exit(main())
