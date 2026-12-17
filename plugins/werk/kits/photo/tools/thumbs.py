#!/usr/bin/env python3
"""Make a thumbnail of every photo in the manifest and the list for the contact sheet of 03_cull.

    python3 -I _tools/thumbs.py RUN

Run it from the workspace folder. It reads the size and orientation of every original with exiftool, at
most 200 files a call, then writes renders/<run>/thumbs/<id>-<sha>.jpg (<sha>: the first 12 characters of the
original's sha256 in the manifest; 320 on its long edge, turned upright) with ffmpeg: from the
photo itself for JPEG, PNG, TIFF and WebP, from the preview embedded in a RAW or HEIC file otherwise. A
thumbnail already there under that name is kept, so a stopped run goes on and a changed original
gets a new one. Then it writes sheet.tsv in the 03_cull run
folder, whose first line names the sha256 of the manifest.tsv it was made from, and never over one. A photo
with no preview shows as "no preview". Exits 0 with "<sheet.tsv>: <n> photos, <m> with no preview", 1 on a
failure, told on stderr. Standard library only, so the copy in _tools/ works on its own.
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

USAGE = "python3 -I _tools/thumbs.py RUN"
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
STAGE = "03_cull"
START = ["-nostdin", "-hide_banner", "-v", "error"]
THUMB_EDGE = 320
THUMB_QUALITY = "5"
JPEG = b"\xff\xd8\xff"
TAGS = ("ImageWidth", "ImageHeight", "Orientation", "FileType")
PREVIEWS = ("PreviewImage", "JpgFromRaw", "ThumbnailImage")
# The extensions ffmpeg reads as stills; every other photo (RAW, HEIC) is shown by its embedded preview.
STILLS = ("jpg", "jpeg", "png", "tif", "tiff", "webp")
# EXIF Orientation 1 to 8 as the filters that show the photo upright (Call 42).
TURNS = {1: [], 2: ["hflip"], 3: ["hflip", "vflip"], 4: ["vflip"], 5: ["transpose=0"], 6: ["transpose=1"],
         7: ["transpose=3"], 8: ["transpose=2"]}


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>"."""

    def __init__(self, what, why, next_step):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))


# readers: begin
# These readers are copied, unchanged, into ingest.py, thumbs.py and the photo checks; a test keeps the copies equal.
MANIFEST_HEADER = "id\tfile\tbytes\tsha256"
# The extension of a photo, any case, and the kind its first bytes must show.
KINDS = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "tif": "tiff", "tiff": "tiff", "dng": "tiff", "cr2": "tiff",
         "nef": "tiff", "arw": "tiff", "webp": "webp", "heic": "isobmff", "heif": "isobmff", "cr3": "isobmff",
         "raf": "raf", "rw2": "rw2", "orf": "orf"}
_ID = re.compile(r"p[0-9]{4,}")
_SHA = re.compile(r"[0-9a-f]{64}")
_DIGITS = re.compile(r"[0-9]+")


def _relative(path):
    """True for a relative path with no empty or .. part."""
    return not path.startswith("/") and all(part not in ("", "..") for part in path.split("/"))


def _good_id(text):
    """True for p0001 up: p and at least four digits, never p0000, no extra leading zero."""
    return bool(_ID.fullmatch(text)) and int(text[1:]) > 0 and text == "p%04d" % int(text[1:])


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


def shown_size(width, height, orientation):
    # type: (int, int, int) -> tuple
    """(width, height) as the photo is shown: EXIF Orientation 5 to 8 turn it a quarter."""
    return (height, width) if orientation in (5, 6, 7, 8) else (width, height)


