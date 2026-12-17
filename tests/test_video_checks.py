"""The video kit's five check scripts, each run as ws check runs it: python3 -I <script> <ws> <run folder>, with
the fake ffmpeg and ffprobe first on PATH where a check needs them."""
import os
import shutil
import subprocess
import sys
import unittest

from helpers import LAYOUTS, TmpCase, fake_media, fake_media_tools, load_tool, make_dir_link, make_tmp, run_ws
from test_video_tools import (KIT, RUN, STORY, brief_text, put, read_bytes, readers_block, run_tool, sha256,
                              shots_text, video_workspace, write_run)

CHECKS = os.path.join(KIT, "checks")
STAGES = ("01_brief", "02_script", "03_storyboard", "04_assemble", "05_render")
NAMES = {"draft": ("04_assemble", RUN + "-draft", "draft"), "full": ("05_render", RUN, "render")}
SCRIPT = "# Script\n\n## Beats\n\n- 6: the start\n- 6.5: the end\n"
SPECS = os.path.join("_shared", "platform-specs.md")


def folder_of(ws, stage, run=RUN):
    folder = os.path.join(ws, "stages", stage, "output", run)
    os.makedirs(folder, exist_ok=True)
    return folder


def tools_without(*programs):
    """A folder of the fake media tools without programs."""
    folder = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
    suffix = ".cmd" if os.name == "nt" else ""
    for program in programs:
        os.remove(os.path.join(folder, program + suffix))
    return folder


def run_check(ws, stage, run=RUN, tools=None):
    """(exit code, fact line, verdict line) of the plugin's check script for stage; tools (default: fresh
    fakes) is the only folder on PATH. Fails unless it printed exactly two lines and nothing on stderr."""
    tools = tools or fake_media_tools(os.path.join(make_tmp(), "fake bin"))
    result = subprocess.run([sys.executable, "-I", os.path.join(CHECKS, stage + ".py"), ws, folder_of(ws, stage, run)],
                            cwd=ws, capture_output=True, text=True, env=dict(os.environ, PATH=tools), timeout=120)
    lines = result.stdout.splitlines()
    if result.stderr or len(lines) != 2 or not all(line.strip() for line in lines):
        raise AssertionError("%s printed %r, stderr %r" % (stage, result.stdout, result.stderr))
    return result.returncode, lines[0], lines[1]


def set_specs(ws, text):
    path = os.path.join(ws, SPECS)
    os.chmod(path, 0o644)
    put(path, text)


def specs_text(ws):
    with open(os.path.join(ws, SPECS), encoding="utf-8") as handle:
        return handle.read()


def make_sheet(ws):
    for script, args in (("frames.py", [RUN]), ("contact.py", [STORY + "/sheet.tsv", STORY + "/sheet.html"])):
        result = run_tool(ws, script, args)
        if result.returncode != 0:
            raise AssertionError(result.stderr)


def render(ws, mode, run=RUN):
    result = run_tool(ws, "render.py", [mode, run])
    if result.returncode != 0:
        raise AssertionError(result.stderr)


def shots_sha(ws, run=RUN):
    return sha256(os.path.join(ws, "stages", "03_storyboard", "output", run, "shots.md"))


def version(ws, mode, number, sound="silent", shots=None, **info):
    """A version made by hand as render.py makes it: the fake media file and its record. info is fake_media's."""
    stage, name, prefix = NAMES[mode]
    media = dict({"width": 1920, "height": 1080, "fps": "25/1", "frames": 300}, **info)
    relative = "renders/%s/%s-v%d.mp4" % (RUN, name, number)
    put(os.path.join(ws, relative), fake_media("mp4", **media))
    put(os.path.join(folder_of(ws, stage), "%s-v%d.md" % (prefix, number)), "".join([
        "# %s v%d of %s\n\n" % (prefix, number, RUN), "- file: %s\n" % relative,
        "- sha256: %s\n" % sha256(os.path.join(ws, relative)), "- shots sha256: %s\n" % (shots or shots_sha(ws)),
        "- frames: %d\n" % media["frames"], "- size: %d by %d\n" % (media["width"], media["height"]),
        "- fps: 25\n", "- sound: %s\n" % sound]))
    return relative


def replace(path, data):
    os.chmod(path, 0o644)
    put(path, data)


