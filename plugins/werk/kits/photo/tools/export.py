#!/usr/bin/env python3
"""Export the picks of a shoot to the brief's export row, as one new version.

    python3 -I _tools/export.py RUN

Run it from the workspace folder. Per pick in picks.md it takes the source its edits.md row names (the edited
file, else the original in originals/), reads it with ffmpeg -noautorotate, turns it by its EXIF Orientation,
applies the crop or rotation, scales it to the row's long edge (never up) and copies Artist and Copyright from
the original (and GPS when the row keeps it) and the ICC profile from the source with exiftool. JPEG tries
-q:v 2, 4, 6 and 9 until the file fits the row's largest size. It claims one version for the batch,
exports/<run>/<id>-v<N>.<jpg|png>, never over a file, then the record stages/05_export/output/<run>/export-v<N>.tsv,
and makes them read only. The record's first line names the sha256 of the edits.md used; then per picture the
file, its bytes and sha256, its long edge and the sha256 of its source. Exits 0 with
"exports/<run>: <n> pictures, v<N>, <row>", 3 when a picture is still
larger than the row allows (it is written and named), 1 on a failure, told on stderr. Standard library only,
so the copy in _tools/ works on its own.
"""
import contextlib
import hashlib
import json
import os

def _same_root(root, path):
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from typing import Optional

USAGE = "python3 -I _tools/export.py RUN"
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
SESSION = re.compile(r"[a-z]+-([0-9]+)-[A-Za-z0-9_]+")
SIGNALS = {sig for name in ("SIGTERM", "SIGHUP") for sig in (getattr(signal, name, None),) if sig is not None}


def _block_signals(block):
    if hasattr(signal, "pthread_sigmask"):
        signal.pthread_sigmask(signal.SIG_BLOCK if block else signal.SIG_UNBLOCK, SIGNALS)


def _rmtree(path):
    if not os.path.exists(path):
        return
    def _clear(func, target, _exc):
        try:
            os.chmod(target, 0o600)
            func(target)
        except OSError:
            pass
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_clear)
    else:
        shutil.rmtree(path, onerror=_clear)
TIMEOUT = 3600
BATCH = 200
HEAD = 16
CLAIM_TRIES = 5
STAGE = "05_export"
START = ["-nostdin", "-hide_banner", "-v", "error"]
QUALITIES = {"jpg": ["2", "4", "6", "9"], "png": ["2"]}
FILE_TYPES = {"jpg": "JPEG", "png": "PNG"}
# The extensions ffmpeg reads as stills; every other photo (RAW, HEIC) exports only from an edited file.
STILLS = ("jpg", "jpeg", "png", "tif", "tiff", "webp")
EDITED_KINDS = {"jpeg": "JPEG", "png": "PNG", "tiff": "TIFF"}
# EXIF Orientation 1 to 8 as the filters that show the photo upright (Call 42).
TURNS = {1: [], 2: ["hflip"], 3: ["hflip", "vflip"], 4: ["vflip"], 5: ["transpose=0"], 6: ["transpose=1"],
         7: ["transpose=3"], 8: ["transpose=2"]}
ROTATIONS = {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}
SOURCE_TAGS = ("ImageWidth", "ImageHeight", "Orientation", "FileType", "Artist", "Copyright", "GPSLatitude",
               "GPSLongitude")
EXPORT_NAME = re.compile(r"p[0-9]{4,}-v([1-9][0-9]*)\.(jpg|png)")
RECORD_NAME = re.compile(r"export-v([1-9][0-9]*)\.tsv")
RECORD_HEADER = "id\tfile\tbytes\tsha256\tlong_edge\tsource_sha256\n"


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>"."""

    def __init__(self, what, why, next_step):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))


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



def workspace(tool):
    """The folder above this script's own; refuses unless it holds _meta/workspace.json."""
    ws = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isfile(os.path.join(ws, "_meta", "workspace.json")):
        raise Refusal("%s runs only inside a workspace" % tool, "%s holds no _meta/workspace.json" % ws,
                      "run the workspace's copy in _tools/")
    return ws


