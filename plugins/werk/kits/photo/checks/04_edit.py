#!/usr/bin/env python3
"""Check 04_edit of the photo kit: edits.md has one row per pick, each action is as shot, a rotation, a crop
inside the photo as shown (its size and Orientation read with exiftool) or an edited JPEG, PNG or TIFF in
edited/<run>/; a RAW or HEIC pick is edited. Exits 0 on a pass, 1 on a fail.

    python3 -I checks/04_edit.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py. The readers between the
markers are export.py's, copied unchanged; a test keeps them equal, and every other function that shares a name
with one in another photo script.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys


# readers: begin
# These readers are copied, unchanged, into ingest.py, thumbs.py and the photo checks; a test keeps the copies equal.
ROWS_HEADER = "| name | long edge | format | largest | gps |"
EDITS_HEADER = "| id | action | file |"
MANIFEST_HEADER = "id\tfile\tbytes\tsha256"
BRIEF_ITEMS = ("brief.md: ## Shoot holds - folder: <path under originals/, or .>, - picks: <n> or <n>-<m> and "
               "- export: <row>, each once")
ACTIONS = "as shot, rotate 90|180|270, crop <w>x<h>+<x>+<y> or edited"
# The extension of a photo, any case, and the kind its first bytes must show.
KINDS = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "tif": "tiff", "tiff": "tiff", "dng": "tiff", "cr2": "tiff",
         "nef": "tiff", "arw": "tiff", "webp": "webp", "heic": "isobmff", "heif": "isobmff", "cr3": "isobmff",
         "raf": "raf", "rw2": "rw2", "orf": "orf"}
_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_WHOLE = re.compile(r"[1-9][0-9]*")
_PICKS = re.compile(r"([1-9][0-9]*)(-([1-9][0-9]*))?")
_ID = re.compile(r"p[0-9]{4,}")
_SHA = re.compile(r"[0-9a-f]{64}")
_DIGITS = re.compile(r"[0-9]+")
_ITEM = re.compile(r"- (folder|picks|export): (.*\S)")
_PICK = re.compile(r"- (p[0-9]+)(: .*)?")
_ROTATE = re.compile(r"rotate (90|180|270)")
_CROP = re.compile(r"crop ([1-9][0-9]*)x([1-9][0-9]*)\+([0-9]+)\+([0-9]+)")
_EDITED = re.compile(r"edited/([a-z0-9]+(?:-[a-z0-9]+)*)/(p[0-9]+)\.(jpg|png|tif)")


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


def _relative(path):
    """True for a relative path with no empty or .. part."""
    return not path.startswith("/") and all(part not in ("", "..") for part in path.split("/"))


def _good_id(text):
    """True for p0001 up: p and at least four digits, never p0000, no extra leading zero."""
    return bool(_ID.fullmatch(text)) and int(text[1:]) > 0 and text == "p%04d" % int(text[1:])


def read_rows(text):
    # type: (str) -> dict
    """The rows of export-specs.md by name: name, long_edge and largest (ints), format (jpg or png), gps
    (remove or keep). Raises ValueError naming the first bad row."""
    rows = _table(text.splitlines(), ROWS_HEADER)
    if not rows:
        raise ValueError("export-specs.md has no table %s" % ROWS_HEADER)
    found = {}
    for number, cells in enumerate(rows, 1):
        good = (cells is not None and len(cells) == 5 and _NAME.fullmatch(cells[0]) and _WHOLE.fullmatch(cells[1])
                and cells[2] in ("jpg", "png") and _WHOLE.fullmatch(cells[3]) and cells[4] in ("remove", "keep"))
        if not good:
            raise ValueError("export-specs.md: row %d is not written as %s" % (number, ROWS_HEADER))
        if cells[0] in found:
            raise ValueError("export-specs.md: the row %s appears twice" % cells[0])
        found[cells[0]] = {"name": cells[0], "long_edge": int(cells[1]), "format": cells[2],
                           "largest": int(cells[3]), "gps": cells[4]}
    return found


def read_brief(text):
    # type: (str) -> dict
    """folder (a path under originals/, or .), picks (low, high) and export (a row name) from the ## Shoot
    section of brief.md. Raises ValueError naming what is wrong."""
    lines = _section(text, "## Shoot")
    if lines is None:
        raise ValueError("brief.md has no ## Shoot section")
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
    if items["folder"] != "." and not _relative(items["folder"]):
        raise ValueError("brief.md: folder %s is not a path under originals/" % items["folder"])
    match = _PICKS.fullmatch(items["picks"])
    if match is None or (match.group(3) and int(match.group(3)) < int(match.group(1))):
        raise ValueError("brief.md: picks %s is not a whole number from 1 or a range such as 10-20" % items["picks"])
    low = int(match.group(1))
    return {"folder": items["folder"], "picks": (low, int(match.group(3)) if match.group(3) else low),
            "export": items["export"]}


def read_manifest(path):
    # type: (str) -> list
    """The rows of a manifest.tsv as (id, file, bytes, sha256) tuples, bytes an int, in file order. Raises
    ValueError naming what is wrong."""
    name = os.path.basename(path)
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8")
    except OSError as error:
        raise ValueError("%s cannot be read: %s" % (name, error.strerror))
    except UnicodeDecodeError:
        raise ValueError("%s is not UTF-8 text" % name)
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    if not lines or lines[0] != MANIFEST_HEADER:
        raise ValueError("%s does not start with the line %s" % (name, MANIFEST_HEADER.replace("\t", " ")))
    rows, ids, files = [], set(), set()
    for number, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        if (len(cells) != 4 or not _good_id(cells[0]) or not cells[1] or not _relative(cells[1])
                or not _DIGITS.fullmatch(cells[2]) or not _SHA.fullmatch(cells[3])):
            raise ValueError("%s: line %d is not id, file, bytes and sha256 split by tabs" % (name, number))
        if cells[0] in ids or cells[1] in files:
            raise ValueError("%s: %s appears twice" % (name, cells[0] if cells[0] in ids else cells[1]))
        ids.add(cells[0])
        files.add(cells[1])
        rows.append((cells[0], cells[1], int(cells[2]), cells[3]))
    return rows


def read_picks(text):
    # type: (str) -> list
    """The ids of the ## Picks section of picks.md, in order. Raises ValueError naming what is wrong."""
    lines = _section(text, "## Picks")
    if lines is None:
        raise ValueError("picks.md has no ## Picks section")
    picks = []
    for line in lines:
        if not line.strip():
            continue
        match = _PICK.fullmatch(line.strip())
        if match is None or not _good_id(match.group(1)):
            raise ValueError("picks.md: %s is not written as - p0003 or - p0003: <note>" % line.strip())
        if match.group(1) in picks:
            raise ValueError("picks.md: %s is named twice" % match.group(1))
        picks.append(match.group(1))
    if not picks:
        raise ValueError("picks.md names no pick")
    return picks


