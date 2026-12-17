import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unittest

from helpers import PLUGIN, TmpCase, make_tmp, media_argv
from test_photo_tools import RUN as PHOTO_RUN, brief_text as photo_brief, edits_text, photo_workspace, thumb_names
from test_photo_tools import write_run as write_photo_run
from test_video_tools import brief_text, put, shots_text, video_workspace, write_run

TOOLS = ("ffmpeg", "ffprobe", "exiftool")


def real_clip(path, rate, seconds, size="320x180", sound=False):
    """A real test clip: lavfi testsrc2 at rate for seconds, with a 440 Hz tone when sound."""
    argv = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n",
            "-f", "lavfi", "-i", "testsrc2=size=%s:rate=%s" % (size, rate)]
    if sound:
        argv += ["-f", "lavfi", "-i", "sine=frequency=440"]
    argv += ["-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if sound:
        argv += ["-c:a", "aac"]
    subprocess.run(argv + [path], check=True, capture_output=True)
    return path


def real_jpeg(path, width, height, tags):
    """A real grey JPEG of width by height with the EXIF tags given (numeric values, as exiftool -n)."""
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n", "-f", "lavfi",
                    "-i", "color=c=gray:size=%dx%d" % (width, height), "-frames:v", "1", path],
                   check=True, capture_output=True)
    if tags:
        subprocess.run(["exiftool", "-q", "-overwrite_original", "-n"]
                       + ["-%s=%s" % (name, value) for name, value in sorted(tags.items())] + [path],
                       check=True, capture_output=True)
    return path