def refuse_passed(ws, stage, run):
    """Refuse a stage run folder whose check.md line 1 is exactly pass: the guard cannot see script writes.
    A check.md that is there but cannot be read counts as locked."""
    try:
        with open(os.path.join(ws, "stages", stage, "output", run, "check.md"), "rb") as handle:
            first = handle.readline()
    except FileNotFoundError:
        return
    except OSError as error:
        raise Refusal("%s of %s may have passed" % (stage, run),
                      "its check.md cannot be read (%s), so the stage counts as locked" % error.strerror,
                      "ws check %s %s --reopen '<words>'" % (stage, run))
    first = first[:-2] if first.endswith(b"\r\n") else first[:-1] if first.endswith(b"\n") else first
    try:
        first.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal("%s of %s may have passed" % (stage, run),
                      "line 1 of its check.md is not UTF-8 text, so the stage counts as locked",
                      "ws check %s %s --reopen '<words>'" % (stage, run))
    if first == b"pass":
        raise Refusal("%s of %s has passed" % (stage, run), "a passed stage is locked",
                      "ws check %s %s --reopen '<words>'" % (stage, run))


def protected_place(ws, where, own):
    """The name of the protected folder that is where or one of its parent folders, judged by identity
    (os.path.samestat), so a link or a path spelled in other capitals is still found; None when there is none.
    The protected folders are the list in _meta/workspace.json and own, the kit's originals, always."""
    try:
        with open(os.path.join(ws, "_meta", "workspace.json"), encoding="utf-8") as handle:
            listed = json.load(handle).get("protected")
    except (OSError, ValueError, AttributeError):
        listed = None
    names = [own] + ([name for name in listed if isinstance(name, str)] if isinstance(listed, list) else [])
    roots = []
    for name in names:
        name = name.strip("/")
        try:
            if name:
                roots.append((name, os.stat(os.path.realpath(os.path.join(ws, name)))))
        except (OSError, ValueError):
            pass
    path = where
    while roots:
        try:
            here = os.stat(path)
        except (OSError, ValueError):
            here = None
        for name, root in roots:
            if here is not None and os.path.samestat(root, here):
                return name
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return None


def inside(ws, relative, tool):
    """Refuse a destination folder that resolves into a protected folder or outside the workspace (a link elsewhere)."""
    real, where = os.path.realpath(ws), os.path.realpath(os.path.join(ws, relative))
    name = protected_place(ws, where, "originals")
    if name:
        raise Refusal("%s is inside %s/" % (relative, name),
                      "it resolves to %s, in a protected folder, and %s never writes there" % (where, tool),
                      "remove the link and run this again")
    if not _same_root(real, where):
        raise Refusal("%s is outside the workspace" % relative,
                      "it resolves to %s, and %s writes only inside the workspace" % (where, tool),
                      "remove the link and run this again")


def make_folder(ws, relative, tool):
    """Create the folder relative (and its parents) inside the workspace, checked before and after."""
    inside(ws, relative, tool)
    os.makedirs(os.path.join(ws, relative), exist_ok=True)
    inside(ws, relative, tool)


def alive(pid):
    """True unless no process has this pid."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == 259
            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def sweep(scratch):
    """Remove the folders <tool>-<pid>-<random> in scratch whose process is gone."""
    for name in os.listdir(scratch):
        match = SESSION.fullmatch(name)
        path = os.path.join(scratch, name)
        if match and os.path.isdir(path) and not os.path.islink(path) and not alive(int(match.group(1))):
            _rmtree(path)


@contextlib.contextmanager
def session(ws, tool):
    """A fresh folder _scratch/<tool>-<pid>-<random>/ for this run's trial files, removed on the way out,
    also on SIGTERM and SIGHUP (main turns them into Stopped). Folders of dead runs go first; _scratch/ is
    refused when it resolves into a protected folder or outside the workspace, before it is made and before the sweep."""
    make_folder(ws, "_scratch", tool + ".py")
    scratch = os.path.join(ws, "_scratch")
    inside(ws, "_scratch", tool + ".py")
    sweep(scratch)
    inside(ws, "_scratch", tool + ".py")
    folder = tempfile.mkdtemp(prefix="%s-%d-" % (tool, os.getpid()), dir=scratch)
    try:
        yield folder
    finally:
        _block_signals(True)
        try:
            _rmtree(folder)
            if os.path.exists(folder):
                print("Also: %s was not removed. Why: a file in it could not be deleted. Next: remove it yourself"
                      % folder, file=sys.stderr)
        finally:
            _block_signals(False)


class Stopped(BaseException):
    """SIGTERM or SIGHUP arrived; raised so that every finally block runs."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


