"""clips.py, the footage survey of the video kit, run as the workspace copy in _tools/ with the fake ffmpeg and
ffprobe first on PATH."""
import os
import shutil
import signal
import subprocess
import sys
import time

from helpers import LAYOUTS, TmpCase, fake_media, fake_media_tools, make_dir_link, make_tmp
from test_video_tools import RUN, footage_destination, link_into, second_protected, logged, media_info, put, read_bytes, run_tool, scratch_files, video_workspace

SURVEY = os.path.join("renders", RUN, "clips-v1")


def survey_workspace(layout="root"):
    """A video workspace whose footage/ holds three clips in two folders, one sound, one text file and a
    hidden file."""
    ws = video_workspace(layout, clips=False)
    footage = os.path.join(ws, "footage")
    put(os.path.join(footage, "day", "b.mp4"), fake_media("mp4", width=1920, height=1080, fps="25/1", frames=1000))
    put(os.path.join(footage, "day", "a clip.mp4"), fake_media("mp4", width=3840, height=2160, fps="30000/1001",
                                                               frames=300, audio={"loudness": -20, "peak": -3}))
    put(os.path.join(footage, "night", "c.mp4"), fake_media("mp4", width=1280, height=720, fps="50/1", frames=100,
                                                            avg_fps="0/0"))
    put(os.path.join(footage, "music", "tone.wav"), fake_media("wav", seconds=12.5,
                                                               audio={"loudness": -20, "peak": -3}))
    put(os.path.join(footage, "notes.txt"), "words\n")
    put(os.path.join(footage, ".hidden.mp4"), fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
    return ws


def survey(ws, *args, env=None, tools=None):
    return run_tool(ws, "clips.py", [RUN] + list(args), env=env, tools=tools)


def text_of(ws, *parts):
    with open(os.path.join(ws, *parts), encoding="utf-8") as handle:
        return handle.read()


def tools_without(program):
    """A fresh folder of fakes with program removed."""
    tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
    os.remove(os.path.join(tools, program + (".cmd" if os.name == "nt" else "")))
    return tools


def first_sentence(stderr):
    return stderr.split(". Why: ", 1)[0]


class SurveyTest(TmpCase):
    def test_survey_lists_clips_and_sounds(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = survey_workspace(layout)
                result = survey(ws)
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertEqual(result.stdout, "renders/%s/clips-v1/: 3 clips, 1 sound\n" % RUN)
                self.assertEqual(text_of(ws, SURVEY, "clips.tsv"), (
                    "# footage/: 3 clips, 1 sounds, 1 other files skipped\n"
                    "c001\tclip\tday/a clip.mp4\t10.01\t30000/1001\t3840x2160\taudio\n"
                    "c002\tclip\tday/b.mp4\t40.00\t25/1\t1920x1080\tsilent\n"
                    "c003\tclip\tnight/c.mp4\t2.00\t50/1\t1280x720\tsilent\n"
                    "a001\tsound\tmusic/tone.wav\t12.50\t-\t-\taudio\n"))
                self.assertEqual(scratch_files(ws), [])

    def test_strip_per_clip_and_sheet(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = survey_workspace(layout)
                log = os.path.join(make_tmp(), "calls.log")
                result = survey(ws, env={"FAKE_MEDIA_LOG": log})
                self.assertEqual(result.returncode, 0, result.stderr)
                folder = os.path.join(ws, SURVEY)
                self.assertEqual(sorted(os.listdir(folder)),
                                 ["c001.jpg", "c002.jpg", "c003.jpg", "clips.tsv", "sheet.tsv"])
                for ident in ("c001", "c002", "c003"):
                    picture = read_bytes(os.path.join(folder, ident + ".jpg"))
                    self.assertTrue(picture.startswith(b"\xff\xd8\xff"))
                    self.assertEqual(media_info(os.path.join(folder, ident + ".jpg"))["width"], 960)
                calls = logged(log)
                b = os.path.join(ws, "footage", "day", "b.mp4")
                self.assertEqual([call[call.index("-ss") + 1] for call in calls
                                  if call[0] == "ffmpeg" and b in call], ["4.0", "20.0", "36.0"])
                strips = [call for call in calls if "-filter_complex" in call]
                self.assertEqual(len(strips), 3)
                self.assertEqual(strips[0][strips[0].index("-filter_complex") + 1], "hstack=inputs=3")
                shown_survey = SURVEY.replace(os.sep, "/")
                self.assertEqual(text_of(ws, SURVEY, "sheet.tsv"), (
                    "# clips of footage/\n"
                    "c001\t%s/c001.jpg\tday/a clip.mp4, 10.01 s, 30000/1001 fps, 3840x2160, audio\n"
                    "c002\t%s/c002.jpg\tday/b.mp4, 40.00 s, 25/1 fps, 1920x1080, silent\n"
                    "c003\t%s/c003.jpg\tnight/c.mp4, 2.00 s, 50/1 fps, 1280x720, silent\n"
                    % (shown_survey, shown_survey, shown_survey)))
                page = os.path.join(SURVEY, "clips.html")
                result = run_tool(ws, "contact.py", [os.path.join(SURVEY, "sheet.tsv"), page])
                self.assertEqual(result.returncode, 0, result.stderr)
                html = text_of(ws, page)
                self.assertEqual(html.count("<figure "), 3)
                self.assertIn('<figure id="c003">', html)
                self.assertIn('src="c001.jpg"', html)

    def test_second_survey_is_v2_and_v1_unchanged(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                self.second_survey(survey_workspace(layout))

    def second_survey(self, ws):
        self.assertEqual(survey(ws).returncode, 0)
        first = os.path.join(ws, SURVEY)
        before = {name: (read_bytes(os.path.join(first, name)), os.stat(os.path.join(first, name)).st_mtime_ns)
                  for name in os.listdir(first)}
        time.sleep(0.05)
        put(os.path.join(ws, "footage", "night", "d.mp4"), fake_media("mp4", width=640, height=360, fps="25/1",
                                                                      frames=50))
        result = survey(ws)
        self.assertEqual((result.returncode, result.stdout), (0, "renders/%s/clips-v2/: 4 clips, 1 sound\n" % RUN))
        self.assertEqual({name: (read_bytes(os.path.join(first, name)), os.stat(os.path.join(first, name)).st_mtime_ns)
                          for name in os.listdir(first)}, before)
        self.assertIn("\tnight/d.mp4\t", text_of(ws, "renders", RUN, "clips-v2", "clips.tsv"))
        self.assertIn("renders/%s/clips-v2/c004.jpg" % RUN, text_of(ws, "renders", RUN, "clips-v2", "sheet.tsv"))

    def test_folder_argument(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = survey_workspace(layout)
                result = survey(ws, "day")
                self.assertEqual((result.returncode, result.stdout),
                                 (0, "renders/%s/clips-v1/: 2 clips, 0 sounds\n" % RUN))
                tsv = text_of(ws, SURVEY, "clips.tsv")
                self.assertTrue(tsv.startswith("# footage/day: 2 clips, 0 sounds, 0 other files skipped\n"), tsv)
                self.assertIn("\tday/a clip.mp4\t", tsv)
                self.assertNotIn("night", tsv)
                self.assertTrue(text_of(ws, SURVEY, "sheet.tsv").startswith("# clips of footage/day\n"))
        ws = survey_workspace()
        outside = os.path.realpath(make_tmp())
        put(os.path.join(outside, "x.mp4"), fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        make_dir_link(outside, os.path.join(ws, "footage", "elsewhere"))
        for folder in (outside, "..", "day/../..", "elsewhere"):
            with self.subTest(folder=folder):
                result = survey(ws, folder)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(first_sentence(result.stderr), "%s is not in footage/" % folder)
                self.assertTrue(result.stderr.endswith("\n") and ". Next: " in result.stderr)
                self.assertFalse(os.path.exists(os.path.join(ws, "renders")))

    def test_refusals(self):
        ws = video_workspace(clips=False)
        os.rmdir(os.path.join(ws, "footage"))
        result = survey(ws)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(first_sentence(result.stderr), "footage/ is missing")
        os.makedirs(os.path.join(ws, "footage", "empty"))
        put(os.path.join(ws, "footage", "notes.txt"), "words\n")
        result = survey(ws)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(first_sentence(result.stderr), "footage/ holds no clip ffprobe can read")
        result = survey(ws, "empty")
        self.assertEqual(first_sentence(result.stderr), "footage/empty holds no clip ffprobe can read")
        for name, program in (("ffprobe missing", "ffprobe"), ("ffmpeg missing", "ffmpeg")):
            with self.subTest(row=name):
                ws = survey_workspace()
                tools = tools_without(program)
                result = survey(ws, tools=tools, env={"PATH": tools})
                self.assertEqual(result.returncode, 1)
                self.assertEqual(first_sentence(result.stderr), "%s was not found" % program)
                self.assertTrue(result.stderr.endswith(". Next: install ffmpeg with /werk:tools\n"), result.stderr)
                self.assertFalse(os.path.exists(os.path.join(ws, "renders")))
        ws = video_workspace(clips=False)
        clip = fake_media("mp4", width=64, height=36, fps="25/1", frames=10)
        for n in range(301):
            put(os.path.join(ws, "footage", "many", "c%03d.mp4" % n), clip)
        result = survey(ws, "many")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(first_sentence(result.stderr),
                         "footage/many holds 301 clips; name a folder under footage/ with 300 or fewer")
        self.assertFalse(os.path.exists(os.path.join(ws, "renders")))
        self.assertEqual(scratch_files(ws), [])

    def test_unreadable_file_is_skipped(self):
        ws = survey_workspace()
        put(os.path.join(ws, "footage", "day", "broken.mp4"), "not a video\n")
        result = survey(ws)
        self.assertEqual(result.returncode, 0, result.stderr)
        tsv = text_of(ws, SURVEY, "clips.tsv")
        self.assertTrue(tsv.startswith("# footage/: 3 clips, 1 sounds, 2 other files skipped\n"), tsv)
        self.assertNotIn("broken", tsv)

    def test_short_clip_gets_one_frame(self):
        ws = video_workspace(clips=False)
        put(os.path.join(ws, "footage", "blink.mp4"), fake_media("mp4", width=1920, height=1080, fps="25/1", frames=2))
        log = os.path.join(make_tmp(), "calls.log")
        result = survey(ws, env={"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [call for call in logged(log) if call[0] == "ffmpeg"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][calls[0].index("-ss") + 1], "0.04")
        self.assertEqual(media_info(os.path.join(ws, SURVEY, "c001.jpg"))["width"], 320)
        self.assertIn("c001\tclip\tblink.mp4\t0.08\t25/1\t1920x1080\tsilent\n", text_of(ws, SURVEY, "clips.tsv"))

    def test_sigterm_leaves_no_folder(self):
        if os.name == "nt":
            self.skipTest("POSIX SIGTERM handling")
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                self.sigterm(survey_workspace(layout))

    def sigterm(self, ws):
        tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
        env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""), FAKE_FFMPEG_SLEEP="30")
        process = subprocess.Popen([sys.executable, "-I", os.path.join(ws, "_tools", "clips.py"), RUN], cwd=ws,
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.time() + 30
        while not scratch_files(ws) and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(1.5)
        process.send_signal(signal.SIGTERM)
        _, err = process.communicate(timeout=20)
        self.assertEqual(process.returncode, 128 + signal.SIGTERM, err)
        self.assertEqual(err, "clips.py was stopped. Why: it got signal %d. Next: run it again\n" % signal.SIGTERM)
        self.assertFalse(os.path.exists(os.path.join(ws, SURVEY)))
        self.assertEqual(scratch_files(ws), [])

    def test_linked_footage_before_shots(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = video_workspace(layout, clips=False)
                os.rmdir(os.path.join(ws, "footage"))
                os.remove(os.path.join(ws, "stages", "03_storyboard", "output", RUN, "shots.md"))
                outside = os.path.join(os.path.realpath(make_tmp()), "the clips")
                put(os.path.join(outside, "day", "a.mp4"), fake_media("mp4", width=1920, height=1080, fps="25/1",
                                                                      frames=250))
                put(os.path.join(outside, "tone.wav"), fake_media("wav", seconds=3, audio={"loudness": -20,
                                                                                            "peak": -3}))
                make_dir_link(outside, os.path.join(ws, "footage"))
                result = survey(ws)
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertEqual(result.stdout, "renders/%s/clips-v1/: 1 clip, 1 sound\n" % RUN)
                self.assertEqual(text_of(ws, SURVEY, "clips.tsv"), (
                    "# footage/: 1 clips, 1 sounds, 0 other files skipped\n"
                    "c001\tclip\tday/a.mp4\t10.00\t25/1\t1920x1080\tsilent\n"
                    "a001\tsound\ttone.wav\t3.00\t-\t-\taudio\n"))
                self.assertEqual(media_info(os.path.join(ws, SURVEY, "c001.jpg"))["width"], 960)
                self.assertEqual(sorted(os.listdir(outside)), ["day", "tone.wav"])

    def test_frame_past_the_end_falls_back_to_the_first(self):
        ws = video_workspace(clips=False)
        put(os.path.join(ws, "footage", "a.mp4"), fake_media("mp4", width=1920, height=1080, fps="25/1", frames=10,
                                                             nb_frames=40))
        log = os.path.join(make_tmp(), "calls.log")
        result = survey(ws, env={"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call[call.index("-ss") + 1] for call in logged(log) if "-ss" in call],
                         ["0.16", "0.8", "0.0", "1.44", "0.0"])
        self.assertEqual(media_info(os.path.join(ws, SURVEY, "c001.jpg"))["width"], 960)

    def test_clip_with_no_frame_is_skipped(self):
        ws = video_workspace(clips=False)
        put(os.path.join(ws, "footage", "a.mp4"), fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        put(os.path.join(ws, "footage", "b.mp4"), fake_media("mp4", width=640, height=360, fps="25/1", frames=0,
                                                             nb_frames=5))
        result = survey(ws)
        self.assertEqual((result.returncode, result.stdout), (0, "renders/%s/clips-v1/: 1 clip, 0 sounds\n" % RUN),
                         result.stderr)
        tsv = text_of(ws, SURVEY, "clips.tsv")
        self.assertTrue(tsv.startswith("# footage/: 1 clips, 0 sounds, 1 other files skipped\nc001\tclip\ta.mp4\t"),
                        tsv)
        self.assertEqual(sorted(os.listdir(os.path.join(ws, SURVEY))), ["c001.jpg", "clips.tsv", "sheet.tsv"])
        put(os.path.join(ws, "footage", "a.mp4.gone"), b"")
        os.remove(os.path.join(ws, "footage", "a.mp4"))
        result = survey(ws)
        self.assertEqual(first_sentence(result.stderr), "footage/ holds no clip ffprobe can read")
        self.assertEqual(scratch_files(ws), [])

    def test_destination_inside_footage_refused(self):
        for layout in LAYOUTS:
            for variant in ("plain", "capitals", "linked"):
                for name, shown in (("renders", "renders/%s" % RUN), ("_scratch", "_scratch/")):
                    with self.subTest(layout=layout, variant=variant, link=name):
                        ws = survey_workspace(layout)
                        found = footage_destination(ws, variant)
                        if found is None:
                            self.skipTest("this file system keeps case apart")
                        target, link_to = found
                        make_dir_link(link_to, os.path.join(ws, name))
                        result = survey(ws)
                        self.assertEqual(result.returncode, 1, result.stdout)
                        self.assertEqual(first_sentence(result.stderr), "%s is inside footage/" % shown)
                        self.assertEqual(os.listdir(target), [])

    def test_destination_in_a_second_protected_folder_refused(self):
        for layout in LAYOUTS:
            for name, shown in (("renders", "renders/%s" % RUN), ("_scratch", "_scratch/")):
                with self.subTest(layout=layout, link=name):
                    ws = survey_workspace(layout)
                    target = second_protected(ws)
                    link_into(ws, name, target)
                    result = survey(ws)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertEqual(first_sentence(result.stderr), "%s is inside vault/" % shown)
                    self.assertEqual(os.listdir(target), [])

    def test_failed_strip_leaves_the_next_clip_whole(self):
        ws = video_workspace(clips=False)
        put(os.path.join(ws, "footage", "a.mp4"), fake_media("mp4", width=640, height=360, fps="25/1", frames=50,
                                                             broken=True))
        put(os.path.join(ws, "footage", "b.mp4"), fake_media("mp4", width=640, height=360, fps="25/1", frames=50))
        log = os.path.join(make_tmp(), "calls.log")
        result = survey(ws, env={"FAKE_MEDIA_LOG": log})
        self.assertEqual((result.returncode, result.stdout), (0, "renders/%s/clips-v1/: 1 clip, 0 sounds\n" % RUN),
                         result.stderr)
        b = os.path.join(ws, "footage", "b.mp4")
        self.assertEqual([call[call.index("-ss") + 1] for call in logged(log)
                          if b in call and "-ss" in call], ["0.2", "1.0", "1.8"])
        tsv = text_of(ws, SURVEY, "clips.tsv")
        self.assertTrue(tsv.startswith("# footage/: 1 clips, 0 sounds, 1 other files skipped\nc001\tclip\tb.mp4\t"),
                        tsv)
        self.assertEqual(media_info(os.path.join(ws, SURVEY, "c001.jpg"))["width"], 960)

    def test_seek_is_rounded_down(self):
        ws = video_workspace(clips=False)
        put(os.path.join(ws, "footage", "a.mp4"), fake_media("mp4", width=640, height=360, fps="30/1", frames=9))
        log = os.path.join(make_tmp(), "calls.log")
        result = survey(ws, env={"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call[call.index("-ss") + 1] for call in logged(log) if "-ss" in call],
                         ["0.0", "0.133333", "0.266666"])

    def test_destination_outside_workspace_refused(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = survey_workspace(layout)
                outside = os.path.realpath(make_tmp())
                make_dir_link(outside, os.path.join(ws, "renders"))
                result = survey(ws)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(first_sentence(result.stderr), "renders/%s is outside the workspace" % RUN)
                self.assertEqual(os.listdir(outside), [])
                self.assertEqual(scratch_files(ws), [])