def read_edits(text):
    # type: (str) -> list
    """The rows of the ## Edits table of edits.md, in order, each a dict: id, action (as written), kind (as shot,
    rotate, crop or edited), degrees (rotate), crop ((w, h, x, y) for crop), file (for edited, else None).
    Raises ValueError naming what is wrong."""
    lines = _section(text, "## Edits")
    rows = _table(lines, EDITS_HEADER) if lines is not None else None
    if not rows:
        raise ValueError("edits.md has no ## Edits table %s" % EDITS_HEADER)
    edits, seen = [], set()
    for number, cells in enumerate(rows, 1):
        if cells is None or len(cells) != 3 or not _good_id(cells[0]):
            raise ValueError("edits.md: row %d is not written as %s" % (number, EDITS_HEADER))
        ident, action, path = cells
        if ident in seen:
            raise ValueError("edits.md: %s has two rows" % ident)
        seen.add(ident)
        rotate, crop = _ROTATE.fullmatch(action), _CROP.fullmatch(action)
        row = {"id": ident, "action": action, "degrees": None, "crop": None, "file": None}
        if action in ("as shot", "edited"):
            row["kind"] = action
        elif rotate:
            row.update(kind="rotate", degrees=int(rotate.group(1)))
        elif crop:
            row.update(kind="crop", crop=tuple(int(crop.group(n)) for n in range(1, 5)))
        else:
            raise ValueError("edits.md: %s: %s is not an action: %s" % (ident, action, ACTIONS))
        if action == "edited":
            match = _EDITED.fullmatch(path)
            if match is None or match.group(2) != ident:
                raise ValueError("edits.md: %s: the file %s is not edited/<run>/%s.<jpg|png|tif>" % (ident, path, ident))
            row["file"] = path
        elif path != "-":
            raise ValueError("edits.md: %s: the file is - unless the action is edited" % ident)
        edits.append(row)
    return edits