class RealMediaCase(TmpCase):
    """Runs only where ffmpeg, ffprobe and exiftool are on PATH; fails without them when WERK_REAL_MEDIA is set."""

    @classmethod
    def setUpClass(cls):
        missing = [name for name in TOOLS if shutil.which(name) is None]
        if missing and os.environ.get("WERK_REAL_MEDIA"):
            raise AssertionError("WERK_REAL_MEDIA is set but these are missing: " + ", ".join(missing))
        if missing:
            raise unittest.SkipTest("not on PATH: " + ", ".join(missing))

    def setUp(self):
        self.dir = os.path.join(os.path.realpath(make_tmp()), "real media")
        os.makedirs(self.dir)

    def probe(self, path):
        result = subprocess.run(media_argv("probe", src=path), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def run_form(self, name, **values):
        return subprocess.run(media_argv(name, **values), capture_output=True, text=True)


class RealToolsTest(RealMediaCase):
    def test_real_tools_answer_as_measured(self):
        clip = real_clip(os.path.join(self.dir, "a clip.mp4"), 50, 2)
        video = self.probe(clip)["streams"][0]
        self.assertEqual((video["r_frame_rate"], video["nb_frames"]), ("50/1", "100"))
        self.assertIn("avg_frame_rate", video)
        with open(clip, "rb") as handle:
            before = handle.read()
        result = self.run_form("frame", at="0.5", src=clip, filters="scale=320:-2", out=clip)
        self.assertIn("already exists", result.stderr.lower())
        with open(clip, "rb") as handle:
            self.assertEqual(handle.read(), before)
        big = real_jpeg(os.path.join(self.dir, "big.jpg"), 6000, 4000, {"Orientation": 6})
        read = subprocess.run(["exiftool", "-json", "-n", "-Orientation", big], capture_output=True, text=True)
        self.assertEqual(json.loads(read.stdout)[0].get("Orientation"), 6)
        out = os.path.join(self.dir, "small.jpg")
        result = self.run_form("still", src=big, quality="2", out=out,
                               filters="scale=w=2048:h=2048:force_original_aspect_ratio=decrease")
        self.assertEqual(result.stderr, "")
        stream = self.probe(out)["streams"][0]
        self.assertEqual((stream["width"], stream["height"]), (2048, 1365))
        outside = os.path.join(self.dir, "outside.jpg")
        result = self.run_form("still", src=big, quality="2", out=outside,
                               filters="crop=7000:10:0:0:exact=1,scale=w=2048:h=2048:force_original_aspect_ratio=decrease")
        self.assertTrue(not os.path.exists(outside) or os.path.getsize(outside) == 0)
        self.assertIn("7000", result.stderr.lower())

    def test_every_ffmpeg_form_runs(self):
        source = real_clip(os.path.join(self.dir, "source.mp4"), 50, 2)
        sound = real_clip(os.path.join(self.dir, "tone.mp4"), 25, 3, sound=True)
        cuts = []
        for n, filters in enumerate(("setpts=2*PTS,fps=25",
                                     "setpts=2*PTS,fps=25,scale=640:360:force_original_aspect_ratio=decrease,"
                                     "pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1")):
            cuts.append(os.path.join(self.dir, "cut %d.mp4" % n))
            result = self.run_form("cut", start="0.000", src=source, filters=filters, frames="40", out=cuts[-1])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.probe(cuts[-1])["streams"][0]["nb_frames"], "40")
        listing = os.path.join(self.dir, "list.txt")
        with open(listing, "w", encoding="utf-8") as handle:
            handle.write("file '%s'\nfile '%s'\n" % (cuts[0], cuts[0]))
        joined = os.path.join(self.dir, "joined.mp4")
        self.assertEqual(self.run_form("concat", list=listing, out=joined).returncode, 0)
        self.assertEqual(self.probe(joined)["streams"][0]["nb_frames"], "80")
        target = "loudnorm=I=-14:TP=-2.5:LRA=11"
        first = self.run_form("loudnorm", sound=sound, filters="apad,atrim=0:3.2,%s:print_format=json" % target)
        self.assertEqual(first.returncode, 0, first.stderr)
        measured = json.loads(first.stderr[first.stderr.rindex("{"):first.stderr.rindex("}") + 1])
        filters = "apad,atrim=0:3.2,%s:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true" % (
            target, measured["input_i"], measured["input_tp"], measured["input_lra"],
            measured["input_thresh"], measured["target_offset"])
        loud = os.path.join(self.dir, "loud.mp4")
        result = self.run_form("sound", video=joined, sound=sound, filters=filters, frames="80", out=loud)
        self.assertEqual(result.returncode, 0, result.stderr)
        streams = self.probe(loud)["streams"]
        self.assertEqual([s["codec_type"] for s in streams], ["video", "audio"])
        self.assertEqual(streams[0]["nb_frames"], "80")
        summary = self.run_form("ebur128", src=loud).stderr
        self.assertRegex(summary, re.compile(r"^    I: +-1[0-9]\.[0-9] LUFS$", re.M))
        self.assertRegex(summary, re.compile(r"^    Peak: +-?[0-9.]+ dBFS$", re.M))
        self.assertEqual(self.run_form("decode", src=loud).returncode, 0)
        frame = os.path.join(self.dir, "frame.jpg")
        self.assertEqual(self.run_form("frame", at="0.5", src=loud, filters="scale=320:-2", out=frame).returncode, 0)
        stream = self.probe(frame)["streams"][0]
        self.assertEqual((stream["width"], stream["height"]), (320, 180))
        strip = os.path.join(self.dir, "strip.jpg")
        result = self.run_form("strip", a=frame, b=frame, c=frame, out=strip)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        stream = self.probe(strip)["streams"][0]
        self.assertEqual((stream["codec_name"], stream["width"], stream["height"]), ("mjpeg", 960, 180))
        text = os.path.join(self.dir, "text.jpg")
        with open(text, "w", encoding="utf-8") as handle:
            handle.write("not a picture\n")
        bad = os.path.join(self.dir, "bad.jpg")
        result = self.run_form("strip", a=frame, b=text, c=frame, out=bad)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(os.path.exists(bad))
        past = os.path.join(self.dir, "past.jpg")
        self.run_form("frame", at="9", src=loud, filters="scale=320:-2", out=past)
        self.assertFalse(os.path.exists(past))


