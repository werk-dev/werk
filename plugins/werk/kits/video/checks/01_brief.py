#!/usr/bin/env python3
"""Check 01_brief of the video kit: footage/ holds clips and is not a link to the workspace or above it,
the brief names a row of _shared/platform-specs.md, a length the row allows and a sound inside footage/ or silent.
Exits 0 on a pass, 1 on a fail; it runs no program.

    python3 -I checks/01_brief.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py. The readers between the
markers are render.py's, copied unchanged; a test keeps them equal.
"""
import os

def _same_root(root, path):
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False
import re
import sys
from fractions import Fraction


# readers: begin
# These readers are copied, unchanged, into frames.py and the video checks; a test keeps the copies equal.
ROWS_HEADER = "| name | width | height | fps | longest | loudness | peak |"
SHOTS_HEADER = "| id | clip | in | frames | speed | fill | why |"
BRIEF_ITEMS = "brief.md: ## Video holds - platform: <row>, - seconds: <number> and - sound: silent or <path>, each once"
_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_EVEN = re.compile(r"[1-9][0-9]*")
_FPS = re.compile(r"[1-9][0-9]*(/[1-9][0-9]*)?")
_DECIMAL = re.compile(r"[0-9]+(\.[0-9]+)?")
_SIGNED = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_SECONDS = re.compile(r"[0-9]+(\.[0-9]{1,2})?")
_SHOT_ID = re.compile(r"s(0[1-9]|[1-9][0-9])")
_IN = re.compile(r"[0-9]+(\.[0-9]{1,3})?")
_FRAMES = re.compile(r"[1-9][0-9]*")
_ITEM = re.compile(r"- (platform|seconds|sound): (.*\S)")


def _section(text, heading):
    """The lines under the line heading up to the next ## heading, or None without that heading."""
    lines = [line.rstrip() for line in text.splitlines()]
    if heading not in lines:
        return None
    found = []
    for line in lines[lines.index(heading) + 1:]:
        if line.startswith("## "):
            break
        found.append(line)
    return found


def _table(lines, header):
    """The cells of each row under the line header, separator rows left out; None for a row not closed
    by |; None without the header."""
    lines = [line.strip() for line in lines]
    if header not in lines:
        return None
    rows = []
    for line in lines[lines.index(header) + 1:]:
        if not line.startswith("|"):
            break
        cells = [cell.strip() for cell in line[1:-1].split("|")] if len(line) > 1 and line.endswith("|") else None
        if cells and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        rows.append(cells)
    return rows


def _in_footage(path):
    """True for a relative path with no empty or .. part."""
    return not path.startswith("/") and all(part not in ("", "..") for part in path.split("/"))


def read_rows(text):
    # type: (str) -> dict
    """The rows of platform-specs.md by name: width, height (ints), fps, longest, loudness, peak (Fractions).
    Raises ValueError naming the first bad row."""
    rows = _table(text.splitlines(), ROWS_HEADER)
    if not rows:
        raise ValueError("platform-specs.md has no table %s" % ROWS_HEADER)
    found = {}
    for number, cells in enumerate(rows, 1):
        good = (cells is not None and len(cells) == 7 and _NAME.fullmatch(cells[0])
                and all(_EVEN.fullmatch(cell) and int(cell) % 2 == 0 for cell in cells[1:3])
                and _FPS.fullmatch(cells[3]) and _DECIMAL.fullmatch(cells[4]) and Fraction(cells[4]) > 0
                and _SIGNED.fullmatch(cells[5]) and _SIGNED.fullmatch(cells[6]))
        if not good:
            raise ValueError("platform-specs.md: row %d is not written as %s" % (number, ROWS_HEADER))
        if cells[0] in found:
            raise ValueError("platform-specs.md: the row %s appears twice" % cells[0])
        found[cells[0]] = {"name": cells[0], "width": int(cells[1]), "height": int(cells[2]),
                           "fps": Fraction(cells[3]), "longest": Fraction(cells[4]),
                           "loudness": Fraction(cells[5]), "peak": Fraction(cells[6])}
    return found


