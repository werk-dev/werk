#!/usr/bin/env python3
"""Take one frame from the middle of every shot, for the contact sheet of 03_storyboard.

    python3 -I _tools/frames.py RUN

Run it from the workspace folder. It reads the brief, the shots and the platform row and writes
stages/03_storyboard/output/<run>/frames/<id>.jpg (320 wide) and sheet.tsv, whose first line names the
sha256 of the shots.md it was made from. It never writes over frames/ or sheet.tsv: an old sheet moves to
_archive/03_storyboard/<run>-<n>/ first. Exits 0 with "<sheet.tsv>: <n> frames", 1 on a failure, told on
stderr. Standard library only, so the copy in _tools/ works on its own.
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
from fractions import Fraction

USAGE = "python3 -I _tools/frames.py RUN"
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
FRAME_WIDTH = 320
JPEG = b"\xff\xd8\xff"
START = ["-nostdin", "-hide_banner", "-v", "error"]
STAGE = "03_storyboard"


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>"."""

    def __init__(self, what, why, next_step):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))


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



def target_frames(seconds, fps):
    # type: (Fraction, Fraction) -> int
    """The brief's seconds times the row's fps, rounded as Python's round() (Call 24)."""
    return round(seconds * fps)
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
    """Refuse a destination folder that resolves outside the workspace (a link elsewhere) or into a protected folder."""
    real, where = os.path.realpath(ws), os.path.realpath(os.path.join(ws, relative))
    name = protected_place(ws, where, "footage")
    if name:
        raise Refusal("%s is inside %s/" % (relative, name),
                      "it resolves to %s, in a protected folder, and %s never writes there" % (where, tool),
                      "remove the link and run this again")
    if not _same_root(real, where):
        raise Refusal("%s is outside the workspace" % relative,
                      "it resolves to %s, and %s writes only inside the workspace" % (where, tool),
                      "remove the link and run this again")


def scratch_folder(ws, tool):
    """<ws>/_scratch, refused when it resolves outside the workspace (a link elsewhere) or into a protected folder."""
    scratch = os.path.join(ws, "_scratch")
    real, where = os.path.realpath(ws), os.path.realpath(scratch)
    name = protected_place(ws, where, "footage")
    if name:
        raise Refusal("_scratch/ is inside %s/" % name,
                      "it resolves to %s, in a protected folder, and %s never writes there" % (where, tool),
                      "remove the link _scratch and run this again")
    if not _same_root(real, where):
        raise Refusal("_scratch/ is outside the workspace",
                      "it resolves to %s, and %s keeps its short-lived files in the workspace" % (where, tool),
                      "remove the link _scratch and run this again")
    return scratch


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
    also on SIGTERM and SIGHUP (main turns them into Stopped). Folders of dead runs go first."""
    scratch = scratch_folder(ws, tool + ".py")
    os.makedirs(scratch, exist_ok=True)
    sweep(scratch)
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


def find_ffmpeg(tool, why):
    """The path of ffmpeg on PATH, or the three-part refusal."""
    path = shutil.which("ffmpeg")
    if path is None:
        raise Refusal("ffmpeg was not found", "%s %s" % (tool, why), "install ffmpeg with /werk:tools")
    return path


def run_ffmpeg(argv, what, next_step):
    """Run one ffmpeg or ffprobe argument list; returns (stdout, stderr). A failure is told as what, with the
    program's last stderr line in the Why."""
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Refusal(what, "it ran past %d s" % TIMEOUT, next_step)
    except OSError as error:
        raise Refusal(what, "it did not start: %s" % error.strerror, "install ffmpeg with /werk:tools")
    err = result.stderr.decode("utf-8", "replace")
    if result.returncode != 0:
        last = ([line.strip() for line in err.splitlines() if line.strip()] or [""])[-1]
        prog = os.path.basename(argv[0])
        if os.name == "nt" and prog.lower().endswith((".cmd", ".bat", ".exe")):
            prog = os.path.splitext(prog)[0]
        raise Refusal(what, "%s exited %d%s" % (prog, result.returncode,
                                                ": " + last if last else ""), next_step)
    return result.stdout.decode("utf-8", "replace"), err

def read_text(ws, relative):
    """(text, bytes) of a text file a person made; refuses a missing file and one that is not UTF-8 text."""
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
    return text, data


def parse(reader, text, next_step):
    """reader(text), a ValueError told as a refusal."""
    try:
        return reader(text)
    except ValueError as error:
        raise Refusal(str(error), "the run reads it as written", next_step)


