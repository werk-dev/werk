#!/usr/bin/env python3
"""Write a manifest of a shoot's originals: id, file, bytes and sha256 of every photo. Copies nothing.

    python3 -I _tools/ingest.py RUN

Run it from the workspace folder. It reads the folder the brief names under originals/, takes every file
whose extension (any case) is a photo's, skips hidden ones and counts the rest, sorts the paths as text and
numbers them p0001 up. It writes stages/02_ingest/output/<run>/manifest.tsv, read only, and never over one: a
manifest already there moves to _archive/02_ingest/<run>-<n>/ first, every path keeps the id the newest
manifest gave it, and new paths are numbered after the highest id ever used, so no id is reused. It starts
no program. Exits 0 with "<manifest>: <n> originals, <size>; <m> other files skipped", 1 on a failure, told
on stderr. Standard library only, so the copy in _tools/ works on its own.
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
import sys
import tempfile

USAGE = "python3 -I _tools/ingest.py RUN"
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
STAGE = "02_ingest"
TRIES = 5


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>"."""

    def __init__(self, what, why, next_step):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))


# readers: begin
# These readers are copied, unchanged, into ingest.py, thumbs.py and the photo checks; a test keeps the copies equal.
MANIFEST_HEADER = "id\tfile\tbytes\tsha256"
BRIEF_ITEMS = ("brief.md: ## Shoot holds - folder: <path under originals/, or .>, - picks: <n> or <n>-<m> and "
               "- export: <row>, each once")
# The extension of a photo, any case, and the kind its first bytes must show.
KINDS = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "tif": "tiff", "tiff": "tiff", "dng": "tiff", "cr2": "tiff",
         "nef": "tiff", "arw": "tiff", "webp": "webp", "heic": "isobmff", "heif": "isobmff", "cr3": "isobmff",
         "raf": "raf", "rw2": "rw2", "orf": "orf"}
_PICKS = re.compile(r"([1-9][0-9]*)(-([1-9][0-9]*))?")
_ID = re.compile(r"p[0-9]{4,}")
_SHA = re.compile(r"[0-9a-f]{64}")
_DIGITS = re.compile(r"[0-9]+")
_ITEM = re.compile(r"- (folder|picks|export): (.*\S)")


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


def _relative(path):
    """True for a relative path with no empty or .. part."""
    return not path.startswith("/") and all(part not in ("", "..") for part in path.split("/"))


def _good_id(text):
    """True for p0001 up: p and at least four digits, never p0000, no extra leading zero."""
    return bool(_ID.fullmatch(text)) and int(text[1:]) > 0 and text == "p%04d" % int(text[1:])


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


def size_text(number):
    """A size in bytes as people read it: 999 bytes, 1.5 kB, 2.5 MB, 6.1 GB."""
    for unit, size in (("GB", 10 ** 9), ("MB", 10 ** 6), ("kB", 10 ** 3)):
        if number >= size:
            return "%.1f %s" % (number / size, unit)
    return "%d bytes" % number


def shoot_folder(root, folder):
    """(real path, the name shown: originals/ or originals/<folder>) of the brief's folder, refused unless it
    resolves to a folder inside root."""
    real = os.path.realpath(os.path.join(root, folder))
    if not _same_root(root, real) or not os.path.isdir(real):
        raise Refusal("%s is not a folder in originals/" % folder, "ingest.py reads only a folder under originals/",
                      "fix the folder in brief.md")
    relative = os.path.relpath(real, root)
    return real, "originals/" + ("" if relative == "." else relative)


def photos_under(top, root, ws_real):
    """(the paths relative to root of the photos under top, sorted as text; the count of other files). Hidden
    folders and the workspace's own real path are not entered; a hidden file, or one whose extension is not a
    photo's, is counted; a file whose real path leaves root is left out. A tab or line break in a name stops."""
    photos, others = [], 0
    for folder, names, files in os.walk(top):
        names[:] = [name for name in names if not name.startswith(".")
                    and os.path.realpath(os.path.join(folder, name)) != ws_real]
        for name in files:
            path = os.path.join(folder, name)
            if not os.path.isfile(path) or not _same_root(root, os.path.realpath(path)):
                continue
            relative = os.path.relpath(path, root).replace(os.sep, "/")
            if any(mark in relative for mark in "\t\n\r"):
                for mark in "\t\n\r":
                    relative = relative.replace(mark, " ")
                raise Refusal("originals/%s has a tab or a line break in its name" % relative,
                              "manifest.tsv splits its columns by tabs and its lines by line breaks",
                              "rename the file in originals/ and run ingest.py again")
            if name.startswith(".") or os.path.splitext(name)[1][1:].lower() not in KINDS:
                others += 1
            else:
                photos.append(relative)
    return sorted(photos), others


def archived(ws, run):
    """The numbers n of the folders _archive/02_ingest/<run>-<n>, from low to high."""
    pattern = re.compile(r"%s-([1-9][0-9]*)" % re.escape(run))
    try:
        names = os.listdir(os.path.join(ws, "_archive", STAGE))
    except FileNotFoundError:
        return []
    return sorted(int(match.group(1)) for match in map(pattern.fullmatch, names) if match)