def stop(signum, frame):
    raise Stopped(signum)


@contextlib.contextmanager
def held():
    """Hold SIGTERM and SIGHUP while outputs are published; one that came meanwhile acts after."""
    _block_signals(True)
    try:
        yield
    finally:
        _block_signals(False)



def find(program, tool, why):
    """The path of program on PATH, or the three-part refusal."""
    path = shutil.which(program)
    if path is None:
        package = "exiftool" if program == "exiftool" else "ffmpeg"
        raise Refusal("%s was not found" % program, "%s %s" % (tool, why), "install %s with /werk:tools" % package)
    return path


def last_line(err):
    return ([line.strip() for line in err.splitlines() if line.strip()] or [""])[-1]


def run_program(argv, what, next_step, check=True, cwd=None):
    """Run one ffmpeg or exiftool argument list; returns (exit code, stdout bytes, stderr text). With check, a
    non-zero exit is told as what, with the program's last stderr line in the Why."""
    prog = os.path.basename(argv[0])
    if os.name == "nt" and prog.lower().endswith((".cmd", ".bat", ".exe")):
        prog = os.path.splitext(prog)[0]
    try:
        result = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Refusal(what, "%s ran past %d s" % (prog, TIMEOUT), next_step)
    except OSError as error:
        raise Refusal(what, "%s did not start: %s" % (prog, error.strerror),
                      "install it with /werk:tools")
    err = result.stderr.decode("utf-8", "replace")
    if check and result.returncode != 0:
        last = last_line(err)
        raise Refusal(what, "%s exited %d%s" % (prog, result.returncode,
                                                ": " + last if last else ""), next_step)
    return result.returncode, result.stdout, err


def read_tags(exiftool, paths, tags, shown, next_step):
    """{path: {tag: value}} of every path from exiftool -json -n calls of at most BATCH files each, so a large
    shoot stays under the system's argument limit; a path exiftool gives no entry for is refused, named by
    shown(path), with exiftool's last stderr line in the Why."""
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
        code, out, err = run_program([exiftool, "-json", "-n"] + ["-" + tag for tag in tags] + call_batch,
                                     "exiftool could not read %s" % shown(batch[0]), next_step, check=False, cwd=cwd)
        try:
            entries = json.loads(out.decode("utf-8", "replace")) if out.strip() else []
            read = {entry["SourceFile"]: entry for entry in entries
                    if isinstance(entry, dict) and "SourceFile" in entry}
            by_norm = {os.path.normcase(os.path.normpath(os.path.abspath(
                os.path.join(cwd, k) if cwd and not os.path.isabs(k) else k))): v for k, v in read.items()}
        except (ValueError, TypeError):
            read, by_norm = {}, {}
        for path in batch:
            entry = read.get(path) or by_norm.get(os.path.normcase(os.path.normpath(os.path.abspath(path))))
            if entry is None:
                last = last_line(err)
                raise Refusal("%s cannot be read by exiftool" % shown(path),
                              "exiftool exited %d%s" % (code, ": " + last if last else ""), next_step)
            found[path] = entry
    return found