def seconds_text(value):
    """value in seconds with one to three decimals: 2 is 2.0, 1/3 is 0.333."""
    whole, rest = divmod(int(round(Fraction(value) * 1000)), 1000)
    return ("%d.%03d" % (whole, rest)).rstrip("0").rstrip(".") if rest else "%d.0" % whole


def fraction_text(value):
    """25 for 25, 30000/1001 for a fraction."""
    value = Fraction(value)
    return str(value.numerator) if value.denominator == 1 else "%d/%d" % (value.numerator, value.denominator)


def number_text(value):
    """An exact decimal as short as it goes (12, -2.5); others cut at six decimals."""
    value = Fraction(value)
    sign, value = ("-" if value < 0 else ""), abs(value)
    whole, rest = divmod(value, 1)
    digits = ""
    while rest and len(digits) < 6:
        digit, rest = divmod(rest * 10, 1)
        digits += str(int(digit))
    return sign + str(int(whole)) + ("." + digits if digits else "")



def found_in_footage(root, path):
    """True when path is a file whose real path lies under root, the real path of footage/."""
    real = os.path.realpath(path)
    return os.path.isfile(real) and real != root and _same_root(root, real)


def run_inputs(ws, run, tool):
    """(row, brief, shots, sha256 of shots.md) of the run, each checked; every clip must be in footage/."""
    rows = parse(read_rows, read_text(ws, os.path.join("_shared", "platform-specs.md"))[0],
                 "fix the table in _shared/platform-specs.md")
    brief = parse(read_brief, read_text(ws, "stages/01_brief/output/%s/brief.md" % run)[0], "fix brief.md")
    text, data = read_text(ws, "stages/03_storyboard/output/%s/shots.md" % run)
    shots = parse(read_shots, text, "fix shots.md")
    row = rows.get(brief["platform"])
    if row is None:
        raise Refusal("brief.md: platform %s is not a row of _shared/platform-specs.md" % brief["platform"],
                      "%s takes the size and fps from the row" % tool, "name a row, or add it to the table")
    target = target_frames(brief["seconds"], row["fps"])
    total = sum(shot["frames"] for shot in shots)
    if total != target:
        raise Refusal("shots.md: the shots add up to %d frames; the brief asks %d (%s s at %s fps)"
                      % (total, target, number_text(brief["seconds"]), fraction_text(row["fps"])),
                      "the shots fill the video exactly", "fix the frames in shots.md")
    root = os.path.realpath(os.path.join(ws, "footage"))
    for shot in shots:
        if not found_in_footage(root, os.path.join(ws, "footage", shot["clip"])):
            raise Refusal("shots.md: %s: the clip %s is not in footage/" % (shot["id"], shot["clip"]),
                          "%s reads every clip through footage/" % tool, "fix the clip in shots.md")
    return row, brief, shots, hashlib.sha256(data).hexdigest()


def frame_time(shot, fps):
    """The middle of the shot in its clip: in + (frames x speed / fps) / 2."""
    return shot["in"] + Fraction(shot["frames"]) * shot["speed"] / fps / 2


def is_jpeg(path):
    """True for a regular file whose first bytes are a JPEG's."""
    try:
        if not os.path.isfile(path) or os.path.islink(path):
            return False
        with open(path, "rb") as handle:
            return handle.read(len(JPEG)) == JPEG
    except OSError:
        return False


def take_frame(ffmpeg, source, shot, fps, out, again):
    """Write out, one JPEG of the shot: the frame at its middle, else (a seek past the clip's last frame, as for a
    one-frame shot, gives nothing) its first frame, as clips.py falls back for its strips. A try that fails leaves
    no out behind; the last failure is told."""
    times = [frame_time(shot, fps)]
    if shot["in"] != times[0]:
        times.append(shot["in"])
    for number, at in enumerate(times, 1):
        try:
            run_ffmpeg([ffmpeg] + START + ["-n", "-ss", seconds_text(at), "-i", source, "-frames:v", "1", "-vf",
                                           "scale=%d:-2" % FRAME_WIDTH, out],
                       "%s: %s is not a video ffmpeg can read" % (shot["id"], shot["clip"]), "fix the clip in shots.md")
        except Refusal:
            if os.path.lexists(out):
                os.remove(out)
            if number == len(times):
                raise
            continue
        if is_jpeg(out):
            return
        if os.path.lexists(out):
            os.remove(out)
    raise Refusal("ffmpeg wrote no JPEG for %s" % shot["id"], "the frame's first bytes are wrong", again)


def caption(shot):
    """<clip>, from <in> s, <frames> frames at x<speed>[, blend]: <why>, on one line with no tab."""
    text = "%s, from %s s, %d frames at x%s%s: %s" % (shot["clip"], shot["in_text"], shot["frames"],
                                                     shot["speed_text"], ", blend" if shot["fill"] == "blend" else "",
                                                     shot["why"])
    return " ".join(text.split())