def history(ws, run, current):
    """(path -> id of the newest manifest, the highest id any manifest of the run used). The run's manifest.tsv,
    when it is there, is the newest: it is archived before the new one is written."""
    paths = [os.path.join(ws, "_archive", STAGE, "%s-%d" % (run, n), "manifest.tsv") for n in archived(ws, run)]
    paths = [path for path in paths if os.path.isfile(path)]
    if os.path.lexists(current):
        paths.append(current)
    newest, highest = {}, 0
    for path in paths:
        rows = parse(read_manifest, path, "move the broken %s out of the way, then run ingest.py again"
                     % os.path.relpath(path, ws).replace(os.sep, "/"))
        highest = max([highest] + [int(row[0][1:]) for row in rows])
        newest = {row[1]: row[0] for row in rows}
    return newest, highest


def archive(ws, run, target):
    """Move the manifest at target into a new folder _archive/02_ingest/<run>-<n>/; returns its new path."""
    relative = "_archive/%s" % STAGE
    make_folder(ws, relative, "ingest.py")
    for _ in range(TRIES):
        folder = os.path.join(ws, relative, "%s-%d" % (run, 1 + max(archived(ws, run) + [0])))
        try:
            os.mkdir(folder)
        except FileExistsError:
            continue
        inside(ws, relative, "ingest.py")
        moved = os.path.join(folder, "manifest.tsv")
        os.rename(target, moved)
        return moved
    raise Refusal("No free archive folder in %s" % relative, "%d tries found each taken" % TRIES,
                  "run ingest.py again")


def restore(ws, records, moved, target):
    """Put the archived manifest back at target after a failed claim, never through a path outside the
    workspace and never over a file."""
    try:
        inside(ws, records, "ingest.py")
        inside(ws, "_archive/%s" % STAGE, "ingest.py")
        os.link(moved, target)
    except (Refusal, FileExistsError):
        raise Refusal("The old manifest stays in %s" % os.path.relpath(moved, ws).replace(os.sep, "/"),
                      "the new one could not be put in its place and the old one could not go back",
                      "check the run folder %s, then run ingest.py again" % records)
    if os.name == "nt":
        try:
            os.chmod(moved, 0o600)
        except OSError:
            pass
    os.remove(moved)
    if os.name == "nt":
        try:
            os.chmod(target, 0o444)
        except OSError:
            pass


def place(ws, run, made):
    """Archive the manifest already in the run folder, then claim made as the new manifest.tsv by a link, with
    SIGTERM and SIGHUP held; a failed claim puts the old one back."""
    records = "stages/%s/output/%s" % (STAGE, run)
    refuse_passed(ws, STAGE, run)
    make_folder(ws, records, "ingest.py")
    target = os.path.join(ws, records, "manifest.tsv")
    with held():
        inside(ws, records, "ingest.py")
        moved = archive(ws, run, target) if os.path.lexists(target) else None
        try:
            inside(ws, records, "ingest.py")
            os.link(made, target)
            if os.name == "nt":
                try:
                    os.remove(made)
                except OSError:
                    pass
                os.chmod(target, 0o444)
        except BaseException as error:
            if moved:
                restore(ws, records, moved, target)
            if isinstance(error, FileExistsError):
                raise Refusal("%s/manifest.tsv appeared while ingest.py ran" % records,
                              "ingest.py never writes over a manifest", "run ingest.py again")
            raise


def ingest(argv):
    ws = workspace("ingest.py")
    if len(argv) != 1 or not SLUG.fullmatch(argv[0]):
        raise Refusal("ingest.py needs RUN", "it got %s" % (" ".join(argv) or "nothing"), USAGE)
    run = argv[0]
    refuse_passed(ws, STAGE, run)
    if not os.path.isdir(os.path.join(ws, "stages", STAGE)):
        raise Refusal("stages/%s is missing" % STAGE, "ingest.py writes the manifest there", "run ws doctor")
    brief = parse(read_brief, read_text(ws, "stages/01_brief/output/%s/brief.md" % run), "fix brief.md")
    root = originals_root(ws, "ingest.py")
    top, shown = shoot_folder(root, brief["folder"])
    photos, others = photos_under(top, root, os.path.realpath(ws))
    if not photos:
        raise Refusal("%s holds no photo" % shown.replace("\\", "/").rstrip("/"), "ingest.py takes the files whose extension is %s"
                      % ", ".join(sorted(KINDS)), "name a folder of the shoot in brief.md, or add the photos there")
    records = "stages/%s/output/%s" % (STAGE, run)
    for relative in (records, "_archive/%s" % STAGE):
        inside(ws, relative, "ingest.py")
    newest, highest = history(ws, run, os.path.join(ws, records, "manifest.tsv"))
    ids = {}
    for path in photos:
        if path in newest:
            ids[path] = newest[path]
        else:
            highest += 1
            ids[path] = "p%04d" % highest
    total = 0
    with session(ws, "ingest") as folder:
        lines = []
        for path in sorted(photos, key=lambda each: int(ids[each][1:])):
            full = os.path.join(root, path)
            size = os.path.getsize(full)
            total += size
            lines.append("%s\t%s\t%d\t%s\n" % (ids[path], path, size, sha256_file(full)))
        made = os.path.join(folder, "manifest.tsv")
        with open(made, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(MANIFEST_HEADER + "\n" + "".join(lines))
        if os.name != "nt":
            os.chmod(made, 0o444)
        place(ws, run, made)
    print("%s/manifest.tsv: %s, %s; %s skipped" % (records, counted(len(photos), "original"), size_text(total),
                                                   counted(others, "other file")))
    return 0


def main():
    for each in SIGNALS:
        signal.signal(each, stop)
    try:
        return ingest(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except Stopped as stopped:
        print("ingest.py was stopped. Why: it got signal %d. Next: run it again" % stopped.signum, file=sys.stderr)
        return 128 + stopped.signum
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
