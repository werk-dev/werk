#!/usr/bin/env python3
"""Check 04_verify of the software kit: verify.md has a line of evidence under ## Evidence for every criterion of the spec.

    python3 -I checks/04_verify.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Exits 0 on a pass, 1 on a fail.
Standard library only, so a copy works as a workspace kit.py.
"""
import os
import re
import sys

ITEM = re.compile(r"^- AC([0-9]+): \S")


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


def numbers(path, heading):
    """The AC numbers listed under heading in the file, in order, or None without the heading."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = section(handle.read(), heading)
    if lines is None:
        return None
    found = []
    for line in lines:
        match = ITEM.match(line)
        if match and int(match.group(1)) not in found:
            found.append(int(match.group(1)))
    return found


def listed(found):
    return ", ".join("AC%d" % number for number in found) or "none"


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    run = os.path.basename(os.path.normpath(folder))
    spec = os.path.join(ws, "stages", "01_spec", "output", run, "spec.md")
    if not os.path.isfile(spec):
        return verdict("01_spec/%s/spec.md: not found" % run, "the spec of %s is missing" % run, 1)
    criteria = numbers(spec, "## Acceptance criteria") or []
    fact = "spec criteria: %s" % listed(criteria)
    if not criteria:
        return verdict(fact, "the spec of %s lists no acceptance criteria" % run, 1)
    path = os.path.join(folder, "verify.md")
    if not os.path.isfile(path):
        return verdict(fact + "; verify.md: not found", "verify.md is missing", 1)
    evidence = numbers(path, "## Evidence")
    if evidence is None:
        return verdict(fact + "; verify.md: no ## Evidence heading", "verify.md has no ## Evidence section", 1)
    fact += "; evidence: %s" % listed(evidence)
    for number in criteria:
        if number not in evidence:
            return verdict(fact, "verify.md: AC%d has no evidence" % number, 1)
    for number in evidence:
        if number not in criteria:
            return verdict(fact, "verify.md: AC%d is not in the spec" % number, 1)
    return verdict(fact, "verify.md: evidence for %d of %d criteria" % (len(criteria), len(criteria)), 0)


if __name__ == "__main__":
    sys.exit(main())