def read_brief(text):
    # type: (str) -> dict
    """platform, seconds (a Fraction above 0) and sound (a path relative to footage/, or None for silent)
    from the ## Video section of brief.md. Raises ValueError naming what is wrong."""
    lines = _section(text, "## Video")
    if lines is None:
        raise ValueError("brief.md has no ## Video section")
    items = {}
    for line in lines:
        if not line.strip():
            continue
        match = _ITEM.fullmatch(line.strip())
        if match is None or match.group(1) in items:
            raise ValueError(BRIEF_ITEMS)
        items[match.group(1)] = match.group(2).strip()
    if len(items) != 3:
        raise ValueError(BRIEF_ITEMS)
    if not _SECONDS.fullmatch(items["seconds"]) or Fraction(items["seconds"]) <= 0:
        raise ValueError("brief.md: seconds %s is not a number above 0 with two decimals at most"
                         % items["seconds"])
    sound = None if items["sound"] == "silent" else items["sound"]
    if sound is not None and not _in_footage(sound):
        raise ValueError("brief.md: sound %s is not a path inside footage/" % sound)
    return {"platform": items["platform"], "seconds": Fraction(items["seconds"]), "sound": sound}


def read_shots(text):
    # type: (str) -> list
    """The rows of the ## Shots table of shots.md, in order, each a dict: id, clip, in and speed (Fractions)
    with in_text and speed_text as written, frames (int), fill (- or blend), why. Raises ValueError."""
    lines = _section(text, "## Shots")
    rows = _table(lines, SHOTS_HEADER) if lines is not None else None
    if not rows:
        raise ValueError("shots.md has no ## Shots table")
    shots, seen = [], set()
    for number, cells in enumerate(rows, 1):
        good = (cells is not None and len(cells) == 7 and _SHOT_ID.fullmatch(cells[0]) and cells[1]
                and _in_footage(cells[1]) and _IN.fullmatch(cells[2]) and _FRAMES.fullmatch(cells[3])
                and _DECIMAL.fullmatch(cells[4]) and cells[5] in ("-", "blend") and cells[6])
        if not good:
            raise ValueError("shots.md: row %d is not written as %s" % (number, SHOTS_HEADER))
        if cells[0] in seen:
            raise ValueError("shots.md: %s appears twice" % cells[0])
        seen.add(cells[0])
        speed = Fraction(cells[4])
        if not Fraction(1, 10) <= speed <= 4:
            raise ValueError("shots.md: %s: speed %s is outside 0.1 to 4" % (cells[0], cells[4]))
        shots.append({"id": cells[0], "clip": cells[1], "in": Fraction(cells[2]), "in_text": cells[2],
                      "frames": int(cells[3]), "speed": speed, "speed_text": cells[4], "fill": cells[5],
                      "why": cells[6]})
    return shots


def versions(folder, name, ext):
    # type: (str, str, str) -> list
    """The numbers N of the entries <name>-vN.<ext> in folder, as ints from low to high (v10 after v9)."""
    pattern = re.compile(r"%s-v([1-9][0-9]*)\.%s" % (re.escape(name), re.escape(ext)))
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    return sorted(int(match.group(1)) for match in map(pattern.fullmatch, names) if match)


def newest_record(folder, prefix):
    # type: (str, str) -> Optional[tuple]
    """(N, path) of the record <prefix>-vN.md in folder with the highest N, or None."""
    numbers = versions(folder, prefix, "md")
    if not numbers:
        return None
    return numbers[-1], os.path.join(folder, "%s-v%d.md" % (prefix, numbers[-1]))


def target_frames(seconds, fps):
    # type: (Fraction, Fraction) -> int
    """The brief's seconds times the row's fps, rounded as Python's round() (Call 24)."""
    return round(seconds * fps)
# readers: end


class Fail(Exception):
    """The verdict line of a failure."""


def verdict(report, line, code):
    print(report["fact"])
    print(line)
    return code


