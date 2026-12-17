#!/usr/bin/env python3
"""Build a video from its shots: a small draft for 04_assemble, or the full size for 05_render.

    python3 -I _tools/render.py draft|full RUN

Run it from the workspace folder. It reads the brief, the shots and the platform row, cuts every shot from
its clip in footage/ into _scratch/, joins the cuts and, with a sound file, adds the sound at the row's
loudness. It claims the next version, renders/<run>/<run>-draft-v<N>.mp4 (640 on its long side) or
renders/<run>/<run>-v<N>.mp4 (the row's size), never over a file, then writes its record,
stages/04_assemble/output/<run>/draft-v<N>.md or stages/05_render/output/<run>/render-v<N>.md, and makes
both read only. Exits 0 with "<file>: <n> frames, <w> by <h>, <fps> fps", 1 on a failure, told on stderr.
Standard library only, so the copy in _tools/ works on its own.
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
from typing import Optional

USAGE = "python3 -I _tools/render.py draft|full RUN"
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
DRAFT_LONG_SIDE = 640
PEAK_MARGIN = Fraction(3, 2)  # AAC at 48 kHz raises the true peak, so loudnorm aims this far under the row
LRA = "11"
CLAIM_TRIES = 5
START = ["-nostdin", "-hide_banner", "-v", "error"]
MEASURED = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
# mode: (stage of the record, media name, record prefix)
MODES = {"draft": ("04_assemble", "%s-draft", "draft"), "full": ("05_render", "%s", "render")}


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
    """(row, brief, shots, sha256 of shots.md) of the run, each checked; clips and the sound must be in footage/."""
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
    if brief["sound"] is not None and not found_in_footage(root, os.path.join(ws, "footage", brief["sound"])):
        raise Refusal("brief.md: sound %s is not in footage/" % brief["sound"],
                      "%s reads the sound through footage/" % tool, "fix the sound in brief.md")
    return row, brief, shots, hashlib.sha256(data).hexdigest()


def draft_size(width, height):
    """The row's shape with 640 on its long side and an even short side."""
    long_side, short_side = max(width, height), min(width, height)
    short = max(2, 2 * int(Fraction(short_side * DRAFT_LONG_SIDE, long_side * 2) + Fraction(1, 2)))
    return (DRAFT_LONG_SIDE, short) if width >= height else (short, DRAFT_LONG_SIDE)


def cut_filters(shot, fps, width, height):
    """Slow or speed the shot, blend it when marked, set the fps, then scale and pad to width by height."""
    parts = ["setpts=%s*PTS" % fraction_text(1 / shot["speed"])]
    if shot["fill"] == "blend":
        parts.append("minterpolate=fps=%s" % fraction_text(fps))
    parts.append("fps=%s" % fraction_text(fps))
    parts.append("scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1"
                 % (width, height, width, height))
    return ",".join(parts)


def concat_line(path):
    """One line of a concat list: the path in single quotes, a quote inside as '\''."""
    return "file '%s'\n" % path.replace("'", "'\\''")


def loudness_target(row):
    return "loudnorm=I=%s:TP=%s:LRA=%s" % (number_text(row["loudness"]), number_text(row["peak"] - PEAK_MARGIN), LRA)


def add_sound(ffmpeg, folder, video, sound, name, row, seconds, frames, again):
    """Two-pass loudnorm: measure the sound padded and cut to the length, then add it at the row's loudness. Both
    passes take the sound file's first audio stream (0:a:0, 1:a:0) and the video's first stream, so the render
    holds one of each and the one measured is the one heard."""
    head = "apad,atrim=0:%s,%s" % (number_text(seconds), loudness_target(row))
    _, err = run_ffmpeg([ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-i", sound, "-map", "0:a:0", "-af",
                         head + ":print_format=json", "-f", "null", "-"],
                        "the sound %s is not audio ffmpeg can read" % name, "name a sound file in brief.md")
    try:
        measured = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
        values = [str(measured[key]) for key in MEASURED]
    except (ValueError, KeyError):
        raise Refusal("ffmpeg measured no loudness", "loudnorm printed no result for the sound",
                      "check the sound file with ffprobe")
    if not all(NUMBER.fullmatch(value) for value in values):
        raise Refusal("The sound cannot be measured", "loudnorm read %s, which is not a number"
                      % ", ".join(values), "name a sound file with sound in it")
    filters = head + ":measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true" % tuple(
        values)
    out = os.path.join(folder, "sound.mp4")
    run_ffmpeg([ffmpeg] + START + ["-n", "-i", video, "-i", sound, "-map", "0:v:0", "-map", "1:a:0", "-af", filters,
                                   "-frames:v", str(frames), "-c:v", "copy", "-ar", "48000", "-c:a", "aac", out],
               "ffmpeg failed to add the sound", again)
    return out