def whole(value):
    """value as an int when exiftool gave a whole number, else None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def orientation(tags):
    """The EXIF Orientation, 1 to 8; 1 when it is absent or another value."""
    value = whole(tags.get("Orientation"))
    return value if value in TURNS else 1



def read_text(ws, relative):
    """The text of a file a person made; refuses a missing file and one that is not UTF-8 text."""
    try:
        with open(os.path.join(ws, relative), "rb") as handle:
            data = handle.read()
    except OSError:
        raise Refusal("%s is missing" % relative, "the run needs it", "write it, then run this again")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or "\x00" in text:
        raise Refusal("%s is not text" % relative, "its first bytes are not UTF-8 text",
                      "write it again as plain text")
    return text


def parse(reader, text, next_step):
    """reader(text), a ValueError told as a refusal."""
    try:
        return reader(text)
    except ValueError as error:
        raise Refusal(str(error), "the run reads it as written", next_step)


def counted(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def head_of(path):
    """The first bytes of the file at path."""
    with open(path, "rb") as handle:
        return handle.read(HEAD)


def manifest_of(ws, run, tool):
    """The rows of the run's manifest.tsv and its path; refuses a missing or broken one."""
    path = os.path.join(ws, "stages", "02_ingest", "output", run, "manifest.tsv")
    if not os.path.isfile(path):
        raise Refusal("stages/02_ingest/output/%s/manifest.tsv is missing" % run,
                      "%s reads the photos from it" % tool, "python3 -I _tools/ingest.py %s" % run)
    rows = parse(read_manifest, path, "python3 -I _tools/ingest.py %s" % run)
    return rows, path


def originals_root(ws, tool):
    """The real path of originals/; refuses a missing originals/ and a link that points to nothing."""
    originals = os.path.join(ws, "originals")
    if not os.path.lexists(originals):
        raise Refusal("originals/ is missing", "%s reads the photos through originals/" % tool,
                      ('link the photos with cmd /c mklink /J originals "<folder>"' if os.name == "nt" else 'link the photos with ln -s "<folder>" originals'))
    real = os.path.realpath(originals)
    if not os.path.isdir(originals):
        raise Refusal("originals/ points to %s, which is not there" % real,
                      "the drive or folder that holds the photos is not connected", "connect it and run this again")
    return real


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


def jobs(ws, run, picks, edits, manifest, root):
    """One job per pick, in the order of picks.md: id, the original and the source (absolute paths, with the
    names shown), and its edits row. Refuses, before any work, a pick not in the manifest or with no row, a RAW
    or HEIC pick that is not edited, and an original or edited file that is missing or whose first bytes are
    not what its name says."""
    rows = {row["id"]: row for row in edits}
    files = {ident: name for ident, name, _, _ in manifest}
    found = []
    for ident in picks:
        if ident not in files:
            raise Refusal("picks.md: %s is not in manifest.tsv" % ident, "export.py exports the photos the manifest "
                          "lists", "fix picks.md, or ingest again")
        if ident not in rows:
            raise Refusal("edits.md: %s has no row" % ident, "export.py exports each pick as its row says",
                          "add a row for %s to edits.md" % ident)
        row, name = rows[ident], files[ident]
        original = os.path.join(ws, "originals", *name.split("/"))
        shown = "originals/" + name
        if not os.path.isfile(original) or not _same_root(root, os.path.realpath(original)):
            raise Refusal("%s is missing" % shown, "the manifest lists it as %s" % ident,
                          "connect the drive that holds the photos, or ingest again")
        extension = os.path.splitext(name)[1][1:].lower()
        if row["kind"] != "edited" and extension not in STILLS:
            raise Refusal("%s: %s is RAW or HEIC and its row is not edited" % (ident, shown),
                          "ffmpeg may not read RAW or HEIC, so such a pick exports only from an edited JPEG, PNG "
                          "or TIFF", "save the edited file as edited/%s/%s.jpg and mark the row edited" % (run, ident))
        if row["kind"] == "edited":
            source, source_shown = os.path.join(ws, *row["file"].split("/")), row["file"]
            if row["file"].split("/")[1] == run and not os.path.isfile(source):
                raise Refusal("%s is missing" % source_shown, "the row of %s is edited" % ident,
                              "save the edited file there, then run export.py again")
            # The rule of the 04_edit and 05_export checks: the real path lies in edited/<run>/ and the workspace.
            if (row["file"].split("/")[1] != run or not lies_in(os.path.join(ws, "edited", run), source)
                    or not lies_in(ws, source)):
                raise Refusal("edits.md: %s: %s is not in edited/%s/" % (ident, row["file"], run),
                              "an edited file belongs to its run, and the checks read it there",
                              "fix the file in edits.md, or put the edited file itself in edited/%s/" % run)
            kind = magic_kind(head_of(source))
            if kind not in EDITED_KINDS or kind != KINDS[os.path.splitext(source)[1][1:]]:
                raise Refusal("%s is not a JPEG, PNG or TIFF" % source_shown,
                              "its first bytes are not those its name says", "save it again as a JPEG, PNG or TIFF")
        else:
            source, source_shown = original, shown
            if magic_kind(head_of(original)) != KINDS[extension]:
                raise Refusal("%s is not a photo of the kind its name says" % shown,
                              "its first bytes are not those of a %s file" % extension, "leave it out of picks.md")
        found.append({"id": ident, "original": original, "shown": shown, "source": source,
                      "source_shown": source_shown, "row": row})
    return found


