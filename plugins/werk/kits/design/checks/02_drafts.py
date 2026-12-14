#!/usr/bin/env python3
"""Check 02_drafts of the design kit: at least two drafts <name>.html, each with a screenshot at 390 and at 1280.
Exits 0 on a pass, 1 on a fail, 3 on a pass where a pasted screenshot stands in for a shot.

    python3 -I checks/02_drafts.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py.
"""
import os
import re
import struct
import sys


DRAFT = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PARTIAL = 3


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


def main():
    folder = sys.argv[2]
    files = [name for name in os.listdir(folder) if os.path.isfile(os.path.join(folder, name))]
    drafts = sorted(name[:-len(".html")] for name in files if name.endswith(".html"))
    pictures = sum(1 for name in files if SCREENSHOT.match(name))
    fact = "run folder: %d .html files, %d screenshots" % (len(drafts), pictures)
    if not drafts:
        return verdict(fact, "no drafts: write each draft as <name>.html", 1)
    if len(drafts) == 1:
        return verdict(fact, "only one draft: the pick needs at least two", 1)
    for name in drafts:
        if not DRAFT.match(name):
            return verdict(fact, "draft %s.html: the name is not a lower-case slug" % name, 1)
    pasted, problem = judge_screenshots(folder, drafts, "%s.html has no screenshot at %d", "%s belongs to no draft")
    if problem:
        return verdict(fact, problem, 1)
    line = "drafts: %d drafts at 390 and 1280" % len(drafts)
    if pasted:
        return verdict(fact, line + "; %d screenshots pasted, sizes not checked" % pasted, PARTIAL)
    return verdict(fact, line, 0)


if __name__ == "__main__":
    sys.exit(main())