class RealVideoKitTest(RealMediaCase):
    """The video kit's scripts on real media: workspace copies, real ffmpeg and ffprobe."""

    def workspace(self, seconds, shots, sound="silent", clip_rate=25, clip_seconds=4):
        ws = video_workspace(clips=False)
        specs = os.path.join(ws, "_shared", "platform-specs.md")
        with open(specs, encoding="utf-8") as handle:
            text = handle.read()
        os.chmod(specs, 0o644)
        put(specs, text.replace("| tall-hd |", "| tiny | 320 | 180 | 25 | 60 | -14 | -1 |\n| tall-hd |", 1))
        os.makedirs(os.path.join(ws, "footage", "day"))
        real_clip(os.path.join(ws, "footage", "day", "a clip.mp4"), clip_rate, clip_seconds)
        write_run(ws, brief=brief_text(platform="tiny", seconds=seconds, sound=sound), shots=shots_text(shots))
        return ws

    def tool(self, ws, script, *args):
        result = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", script)] + list(args), cwd=ws,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def check(self, ws, stage, run):
        """(exit code, last line) of the kit's check script for stage, run as ws check runs it."""
        folder = os.path.join(ws, "stages", stage, "output", run)
        result = subprocess.run([sys.executable, "-I", os.path.join(PLUGIN, "kits", "video", "checks", stage + ".py"),
                                 ws, folder], cwd=ws, capture_output=True, text=True)
        self.assertEqual(result.stderr, "")
        return result.returncode, result.stdout.splitlines()[-1]

    def test_real_slow_motion_cut_is_exact(self):
        source = real_clip(os.path.join(self.dir, "fast.mp4"), 50, 4)
        out = os.path.join(self.dir, "slow.mp4")
        result = self.run_form("cut", start="0.0", src=source, filters="setpts=2*PTS,fps=25", frames="50", out=out)
        self.assertEqual(result.returncode, 0, result.stderr)
        counted = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-print_format", "json", "-show_streams",
                                  "-show_format", out], capture_output=True, text=True)
        data = json.loads(counted.stdout)
        self.assertEqual(data["streams"][0]["nb_read_frames"], "50")
        self.assertAlmostEqual(float(data["format"]["duration"]), 2.0, places=2)

    def test_real_render_with_sound_meets_target(self):
        shot = [("s01", "day/a clip.mp4", "0", "75", "1", "-", "all of it")]
        ws = self.workspace("3", shot, sound="music/tone.wav")
        music = os.path.join(ws, "footage", "music")
        os.makedirs(music)
        for name, source in (("tone.wav", "sine=frequency=440:duration=3"),
                             ("noise.wav", "anoisesrc=color=pink:amplitude=1:duration=3")):
            subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n", "-f", "lavfi", "-i", source,
                            os.path.join(music, name)], check=True, capture_output=True)
        write_run(ws, run="noise", brief=brief_text(platform="tiny", seconds="3", sound="music/noise.wav"),
                  shots=shots_text(shot))
        for run in ("trip", "noise"):
            with self.subTest(run=run):
                out = self.tool(ws, "render.py", "full", run)
                self.assertEqual(out, "renders/%s/%s-v1.mp4: 75 frames, 320 by 180, 25 fps\n" % (run, run))
                path = os.path.join(ws, "renders", run, "%s-v1.mp4" % run)
                streams = self.probe(path)["streams"]
                self.assertEqual([s["codec_type"] for s in streams], ["video", "audio"])
                self.assertEqual((streams[0]["width"], streams[0]["height"], streams[0]["nb_frames"],
                                  streams[0]["r_frame_rate"]), (320, 180, "75", "25/1"))
                self.assertEqual(streams[1]["sample_rate"], "48000")
                code, last = self.check(ws, "05_render", run)
                self.assertEqual(code, 0, last)
                self.assertRegex(last, r"^render: v1, renders/%s/%s-v1\.mp4, 320 by 180, 25 fps, 75 frames, "
                                       r"-?[0-9.]+ LUFS, peak -?[0-9.]+$" % (run, run))

    def test_real_render_takes_the_first_of_two_sound_tracks(self):
        # Track 1 is a mono tone, track 2 stereo silence (the stream ffmpeg would pick by itself): the render holds
        # one sound stream at the row's loudness, which silence cannot reach, and the 05 check passes it.
        shot = [("s01", "day/a clip.mp4", "0", "75", "1", "-", "all of it")]
        ws = self.workspace("3", shot, sound="music/two.m4a")
        music = os.path.join(ws, "footage", "music")
        os.makedirs(music)
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", "-t", "3",
                        "-map", "0", "-map", "1", "-c:a", "aac", os.path.join(music, "two.m4a")],
                       check=True, capture_output=True)
        self.assertEqual([s["codec_type"] for s in self.probe(os.path.join(music, "two.m4a"))["streams"]],
                         ["audio", "audio"])
        self.assertEqual(self.tool(ws, "render.py", "full", "trip"),
                         "renders/trip/trip-v1.mp4: 75 frames, 320 by 180, 25 fps\n")
        path = os.path.join(ws, "renders", "trip", "trip-v1.mp4")
        self.assertEqual([s["codec_type"] for s in self.probe(path)["streams"]], ["video", "audio"])
        summary = self.run_form("ebur128", src=path).stderr
        loudness = float(re.findall(r"^\s*I:\s+(-?[0-9.]+) LUFS", summary, re.M)[-1])
        self.assertLessEqual(abs(loudness - -14), 1)
        code, last = self.check(ws, "05_render", "trip")
        self.assertEqual(code, 0, last)
        self.assertTrue(last.startswith("render: v1, renders/trip/trip-v1.mp4, 320 by 180, 25 fps, 75 frames, "), last)

    def test_real_render_decodes_cleanly(self):
        shots = [("s01", "day/a clip.mp4", "0.5", "25", "0.5", "-", "slow"),
                 ("s02", "day/a clip.mp4", "1", "25", "1", "blend", "blended")]
        ws = self.workspace("2", shots, clip_rate=50)
        out = self.tool(ws, "render.py", "draft", "trip")
        self.assertEqual(out, "renders/trip/trip-draft-v1.mp4: 50 frames, 640 by 360, 25 fps\n")
        path = os.path.join(ws, "renders", "trip", "trip-draft-v1.mp4")
        streams = self.probe(path)["streams"]
        self.assertEqual([s["codec_type"] for s in streams], ["video"])
        self.assertEqual((streams[0]["width"], streams[0]["height"], streams[0]["nb_frames"]), (640, 360, "50"))
        result = self.run_form("decode", src=path)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.check(ws, "04_assemble", "trip"),
                         (0, "assemble: draft v1, 2 shots from 1 clip, 50 frames at 25 fps"))

    def test_real_short_blend_cut_stops(self):
        shots = [("s01", "day/a clip.mp4", "0", "50", "1", "blend", "too long")]
        ws = self.workspace("2", shots, clip_seconds=1)
        result = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", "render.py"), "draft", "trip"],
                                cwd=ws, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertRegex(result.stderr, r"^s01: the cut of day/a clip\.mp4 has [0-9]+ frames, not 50\. Why: ")
        self.assertFalse(os.path.exists(os.path.join(ws, "renders", "trip")))

    def test_real_survey(self):
        ws = self.workspace("3", [("s01", "day/a clip.mp4", "0", "75", "1", "-", "all")])
        real_clip(os.path.join(ws, "footage", "day", "b.mp4"), 50, 2, size="640x360", sound=True)
        self.assertEqual(self.tool(ws, "clips.py", "trip"), "renders/trip/clips-v1/: 2 clips, 0 sounds\n")
        folder = os.path.join(ws, "renders", "trip", "clips-v1")
        with open(os.path.join(folder, "clips.tsv"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertEqual(lines[0], "# footage/: 2 clips, 0 sounds, 0 other files skipped")
        self.assertEqual(len(lines), 3)
        for line, ident, name in zip(lines[1:], ("c001", "c002"), ("a clip.mp4", "b.mp4")):
            data = self.probe(os.path.join(ws, "footage", "day", name))
            video = [s for s in data["streams"] if s["codec_type"] == "video"][0]
            rate = video["avg_frame_rate"] if video["avg_frame_rate"] != "0/0" else video["r_frame_rate"]
            sound = "audio" if any(s["codec_type"] == "audio" for s in data["streams"]) else "silent"
            self.assertEqual(line.split("\t"), [ident, "clip", "day/" + name, "%.2f" % float(video["duration"]), rate,
                                                "%dx%d" % (video["width"], video["height"]), sound])
            path = os.path.join(folder, ident + ".jpg")
            with open(path, "rb") as handle:
                self.assertEqual(handle.read(3), b"\xff\xd8\xff")
            stream = self.probe(path)["streams"][0]
            self.assertEqual((stream["codec_name"], stream["width"]), ("mjpeg", 960))

    def test_real_survey_of_short_clips(self):
        ws = self.workspace("3", [("s01", "day/a clip.mp4", "0", "75", "1", "-", "all")])
        os.remove(os.path.join(ws, "footage", "day", "a clip.mp4"))
        for frames in (1, 3, 9):
            subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n", "-f", "lavfi", "-i",
                            "testsrc2=size=320x180:rate=25", "-frames:v", str(frames), "-c:v", "libx264", "-pix_fmt",
                            "yuv420p", os.path.join(ws, "footage", "day", "f%d.mp4" % frames)],
                           check=True, capture_output=True)
        self.assertEqual(self.tool(ws, "clips.py", "trip"), "renders/trip/clips-v1/: 3 clips, 0 sounds\n")
        folder = os.path.join(ws, "renders", "trip", "clips-v1")
        for ident, width in (("c001", 320), ("c002", 960), ("c003", 960)):
            path = os.path.join(folder, ident + ".jpg")
            with open(path, "rb") as handle:
                self.assertEqual(handle.read(3), b"\xff\xd8\xff")
            stream = self.probe(path)["streams"][0]
            self.assertEqual((stream["codec_name"], stream["width"]), ("mjpeg", width))

    def test_real_seek_lands_on_each_frame(self):
        ws = self.workspace("3", [("s01", "day/a clip.mp4", "0", "75", "1", "-", "all")])
        os.remove(os.path.join(ws, "footage", "day", "a clip.mp4"))
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n", "-f", "lavfi", "-i",
                        "testsrc2=size=320x180:rate=30", "-frames:v", "9", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        os.path.join(ws, "footage", "day", "nine.mp4")], check=True, capture_output=True)
        wrapper = os.path.join(self.dir, "logged bin")
        os.makedirs(wrapper)
        log = os.path.join(self.dir, "ffmpeg.log")
        if os.name == "nt":
            py = os.path.join(wrapper, "log_ffmpeg.py")
            with open(py, "w", encoding="utf-8") as handle:
                handle.write("import subprocess, sys\n"
                             "with open(%r, 'a', encoding='utf-8') as f:\n"
                             "    for a in sys.argv[1:]: f.write(a + '\\n')\n"
                             "sys.exit(subprocess.call([%r] + sys.argv[1:]))\n" % (log, shutil.which("ffmpeg")))
            with open(os.path.join(wrapper, "ffmpeg.cmd"), "w", encoding="utf-8", newline="\r\n") as handle:
                handle.write('@echo off\n"%s" -I "%s" %%*\n' % (sys.executable, py))
        else:
            with open(os.path.join(wrapper, "ffmpeg"), "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\nfor arg in \"$@\"; do printf '%%s\\n' \"$arg\"; done >> %s\nexec %s \"$@\"\n"
                             % (shlex.quote(log), shlex.quote(shutil.which("ffmpeg"))))
            os.chmod(os.path.join(wrapper, "ffmpeg"), 0o755)
        result = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", "clips.py"), "trip"], cwd=ws,
                                capture_output=True, text=True,
                                env=dict(os.environ, PATH=wrapper + os.pathsep + os.environ.get("PATH", "")))
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(log, encoding="utf-8") as handle:
            words = handle.read().splitlines()
        self.assertEqual([words[n + 1] for n, word in enumerate(words) if word == "-ss"], ["0.0", "0.133333", "0.266666"])
        strip = os.path.join(ws, "renders", "trip", "clips-v1", "c001.jpg")
        parts = []
        for n in range(3):
            part = os.path.join(self.dir, "part %d.png" % n)
            subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n", "-i", strip, "-vf",
                            "crop=320:ih:%d:0" % (320 * n), part], check=True, capture_output=True)
            with open(part, "rb") as handle:
                parts.append(handle.read())
        self.assertEqual(len(set(parts)), 3)

    def test_real_frames_and_sheet(self):
        shots = [("s01", "day/a clip.mp4", "0", "25", "1", "-", "first"),
                 ("s02", "day/a clip.mp4", "1.5", "50", "1", "-", "second")]
        ws = self.workspace("3", shots)
        story = "stages/03_storyboard/output/trip"
        self.assertEqual(self.tool(ws, "frames.py", "trip"), "%s/sheet.tsv: 2 frames\n" % story)
        for ident in ("s01", "s02"):
            path = os.path.join(ws, story, "frames", ident + ".jpg")
            with open(path, "rb") as handle:
                self.assertEqual(handle.read(3), b"\xff\xd8\xff")
            stream = self.probe(path)["streams"][0]
            self.assertEqual((stream["codec_name"], stream["width"], stream["height"]), ("mjpeg", 320, 180))
        out = self.tool(ws, "contact.py", story + "/sheet.tsv", story + "/sheet.html")
        self.assertEqual(out, "%s/sheet.html: 2 pictures\n" % story)
        with open(os.path.join(ws, story, "sheet.html"), encoding="utf-8") as handle:
            page = handle.read()
        self.assertIn('<figure id="s02">', page)
        self.assertIn('src="frames/s01.jpg"', page)

    def test_real_frames_of_short_shots(self):
        # s01 is one frame; s02 is one frame that ends on the clip's last frame (3.96 s of a 4 s clip at 25 fps).
        # The middle of each lies past its only frame, where a seek gives nothing: frames.py takes the first.
        shots = [("s01", "day/a clip.mp4", "0", "1", "1", "-", "one frame"),
                 ("s02", "day/a clip.mp4", "3.96", "1", "1", "-", "the last frame"),
                 ("s03", "day/a clip.mp4", "1", "73", "1", "-", "the rest")]
        ws = self.workspace("3", shots)
        story = "stages/03_storyboard/output/trip"
        self.assertEqual(self.tool(ws, "frames.py", "trip"), "%s/sheet.tsv: 3 frames\n" % story)
        pictures = []
        for ident in ("s01", "s02", "s03"):
            path = os.path.join(ws, story, "frames", ident + ".jpg")
            with open(path, "rb") as handle:
                data = handle.read()
            self.assertEqual(data[:3], b"\xff\xd8\xff")
            stream = self.probe(path)["streams"][0]
            self.assertEqual((stream["codec_name"], stream["width"], stream["height"]), ("mjpeg", 320, 180))
            pictures.append(data)
        self.assertEqual(len(set(pictures)), 3)
        self.tool(ws, "contact.py", story + "/sheet.tsv", story + "/sheet.html")
        self.assertEqual(self.check(ws, "03_storyboard", "trip"),
                         (4, "storyboard: 3 shots, 75 frames; the person decides on the contact sheet"))


