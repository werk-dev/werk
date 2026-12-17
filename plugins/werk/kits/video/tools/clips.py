#!/usr/bin/env python3
"""Survey the footage: list every clip and sound under footage/ and make a strip of three frames per clip, so
shots are chosen from what the clips hold.

    python3 -I _tools/clips.py RUN [FOLDER]

Run it from the workspace folder. FOLDER is a path under footage/ (default: all of it). It probes every file
there with ffprobe and writes one new folder renders/<run>/clips-v<N>/ holding clips.tsv (one line per clip
and sound), c001.jpg and on (three frames at 10, 50 and 90 percent of each clip, side by side) and sheet.tsv
for contact.py. N is one more than the highest survey folder of the run; a folder is never written over.
Exits 0 with "renders/<run>/clips-v<N>/: <n> clips, <m> sounds", 1 on a failure, told on stderr. Standard
library only, so the copy in _tools/ works on its own.
"""
import contextlib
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

USAGE = "python3 -I _tools/clips.py RUN [FOLDER]"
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
MOST_CLIPS = 300
TRIES = 5
POINTS = (Fraction(1, 10), Fraction(1, 2), Fraction(9, 10))
JPEG = b"\xff\xd8\xff"
START = ["-nostdin", "-hide_banner", "-v", "error"]
FOLDER = re.compile(r"clips-v([1-9][0-9]*)")


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>"."""

    def __init__(self, what, why, next_step):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))


def workspace(tool):
    """The folder above this script's own; refuses unless it holds _meta/workspace.json."""
    ws = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isfile(os.path.join(ws, "_meta", "workspace.json")):
        raise Refusal("%s runs only inside a workspace" % tool, "%s holds no _meta/workspace.json" % ws,
                      "run the workspace's copy in _tools/")
    return ws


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