def sha256_file(path):
    # type: (str) -> str
    """The sha256 of the file at path, read in 1 MiB chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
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


def refuse_old(ws, run):
    archive = os.path.join(ws, "_archive", STAGE)
    pattern = re.compile(r"%s-([1-9][0-9]*)" % re.escape(run))
    try:
        taken = [int(match.group(1)) for match in map(pattern.fullmatch, os.listdir(archive)) if match]
    except FileNotFoundError:
        taken = []
    raise Refusal("stages/%s/output/%s/sheet.tsv is already there" % (STAGE, run),
                  "thumbs.py never writes over a sheet",
                  "move sheet.tsv and sheet.html to _archive/%s/%s-%d/" % (STAGE, run, 1 + max(taken + [0])))


def preview(exiftool, folder, ident, path, shown, again):
    """The first embedded preview of path that is a JPEG, written to folder; None when there is none."""
    for tag in PREVIEWS:
        _, data, _ = run_program([exiftool, "-b", "-" + tag, path], "exiftool could not read %s" % shown, again)
        if data.startswith(JPEG):
            out = os.path.join(folder, "%s-preview.jpg" % ident)
            with open(out, "xb") as handle:
                handle.write(data)
            return out
    return None


def make_thumb(ffmpeg, exiftool, folder, ident, path, shown, tags, again):
    """A thumbnail of the photo at path in folder, turned by its Orientation; None when its first bytes are not
    what its name says or a RAW or HEIC file holds no preview."""
    extension = os.path.splitext(path)[1][1:].lower()
    if magic_kind(head_of(path)) != KINDS.get(extension):
        return None
    source = path
    if extension not in STILLS:
        source = preview(exiftool, folder, ident, path, shown, again)
        if source is None:
            return None
    out = os.path.join(folder, ident + ".jpg")
    filters = ",".join(TURNS[orientation(tags)]
                       + ["scale=w=%d:h=%d:force_original_aspect_ratio=decrease" % (THUMB_EDGE, THUMB_EDGE)])
    run_program([ffmpeg] + START + ["-n", "-noautorotate", "-i", source, "-vf", filters, "-q:v", THUMB_QUALITY, out],
                "%s is not a photo ffmpeg can read" % shown, again)
    if not os.path.isfile(out) or not head_of(out).startswith(JPEG):
        raise Refusal("ffmpeg wrote no JPEG for %s" % shown, "the thumbnail's first bytes are wrong", again)
    return out


def publish_thumb(ws, thumbs_folder, made, thumb):
    """Link the finished thumbnail into the thumbnails folder, checked inside the workspace right before, with
    SIGTERM and SIGHUP held; one already there is kept."""
    if os.name != "nt":
        os.chmod(made, 0o444)
    make_folder(ws, thumbs_folder, "thumbs.py")
    target = os.path.join(ws, thumbs_folder, thumb)
    with held():
        inside(ws, thumbs_folder, "thumbs.py")
        try:
            os.link(made, target)
            if os.name == "nt":
                try:
                    os.remove(made)
                except OSError:
                    pass
                os.chmod(target, 0o444)
        except FileExistsError:
            pass


def place_sheet(ws, run, cull, sheet):
    """Claim the finished sheet.tsv in the run folder cull by a link, checked inside the workspace right before,
    with SIGTERM and SIGHUP held; never over a sheet."""
    if os.name != "nt":
        os.chmod(sheet, 0o444)
    make_folder(ws, cull, "thumbs.py")
    target = os.path.join(ws, cull, "sheet.tsv")
    with held():
        inside(ws, cull, "thumbs.py")
        try:
            os.link(sheet, target)
            if os.name == "nt":
                try:
                    os.remove(sheet)
                except OSError:
                    pass
                os.chmod(target, 0o444)
        except FileExistsError:
            refuse_old(ws, run)


def caption(name, tags, pictured):
    """<file>, <w> by <h> as the photo is shown; <file>, no preview without a thumbnail."""
    if not pictured:
        return "%s, no preview" % name
    width, height = whole(tags.get("ImageWidth")), whole(tags.get("ImageHeight"))
    if not width or not height:
        return "%s, size unknown" % name
    return "%s, %d by %d" % ((name,) + shown_size(width, height, orientation(tags)))


def thumbs(argv):
    ws = workspace("thumbs.py")
    if len(argv) != 1 or not SLUG.fullmatch(argv[0]):
        raise Refusal("thumbs.py needs RUN", "it got %s" % (" ".join(argv) or "nothing"), USAGE)
    run = argv[0]
    refuse_passed(ws, STAGE, run)
    cull = "stages/%s/output/%s" % (STAGE, run)
    if os.path.lexists(os.path.join(ws, cull, "sheet.tsv")):
        refuse_old(ws, run)
    ffmpeg = find("ffmpeg", "thumbs.py", "makes every thumbnail with it")
    exiftool = find("exiftool", "thumbs.py", "reads the size and orientation of every photo with it")
    manifest_rel = "stages/02_ingest/output/%s/manifest.tsv" % run
    ingest = "python3 -I _tools/ingest.py %s" % run
    if not os.path.isfile(os.path.join(ws, manifest_rel)):
        raise Refusal("%s is missing" % manifest_rel, "thumbs.py reads the photos from it", ingest)
    try:
        with open(os.path.join(ws, manifest_rel), "rb") as handle:
            data = handle.read()
    except OSError:
        raise Refusal("%s is missing" % manifest_rel, "thumbs.py reads the photos from it", ingest)
    root = originals_root(ws, "thumbs.py")
    thumbs_folder = "renders/%s/thumbs" % run
    for relative in (thumbs_folder, cull):
        inside(ws, relative, "thumbs.py")
    again = "leave the photo out of the shoot folder and ingest again, then run python3 -I _tools/thumbs.py %s" % run
    missing = 0
    with session(ws, "thumbs") as folder:
        # The rows and the sheet's stamp come from the same bytes, read once.
        copy = os.path.join(folder, "manifest.tsv")
        with open(copy, "xb") as handle:
            handle.write(data)
        manifest = parse(read_manifest, copy, ingest)
        lines = ["# made from manifest.tsv %s\n" % hashlib.sha256(data).hexdigest()]
        paths = {}
        for ident, name, _, _ in manifest:
            path = os.path.join(ws, "originals", name)
            if not os.path.isfile(path) or not _same_root(root, os.path.realpath(path)):
                raise Refusal("originals/%s is missing" % name, "the manifest lists it as %s" % ident,
                              "connect the drive that holds the photos, or ingest again")
            paths[ident] = path
        shown = {paths[ident]: "originals/" + name for ident, name, _, _ in manifest}
        # A thumbnail is named by the manifest's sha256: every photo that needs one is hashed again first, so a
        # changed original stops the run before anything is published.
        for ident, name, _, digest in manifest:
            if not os.path.lexists(os.path.join(ws, thumbs_folder, "%s-%s.jpg" % (ident, digest[:12]))):
                if sha256_file(paths[ident]) != digest:
                    raise Refusal("%s changed since ingest (sha256 differs)" % shown[paths[ident]],
                                  "the manifest names other bytes, so its thumbnail would show another photo",
                                  "run ingest.py again")
        tags = read_tags(exiftool, list(paths.values()), TAGS, shown.get, again) if paths else {}
        for ident, name, _, digest in manifest:
            path = paths[ident]
            thumb = "%s-%s.jpg" % (ident, digest[:12])
            picture = "%s/%s" % (thumbs_folder, thumb)
            pictured = os.path.lexists(os.path.join(ws, picture))
            if not pictured:
                made = make_thumb(ffmpeg, exiftool, folder, ident, path, shown[path], tags[path], again)
                if made:
                    publish_thumb(ws, thumbs_folder, made, thumb)
                    pictured = True
            missing += 0 if pictured else 1
            lines.append("%s\t%s\t%s\n" % (ident, picture if pictured else "", caption(name, tags[path], pictured)))
        sheet = os.path.join(folder, "sheet.tsv")
        with open(sheet, "x", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(lines))
        place_sheet(ws, run, cull, sheet)
    print("%s/sheet.tsv: %s, %d with no preview" % (cull, counted(len(manifest), "photo"), missing))
    return 0


def main():
    for each in SIGNALS:
        signal.signal(each, stop)
    try:
        return thumbs(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except Stopped as stopped:
        print("thumbs.py was stopped. Why: it got signal %d. Next: run it again" % stopped.signum, file=sys.stderr)
        return 128 + stopped.signum
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