def magic_kind(head):
    # type: (bytes) -> Optional[str]
    """The kind of picture the first bytes show: jpeg, png, tiff, webp, isobmff, raf, rw2 or orf; None for others."""
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp":
        return "isobmff"
    if head.startswith(b"FUJIFILMCCD-RAW"):
        return "raf"
    if head[:4] == b"IIU\x00":
        return "rw2"
    if head[:4] in (b"IIRO", b"IIRS", b"MMOR"):
        return "orf"
    return None


def sha256_file(path):
    # type: (str) -> str
    """The sha256 of the file at path, read in 1 MiB chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def shown_size(width, height, orientation):
    # type: (int, int, int) -> tuple
    """(width, height) as the photo is shown: EXIF Orientation 5 to 8 turn it a quarter."""
    return (height, width) if orientation in (5, 6, 7, 8) else (width, height)
# readers: end


class Fail(Exception):
    """The verdict line of a failure."""


def verdict(report, line, code):
    print(report["fact"])
    print(line)
    return code


def read_file(path, name):
    """(text, bytes) of a text file a person made; a file that is missing, not a regular file or not UTF-8 text
    fails."""
    try:
        if not os.path.isfile(path):
            raise OSError("not a regular file")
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


def parsed(reader, text):
    """reader(text), a ValueError told as the verdict line."""
    try:
        return reader(text)
    except ValueError as error:
        raise Fail(str(error))


def stage_file(ws, stage, run, name):
    return os.path.join(ws, "stages", stage, "output", run, name)


def counted(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def lies_in(folder, path):
    """True when the real path of path lies under folder, judged by identity (os.path.samestat), so other
    capitals or a link on the way still count; folder itself does not count."""
    try:
        root = os.stat(folder)
    except OSError:
        return False
    here = os.path.realpath(path)
    while True:
        parent = os.path.dirname(here)
        if parent == here:
            return False
        here = parent
        try:
            if os.path.samestat(root, os.stat(here)):
                return True
        except OSError:
            pass


def originals_folder(ws):
    """The real path of originals/; fails when it is missing, points to nothing or holds the workspace."""
    originals = os.path.join(ws, "originals")
    if not os.path.lexists(originals):
        raise Fail('originals/ is missing: link the photos with ' + ('cmd /c mklink /J originals "<folder>"' if os.name == "nt" else 'ln -s "<folder>" originals'))
    real = os.path.realpath(originals)
    if not os.path.exists(originals):
        raise Fail("originals/ points to %s, which is not there" % real)
    if real == os.path.realpath(ws) or lies_in(real, ws):
        raise Fail("originals/ points to %s, which holds this workspace" % real)
    if not os.path.isdir(originals):
        raise Fail("originals/ is not a folder")
    return real


def manifest_rows(ws, run):
    """The rows of the run's manifest.tsv and its path; fails on a missing or broken one."""
    path = stage_file(ws, "02_ingest", run, "manifest.tsv")
    if not os.path.isfile(path):
        raise Fail("manifest.tsv is missing: run python3 -I _tools/ingest.py %s" % run)
    return parsed(read_manifest, path), path


# The word for the kind of file an extension names.
NAMED = {"jpg": "JPEG", "jpeg": "JPEG", "tif": "TIFF", "tiff": "TIFF", "webp": "WebP"}


def starts_right(path, name):
    """Fails a photo whose first bytes are not those its extension names; an unreadable one is missing."""
    extension = os.path.splitext(name)[1][1:].lower()
    try:
        with open(path, "rb") as handle:
            head = handle.read(16)
    except OSError:
        raise Fail("%s is in the manifest but missing from originals/" % name)
    if magic_kind(head) != KINDS.get(extension):
        raise Fail("%s does not start like a %s file" % (name, NAMED.get(extension, extension.upper())))


TIMEOUT = 3600
BATCH = 200
# EXIF Orientation 1 to 8 as the filters that show the photo upright (Call 42); a check reads only its keys.
TURNS = {1: [], 2: ["hflip"], 3: ["hflip", "vflip"], 4: ["vflip"], 5: ["transpose=0"], 6: ["transpose=1"],
         7: ["transpose=3"], 8: ["transpose=2"]}


