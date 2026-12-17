#!/usr/bin/env python3
"""Check 03_cull of the photo kit: picks.md names photos of the manifest, each once, as many as the brief asks,
and sheet.html, made from this manifest.tsv, shows every photo by the thumbnail thumbs.py names for it, or
"no preview" for a RAW or HEIC photo. Exits 1 on a fail, else 4: the person decides on the contact sheet. It
runs no program.

    python3 -I checks/03_cull.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py. The readers between the
markers are export.py's, copied unchanged; a test keeps them equal, and every other function that shares a name
with one in another photo script.
"""
import hashlib
import html.parser
import os
import re
import sys
import urllib.parse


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


SOURCE = re.compile(r" made from manifest\.tsv ([0-9a-f]{64}) ")
JPEG = b"\xff\xd8\xff"
PERSON = 4
# The extensions ffmpeg reads as stills; thumbs.py shows every other photo (RAW, HEIC) by its preview, if any.
STILLS = ("jpg", "jpeg", "png", "tif", "tiff", "webp")


class Sheet(html.parser.HTMLParser):
    """Per figure element with an id: the src of each img in it and the text of each p in it; the text of every
    comment. A figure inside a comment is no figure. doubled: the ids whose figure holds an img with more than one
    src attribute (a browser loads the first, a dict keeps the last)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.figure = None
        self.paragraph = None
        self.found = {}
        self.comments = []
        self.doubled = set()

    def handle_starttag(self, tag, attrs):
        sources = [value for name, value in attrs if name == "src"]
        attrs = dict(attrs)
        if tag == "figure":
            self.figure = attrs.get("id")
            if self.figure is not None:
                self.found.setdefault(self.figure, {"img": [], "p": []})
        elif self.figure is not None and tag == "img":
            if len(sources) > 1:
                self.doubled.add(self.figure)
            self.found[self.figure]["img"].append(sources[0] or "" if sources else "")
        elif self.figure is not None and tag == "p":
            self.paragraph = []

    def handle_data(self, data):
        if self.paragraph is not None:
            self.paragraph.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.paragraph is not None and self.figure is not None:
            self.found[self.figure]["p"].append("".join(self.paragraph).strip())
            self.paragraph = None
        elif tag == "figure":
            self.figure = None
            self.paragraph = None

    def handle_comment(self, data):
        self.comments.append(data)


def read_sheet(page):
    reader = Sheet()
    reader.feed(page)
    reader.close()
    return reader


def is_jpeg(path):
    """True for a regular file whose first bytes are a JPEG's."""
    try:
        if not os.path.isfile(path):
            return False
        with open(path, "rb") as handle:
            return handle.read(len(JPEG)) == JPEG
    except OSError:
        return False


def judge_figures(ws, folder, run, rows, sheet):
    """Fails the first photo of the manifest whose figure has an img with two src attributes, or shows a picture other than the thumbnail thumbs.py names
    for it (renders/<run>/thumbs/<id>-<first 12 of its sha256>.jpg, inside the workspace): an img whose src, as
    html.parser reads it, is any text but the one contact.py writes for that thumbnail, or a link at that path. Or
    that shows none: no figure, a thumbnail that is not a regular JPEG file, or "no preview" for a photo that is
    not RAW or HEIC."""
    base = os.path.realpath(folder)
    for ident, name, _, digest in rows:
        if ident in sheet.doubled:
            raise Fail("sheet.html: two addresses on one picture for %s" % ident)
        figure = sheet.found.get(ident) or {"img": [], "p": []}
        picture = "renders/%s/thumbs/%s-%s.jpg" % (run, ident, digest[:12])
        wanted = os.path.join(ws, picture)
        # The src contact.py writes for picture in sheet.tsv, before HTML escaping: compared as text, so no
        # scheme, drive, query, fragment or other spelling of the path names this thumbnail.
        written = urllib.parse.quote(os.path.relpath(os.path.join(os.path.realpath(ws), picture), base)
                                     .replace(os.sep, "/"))
        for source in figure["img"]:
            if source != written or os.path.islink(wanted) or not lies_in(ws, wanted):
                raise Fail("sheet.html shows another picture for %s" % ident)
        if figure["img"] and is_jpeg(wanted):
            continue
        raw = os.path.splitext(name)[1][1:].lower() not in STILLS
        if not (raw and ident in sheet.found and not figure["img"] and "no preview" in figure["p"]):
            raise Fail("sheet.html has no picture for %s" % ident)


def judge(ws, folder, report):
    run = os.path.basename(os.path.normpath(folder))
    rows, manifest = manifest_rows(ws, run)
    report["fact"] = "manifest: %s" % counted(len(rows), "photo")
    brief = parsed(read_brief, read_file(stage_file(ws, "01_brief", run, "brief.md"), "brief.md")[0])
    picks = parsed(read_picks, read_file(os.path.join(folder, "picks.md"), "picks.md")[0])
    names = {ident: name for ident, name, _, _ in rows}
    for ident in picks:
        if ident not in names:
            raise Fail("picks.md: %s is not in the manifest" % ident)
    low, high = brief["picks"]
    if not low <= len(picks) <= high:
        raise Fail("picks.md: %s; the brief asks %s" % (counted(len(picks), "pick"),
                                                         str(low) if low == high else "%d-%d" % (low, high)))
    path = os.path.join(folder, "sheet.html")
    try:
        if not os.path.isfile(path):
            raise OSError("not a regular file")
        with open(path, "rb") as handle:
            sheet = read_sheet(handle.read().decode("utf-8", "replace"))
        digest = sha256_file(manifest)
    except OSError:
        raise Fail("sheet.html is missing: run thumbs.py, then contact.py")
    made = [match.group(1) for match in map(SOURCE.fullmatch, sheet.comments) if match]
    if made != [digest]:
        raise Fail("sheet.html was made from an older manifest.tsv: archive the sheet, run thumbs.py again")
    judge_figures(ws, folder, run, rows, sheet)
    return "cull: %s of %d; the person decides on the contact sheet" % (counted(len(picks), "pick"), len(rows)), PERSON


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    report = {"fact": "manifest: not read"}
    try:
        line, code = judge(ws, folder, report)
    except Fail as fail:
        line, code = str(fail), 1
    return verdict(report, line, code)


if __name__ == "__main__":
    sys.exit(main())