def next_archive(ws, run):
    """_archive/03_storyboard/<run>-<n>/ with n one more than the highest there."""
    taken = versions_of_archive(os.path.join(ws, "_archive", STAGE), run)
    return "_archive/%s/%s-%d/" % (STAGE, run, 1 + max(taken + [0]))


def versions_of_archive(folder, run):
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    pattern = re.compile(r"%s-([1-9][0-9]*)" % re.escape(run))
    return [int(match.group(1)) for match in map(pattern.fullmatch, names) if match]


def refuse_old(ws, run, name):
    relative = "stages/%s/output/%s/%s" % (STAGE, run, name)
    raise Refusal("%s is already there" % relative, "frames.py never writes over a sheet or its frames",
                  "move frames/ and sheet.tsv to %s" % next_archive(ws, run))


def place(ws, run, story, made, sheet):
    """Move the finished frames/ and sheet.tsv from scratch into the run folder story (relative to ws, checked
    inside it right before): sheet.tsv claimed by a link, then frames/ renamed in, with SIGTERM and SIGHUP
    held between; a failure between removes the claimed sheet. When story has left the workspace meanwhile,
    nothing is removed through it: the refusal says the sheet is already in place."""
    inside(ws, story, "frames.py")
    os.makedirs(os.path.join(ws, story), exist_ok=True)
    with held():
        inside(ws, story, "frames.py")
        target = os.path.join(ws, story, "sheet.tsv")
        try:
            os.link(sheet, target)
        except FileExistsError:
            refuse_old(ws, run, "sheet.tsv")
        try:
            if os.path.lexists(os.path.join(ws, story, "frames")):
                refuse_old(ws, run, "frames")
        except BaseException:
            os.remove(target)
            raise
        try:
            inside(ws, story, "frames.py")
        except Refusal:
            raise Refusal("%s is outside the workspace" % story,
                          "it now resolves to %s, after sheet.tsv was already put in place, and frames.py removes "
                          "nothing through a path outside the workspace" % os.path.realpath(os.path.join(ws, story)),
                          "remove the link, remove the sheet.tsv this run left in the folder %s was before, "
                          "and run this again" % story)
        try:
            os.rename(made, os.path.join(ws, story, "frames"))
        except BaseException:
            os.remove(target)
            raise


@contextlib.contextmanager
def held():
    """Hold SIGTERM and SIGHUP while both outputs are published; one that came meanwhile acts after."""
    _block_signals(True)
    try:
        yield
    finally:
        _block_signals(False)


def frames(argv):
    ws = workspace("frames.py")
    if len(argv) != 1 or not SLUG.fullmatch(argv[0]):
        raise Refusal("frames.py needs RUN", "it got %s" % (" ".join(argv) or "nothing"), USAGE)
    run = argv[0]
    refuse_passed(ws, STAGE, run)
    story = os.path.join(ws, "stages", STAGE, "output", run)
    for name in ("frames", "sheet.tsv"):
        if os.path.lexists(os.path.join(story, name)):
            refuse_old(ws, run, name)
    ffmpeg = find_ffmpeg("frames.py", "takes one frame of every shot with it")
    row, _, shots, shots_sha = run_inputs(ws, run, "frames.py")
    inside(ws, "stages/%s/output/%s" % (STAGE, run), "frames.py")
    again = "fix shots.md or the clip it names, then run python3 -I _tools/frames.py %s" % run
    lines = ["# made from shots.md %s\n" % shots_sha]
    with session(ws, "frames") as folder:
        made = os.path.join(folder, "frames")
        os.mkdir(made)
        for shot in shots:
            out = os.path.join(made, shot["id"] + ".jpg")
            take_frame(ffmpeg, os.path.join(ws, "footage", shot["clip"]), shot, row["fps"], out, again)
            lines.append("%s\tstages/%s/output/%s/frames/%s.jpg\t%s\n" % (shot["id"], STAGE, run, shot["id"],
                                                                         caption(shot)))
        sheet = os.path.join(folder, "sheet.tsv")
        with open(sheet, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(lines))
        place(ws, run, "stages/%s/output/%s" % (STAGE, run), made, sheet)
    print("stages/%s/output/%s/sheet.tsv: %d frames" % (STAGE, run, len(shots)))
    return 0


def main():
    for each in SIGNALS:
        signal.signal(each, stop)
    try:
        return frames(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except Stopped as stopped:
        print("frames.py was stopped. Why: it got signal %d. Next: run it again" % stopped.signum, file=sys.stderr)
        return 128 + stopped.signum
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