def filters_for(job, tags):
    """(the -vf filters, the long edge after the crop or turn) of a job: the turn for the source's Orientation,
    then the crop or the rotation; the scale comes last."""
    width, height = whole(tags.get("ImageWidth")), whole(tags.get("ImageHeight"))
    if not width or not height:
        raise Refusal("%s has no size exiftool can read" % job["source_shown"],
                      "export.py scales by the photo's size", "check the file, or edit it again")
    turn = orientation(tags)
    width, height = shown_size(width, height, turn)
    parts = list(TURNS[turn])
    row = job["row"]
    if row["kind"] == "crop":
        crop_w, crop_h, x, y = row["crop"]
        if x + crop_w > width or y + crop_h > height:
            raise Refusal("edits.md: %s: %s falls outside the photo, %d by %d" % (row["id"], row["action"], width,
                                                                                  height),
                          "a crop is in pixels as the photo is shown", "fix the crop in edits.md")
        parts.append("crop=%d:%d:%d:%d:exact=1" % row["crop"])
        width, height = crop_w, crop_h
    elif row["kind"] == "rotate":
        parts.extend(ROTATIONS[row["degrees"]])
    return parts, max(width, height)


def gps(tags):
    return {key: value for key, value in tags.items() if key.startswith("GPS")}


def make_one(ffmpeg, exiftool, folder, job, source_tags, original_tags, spec):
    """Write the export of one job in folder, trying each quality until it fits; checks what ffmpeg and exiftool
    wrote (type, long edge, tags) as read back. Returns (path, long edge, bytes, fits)."""
    parts, long_edge = filters_for(job, source_tags)
    edge = min(spec["long_edge"], long_edge)
    filters = ",".join(parts + ["scale=w=%d:h=%d:force_original_aspect_ratio=decrease" % (edge, edge)])
    again = "check the photo, or edit it again, then run python3 -I _tools/export.py"
    copied = ["-Artist", "-Copyright"] + (["-gps:all"] if spec["gps"] == "keep" else [])
    for quality in QUALITIES[spec["format"]]:
        out = os.path.join(folder, "%s-q%s.%s" % (job["id"], quality, spec["format"]))
        run_program([ffmpeg] + START + ["-n", "-noautorotate", "-i", job["source"], "-vf", filters, "-q:v", quality,
                                        out], "%s is not a photo ffmpeg can read" % job["source_shown"], again)
        if not os.path.isfile(out):
            raise Refusal("ffmpeg wrote no export of %s" % job["id"], "it exited 0 and left no file", again)
        run_program([exiftool, "-q", "-overwrite_original", "-tagsFromFile", job["original"]] + copied + [out],
                    "exiftool could not copy the tags of %s" % job["shown"], again)
        run_program([exiftool, "-q", "-overwrite_original", "-tagsFromFile", job["source"], "-ICC_Profile", out],
                    "exiftool could not copy the colour profile of %s" % job["source_shown"], again)
        made = read_tags(exiftool, [out], SOURCE_TAGS, lambda path: "the export of %s" % job["id"], again)[out]
        size = (whole(made.get("ImageWidth")) or 0, whole(made.get("ImageHeight")) or 0)
        wrong = None
        if made.get("FileType") != FILE_TYPES[spec["format"]]:
            wrong = "its type is %s, not %s" % (made.get("FileType"), FILE_TYPES[spec["format"]])
        elif max(size) != edge:
            wrong = "its long edge is %d, not %d" % (max(size), edge)
        elif orientation(made) != 1:
            wrong = "it still has Orientation %d" % orientation(made)
        elif any(made.get(tag) != original_tags[tag] for tag in ("Artist", "Copyright") if tag in original_tags):
            wrong = "it lost the Artist or Copyright of %s" % job["shown"]
        elif spec["gps"] == "remove" and gps(made):
            wrong = "it keeps GPS tags against the row %s" % spec["name"]
        elif spec["gps"] == "keep" and set(gps(original_tags)) - set(gps(made)):
            wrong = "it lost the GPS tags of %s" % job["shown"]
        if wrong:
            raise Refusal("The export of %s is wrong" % job["id"], wrong + " as exiftool reads it back", again)
        fits = os.path.getsize(out) <= spec["largest"]
        if fits:
            break
    return out, edge, os.path.getsize(out), fits