class BriefCheckTest(TmpCase):
    def last(self, ws):
        return run_check(ws, "01_brief")[0::2]

    def test_brief_pass(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = video_workspace(layout)
                for n in range(11):
                    put(os.path.join(ws, "footage", "more", "c%d.mp4" % n), fake_media("mp4"))
                put(os.path.join(ws, "footage", ".DS_Store"), b"x")
                write_run(ws, brief=brief_text("wide-4k", "45"))
                self.assertEqual(run_check(ws, "01_brief"), (0, "footage: 14 files",
                                                             "brief: wide-4k, 45 s (1125 frames at 25 fps), silent"))

    def test_brief_pass_with_linked_footage_and_sound(self):
        ws = video_workspace()
        outside = os.path.join(os.path.realpath(make_tmp()), "the clips")
        shutil.move(os.path.join(ws, "footage"), outside)
        make_dir_link(outside, os.path.join(ws, "footage"))
        put(os.path.join(outside, "music", "beat.wav"), fake_media("wav", seconds=12))
        write_run(ws, brief=brief_text(sound="music/beat.wav"))
        self.assertEqual(run_check(ws, "01_brief"), (0, "footage: 4 files",
                                                     "brief: wide-hd, 12 s (300 frames at 25 fps), sound music/beat.wav"))

    def test_brief_footage_missing(self):
        ws = video_workspace()
        shutil.rmtree(os.path.join(ws, "footage"))
        want = ('footage/ is missing: link the clips with cmd /c mklink /J footage "<folder>"'
                if os.name == "nt" else 'footage/ is missing: link the clips with ln -s "<folder>" footage')
        self.assertEqual(self.last(ws), (1, want))

    def test_brief_footage_dangling(self):
        ws = video_workspace()
        shutil.rmtree(os.path.join(ws, "footage"))
        gone = os.path.join(os.path.realpath(make_tmp()), "drive", "clips")
        make_dir_link(gone, os.path.join(ws, "footage"))
        code, line = self.last(ws)
        self.assertEqual(code, 1)
        self.assertIn("which is not there", line)

    def test_brief_footage_holds_workspace(self):
        for target in ("workspace", "above"):
            with self.subTest(target=target):
                ws = video_workspace()
                shutil.rmtree(os.path.join(ws, "footage"))
                real = os.path.realpath(ws if target == "workspace" else os.path.dirname(ws))
                make_dir_link(real, os.path.join(ws, "footage"))
                self.assertEqual(self.last(ws), (1, "footage/ points to %s, which holds this workspace" % real))

    def test_brief_footage_empty(self):
        ws = video_workspace(clips=False)
        self.assertEqual(self.last(ws), (1, "footage/ holds no clips"))

    def test_brief_bad_row(self):
        ws = video_workspace()
        set_specs(ws, specs_text(ws).replace("| wide-hd | 1920 |", "| wide-hd | 1921 |"))
        self.assertEqual(self.last(ws), (1, "platform-specs.md: row 2 is not written as "
                                            "| name | width | height | fps | longest | loudness | peak |"))

    def test_brief_specs_missing(self):
        ws = video_workspace()
        os.chmod(os.path.join(ws, SPECS), 0o644)
        os.remove(os.path.join(ws, SPECS))
        self.assertEqual(self.last(ws), (1, "platform-specs.md is missing"))

    def test_brief_missing(self):
        ws = video_workspace()
        os.remove(os.path.join(folder_of(ws, "01_brief"), "brief.md"))
        self.assertEqual(self.last(ws), (1, "brief.md is missing"))

    def test_brief_not_text(self):
        ws = video_workspace()
        write_run(ws, brief=b"\xff\xfe# Brief\n")
        self.assertEqual(self.last(ws), (1, "brief.md is not UTF-8 text"))

    def test_brief_no_video_section(self):
        ws = video_workspace()
        write_run(ws, brief="# Brief\n\n## Shows\n\nA day out.\n")
        self.assertEqual(self.last(ws), (1, "brief.md has no ## Video section"))

    def test_brief_platform_not_a_row(self):
        ws = video_workspace()
        write_run(ws, brief=brief_text("cinema"))
        self.assertEqual(self.last(ws), (1, "brief.md: platform cinema is not a row of _shared/platform-specs.md"))

    def test_brief_too_long(self):
        ws = video_workspace()
        write_run(ws, brief=brief_text("tall-hd", "120"))
        self.assertEqual(self.last(ws), (1, "brief.md: 120 s is longer than tall-hd allows (90 s)"))

    def test_brief_sound_not_in_footage(self):
        ws = video_workspace()
        write_run(ws, brief=brief_text(sound="music/beat.wav"))
        self.assertEqual(self.last(ws), (1, "brief.md: sound music/beat.wav is not in footage/"))


class ScriptCheckTest(TmpCase):
    def check(self, script, brief=None):
        ws = video_workspace()
        if brief:
            write_run(ws, brief=brief)
        if script is not None:
            put(os.path.join(folder_of(ws, "02_script"), "script.md"), script)
        return run_check(ws, "02_script")

    def test_script_pass(self):
        beats = "".join("- %s: beat %d\n" % (seconds, n) for n, seconds in enumerate(("6", "6", "6", "6.5", "6.5",
                                                                                      "6", "7"), 1))
        self.assertEqual(self.check("# Script\n\n## Beats\n\n" + beats + "\nA note.\n", brief_text("wide-4k", "45")),
                         (0, "brief: 45 s", "script: 7 beats, 44.0 s of 45 s"))

    def test_script_missing(self):
        self.assertEqual(self.check(None)[0::2], (1, "script.md is missing"))

    def test_script_no_beats_section(self):
        self.assertEqual(self.check("# Script\n\n- 12: all\n")[0::2], (1, "script.md has no ## Beats section"))

    def test_script_bad_beat(self):
        self.assertEqual(self.check("# Script\n\n## Beats\n\n- 6: start\n- six: end\n")[0::2],
                         (1, "script.md: a beat is not written as - <seconds>: <text>"))

    def test_script_sum_out_of_range(self):
        script = "# Script\n\n## Beats\n\n- 50: start\n- 50: end\n"
        self.assertEqual(self.check(script, brief_text("wide-hd", "120"))[0::2],
                         (1, "script.md: the beats add up to 100.0 s; the brief asks 120 s (108 to 132)"))

    def test_script_sum_at_the_edges_passes(self):
        for total, code in (("10.8", 0), ("13.2", 0), ("10.79", 1), ("13.21", 1)):
            with self.subTest(total=total):
                self.assertEqual(self.check("# Script\n\n## Beats\n\n- %s: all\n" % total)[0], code)


class StoryboardCheckTest(TmpCase):
    def ready(self, shots=None):
        ws = video_workspace()
        make_sheet(ws)
        if shots is not None:
            write_run(ws, shots=shots)
        return ws

    def last(self, ws):
        return run_check(ws, "03_storyboard", tools=tools_without("ffmpeg", "ffprobe", "exiftool"))[0::2]

    def test_storyboard_exits_4(self):
        ws = self.ready()
        self.assertEqual(run_check(ws, "03_storyboard", tools=tools_without("ffmpeg", "ffprobe", "exiftool")),
                         (4, "target: 300 frames (12 s at 25 fps)",
                          "storyboard: 3 shots, 300 frames; the person decides on the contact sheet"))

    def test_storyboard_no_table(self):
        ws = self.ready("# Shots\n\nNone yet.\n")
        self.assertEqual(self.last(ws), (1, "shots.md has no ## Shots table"))

    def test_storyboard_bad_row(self):
        ws = self.ready(shots_text([("s01", "day/a.mp4", "0", "100", "1", "-", "a"),
                                    ("s02", "day/b.mp4", "0", "100", "1", "-", "b"),
                                    ("s03", "day/a.mp4", "0", "100", "1", "fast", "c")]))
        self.assertEqual(self.last(ws), (1, "shots.md: row 3 is not written as | id | clip | in | frames | speed | "
                                            "fill | why |"))

    def test_storyboard_id_twice(self):
        ws = self.ready(shots_text([("s03", "day/a.mp4", "0", "150", "1", "-", "a"),
                                    ("s03", "day/b.mp4", "0", "150", "1", "-", "b")]))
        self.assertEqual(self.last(ws), (1, "shots.md: s03 appears twice"))

    def test_storyboard_clip_not_in_footage(self):
        ws = self.ready(shots_text([("s01", "day/a.mp4", "0", "150", "1", "-", "a"),
                                    ("s02", "day/x.mp4", "0", "150", "1", "-", "b")]))
        self.assertEqual(self.last(ws), (1, "shots.md: s02: the clip day/x.mp4 is not in footage/"))

    def test_storyboard_speed_out_of_range(self):
        ws = self.ready(shots_text([("s01", "day/a.mp4", "0", "150", "1", "-", "a"),
                                    ("s02", "day/b.mp4", "0", "150", "5", "-", "b")]))
        self.assertEqual(self.last(ws), (1, "shots.md: s02: speed 5 is outside 0.1 to 4"))

    def test_storyboard_wrong_total(self):
        ws = self.ready(shots_text([("s01", "day/a.mp4", "0", "150", "1", "-", "a"),
                                    ("s02", "day/b.mp4", "0", "140", "1", "-", "b")]))
        self.assertEqual(self.last(ws), (1, "shots.md: the shots add up to 290 frames; the brief asks 300 "
                                            "(12 s at 25 fps)"))

    def test_storyboard_shots_missing(self):
        ws = self.ready()
        os.remove(os.path.join(ws, STORY, "shots.md"))
        self.assertEqual(self.last(ws), (1, "shots.md is missing"))

    def test_storyboard_sheet_missing(self):
        ws = video_workspace()
        self.assertEqual(self.last(ws), (1, "sheet.html is missing: run frames.py, then contact.py"))

    def test_storyboard_sheet_without_picture(self):
        for how in ("frame gone", "no preview", "no figure"):
            with self.subTest(how=how):
                ws = self.ready()
                sheet = os.path.join(ws, STORY, "sheet.html")
                page = read_bytes(sheet).decode()
                if how == "frame gone":
                    os.remove(os.path.join(ws, STORY, "frames", "s03.jpg"))
                elif how == "no preview":
                    start = page.index('<figure id="s03">')
                    end = page.index("<figcaption>", start)
                    replace(sheet, page[:start] + '<figure id="s03">\n<p>no preview</p>\n' + page[end:])
                else:
                    replace(sheet, page.replace('<figure id="s03">', '<figure id="s3">'))
                self.assertEqual(self.last(ws), (1, "sheet.html has no picture for s03"))

    def test_storyboard_sheet_shows_another_picture(self):
        for how, ident in (("swapped", "s01"), ("url", "s02"), ("absolute", "s02"), ("link", "s02"),
                           ("query", "s02"), ("outside", "s02")):
            with self.subTest(how=how):
                ws = self.ready()
                sheet = os.path.join(ws, STORY, "sheet.html")
                page = read_bytes(sheet).decode()
                frame = os.path.join(ws, STORY, "frames", "s02.jpg")
                if how == "swapped":
                    page = (page.replace('src="frames/s01.jpg"', "SWAP").replace('src="frames/s02.jpg"',
                                                                                 'src="frames/s01.jpg"')
                            .replace("SWAP", 'src="frames/s02.jpg"'))
                elif how == "link":
                    if os.name == "nt":
                        continue
                    os.remove(frame)
                    os.symlink("s01.jpg", frame)
                    page += "\n"
                else:
                    other = {"url": "http://localhost/frames/s02.jpg", "absolute": frame,
                             "query": "frames/s02.jpg?x=1", "outside": "../%s/frames/s02.jpg" % RUN}[how]
                    page = page.replace('src="frames/s02.jpg"', 'src="%s"' % other)
                self.assertNotEqual(page, read_bytes(sheet).decode())
                replace(sheet, page)
                self.assertEqual(self.last(ws), (1, "sheet.html shows another picture for %s" % ident))

    def test_storyboard_two_addresses_on_one_picture(self):
        ws = self.ready()
        sheet = os.path.join(ws, STORY, "sheet.html")
        page = read_bytes(sheet).decode()
        replace(sheet, page.replace('src="frames/s02.jpg"', 'src="frames/s02.jpg" src="frames/s01.jpg"'))
        self.assertEqual(self.last(ws), (1, "sheet.html: two addresses on one picture for s02"))

    def test_storyboard_sheet_from_older_shots(self):
        ws = self.ready()
        with open(os.path.join(ws, STORY, "shots.md"), "a", encoding="utf-8") as handle:
            handle.write("\nOne more note.\n")
        self.assertEqual(self.last(ws), (1, "sheet.html was made from an older shots.md: archive the sheet and "
                                            "frames, run frames.py again"))

    def test_storyboard_exits_4_and_ws_check_writes_nothing(self):
        for layout in LAYOUTS:
            for where in ("workspace", "sub-folder"):
                with self.subTest(layout=layout, where=where):
                    ws = video_workspace(layout)
                    make_sheet(ws)
                    put(os.path.join(folder_of(ws, "02_script"), "script.md"), SCRIPT)
                    cwd = ws if where == "workspace" else os.path.join(
                        ws if layout == "root" else os.path.dirname(ws), "some notes")
                    os.makedirs(cwd, exist_ok=True)
                    for stage in ("01_brief", "02_script"):
                        result = run_ws(["check", stage, RUN], cwd=cwd)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    result = run_ws(["check", "03_storyboard", RUN], cwd=cwd)
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn("storyboard: 3 shots, 300 frames; the person decides on the contact sheet",
                                  result.stdout + result.stderr)
                    nexts = [line for line in (result.stdout + result.stderr).splitlines() if "Next:" in line]
                    self.assertTrue(nexts and "--pass" in nexts[-1].split("Next:", 1)[1], result.stderr)
                    self.assertFalse(os.path.exists(os.path.join(ws, STORY, "check.md")))
                    brief = run_ws(["brief"], cwd=cwd)
                    self.assertEqual(brief.returncode, 0, brief.stderr)
                    self.assertIn("review 03_storyboard/%s: open the contact sheet, sheet.html in the 03_storyboard "
                                  "run folder" % RUN, brief.stdout)


class AssembleCheckTest(TmpCase):
    def last(self, ws, tools=None):
        return run_check(ws, "04_assemble", tools=tools)[0::2]

    def test_assemble_pass(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = video_workspace(layout)
                render(ws, "draft")
                render(ws, "draft")
                self.assertEqual(run_check(ws, "04_assemble"), (0, "clips: 3 read, 1 shot blended",
                                                                "assemble: draft v2, 3 shots from 3 clips, 300 frames "
                                                                "at 25 fps"))

    def test_assemble_without_ffprobe(self):
        ws = video_workspace()
        render(ws, "draft")
        self.assertEqual(self.last(ws, tools_without("ffprobe")),
                         (1, "ffprobe was not found. Why: 04_assemble reads every clip and the draft with it. "
                             "Next: install ffmpeg with /werk:tools"))

    def test_assemble_clip_unreadable(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "day", "b.mp4"), b"not a video")
        self.assertEqual(self.last(ws), (1, "s02: day/b.mp4 is not a video ffprobe can read"))

    def test_assemble_frames_repeat(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "day", "b.mp4"), fake_media("mp4", fps="30/1", frames=1000))
        write_run(ws, shots=shots_text([("s01", "day/a.mp4", "1.0", "100", "0.5", "-", "a"),
                                        ("s02", "day/b.mp4", "0", "100", "0.5", "-", "b"),
                                        ("s03", "day/a.mp4", "0", "100", "1", "-", "c")]))
        self.assertEqual(self.last(ws), (1, "s02: day/b.mp4 is 30 fps; at speed 0.5 that is 15 frames a second for "
                                            "25 fps, so frames repeat; set fill to blend or choose a clip of 50 fps "
                                            "or more"))

    def test_assemble_rate_table(self):
        rows = [
            # (clip fps, avg fps or None, speed, fill, platform, the repeat line's middle or None)
            ("50/1", None, "0.5", "-", "wide-hd", None),
            ("25/1", None, "0.5", "-", "wide-hd", "25 fps; at speed 0.5 that is 12.5 frames a second for 25 fps"),
            ("25/1", None, "0.5", "blend", "wide-hd", None),
            ("100/1", None, "0.25", "-", "wide-hd", None),
            ("30000/1001", None, "1", "-", "tall-hd", None),
            ("25/1", None, "1", "-", "tall-hd", "25 fps; at speed 1 that is 25 frames a second for 30 fps"),
            ("50/1", "0/0", "0.5", "-", "wide-hd", None),
            ("50/1", "24/1", "0.5", "-", "wide-hd", "24 fps; at speed 0.5 that is 12 frames a second for 25 fps"),
            ("25/1", None, "0.3", "-", "wide-hd", "25 fps; at speed 0.3 that is 7.5 frames a second for 25 fps"),
        ]
        least = {"0.5": "50", "1": "30", "0.3": "83.34"}
        for clip_fps, avg, speed, fill, platform, middle in rows:
            with self.subTest(fps=clip_fps, avg=avg, speed=speed, fill=fill, platform=platform):
                ws = video_workspace(clips=False)
                info = {"fps": clip_fps, "frames": 100000}
                if avg:
                    info["avg_fps"] = avg
                put(os.path.join(ws, "footage", "day", "x.mp4"), fake_media("mp4", **info))
                frames = "300" if platform == "wide-hd" else "360"
                write_run(ws, brief=brief_text(platform), shots=shots_text([("s01", "day/x.mp4", "0", frames, speed,
                                                                             fill, "one")]))
                code, last = self.last(ws)
                if middle is None:
                    self.assertEqual((code, last), (1, "no draft yet: run python3 -I _tools/render.py draft %s" % RUN))
                else:
                    self.assertEqual((code, last), (1, "s01: day/x.mp4 is %s, so frames repeat; set fill to blend or "
                                                       "choose a clip of %s fps or more" % (middle, least[speed])))

    def test_assemble_clip_ends_too_soon(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "day", "c d.mp4"), fake_media("mp4", fps="50/1", frames=618))
        write_run(ws, shots=shots_text([("s01", "day/a.mp4", "1.0", "100", "0.5", "-", "a"),
                                        ("s02", "day/b.mp4", "0", "80", "1", "-", "b"),
                                        ("s04", "day/c d.mp4", "10", "120", "1", "-", "c")]))
        self.assertEqual(self.last(ws), (1, "s04: asks 4.80 s of day/c d.mp4 from 10.00 s, but the clip ends at "
                                            "12.36 s"))

    def test_assemble_sound_without_audio(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "music", "beat.wav"), fake_media("wav", seconds=12))
        write_run(ws, brief=brief_text(sound="music/beat.wav"))
        self.assertEqual(self.last(ws), (1, "the sound music/beat.wav has no audio stream"))

    def test_assemble_no_draft(self):
        ws = video_workspace()
        self.assertEqual(self.last(ws), (1, "no draft yet: run python3 -I _tools/render.py draft %s" % RUN))

    def test_assemble_draft_missing(self):
        ws = video_workspace()
        render(ws, "draft")
        render(ws, "draft")
        path = os.path.join(ws, "renders", RUN, RUN + "-draft-v2.mp4")
        os.chmod(path, 0o644)
        os.remove(path)
        self.assertEqual(self.last(ws), (1, "draft v2: renders/%s/%s-draft-v2.mp4 is missing" % (RUN, RUN)))

    def test_assemble_draft_changed(self):
        ws = video_workspace()
        render(ws, "draft")
        path = os.path.join(ws, "renders", RUN, RUN + "-draft-v1.mp4")
        replace(path, read_bytes(path) + b" ")
        self.assertEqual(self.last(ws), (1, "draft v1: renders/%s/%s-draft-v1.mp4 changed after it was made"
                                            % (RUN, RUN)))

    def test_assemble_draft_from_older_shots(self):
        ws = video_workspace()
        render(ws, "draft")
        with open(os.path.join(ws, STORY, "shots.md"), "a", encoding="utf-8") as handle:
            handle.write("\nOne more note.\n")
        self.assertEqual(self.last(ws), (1, "draft v1 was made from an older shots.md: run render.py draft again"))

    def test_assemble_draft_frames(self):
        ws = video_workspace()
        version(ws, "draft", 2, width=640, height=360, frames=290)
        self.assertEqual(self.last(ws), (1, "draft v2 has 290 frames, not 300"))

    def test_assemble_draft_holds_more_streams(self):
        for info, word in (({"video_tracks": 2}, "video"),
                           ({"audio": {"loudness": -14.0, "peak": -3.0}, "audio_tracks": 2}, "sound")):
            with self.subTest(word=word):
                ws = video_workspace()
                relative = version(ws, "draft", 2, width=640, height=360, **info)
                self.assertEqual(self.last(ws), (1, "%s holds 2 %s streams" % (relative, word)))

    def test_assemble_draft_does_not_decode(self):
        ws = video_workspace()
        version(ws, "draft", 2, width=640, height=360, broken=True)
        self.assertEqual(self.last(ws), (1, "draft v2 does not decode cleanly (ffmpeg -xerror exit 183)"))