def program(name, why):
    """The path of name on PATH, or the three-part failure."""
    path = shutil.which(name)
    if path is None:
        raise Fail("%s was not found. Why: %s. Next: install exiftool with /werk:tools" % (name, why))
    return path


def exif_tags(exiftool, paths, tags, shown):
    """{path: {tag: value}} of every path from exiftool -json -n calls of at most BATCH files each. A path with no
    entry, or whose entry carries an Error field, fails as not a picture exiftool can read, named by shown(path).
    Any non-zero exit fails: the first file whose entry carries an Error, else the three-part message, as does an
    exiftool that does not run."""
    unique = list(dict.fromkeys(paths))
    found = {}
    for start in range(0, len(unique), BATCH):
        batch = unique[start:start + BATCH]
        cwd = None
        call_batch = batch
        if os.name == "nt" and batch:
            try:
                cwd = os.path.commonpath([os.path.dirname(os.path.abspath(p)) for p in batch])
                call_batch = [os.path.relpath(os.path.abspath(p), cwd) for p in batch]
            except ValueError:
                cwd = None
                call_batch = batch
        try:
            result = subprocess.run([exiftool, "-json", "-n"] + ["-" + tag for tag in tags] + call_batch,
                                    cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    timeout=TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as error:
            why = error.strerror if isinstance(error, OSError) else "it ran past %d s" % TIMEOUT
            raise Fail("exiftool did not run. Why: %s. Next: install exiftool with /werk:tools" % why)
        try:
            entries = json.loads(result.stdout.decode("utf-8", "replace")) if result.stdout.strip() else []
        except ValueError:
            entries = []
        entries = [entry for entry in (entries if isinstance(entries, list) else [])
                   if isinstance(entry, dict) and "SourceFile" in entry]
        norm_batch = {os.path.normcase(os.path.normpath(os.path.abspath(p))): p for p in batch}

        def _resolve_src(src):
            full = os.path.join(cwd, src) if cwd and not os.path.isabs(src) else src
            return os.path.normcase(os.path.normpath(os.path.abspath(full)))

        if result.returncode != 0:
            for entry in entries:
                if "Error" in entry:
                    src = entry["SourceFile"]
                    orig = norm_batch.get(_resolve_src(src), "")
                    label = shown(src) or (shown(orig) if orig else "") or src
                    raise Fail("%s is not a picture exiftool can read" % label)
            err = [line.strip() for line in result.stderr.decode("utf-8", "replace").splitlines() if line.strip()]
            raise Fail("exiftool failed. Why: it exited %d%s. Next: install exiftool with /werk:tools"
                       % (result.returncode, ": " + err[-1] if err else ""))
        read = {entry["SourceFile"]: entry for entry in entries if "Error" not in entry}
        by_norm = {_resolve_src(k): v for k, v in read.items()}
        for path in batch:
            entry = read.get(path) or by_norm.get(os.path.normcase(os.path.normpath(os.path.abspath(path))))
            if entry is None:
                raise Fail("%s is not a picture exiftool can read" % shown(path))
            found[path] = entry
    return found


def whole(value):
    """value as an int when exiftool gave a whole number, else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def orientation(tags):
    """The EXIF Orientation, 1 to 8; 1 when it is absent or another value."""
    value = whole(tags.get("Orientation"))
    return value if value in TURNS else 1

# The extensions ffmpeg reads as stills; every other photo (RAW, HEIC) exports only from an edited file.
STILLS = ("jpg", "jpeg", "png", "tif", "tiff", "webp")


def picks_and_edits(ws, run, names):
    """(picks, {id: edits row}) of the run: every pick in the manifest with one row, every row a pick."""
    picks = parsed(read_picks, read_file(stage_file(ws, "03_cull", run, "picks.md"), "picks.md")[0])
    edits = parsed(read_edits, read_file(stage_file(ws, "04_edit", run, "edits.md"), "edits.md")[0])
    rows = {row["id"]: row for row in edits}
    for ident in picks:
        if ident not in names:
            raise Fail("picks.md: %s is not in the manifest" % ident)
        if ident not in rows:
            raise Fail("edits.md: %s is a pick but has no row" % ident)
    for row in edits:
        if row["id"] not in picks:
            raise Fail("edits.md: %s is not a pick" % row["id"])
    return picks, rows


def edited_file(ws, run, row):
    """The path of the edited file of an edited row; fails one outside edited/<run>/, missing, not a regular file
    or not a JPEG, PNG or TIFF whose first bytes match its extension."""
    shown = row["file"]
    path = os.path.join(ws, shown)
    try:
        if not os.path.isfile(path):
            raise OSError("not a regular file")
        inside = shown.split("/")[1] == run and lies_in(os.path.join(ws, "edited", run), path) and lies_in(ws, path)
        with open(path, "rb") as handle:
            head = handle.read(16)
    except OSError:
        raise Fail("edits.md: %s: %s is missing" % (row["id"], shown))
    if not inside:
        raise Fail("edits.md: %s: %s is not in edited/%s/" % (row["id"], shown, run))
    kind = magic_kind(head)
    if kind not in ("jpeg", "png", "tiff") or kind != KINDS[os.path.splitext(shown)[1][1:]]:
        raise Fail("edits.md: %s: %s is not a JPEG, PNG or TIFF file" % (row["id"], shown))
    return path


def original_file(ws, root, name):
    """The path of an original of the manifest; fails one that is missing from originals/."""
    path = os.path.join(ws, "originals", name)
    if not os.path.isfile(path) or not lies_in(root, path):
        raise Fail("%s is in the manifest but missing from originals/" % name)
    return path


def sources(ws, run, root, picks, rows, names):
    """{id: (path, name shown)} of the source export.py reads per pick: the edited file, else the original;
    fails a RAW or HEIC pick that is not edited."""
    found = {}
    for ident in picks:
        row, name = rows[ident], names[ident]
        if row["kind"] == "edited":
            found[ident] = (edited_file(ws, run, row), row["file"])
            continue
        if os.path.splitext(name)[1][1:].lower() not in STILLS:
            raise Fail("edits.md: %s is a camera RAW or HEIC file; save an edited JPEG, PNG or TIFF in edited/%s/ "
                       "and mark it edited" % (ident, run))
        path = original_file(ws, root, name)
        starts_right(path, name)
        found[ident] = (path, "originals/" + name)
    return found


def size_of(ident, shown, tags):
    """(width, height) of a source as it is shown, after its Orientation; fails one exiftool gives no size."""
    width, height = whole(tags.get("ImageWidth")), whole(tags.get("ImageHeight"))
    if not width or not height:
        raise Fail("edits.md: %s: %s has no size exiftool can read" % (ident, shown))
    return shown_size(width, height, orientation(tags))

TAGS = ("ImageWidth", "ImageHeight", "Orientation")
WORDS = (("as shot", "as shot", "as shot"), ("rotate", "rotated", "rotated"), ("crop", "crop", "crops"),
         ("edited", "edited", "edited"))


def judge(ws, folder, report):
    run = os.path.basename(os.path.normpath(folder))
    exiftool = program("exiftool", "04_edit reads the size and orientation of every pick with it")
    manifest, _ = manifest_rows(ws, run)
    names = {ident: name for ident, name, _, _ in manifest}
    picks, rows = picks_and_edits(ws, run, names)
    report["fact"] = "picks: %d, rows: %d" % (len(picks), len(rows))
    found = sources(ws, run, originals_folder(ws), picks, rows, names)
    shown = {path: name for path, name in found.values()}
    tags = exif_tags(exiftool, [path for path, _ in found.values()], TAGS, shown.get)
    for ident in picks:
        path, name = found[ident]
        width, height = size_of(ident, name, tags[path])
        row = rows[ident]
        if row["kind"] == "crop":
            crop_w, crop_h, x, y = row["crop"]
            if x + crop_w > width or y + crop_h > height:
                raise Fail("edits.md: %s: the crop %dx%d+%d+%d is outside the picture (%d by %d as shown)"
                           % ((ident,) + row["crop"] + (width, height)))
    kinds = [rows[ident]["kind"] for ident in picks]
    parts = ["%d %s" % (kinds.count(kind), one if kinds.count(kind) == 1 else many)
             for kind, one, many in WORDS if kind in kinds]
    return "edit: %s: %s" % (counted(len(picks), "pick"), ", ".join(parts)), 0


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    report = {"fact": "picks: not read"}
    try:
        line, code = judge(ws, folder, report)
    except Fail as fail:
        line, code = str(fail), 1
    return verdict(report, line, code)


if __name__ == "__main__":
    sys.exit(main())