def numbers(folder, pattern):
    """The version numbers N in the names of folder that pattern matches; [] without the folder."""
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    return [int(match.group(1)) for match in map(pattern.fullmatch, names) if match]


def unplace(ws, exports, placed):
    """Remove the exports this run put in place, unless exports now resolves where they must not be removed
    through."""
    if not placed:
        return
    try:
        inside(ws, exports, "export.py")
    except Refusal:
        raise Refusal("%s is outside the workspace" % exports,
                      "it now resolves to %s, after %s were already put in place, and export.py removes nothing "
                      "through a path outside the workspace" % (os.path.realpath(os.path.join(ws, exports)),
                                                                counted(len(placed), "export")),
                      "remove the link, remove the exports this run left in the folder %s was before, and run this "
                      "again" % exports)
    for path in placed:
        if os.name == "nt":
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        os.remove(path)


def claim(ws, made, extension, record, exports, records):
    """Link every made (id, path) to <id>-vN.<extension> in exports, N one more than the highest export or record,
    then the complete record that record(N) writes in scratch to export-vN.tsv in records; both folders are
    relative to ws and checked inside it right before each claim. SIGTERM and SIGHUP are held while the batch is
    published. A number taken meanwhile moves the batch on to the next, CLAIM_TRIES times; a failure after the
    first claim removes what this run claimed. Returns N."""
    number = 1 + max(numbers(os.path.join(ws, exports), EXPORT_NAME)
                     + numbers(os.path.join(ws, records), RECORD_NAME) + [0])
    for _ in range(CLAIM_TRIES):
        scratch_record = record(number)
        with held():
            inside(ws, exports, "export.py")
            placed = []
            try:
                for ident, path in made:
                    target = os.path.join(ws, exports, "%s-v%d.%s" % (ident, number, extension))
                    os.link(path, target)
                    placed.append(target)
                inside(ws, records, "export.py")
                record_path = os.path.join(ws, records, "export-v%d.tsv" % number)
                os.link(scratch_record, record_path)
                if os.name == "nt":
                    for _, src_path in made:
                        try:
                            os.remove(src_path)
                        except OSError:
                            pass
                    try:
                        os.remove(scratch_record)
                    except OSError:
                        pass
                    for target in placed:
                        os.chmod(target, 0o444)
                    os.chmod(record_path, 0o444)
                return number
            except FileExistsError:
                unplace(ws, exports, placed)
                number += 1
            except BaseException:
                unplace(ws, exports, placed)
                raise
    raise Refusal("No free version number", "another export took %d numbers while this one ran" % CLAIM_TRIES,
                  "run it again")