class RealPhotoKitTest(RealMediaCase):
    """The photo kit's scripts on real media: workspace copies, real ffmpeg and exiftool."""

    def tool(self, ws, script, code=0):
        result = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", script), PHOTO_RUN], cwd=ws,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def tags(self, path, *names):
        read = subprocess.run(["exiftool", "-json", "-n"] + ["-" + name for name in names] + [path],
                              capture_output=True, text=True)
        return json.loads(read.stdout)[0]

    def test_real_rotated_export(self):
        ws = photo_workspace(originals=False)
        original = real_jpeg(os.path.join(ws, "originals", "a.jpg"), 6000, 4000,
                             {"Orientation": 6, "GPSLatitude": 38.7, "GPSLatitudeRef": "N", "GPSLongitude": 9.1,
                              "GPSLongitudeRef": "W", "Artist": "The owner"})
        self.tool(ws, "ingest.py")
        self.tool(ws, "thumbs.py")
        thumb = self.probe(os.path.join(ws, "renders", PHOTO_RUN, "thumbs", thumb_names(ws)["p0001"]))["streams"][0]
        self.assertEqual((thumb["width"], thumb["height"]), (213, 320))
        self.assertEqual(self.tool(ws, "export.py").stdout, "exports/%s: 1 picture, v1, web\n" % PHOTO_RUN)
        out = os.path.join(ws, "exports", PHOTO_RUN, "p0001-v1.jpg")
        stream = self.probe(out)["streams"][0]
        self.assertEqual((stream["width"], stream["height"]), (1365, 2048))
        tags = self.tags(out, "Artist", "GPSLatitude", "GPSLongitude", "Orientation", "FileType")
        self.assertEqual(tags.get("Artist"), "The owner")
        self.assertEqual(tags.get("FileType"), "JPEG")
        for gone in ("GPSLatitude", "GPSLongitude", "Orientation"):
            self.assertNotIn(gone, tags)
        self.assertEqual(self.tags(original, "Orientation", "GPSLatitude")["Orientation"], 6)

    def test_real_gps_group(self):
        path = real_jpeg(os.path.join(make_tmp(), "a.jpg"), 60, 40,
                         {"GPSLatitude": 38.7, "GPSLatitudeRef": "N", "GPSAltitude": 12, "Artist": "The owner"})
        tags = self.tags(path, "ImageWidth", "gps:all")
        self.assertEqual(tags["ImageWidth"], 60)
        self.assertEqual((tags["GPSLatitude"], tags["GPSAltitude"]), (38.7, 12))
        self.assertNotIn("Artist", tags)
        self.assertFalse([key for key in tags if ":" in key], tags)

    def test_real_odd_crop_is_exact(self):
        ws = photo_workspace(originals=False)
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n", "-f", "lavfi", "-i",
                        "testsrc2=size=42x38", "-frames:v", "1", "-pix_fmt", "yuvj420p",
                        os.path.join(ws, "originals", "a.jpg")], check=True, capture_output=True)
        self.tool(ws, "ingest.py")
        write_photo_run(ws, brief=photo_brief(export="full"), edits=edits_text([("p0001", "crop 11x3+3+3", "-")]))
        self.tool(ws, "export.py")
        stream = self.probe(os.path.join(ws, "exports", PHOTO_RUN, "p0001-v1.jpg"))["streams"][0]
        self.assertEqual((stream["width"], stream["height"]), (11, 3))

    def test_real_text_named_jpg_refused(self):
        ws = photo_workspace(originals=False)
        real_jpeg(os.path.join(ws, "originals", "a.jpg"), 600, 400, {})
        self.tool(ws, "ingest.py")
        edited = os.path.join(ws, "edited", PHOTO_RUN, "p0001.jpg")
        os.makedirs(os.path.dirname(edited))
        with open(edited, "w", encoding="utf-8") as handle:
            handle.write("not a picture\n")
        self.assertEqual(self.tags(edited, "FileType")["FileType"], "TXT")
        write_photo_run(ws, edits=edits_text([("p0001", "edited", "edited/%s/p0001.jpg" % PHOTO_RUN)]))
        result = self.tool(ws, "export.py", code=1)
        self.assertTrue(result.stderr.startswith("edited/%s/p0001.jpg is not a JPEG, PNG or TIFF. Why: " % PHOTO_RUN),
                        result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, "exports")))
        with open(edited, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "not a picture\n")


if __name__ == "__main__":
    unittest.main()