def cut_frames(ffprobe, path, again):
    """The frame count of the first video stream of path, read with the probe form."""
    out, _ = run_ffmpeg([ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path],
                        "ffprobe failed on a cut", again)
    try:
        video = [s for s in json.loads(out)["streams"] if s.get("codec_type") == "video"][0]
        return int(video["nb_frames"])
    except (ValueError, KeyError, IndexError, TypeError):
        return 0


def build(ffmpeg, ffprobe, ws, folder, shots, row, brief, size, again):
    """Cut every shot (each checked for its frame count), join the cuts and add the sound; returns the
    finished file in folder."""
    cuts = []
    for number, shot in enumerate(shots, 1):
        out = os.path.join(folder, "cut-%02d.mp4" % number)
        run_ffmpeg([ffmpeg] + START + ["-n", "-ss", seconds_text(shot["in"]), "-i",
                                       os.path.join(ws, "footage", shot["clip"]), "-map", "0:v:0", "-vf",
                                       cut_filters(shot, row["fps"], size[0], size[1]), "-frames:v",
                                       str(shot["frames"]), "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", out],
                   "%s: %s is not a video ffmpeg can read" % (shot["id"], shot["clip"]), "fix the clip in shots.md")
        made = cut_frames(ffprobe, out, again)
        if made != shot["frames"]:
            raise Refusal("%s: the cut of %s has %d frames, not %d" % (shot["id"], shot["clip"], made, shot["frames"]),
                          "the clip ends before the shot does", "choose a longer clip or fewer frames in shots.md")
        cuts.append(out)
    listing = os.path.join(folder, "cuts.txt")
    with open(listing, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("".join(concat_line(cut) for cut in cuts))
    joined = os.path.join(folder, "joined.mp4")
    run_ffmpeg([ffmpeg] + START + ["-n", "-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", joined],
               "ffmpeg failed to join the cuts", again)
    if brief["sound"] is None:
        return joined
    frames = sum(shot["frames"] for shot in shots)
    return add_sound(ffmpeg, folder, joined, os.path.join(ws, "footage", *brief["sound"].split("/")), brief["sound"], row,
                     brief["seconds"], frames, again)


def claim(ws, video, record, renders, name, records, prefix):
    """Link video to the next free <name>-vN.mp4 (one more than the highest file or record), then the complete
    record that record(N) writes in scratch to <prefix>-vN.md; renders and records are relative to ws and
    checked inside it right before each claim. Both are read only before they appear, and SIGTERM and SIGHUP
    are held while the pair is published. A number taken meanwhile moves on to the next, CLAIM_TRIES times;
    a failure after the media claim removes what this run claimed. Returns N."""
    if os.name != "nt":
        os.chmod(video, 0o444)
    number = 1 + max(versions(os.path.join(ws, renders), name, "mp4")
                     + versions(os.path.join(ws, records), prefix, "md") + [0])
    for _ in range(CLAIM_TRIES):
        scratch_record = record(number)
        with held():
            inside(ws, renders, "render.py")
            path = os.path.join(ws, renders, "%s-v%d.mp4" % (name, number))
            try:
                os.link(video, path)
            except FileExistsError:
                number += 1
                continue
            record_path = os.path.join(ws, records, "%s-v%d.md" % (prefix, number))
            try:
                inside(ws, records, "render.py")
                os.link(scratch_record, record_path)
                if os.name == "nt":
                    try:
                        os.remove(video)
                    except OSError:
                        pass
                    try:
                        os.remove(scratch_record)
                    except OSError:
                        pass
                    os.chmod(path, 0o444)
                    os.chmod(record_path, 0o444)
                return number
            except FileExistsError:
                if os.name == "nt":
                    try:
                        os.chmod(path, 0o600)
                    except OSError:
                        pass
                os.remove(path)
                number += 1
            except BaseException:
                if os.name == "nt":
                    try:
                        os.chmod(path, 0o600)
                    except OSError:
                        pass
                os.remove(path)
                raise
    raise Refusal("No free version number", "another render took %d numbers while this one ran" % CLAIM_TRIES,
                  "run it again")


@contextlib.contextmanager
def held():
    """Hold SIGTERM and SIGHUP while both outputs are published; one that came meanwhile acts after."""
    _block_signals(True)
    try:
        yield
    finally:
        _block_signals(False)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def render(argv):
    ws = workspace("render.py")
    if len(argv) != 2 or argv[0] not in MODES:
        raise Refusal("render.py needs draft or full, then RUN", "it got %s" % (" ".join(argv) or "nothing"), USAGE)
    mode, run = argv
    if not SLUG.fullmatch(run):
        raise Refusal("The run name is wrong", "%s is not a run name" % run, USAGE)
    stage, name, prefix = MODES[mode]
    name = name % run
    refuse_passed(ws, stage, run)
    if not os.path.isdir(os.path.join(ws, "stages", stage)):
        raise Refusal("stages/%s is missing" % stage, "render.py writes its record there", "run ws doctor")
    ffmpeg = find_ffmpeg("render.py", "cuts, joins and sounds the video with it")
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise Refusal("ffprobe was not found", "render.py counts the frames of every cut with it",
                      "install ffmpeg with /werk:tools")
    row, brief, shots, shots_sha = run_inputs(ws, run, "render.py")
    size = (row["width"], row["height"]) if mode == "full" else draft_size(row["width"], row["height"])
    frames = sum(shot["frames"] for shot in shots)
    again = "fix shots.md, brief.md or the clip it names, then run %s" % " ".join(["python3 -I _tools/render.py",
                                                                                   mode, run])
    for relative in ("stages/%s/output/%s" % (stage, run), "renders/%s" % run):
        inside(ws, relative, "render.py")
    records = os.path.join(ws, "stages", stage, "output", run)
    renders = os.path.join(ws, "renders", run)
    with session(ws, "render") as folder:
        video = build(ffmpeg, ffprobe, ws, folder, shots, row, brief, size, again)
        digest = sha256_file(video)

        def record(number):
            path = os.path.join(folder, "%s-v%d.md" % (prefix, number))
            with open(path, "x", encoding="utf-8", newline="\n") as handle:
                handle.write("".join([
                    "# %s v%d of %s\n\n" % (prefix, number, run),
                    "- file: renders/%s/%s-v%d.mp4\n" % (run, name, number), "- sha256: %s\n" % digest,
                    "- shots sha256: %s\n" % shots_sha, "- frames: %d\n" % frames, "- size: %d by %d\n" % size,
                    "- fps: %s\n" % fraction_text(row["fps"]), "- sound: %s\n" % (brief["sound"] or "silent")]))
            if os.name != "nt":
                os.chmod(path, 0o444)
            return path

        for made, relative in ((records, "stages/%s/output/%s" % (stage, run)), (renders, "renders/%s" % run)):
            inside(ws, relative, "render.py")
            os.makedirs(made, exist_ok=True)
            inside(ws, relative, "render.py")
        number = claim(ws, video, record, "renders/%s" % run, name, "stages/%s/output/%s" % (stage, run), prefix)
    relative = "renders/%s/%s-v%d.mp4" % (run, name, number)
    print("%s: %d frames, %d by %d, %s fps" % (relative, frames, size[0], size[1], fraction_text(row["fps"])))
    return 0


def main():
    for each in SIGNALS:
        signal.signal(each, stop)
    try:
        return render(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except Stopped as stopped:
        print("render.py was stopped. Why: it got signal %d. Next: run it again" % stopped.signum, file=sys.stderr)
        return 128 + stopped.signum
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