class RecordFolderTest(TmpCase):
    """A record folder that cannot be listed is a verdict that names it: two lines, exit 1, no traceback."""

    def run_on(self, ws, stage, folder):
        result = subprocess.run([sys.executable, "-I", os.path.join(CHECKS, stage + ".py"), ws, folder], cwd=ws,
                                capture_output=True, text=True,
                                env=dict(os.environ, PATH=fake_media_tools(os.path.join(make_tmp(), "fake bin"))))
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 2, result.stdout)
        return result.returncode, lines[1]

    def test_a_file_where_the_record_folder_should_be(self):
        for stage, mode in (("04_assemble", "draft"), ("05_render", "full")):
            with self.subTest(stage=stage):
                ws = video_workspace()
                render(ws, mode)
                folder = os.path.join(ws, "stages", stage, "output", RUN)
                for root, _, names in os.walk(folder):
                    for name in names:
                        os.chmod(os.path.join(root, name), 0o644)
                shutil.rmtree(folder)
                put(folder, "not a folder\n")
                code, line = self.run_on(ws, stage, folder)
                if os.name == "nt":
                    self.assertEqual(code, 1)
                    self.assertTrue(line.startswith("stages/%s/output/%s cannot be listed (" % (stage, RUN)), line)
                else:
                    self.assertEqual((code, line),
                                     (1, "stages/%s/output/%s cannot be listed (Not a directory)" % (stage, RUN)))

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "requires POSIX non-root chmod")
    def test_a_record_folder_that_cannot_be_listed(self):
        for stage, mode in (("04_assemble", "draft"), ("05_render", "full")):
            with self.subTest(stage=stage):
                ws = video_workspace()
                render(ws, mode)
                folder = os.path.join(ws, "stages", stage, "output", RUN)
                os.chmod(folder, 0o311)
                try:
                    self.assertEqual(self.run_on(ws, stage, folder),
                                     (1, "stages/%s/output/%s cannot be listed (Permission denied)" % (stage, RUN)))
                finally:
                    os.chmod(folder, 0o755)


