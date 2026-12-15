#!/usr/bin/env python3
"""Check 05_render of the video kit: the newest render is unchanged and made from this shots.md, and it
meets the platform row: size, fps, the frames of the brief, sound or silence as the brief says, loudness within
1 LU of the row and a true peak at or under its limit, and a clean decode.
Exits 0 on a pass, 1 on a fail. It runs ffprobe and ffmpeg.

    python3 -I checks/05_render.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py. The readers between the
markers are render.py's, copied unchanged; a test keeps them equal.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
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



TIMEOUT = 3600


def find(program, why):
    """The path of program on PATH, or the three-part failure."""
    path = shutil.which(program)
    if path is None:
        raise Fail("%s was not found. Why: 05_render %s. Next: install ffmpeg with /werk:tools" % (program, why))
    return path


def run(argv):
    """The finished process of one argument list, or None when it did not start or ran past TIMEOUT."""
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None


def probe(ffprobe, path):
    """ffprobe's streams and format of path as a dict, or None when it cannot read the file."""
    result = run([ffprobe, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path])
    if result is None or result.returncode != 0:
        return None
    try:
        info = json.loads(result.stdout.decode("utf-8", "replace"))
    except ValueError:
        return None
    return info if isinstance(info, dict) and isinstance(info.get("streams"), list) else None


def streams(info, kind):
    return [stream for stream in info["streams"] if isinstance(stream, dict) and stream.get("codec_type") == kind]


def rate(text):
    """A rate such as 50/1 as a Fraction; 0 for 0/0 or anything unreadable."""
    try:
        top, _, bottom = str(text).partition("/")
        return Fraction(int(top), int(bottom or 1)) if int(bottom or 1) else Fraction(0)
    except ValueError:
        return Fraction(0)