def read_file(path, name):
    """(text, bytes) of a text file a person made; a missing file or one that is not UTF-8 text fails."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        raise Fail("%s is missing" % name)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or "\x00" in text:
        raise Fail("%s is not UTF-8 text" % name)
    return text, data


def parse(reader, text):
    """reader(text), a ValueError told as the verdict line."""
    try:
        return reader(text)
    except ValueError as error:
        raise Fail(str(error))


def number_text(value):
    """An exact decimal as short as it goes (12, -2.5); others cut at six decimals (as render.py)."""
    value = Fraction(value)
    sign, value = ("-" if value < 0 else ""), abs(value)
    whole, rest = divmod(value, 1)
    digits = ""
    while rest and len(digits) < 6:
        digit, rest = divmod(rest * 10, 1)
        digits += str(int(digit))
    return sign + str(int(whole)) + ("." + digits if digits else "")


def fraction_text(value):
    """25 for 25, 30000/1001 for a fraction (as render.py)."""
    value = Fraction(value)
    return str(value.numerator) if value.denominator == 1 else "%d/%d" % (value.numerator, value.denominator)


def stage_file(ws, stage, run, name):
    return os.path.join(ws, "stages", stage, "output", run, name)


def brief_and_row(ws, run):
    """(brief, row) of the run: the platform table first, then the brief, then the brief's row."""
    rows = parse(read_rows, read_file(os.path.join(ws, "_shared", "platform-specs.md"), "platform-specs.md")[0])
    brief = parse(read_brief, read_file(stage_file(ws, "01_brief", run, "brief.md"), "brief.md")[0])
    row = rows.get(brief["platform"])
    if row is None:
        raise Fail("brief.md: platform %s is not a row of _shared/platform-specs.md" % brief["platform"])
    return brief, row



def found_in_footage(root, path):
    """True when path is a file whose real path lies under root, the real path of footage/."""
    real = os.path.realpath(path)
    return os.path.isfile(real) and real != root and _same_root(root, real)


def count_files(top):
    """The files under top that exist and lie inside it, hidden names and hidden folders left out (a dangling
    link or a folder does not count)."""
    root, count = os.path.realpath(top), 0
    for folder, folders, files in os.walk(top):
        folders[:] = [name for name in folders if not name.startswith(".")]
        count += sum(1 for name in files
                     if not name.startswith(".") and found_in_footage(root, os.path.join(folder, name)))
    return count


def judge(ws, folder, report):
    run = os.path.basename(os.path.normpath(folder))
    footage = os.path.join(ws, "footage")
    if not os.path.lexists(footage):
        raise Fail('footage/ is missing: link the clips with ' + ('cmd /c mklink /J footage "<folder>"' if os.name == "nt" else 'ln -s "<folder>" footage'))
    real = os.path.realpath(footage)
    if not os.path.exists(footage):
        raise Fail("footage/ points to %s, which is not there" % real)
    if _same_root(real, os.path.realpath(ws)):
        raise Fail("footage/ points to %s, which holds this workspace" % real)
    if not os.path.isdir(footage):
        raise Fail("footage/ is not a folder")
    count = count_files(footage)
    report["fact"] = "footage: %d %s" % (count, "file" if count == 1 else "files")
    if not count:
        raise Fail("footage/ holds no clips")
    brief, row = brief_and_row(ws, run)
    if brief["seconds"] > row["longest"]:
        raise Fail("brief.md: %s s is longer than %s allows (%s s)"
                   % (number_text(brief["seconds"]), row["name"], number_text(row["longest"])))
    if brief["sound"] is not None and not found_in_footage(real, os.path.join(footage, brief["sound"])):
        raise Fail("brief.md: sound %s is not in footage/" % brief["sound"])
    return "brief: %s, %s s (%d frames at %s fps), %s" % (
        row["name"], number_text(brief["seconds"]), target_frames(brief["seconds"], row["fps"]),
        fraction_text(row["fps"]), "silent" if brief["sound"] is None else "sound " + brief["sound"]), 0


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    report = {"fact": "footage: not read"}
    try:
        line, code = judge(ws, folder, report)
    except Fail as fail:
        line, code = str(fail), 1
    return verdict(report, line, code)


if __name__ == "__main__":
    sys.exit(main())
