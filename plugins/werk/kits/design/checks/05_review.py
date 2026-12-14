#!/usr/bin/env python3
"""Check 05_review of the design kit: a screenshot at 390 and at 1280 for every state of the brief,
and none for another state.
Exits 0 on a pass, 1 on a fail, 3 on a pass where a pasted screenshot stands in for a shot.

    python3 -I checks/05_review.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py.
"""
import os
import re
import struct
import sys


PARTIAL = 3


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


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_size(path):
    # type: (str) -> Optional[tuple]
    """(width, height) from the IHDR chunk of a PNG file, or None for anything else (copied from shot.py)."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


WIDTHS = (390, 1280)
SCREENSHOT = re.compile(r"^(.+)-(390|1280)(?:\.png|-pasted\.(?:png|jpg|jpeg))$")
PASTED_EXTENSIONS = (".png", ".jpg", ".jpeg")
JPEG_SIGNATURE = b"\xff\xd8\xff"


def starts_with(path, signature):
    """True when the file at path starts with the bytes signature."""
    try:
        with open(path, "rb") as handle:
            return handle.read(len(signature)) == signature
    except OSError:
        return False


def judge_screenshots(folder, names, missing, orphan):
    # type: (str, list, str, str) -> tuple
    """(pasted count, problem or None) for the screenshots in folder: names[i]-<width>.png, exactly
    that wide, or a pasted names[i]-<width>-pasted.png/.jpg/.jpeg (size not checked; a pasted file
    must start with the bytes of its format), for every name and width. A shot wins over a pasted file. missing is
    formatted with (name, width), orphan with the file name."""
    files = sorted(name for name in os.listdir(folder) if os.path.isfile(os.path.join(folder, name)))
    pasted = 0
    for name in names:
        for width in WIDTHS:
            shot = "%s-%d.png" % (name, width)
            if shot in files:
                size = png_size(os.path.join(folder, shot))
                if size is None:
                    return pasted, "%s is not a PNG file" % shot
                if size[0] != width:
                    return pasted, "%s is %d pixels wide, not %d" % (shot, size[0], width)
                continue
            found = [name + "-%d-pasted" % width + ext for ext in PASTED_EXTENSIONS
                     if name + "-%d-pasted" % width + ext in files]
            if not found:
                return pasted, missing % (name, width)
            kind, signature = (("PNG", PNG_SIGNATURE) if found[0].endswith(".png") else ("JPEG", JPEG_SIGNATURE))
            if not starts_with(os.path.join(folder, found[0]), signature):
                return pasted, "%s is not a %s picture" % (found[0], kind)
            pasted += 1
    matches = sorted((match.group(1), int(match.group(2)), match.group(0))
                     for match in (SCREENSHOT.match(file) for file in files) if match)
    for name, _, file in matches:
        if name not in names:
            return pasted, orphan % file
    return pasted, None


def verdict(fact, line, code):
    print(fact)
    print(line)
    return code


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    run = os.path.basename(os.path.normpath(folder))
    brief = os.path.join(ws, "stages", "01_brief", "output", run, "brief.md")
    if not os.path.isfile(brief):
        return verdict("01_brief/%s/brief.md: not found" % run, "the brief of %s is missing" % run, 1)
    states = read_states(read(brief))[0]
    fact = "brief states: %s" % (", ".join(states) or "none")
    if not states:
        return verdict(fact, "the brief of %s lists no states" % run, 1)
    pasted, problem = judge_screenshots(folder, states, "state %s has no screenshot at %d",
                                        "%s names no state of the brief")
    if problem:
        return verdict(fact, problem, 1)
    line = "review: %d states at 390 and 1280" % len(states)
    if pasted:
        return verdict(fact, line + "; %d screenshots pasted, sizes not checked" % pasted, PARTIAL)
    return verdict(fact, line, 0)


if __name__ == "__main__":
    sys.exit(main())