def decode_problem(ffmpeg, path):
    """None when ffmpeg -xerror decodes path cleanly, else what went wrong."""
    result = run([ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-i", path, "-f", "null", "-"])
    if result is None:
        return "ffmpeg did not finish"
    return None if result.returncode == 0 else "ffmpeg -xerror exit %d" % result.returncode


def newest_in(ws, stage, run, prefix):
    """newest_record of the stage's run folder; a folder that cannot be listed (a file in its place, no
    permission) is told as the verdict line that names it, never a traceback."""
    try:
        return newest_record(os.path.join(ws, "stages", stage, "output", run), prefix)
    except OSError as error:
        raise Fail("stages/%s/output/%s cannot be listed (%s)" % (stage, run, error.strerror or "an error"))


def newest(ws, run, stage, prefix, name, mode, shots_sha):
    """(N, relative path, record items) of the newest version, checked against its record: the file is there
    and readable, unchanged, and made from the shots.md of now."""
    found = newest_in(ws, stage, run, prefix)
    if found is None:
        raise Fail("no %s yet: run python3 -I _tools/render.py %s %s" % (prefix, mode, run))
    number, path = found
    relative = "renders/%s/%s-v%d.mp4" % (run, name, number)
    try:
        text = read_file(path, os.path.basename(path))[0]
    except Fail:
        text = ""
    items = dict(re.findall(r"^- ([a-z0-9 ]+): (.*\S)$", text, re.M))
    if (items.get("file") != relative or not re.fullmatch(r"[0-9a-f]{64}", items.get("sha256", ""))
            or not re.fullmatch(r"[0-9a-f]{64}", items.get("shots sha256", ""))):
        raise Fail("%s v%d: %s-v%d.md is not a record render.py wrote" % (prefix, number, prefix, number))
    media = os.path.join(ws, relative)
    try:
        if not os.path.isfile(media):
            raise OSError("not a regular file")
        digest = sha256_file(media)
    except OSError:
        raise Fail("%s v%d: %s is missing" % (prefix, number, relative))
    if digest != items["sha256"]:
        raise Fail("%s v%d: %s changed after it was made" % (prefix, number, relative))
    if items["shots sha256"] != shots_sha:
        raise Fail("%s v%d was made from an older shots.md: run render.py %s again" % (prefix, number, mode))
    return number, relative, items


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def video_of(ffprobe, path, label, shown):
    """(info, its one video stream) of a render, or the failure; a render holds one video stream and at most one
    sound stream (render.py maps the first of each), so the stream judged is the one played."""
    info = probe(ffprobe, path)
    video = streams(info, "video") if info else []
    if not video:
        raise Fail("%s is not a video ffprobe can read" % label)
    for kind, word in (("video", "video"), ("audio", "sound")):
        if len(streams(info, kind)) > 1:
            raise Fail("%s holds %d %s streams" % (shown, len(streams(info, kind)), word))
    return info, video[0]


def frame_count(video):
    try:
        return int(video.get("nb_frames"))
    except (TypeError, ValueError):
        return 0



LOUDNESS = re.compile(r"^\s*I:\s+(-?[0-9]+(?:\.[0-9]+)?) LUFS\s*$", re.M)
PEAK = re.compile(r"^\s*Peak:\s+(-?[0-9]+(?:\.[0-9]+)?) dBFS\s*$", re.M)


def measure(ffmpeg, path, label):
    """(integrated loudness, true peak) as ffmpeg's ebur128 summary prints them, or the failure."""
    result = run([ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f",
                  "null", "-"])
    err = result.stderr.decode("utf-8", "replace") if result is not None and result.returncode == 0 else ""
    loudness, peak = LOUDNESS.findall(err), PEAK.findall(err)
    if not loudness or not peak:
        raise Fail("%s: ffmpeg measured no loudness" % label)
    return loudness[-1], peak[-1]


def judge_sound(ffmpeg, path, label, info, brief, row):
    """The sound part of the pass line, after the audio stream and its loudness are judged."""
    audio = streams(info, "audio")
    if brief["sound"] is None:
        if audio:
            raise Fail("%s has sound, and the brief says silent" % label)
        return "silent"
    if not audio:
        raise Fail("%s has no sound; the brief names %s" % (label, brief["sound"]))
    loudness, peak = measure(ffmpeg, path, label)
    if abs(Fraction(loudness) - row["loudness"]) > 1:
        raise Fail("%s is %s LUFS; %s asks %s (%s to %s)" % (
            label, loudness, row["name"], number_text(row["loudness"]), number_text(row["loudness"] - 1),
            number_text(row["loudness"] + 1)))
    if Fraction(peak) > row["peak"]:
        raise Fail("%s peaks at %s; %s allows %s at most" % (label, peak, row["name"], number_text(row["peak"])))
    return "%s LUFS, peak %s" % (loudness, peak)


def judge(ws, folder, report):
    run = os.path.basename(os.path.normpath(folder))
    ffprobe = find("ffprobe", "reads the render with it")
    ffmpeg = find("ffmpeg", "decodes the render and measures its loudness with it")
    brief, row = brief_and_row(ws, run)
    shots_sha = hashlib.sha256(read_file(stage_file(ws, "03_storyboard", run, "shots.md"), "shots.md")[1]).hexdigest()
    found = newest_in(ws, "05_render", run, "render")
    report["fact"] = "record: render-v%d.md" % found[0] if found else "record: none"
    number, relative, items = newest(ws, run, "05_render", "render", run, "full", shots_sha)
    label, path = "render v%d" % number, os.path.join(ws, relative)
    made, wanted = items.get("sound", ""), brief["sound"] or "silent"
    if made != wanted:
        raise Fail("%s was made with another sound (%s; the brief %s): run render.py full again" % (
            label, made, "says silent" if brief["sound"] is None else "names " + brief["sound"]))
    info, video = video_of(ffprobe, path, label, relative)
    size = (video.get("width"), video.get("height"))
    if size != (row["width"], row["height"]):
        raise Fail("%s is %s by %s, not %d by %d" % (label, size[0], size[1], row["width"], row["height"]))
    fps = rate(video.get("r_frame_rate"))
    if fps != row["fps"]:
        raise Fail("%s is %s fps, not %s" % (label, fraction_text(fps), fraction_text(row["fps"])))
    frames = target_frames(brief["seconds"], row["fps"])
    if frame_count(video) != frames:
        raise Fail("%s has %d frames, not %d" % (label, frame_count(video), frames))
    sound = judge_sound(ffmpeg, path, label, info, brief, row)
    problem = decode_problem(ffmpeg, path)
    if problem:
        raise Fail("%s does not decode cleanly (%s)" % (label, problem))
    return "render: v%d, %s, %d by %d, %s fps, %d frames, %s" % (
        number, relative, row["width"], row["height"], fraction_text(row["fps"]), frames, sound), 0


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    report = {"fact": "record: none"}
    try:
        line, code = judge(ws, folder, report)
    except Fail as fail:
        line, code = str(fail), 1
    return verdict(report, line, code)


if __name__ == "__main__":
    sys.exit(main())