class RenderCheckTest(TmpCase):
    def last(self, ws, tools=None):
        return run_check(ws, "05_render", tools=tools)[0::2]

    def test_render_pass_silent(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = video_workspace(layout)
                render(ws, "full")
                render(ws, "full")
                self.assertEqual(run_check(ws, "05_render"),
                                 (0, "record: render-v2.md",
                                  "render: v2, renders/%s/%s-v2.mp4, 1920 by 1080, 25 fps, 300 frames, silent"
                                  % (RUN, RUN)))

    def test_render_holds_more_streams(self):
        for info, word in (({"audio": {"loudness": -14.0, "peak": -3.0}, "video_tracks": 2}, "video"),
                           ({"audio": {"loudness": -14.0, "peak": -3.0}, "audio_tracks": 2}, "sound")):
            with self.subTest(word=word):
                ws = video_workspace()
                put(os.path.join(ws, "footage", "music", "beat.wav"),
                    fake_media("wav", seconds=12, audio={"loudness": -20.0, "peak": -3.0}))
                write_run(ws, brief=brief_text(sound="music/beat.wav"))
                relative = version(ws, "full", 1, sound="music/beat.wav", **info)
                self.assertEqual(self.last(ws), (1, "%s holds 2 %s streams" % (relative, word)))

    def test_render_pass_with_sound(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "music", "beat.wav"),
            fake_media("wav", seconds=12, audio={"loudness": -20.0, "peak": -3.0}))
        write_run(ws, brief=brief_text(sound="music/beat.wav"))
        render(ws, "full")
        self.assertEqual(self.last(ws), (0, "render: v1, renders/%s/%s-v1.mp4, 1920 by 1080, 25 fps, 300 frames, "
                                            "-14.0 LUFS, peak -2.5" % (RUN, RUN)))

    def test_render_none_yet(self):
        ws = video_workspace()
        self.assertEqual(run_check(ws, "05_render"),
                         (1, "record: none", "no render yet: run python3 -I _tools/render.py full %s" % RUN))

    def test_render_file_missing(self):
        ws = video_workspace()
        render(ws, "full")
        path = os.path.join(ws, "renders", RUN, RUN + "-v1.mp4")
        os.chmod(path, 0o644)
        os.remove(path)
        self.assertEqual(self.last(ws), (1, "render v1: renders/%s/%s-v1.mp4 is missing" % (RUN, RUN)))

    def test_render_file_changed(self):
        ws = video_workspace()
        render(ws, "full")
        path = os.path.join(ws, "renders", RUN, RUN + "-v1.mp4")
        replace(path, read_bytes(path) + b" ")
        self.assertEqual(self.last(ws), (1, "render v1: renders/%s/%s-v1.mp4 changed after it was made" % (RUN, RUN)))

    def test_render_from_older_shots(self):
        ws = video_workspace()
        render(ws, "full")
        with open(os.path.join(ws, STORY, "shots.md"), "a", encoding="utf-8") as handle:
            handle.write("\nOne more note.\n")
        self.assertEqual(self.last(ws), (1, "render v1 was made from an older shots.md: run render.py full again"))

    def test_render_wrong_size(self):
        ws = video_workspace()
        write_run(ws, brief=brief_text("wide-4k"))
        version(ws, "full", 2)
        self.assertEqual(self.last(ws), (1, "render v2 is 1920 by 1080, not 3840 by 2160"))

    def test_render_wrong_fps(self):
        ws = video_workspace()
        version(ws, "full", 2, fps="30/1")
        self.assertEqual(self.last(ws), (1, "render v2 is 30 fps, not 25"))

    def test_render_wrong_frames(self):
        ws = video_workspace()
        version(ws, "full", 2, frames=290)
        self.assertEqual(self.last(ws), (1, "render v2 has 290 frames, not 300"))

    def test_render_sound_when_silent(self):
        ws = video_workspace()
        version(ws, "full", 2, audio={"loudness": -14.0, "peak": -2.0})
        self.assertEqual(self.last(ws), (1, "render v2 has sound, and the brief says silent"))

    def test_render_no_sound_when_named(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "music", "beat.wav"), fake_media("wav", seconds=12, audio={"loudness": -20.0,
                                                                                                   "peak": -3.0}))
        write_run(ws, brief=brief_text(sound="music/beat.wav"))
        version(ws, "full", 2, sound="music/beat.wav")
        self.assertEqual(self.last(ws), (1, "render v2 has no sound; the brief names music/beat.wav"))

    def test_render_loudness(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "music", "beat.wav"), fake_media("wav", seconds=12, audio={"loudness": -20.0,
                                                                                                   "peak": -3.0}))
        write_run(ws, brief=brief_text("tall-hd", sound="music/beat.wav"))
        for loudness, peak, line in ((-9.5, -2.0, "render v1 is -9.5 LUFS; tall-hd asks -14 (-15 to -13)"),
                                     (-15.1, -2.0, "render v1 is -15.1 LUFS; tall-hd asks -14 (-15 to -13)"),
                                     (-13.0, -0.4, "render v1 peaks at -0.4; tall-hd allows -1 at most"),
                                     (-15.0, -1.0, None)):
            with self.subTest(loudness=loudness, peak=peak):
                version(ws, "full", 1, width=1080, height=1920, fps="30/1", frames=360,
                        audio={"loudness": loudness, "peak": peak}, sound="music/beat.wav")
                if line:
                    self.assertEqual(self.last(ws), (1, line))
                else:
                    self.assertEqual(self.last(ws)[0], 0)
                folder = folder_of(ws, "05_render")
                os.remove(os.path.join(folder, "render-v1.md"))

    def test_render_does_not_decode(self):
        ws = video_workspace()
        version(ws, "full", 2, broken=True)
        self.assertEqual(self.last(ws), (1, "render v2 does not decode cleanly (ffmpeg -xerror exit 183)"))

    def test_render_judges_newest_version(self):
        ws = video_workspace()
        version(ws, "full", 9, frames=290)
        version(ws, "full", 10)
        self.assertEqual(self.last(ws), (0, "render: v10, renders/%s/%s-v10.mp4, 1920 by 1080, 25 fps, 300 frames, "
                                            "silent" % (RUN, RUN)))