def seek_text(value):
    """value in seconds rounded down to six decimals, never up, so a seek never lands after its frame:
    2 is 2.0, 8/30 is 0.266666."""
    whole, rest = divmod(Fraction(value).numerator * 1000000 // Fraction(value).denominator, 1000000)
    return ("%d.%06d" % (whole, rest)).rstrip("0") if rest else "%d.0" % whole


@contextlib.contextmanager
def held():
    """Hold SIGTERM and SIGHUP while both outputs are published; one that came meanwhile acts after."""
    _block_signals(True)
    try:
        yield
    finally:
        _block_signals(False)


def find(program, why):
    """The path of program on PATH, or the three-part refusal."""
    path = shutil.which(program)
    if path is None:
        raise Refusal("%s was not found" % program, "clips.py %s" % why, "install ffmpeg with /werk:tools")
    return path


def footage_root(ws):
    """The real path of footage/; refuses a missing footage/ and a link that points to nothing."""
    footage = os.path.join(ws, "footage")
    if not os.path.lexists(footage):
        raise Refusal("footage/ is missing", "clips.py reads the clips through footage/",
                      ('link the clips with cmd /c mklink /J footage "<folder>"' if os.name == "nt" else 'link the clips with ln -s "<folder>" footage'))
    real = os.path.realpath(footage)
    if not os.path.isdir(footage):
        raise Refusal("footage/ points to %s, which is not there" % real,
                      "the drive or folder that holds the clips is not connected", "connect it and run this again")
    return real


def survey_folder(root, folder):
    """(real path, the name shown: footage/ or footage/<folder>) of FOLDER, refused unless it resolves to a
    folder inside root."""
    real = os.path.realpath(os.path.join(root, folder))
    if not _same_root(root, real) or not os.path.isdir(real):
        raise Refusal("%s is not in footage/" % folder, "clips.py surveys only a folder under footage/",
                      "name a folder under footage/, or none for all of it")
    relative = os.path.relpath(real, root)
    return real, "footage/" + ("" if relative == "." else relative)


def files_under(top, root, ws_real):
    """The paths relative to root of the regular, non-hidden files under top whose real path is inside root,
    sorted as text; the workspace's own real path is skipped."""
    found = []
    for folder, names, files in os.walk(top):
        names[:] = [name for name in names if not name.startswith(".")
                    and os.path.realpath(os.path.join(folder, name)) != ws_real]
        for name in files:
            path = os.path.join(folder, name)
            real = os.path.realpath(path)
            if not name.startswith(".") and os.path.isfile(path) and _same_root(root, real):
                found.append(os.path.relpath(path, root).replace(os.sep, "/"))
    return sorted(found)


def rate(text):
    """A frame rate such as 30000/1001 as a Fraction; 0 for 0/0 or a value that does not read."""
    try:
        return Fraction(str(text))
    except (ValueError, ZeroDivisionError, TypeError):
        return Fraction(0)


def duration(stream, form):
    """The stream's duration, else the format's duration minus its start time (Call 27); None when unread."""
    for read in (lambda: Fraction(stream["duration"]),
                 lambda: Fraction(form["duration"]) - Fraction(form.get("start_time", "0"))):
        try:
            value = read()
        except (KeyError, ValueError, ZeroDivisionError, TypeError):
            continue
        if value >= 0:
            return value
    return None


def probe(ffprobe, path):
    """What path holds: a dict with kind clip or sound, or None for a file that is neither or that ffprobe
    cannot read."""
    try:
        result = subprocess.run([ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format",
                                 path], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return None
    except OSError as error:
        raise Refusal("ffprobe did not start", error.strerror, "install ffmpeg with /werk:tools")
    try:
        data = json.loads(result.stdout.decode("utf-8", "replace")) if result.returncode == 0 else {}
        streams, form = list(data.get("streams") or []), dict(data.get("format") or {})
    except (ValueError, TypeError, AttributeError):
        return None
    videos = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"]
    sounds = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"]
    if videos:
        video = videos[0]
        fps = video.get("avg_frame_rate") if rate(video.get("avg_frame_rate")) else video.get("r_frame_rate")
        seconds = duration(video, form)
        if seconds is None or not isinstance(video.get("width"), int) or not isinstance(video.get("height"), int):
            return None
        count = str(video.get("nb_frames", ""))
        return {"kind": "clip", "seconds": seconds, "nb_frames": int(count) if count.isdigit() else 0, "fps": str(fps), "rate": rate(fps), "width": video["width"],
                "height": video["height"], "sound": "audio" if sounds else "silent"}
    if sounds:
        seconds = duration(sounds[0], form)
        return None if seconds is None else {"kind": "sound", "seconds": seconds}
    return None


def two_decimals(value):
    """Seconds with two decimals: 10.01, 40.00."""
    whole, rest = divmod(int(round(Fraction(value) * 100)), 100)
    return "%d.%02d" % (whole, rest)


def counted(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def is_jpeg(path):
    with open(path, "rb") as handle:
        return handle.read(len(JPEG)) == JPEG


def frame_count(clip):
    """nb_frames, else the length times the fps rounded down; at least 1."""
    return max(1, clip["nb_frames"] or int(clip["seconds"] * clip["rate"]))


def attempt(argv, out):
    """Run one ffmpeg argument list; True when out is then a JPEG. A failed try leaves no out behind."""
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=TIMEOUT)
        made = result.returncode == 0 and os.path.isfile(out) and is_jpeg(out)
    except subprocess.TimeoutExpired:
        made = False
    except OSError as error:
        raise Refusal("ffmpeg did not start", error.strerror, "install ffmpeg with /werk:tools")
    if not made and os.path.lexists(out):
        os.remove(out)
    return made


def take_frame(ffmpeg, source, index, fps, out):
    """The frame at index (seeking to index / fps), else the frame at 0; False when neither is written."""
    times = [Fraction(index) / fps] if index and fps else []
    for at in times + [Fraction(0)]:
        if attempt([ffmpeg] + START + ["-n", "-ss", seek_text(at), "-i", source, "-frames:v", "1", "-vf",
                                       "scale=%d:-2" % FRAME_WIDTH, out], out):
            return True
    return False


def strip(ffmpeg, folder, tag, clip, source, out):
    """Write out: the frames at 10, 50 and 90 percent of the clip, 320 wide, side by side; one frame, from the
    middle, for a clip under three frames. The frames go to folder as <tag>-1.jpg to -3.jpg, tag unique to this
    clip. False when no picture could be made."""
    count = frame_count(clip)
    indexes = [count // 2] if count < 3 else [min(count - 1, count * point.numerator // point.denominator)
                                              for point in POINTS]
    frames = [out] if len(indexes) == 1 else [os.path.join(folder, "%s-%d.jpg" % (tag, n)) for n in (1, 2, 3)]
    for index, path in zip(indexes, frames):
        if not take_frame(ffmpeg, source, index, clip["rate"], path):
            return False
    if len(frames) == 1:
        return True
    return attempt([ffmpeg] + START + ["-n", "-i", frames[0], "-i", frames[1], "-i", frames[2], "-filter_complex",
                                       "hstack=inputs=3", "-frames:v", "1", out], out)


def next_number(renders):
    """One more than the highest N of the entries clips-v<N> in renders."""
    try:
        names = os.listdir(renders)
    except FileNotFoundError:
        names = []
    return 1 + max([int(match.group(1)) for match in map(FOLDER.fullmatch, names) if match] + [0])


def write_lists(made, run, number, shown, clips, sounds, skipped):
    """clips.tsv and sheet.tsv in made, naming the folder clips-v<number>."""
    where = "renders/%s/clips-v%d" % (run, number)
    lines = ["# %s: %d clips, %d sounds, %d other files skipped\n" % (shown, len(clips), len(sounds), skipped)]
    sheet = ["# clips of %s\n" % shown]
    for clip in clips:
        seconds = two_decimals(clip["seconds"])
        size = "%dx%d" % (clip["width"], clip["height"])
        lines.append("\t".join([clip["id"], "clip", clip["path"], seconds, clip["fps"], size, clip["sound"]]) + "\n")
        sheet.append("%s\t%s/%s.jpg\t%s, %s s, %s fps, %s, %s\n" % (clip["id"], where, clip["id"], clip["path"], seconds,
                                                                 clip["fps"], size, clip["sound"]))
    for sound in sounds:
        lines.append("\t".join([sound["id"], "sound", sound["path"], two_decimals(sound["seconds"]), "-", "-",
                                "audio"]) + "\n")
    for name, text in (("clips.tsv", lines), ("sheet.tsv", sheet)):
        with open(os.path.join(made, name), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(text))


def publish(ws, run, made, write):
    """Rename made into renders/<run>/clips-v<N>/, N the next number, checked inside the workspace right before,
    with SIGTERM and SIGHUP held; a folder already there is never replaced: the next N is tried, 5 times.
    write(N) writes the lists naming N first. Returns N."""
    relative = "renders/%s" % run
    renders = os.path.join(ws, relative)
    inside(ws, relative, "clips.py")
    os.makedirs(renders, exist_ok=True)
    for _ in range(TRIES):
        number = next_number(renders)
        write(number)
        target = os.path.join(renders, "clips-v%d" % number)
        with held():
            inside(ws, relative, "clips.py")
            if not os.path.lexists(target):
                try:
                    os.rename(made, target)
                    return number
                except OSError:
                    if not os.path.lexists(target):
                        raise
    raise Refusal("No free survey folder in %s" % relative, "%d tries found each taken" % TRIES,
                  "run clips.py again")


def clips(argv):
    ws = workspace("clips.py")
    if len(argv) not in (1, 2) or not SLUG.fullmatch(argv[0]):
        raise Refusal("clips.py needs RUN, then a folder under footage/ if you like",
                      "it got %s" % (" ".join(argv) or "nothing"), USAGE)
    run = argv[0]
    root = footage_root(ws)
    top, shown = survey_folder(root, argv[1] if len(argv) == 2 else ".")
    ffprobe = find("ffprobe", "reads the length, rate and size of every file with it")
    ffmpeg = find("ffmpeg", "takes three frames of every clip with it")
    inside(ws, "renders/%s" % run, "clips.py")
    found, skipped = {"clip": [], "sound": []}, 0
    for path in files_under(top, root, os.path.realpath(ws)):
        if "\t" in path or "\n" in path or "\r" in path:
            raise Refusal("footage/%s has a tab or a line break in its name" % path.replace("\t", " "),
                          "clips.tsv splits its columns by tabs and its lines by line breaks",
                          "rename the file in footage/ and run clips.py again")
        info = probe(ffprobe, os.path.join(root, *path.split("/")))
        if info is None:
            skipped += 1
            continue
        info["path"] = path
        found[info["kind"]].append(info)
    clips_found, sounds = found["clip"], found["sound"]
    if not clips_found:
        raise Refusal("%s holds no clip ffprobe can read" % shown, "a clip is a file with a video stream",
                      "name a folder under footage/ that holds clips, or add them there")
    if len(clips_found) > MOST_CLIPS:
        raise Refusal("%s holds %d clips; name a folder under footage/ with %d or fewer"
                      % (shown, len(clips_found), MOST_CLIPS), "a survey of more is too slow to read",
                      "python3 -I _tools/clips.py %s <folder>" % run)
    for number, sound in enumerate(sounds, 1):
        sound["id"] = "a%03d" % number
    with session(ws, "clips") as folder:
        made = os.path.join(folder, "clips")
        os.mkdir(made)
        kept = []
        for number, clip in enumerate(clips_found, 1):
            clip["id"] = "c%03d" % (len(kept) + 1)
            if strip(ffmpeg, folder, "try%d" % number, clip, os.path.join(root, *clip["path"].split("/")),
                     os.path.join(made, clip["id"] + ".jpg")):
                kept.append(clip)
            else:
                skipped += 1
        clips_found = kept
        if not clips_found:
            raise Refusal("%s holds no clip ffprobe can read" % shown, "no clip there gave a frame",
                          "name a folder under footage/ that holds clips, or add them there")
        number = publish(ws, run, made,
                         lambda n: write_lists(made, run, n, shown, clips_found, sounds, skipped))
    print("renders/%s/clips-v%d/: %s, %s" % (run, number, counted(len(clips_found), "clip"),
                                              counted(len(sounds), "sound")))
    return 0


def main():
    for each in SIGNALS:
        signal.signal(each, stop)
    try:
        return clips(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except Stopped as stopped:
        print("clips.py was stopped. Why: it got signal %d. Next: run it again" % stopped.signum, file=sys.stderr)
        return 128 + stopped.signum
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
