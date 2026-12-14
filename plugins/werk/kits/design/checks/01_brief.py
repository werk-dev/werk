#!/usr/bin/env python3
"""Check 01_brief of the design kit: _shared/look.md holds a usable token table and brief.md lists the states.
Exits 0 on a pass, 1 on a fail.

    python3 -I checks/01_brief.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py.
"""
import os
import re
import sys


FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")


def section(text, heading):
    """The lines under heading up to the next heading, or None without the heading. Fenced code
    blocks, fences included, are left out (the rule of the software kit's 04_verify.py)."""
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


TOKEN_HEADER = re.compile(r"^\|\s*Token\s*\|\s*Value\s*\|\s*Use\s*\|$")
TOKEN_SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")
TOKEN_ROW = re.compile(r"^\|\s*`(--[a-z0-9]+(?:-[a-z0-9]+)*)`\s*\|\s*`([^`|]+)`\s*\|[^|]*\|$")
COLOUR_VALUE = re.compile(r"^(#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})"
                          r"|(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(.*\))$", re.IGNORECASE)
LENGTH_VALUE = re.compile(r"^(0|[0-9]*\.?[0-9]+(?:px|rem|em|ch|ex|vw|vh|vmin|vmax|pt|pc|cm|mm|in|q|%))$", re.IGNORECASE)
LOOK = "look.md"


def read_tokens(text):
    # type: (str) -> tuple
    """(tokens, problem): every token row of ## Tokens in look.md as {name: value}, and the first
    problem as a fail line, or None. Without the section, or with a row that does not parse, the
    tokens are {}; any other problem keeps the tokens read (04_build scans with them)."""
    lines = section(text, "## Tokens")
    if lines is None:
        return {}, "look.md has no ## Tokens section"
    tokens = {}
    twice = None
    number = 0
    for line in lines:
        line = line.strip()
        if not line.startswith("|") or TOKEN_HEADER.match(line) or TOKEN_SEPARATOR.match(line):
            continue
        number += 1
        match = TOKEN_ROW.match(line)
        if not match:
            return {}, "look.md: row %d is not written as | `--name` | `value` | use |" % number
        name, value = match.group(1), match.group(2).strip()
        if name in tokens:
            twice = twice or name
        else:
            tokens[name] = value
    if not tokens:
        return tokens, "look.md: the token table has no rows"
    if twice:
        return tokens, "look.md: %s appears twice" % twice
    for kind in ("color", "radius"):
        if not any(name.startswith("--%s-" % kind) for name in tokens):
            return tokens, "look.md: the token table has no --%s- token" % kind
    for name, value in tokens.items():
        if name.startswith("--color-") and (not COLOUR_VALUE.match(value) or "var(" in value.lower()):
            return tokens, "look.md: %s is not a colour value" % name
        if name.startswith("--radius-") and not LENGTH_VALUE.match(value):
            return tokens, "look.md: %s is not a length" % name
    return tokens, None


STATE = re.compile(r"^- ([a-z0-9]+(?:-[a-z0-9]+)*): \S")


def read_states(text):
    # type: (str) -> tuple
    """(states, problem): the state names listed under ## States in brief.md, in order, and the
    first problem as a fail line, or None."""
    lines = section(text, "## States")
    if lines is None:
        return [], "brief.md has no ## States section"
    states = []
    problem = None
    for line in lines:
        if not line.strip() or not line.lstrip().startswith(("-", "*", "+")):
            continue
        match = STATE.match(line.rstrip())
        if not match:
            problem = problem or "brief.md: a state is not written as - <state>: <text>"
        elif match.group(1) in states:
            problem = problem or "brief.md: state %s appears twice" % match.group(1)
        else:
            states.append(match.group(1))
    if not states and problem is None:
        problem = "brief.md lists no states"
    return states, problem


def verdict(fact, line, code):
    print(fact)
    print(line)
    return code


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def look_fact(tokens):
    colours = sum(1 for name in tokens if name.startswith("--color-"))
    radii = sum(1 for name in tokens if name.startswith("--radius-"))
    return "look.md: %d tokens (%d colour, %d radius)" % (len(tokens), colours, radii)


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    look = os.path.join(ws, "_shared", LOOK)
    if not os.path.isfile(look):
        return verdict("look.md: not found", "look.md is missing", 1)
    tokens, problem = read_tokens(read(look))
    fact = look_fact(tokens)
    if problem:
        return verdict(fact, problem, 1)
    brief = os.path.join(folder, "brief.md")
    if not os.path.isfile(brief):
        return verdict(fact, "brief.md is missing", 1)
    states, problem = read_states(read(brief))
    if problem:
        return verdict(fact, problem, 1)
    return verdict(fact, "brief: %d states (%s)" % (len(states), ", ".join(states)), 0)


if __name__ == "__main__":
    sys.exit(main())