class AllChecksTest(TmpCase):
    def test_checks_fail_without_ffprobe(self):
        for missing in (("ffprobe",), ("ffmpeg", "ffprobe"), ("ffmpeg",)):
            for stage in ("04_assemble", "05_render"):
                with self.subTest(missing=missing, stage=stage):
                    ws = video_workspace()
                    render(ws, "draft" if stage == "04_assemble" else "full")
                    code, _, last = run_check(ws, stage, tools=tools_without(*missing))
                    self.assertEqual(code, 1)
                    program = "ffprobe" if "ffprobe" in missing else "ffmpeg"
                    self.assertTrue(last.startswith("%s was not found. Why: " % program), last)
                    self.assertTrue(last.endswith(". Next: install ffmpeg with /werk:tools"), last)

    def test_readers_equal_render_py(self):
        render_py = os.path.join(KIT, "tools", "render.py")
        theirs = readers_block(load_tool(render_py))
        block = readers_text(render_py)
        for stage in STAGES:
            with self.subTest(stage=stage):
                path = os.path.join(CHECKS, stage + ".py")
                self.assertEqual(readers_text(path), block)
                self.assertEqual(readers_block(load_tool(path)), theirs)

    def test_checks_are_self_contained(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                with open(os.path.join(CHECKS, stage + ".py"), encoding="utf-8") as handle:
                    source = handle.read()
                self.assertNotIn("import werk", source)
                self.assertNotIn("from werk", source)
                self.assertTrue(source.startswith("#!/usr/bin/env python3\n"))


class ReviewFixTest(TmpCase):
    def sound_workspace(self, brief_sound):
        ws = video_workspace()
        for name in ("a.wav", "b.wav"):
            put(os.path.join(ws, "footage", "music", name),
                fake_media("wav", seconds=12, audio={"loudness": -20.0, "peak": -3.0}))
        write_run(ws, brief=brief_text(sound=brief_sound))
        return ws

    def test_render_made_with_another_sound(self):
        ws = self.sound_workspace("music/b.wav")
        version(ws, "full", 2, sound="music/a.wav", audio={"loudness": -14.0, "peak": -2.5})
        self.assertEqual(run_check(ws, "05_render")[0::2],
                         (1, "render v2 was made with another sound (music/a.wav; the brief names music/b.wav): "
                             "run render.py full again"))

    def test_render_made_silent_when_the_brief_names_a_sound(self):
        ws = self.sound_workspace("music/b.wav")
        version(ws, "full", 2, audio={"loudness": -14.0, "peak": -2.5})
        self.assertEqual(run_check(ws, "05_render")[0::2],
                         (1, "render v2 was made with another sound (silent; the brief names music/b.wav): "
                             "run render.py full again"))

    def test_assemble_draft_wrong_fps(self):
        ws = video_workspace()
        version(ws, "draft", 2, width=640, height=360, fps="30/1")
        self.assertEqual(run_check(ws, "04_assemble")[0::2], (1, "draft v2 is 30 fps, not 25"))

    def test_assemble_draft_wrong_size(self):
        for platform, size, line in (("wide-hd", (1280, 720), "draft v2 is 1280 by 720, not 640 by 360"),
                                     ("tall-hd", (640, 360), "draft v2 is 640 by 360, not 360 by 640")):
            with self.subTest(platform=platform):
                ws = video_workspace()
                fps, frames = ("25/1", 300) if platform == "wide-hd" else ("30/1", 360)
                write_run(ws, brief=brief_text(platform), shots=shots_text([
                    ("s01", "day/a.mp4", "0", str(frames), "1", "-", "all")]))
                version(ws, "draft", 2, width=size[0], height=size[1], fps=fps, frames=frames)
                self.assertEqual(run_check(ws, "04_assemble")[0::2], (1, line))

    def outside_link(self, ws, relative):
        if os.name == "nt":
            self.skipTest("file symlinks require developer mode or admin on Windows")
        outside = os.path.join(os.path.realpath(make_tmp()), "elsewhere.bin")
        put(outside, fake_media("wav", seconds=12, audio={"loudness": -20.0, "peak": -3.0})
            if relative.endswith(".wav") else fake_media("mp4", fps="50/1", frames=1000))
        os.makedirs(os.path.dirname(os.path.join(ws, "footage", relative)), exist_ok=True)
        os.symlink(outside, os.path.join(ws, "footage", relative))

    def test_clip_linked_outside_footage(self):
        for stage in ("03_storyboard", "04_assemble"):
            with self.subTest(stage=stage):
                ws = video_workspace()
                self.outside_link(ws, "day/out.mp4")
                write_run(ws, shots=shots_text([("s01", "day/a.mp4", "1.0", "150", "0.5", "-", "a"),
                                                ("s02", "day/out.mp4", "0", "150", "1", "-", "b")]))
                self.assertEqual(run_check(ws, stage)[0::2],
                                 (1, "shots.md: s02: the clip day/out.mp4 is not in footage/"))

    def test_sound_linked_outside_footage(self):
        for stage in ("01_brief", "04_assemble"):
            with self.subTest(stage=stage):
                ws = video_workspace()
                self.outside_link(ws, "music/out.wav")
                write_run(ws, brief=brief_text(sound="music/out.wav"))
                self.assertEqual(run_check(ws, stage)[0::2], (1, "brief.md: sound music/out.wav is not in footage/"))

    def test_footage_with_only_a_dangling_link_or_folders(self):
        for what in ("dangling", "folders"):
            with self.subTest(what=what):
                ws = video_workspace(clips=False)
                if what == "dangling":
                    if os.name == "nt":
                        continue
                    os.symlink(os.path.join(os.path.realpath(make_tmp()), "gone.mp4"),
                               os.path.join(ws, "footage", "gone.mp4"))
                else:
                    os.makedirs(os.path.join(ws, "footage", "day", "empty"))
                self.assertEqual(run_check(ws, "01_brief"), (1, "footage: 0 files", "footage/ holds no clips"))

    def test_storyboard_commented_figure_is_no_picture(self):
        ws = video_workspace()
        make_sheet(ws)
        sheet = os.path.join(ws, STORY, "sheet.html")
        page = read_bytes(sheet).decode()
        start = page.index('<figure id="s03">')
        end = page.index("</figure>", start) + len("</figure>")
        replace(sheet, page[:start] + "<!-- " + page[start:end] + " -->" + page[end:])
        self.assertEqual(run_check(ws, "03_storyboard")[0::2], (1, "sheet.html has no picture for s03"))

    def test_unreadable_version_is_missing(self):
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self.skipTest("requires POSIX non-root chmod(0)")
        for mode, stage, name in (("draft", "04_assemble", "draft v1: renders/%s/%s-draft-v1.mp4"),
                                  ("full", "05_render", "render v1: renders/%s/%s-v1.mp4")):
            with self.subTest(stage=stage):
                ws = video_workspace()
                render(ws, mode)
                path = os.path.join(ws, "renders", RUN, (RUN + "-draft-v1.mp4") if mode == "draft" else RUN + "-v1.mp4")
                os.chmod(path, 0)
                self.assertEqual(run_check(ws, stage)[0::2], (1, (name + " is missing") % (RUN, RUN)))

    def test_assemble_clip_without_stream_duration(self):
        for frames, code, last in ((1000, 0, None), (618, 1, "s04: asks 4.80 s of day/c d.mp4 from 10.00 s, but the "
                                                              "clip ends at 12.36 s")):
            with self.subTest(frames=frames):
                ws = video_workspace()
                put(os.path.join(ws, "footage", "day", "c d.mp4"),
                    fake_media("mp4", fps="50/1", frames=frames, container_start=1.5))
                write_run(ws, shots=shots_text([("s01", "day/a.mp4", "1.0", "100", "0.5", "-", "a"),
                                                ("s02", "day/b.mp4", "0", "80", "1", "-", "b"),
                                                ("s04", "day/c d.mp4", "10", "120", "1", "-", "c")]))
                if code == 0:
                    render(ws, "draft")
                    self.assertEqual(run_check(ws, "04_assemble")[0::2],
                                     (0, "assemble: draft v1, 3 shots from 3 clips, 300 frames at 25 fps"))
                else:
                    self.assertEqual(run_check(ws, "04_assemble")[0::2], (1, last))


class NotAFileTest(TmpCase):
    def test_version_not_a_regular_file_is_missing(self):
        kinds = ["folder"] + (["fifo"] if hasattr(os, "mkfifo") else [])
        for mode, stage, name in (("draft", "04_assemble", "draft v1: renders/%s/%s-draft-v1.mp4" % (RUN, RUN)),
                                  ("full", "05_render", "render v1: renders/%s/%s-v1.mp4" % (RUN, RUN))):
            for kind in kinds:
                with self.subTest(stage=stage, kind=kind):
                    ws = video_workspace()
                    render(ws, mode)
                    path = os.path.join(ws, name.split(": ", 1)[1])
                    os.chmod(path, 0o644)
                    os.remove(path)
                    if kind == "folder":
                        os.makedirs(path)
                    else:
                        os.mkfifo(path)
                    self.assertEqual(run_check(ws, stage)[0::2], (1, name + " is missing"))


def readers_text(path):
    """The lines from # readers: begin to # readers: end of a script, both included."""
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    begin = lines.index("# readers: begin")
    return "\n".join(lines[begin:lines.index("# readers: end") + 1])