def export(argv):
    ws = workspace("export.py")
    if len(argv) != 1 or not SLUG.fullmatch(argv[0]):
        raise Refusal("export.py needs RUN", "it got %s" % (" ".join(argv) or "nothing"), USAGE)
    run = argv[0]
    refuse_passed(ws, STAGE, run)
    if not os.path.isdir(os.path.join(ws, "stages", STAGE)):
        raise Refusal("stages/%s is missing" % STAGE, "export.py writes its record there", "run ws doctor")
    ffmpeg = find("ffmpeg", "export.py", "turns, crops and scales every pick with it")
    exiftool = find("exiftool", "export.py", "reads the size, orientation and tags of every pick and copies them with it")
    rows = parse(read_rows, read_text(ws, "_shared/export-specs.md"), "fix the table in _shared/export-specs.md")
    brief = parse(read_brief, read_text(ws, "stages/01_brief/output/%s/brief.md" % run), "fix brief.md")
    spec = rows.get(brief["export"])
    if spec is None:
        raise Refusal("brief.md: export %s is not a row of _shared/export-specs.md" % brief["export"],
                      "export.py takes the long edge, format, largest size and GPS rule from the row",
                      "name a row, or add it to the table")
    manifest, _ = manifest_of(ws, run, "export.py")
    picks = parse(read_picks, read_text(ws, "stages/03_cull/output/%s/picks.md" % run), "fix picks.md")
    edits_text = read_text(ws, "stages/04_edit/output/%s/edits.md" % run)
    edits = parse(read_edits, edits_text, "fix edits.md")
    # read_text decoded the file as strict UTF-8, so encoding it again gives its bytes.
    edits_sha = hashlib.sha256(edits_text.encode("utf-8")).hexdigest()
    work = jobs(ws, run, picks, edits, manifest, originals_root(ws, "export.py"))
    source_digests = {job["id"]: sha256_file(job["source"]) for job in work}
    shown = {job[key]: job[key + "_shown" if key == "source" else "shown"] for job in work
             for key in ("original", "source")}
    tags = read_tags(exiftool, [path for job in work for path in (job["original"], job["source"])], SOURCE_TAGS,
                     shown.get, "check the photo, or edit it again")
    for job in work:
        filters_for(job, tags[job["source"]])
    exports, records = "exports/%s" % run, "stages/%s/output/%s" % (STAGE, run)
    for relative in (records, exports):
        inside(ws, relative, "export.py")
    with session(ws, "export") as folder:
        made = []
        for job in work:
            made.append((job,) + make_one(ffmpeg, exiftool, folder, job, tags[job["source"]], tags[job["original"]],
                                          spec))
        if os.name != "nt":
            for _, path, _, _, _ in made:
                os.chmod(path, 0o444)
        digests = {job["id"]: sha256_file(path) for job, path, _, _, _ in made}

        def record(number):
            path = os.path.join(folder, "export-v%d.tsv" % number)
            with open(path, "x", encoding="utf-8", newline="\n") as handle:
                handle.write("# made from edits.md %s\n" % edits_sha + RECORD_HEADER + "".join(
                    "%s\texports/%s/%s-v%d.%s\t%d\t%s\t%d\t%s\n" % (job["id"], run, job["id"], number,
                                                                   spec["format"], size, digests[job["id"]], edge,
                                                                   source_digests[job["id"]])
                    for job, _, edge, size, _ in made))
            if os.name != "nt":
                os.chmod(path, 0o444)
            return path

        refuse_passed(ws, STAGE, run)
        for relative in (records, exports):
            make_folder(ws, relative, "export.py")
        number = claim(ws, [(job["id"], path) for job, path, _, _, _ in made], spec["format"], record, exports,
                       records)
    print("exports/%s: %s, v%d, %s" % (run, counted(len(made), "picture"), number, spec["name"]))
    large = [(job, size) for job, _, _, size, fits in made if not fits]
    for job, size in large:
        print("exports/%s/%s-v%d.%s holds %d bytes, more than the %d the row %s allows. Why: even -q:v %s left it "
              "too large. Next: choose a row that allows more, or a smaller crop, then run export.py again"
              % (run, job["id"], number, spec["format"], size, spec["largest"], spec["name"],
                 QUALITIES[spec["format"]][-1]), file=sys.stderr)
    return 3 if large else 0


def main():
    for each in SIGNALS:
        signal.signal(each, stop)
    try:
        return export(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except Stopped as stopped:
        print("export.py was stopped. Why: it got signal %d. Next: run it again" % stopped.signum, file=sys.stderr)
        return 128 + stopped.signum
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
