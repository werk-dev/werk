"""The video kit's three scripts, contact.py, frames.py and render.py, each run as the workspace copy in _tools/
with the fake ffmpeg and ffprobe first on PATH."""
import ast
import contextlib
import hashlib
import io
import inspect
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from unittest import mock

from helpers import LAYOUTS, PLUGIN, TmpCase, fake_media, fake_media_tools, load_tool, make_dir_link, make_tmp, run_ws

KIT = os.path.join(PLUGIN, "kits", "video")
RUN = "trip"
SHOTS_HEADER = "| id | clip | in | frames | speed | fill | why |\n| --- | --- | --- | --- | --- | --- | --- |\n"
SHOTS = [("s01", "day/a.mp4", "1.0", "100", "0.5", "-", "opening"),
         ("s02", "day/b.mp4", "0", "100", "1", "-", "middle"),
         ("s03", "day/c d.mp4", "2.5", "100", "0.5", "blend", "end")]
CLIPS = {"day/a.mp4": "50/1", "day/b.mp4": "25/1", "day/c d.mp4": "50/1"}
STORY = os.path.join("stages", "03_storyboard", "output", RUN)
PASSED = "%s of %s has passed. Why: a passed stage is locked. Next: ws check %s %s --reopen '<words>'\n"


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def sha256(path):
    return hashlib.sha256(read_bytes(path)).hexdigest()


def brief_text(platform="wide-hd", seconds="12", sound="silent"):
    return ("# Brief\n\n## Video\n\n- platform: %s\n- seconds: %s\n- sound: %s\n\n## Shows\n\nA day out.\n"
            % (platform, seconds, sound))


def shots_text(shots=SHOTS):
    return "# Shots\n\n## Shots\n\n" + SHOTS_HEADER + "".join("| %s |\n" % " | ".join(row) for row in shots)


def video_workspace(layout="root", clips=True):
    """A workspace built by ws new from the video kit, with footage/ (a real folder) and the brief and
    shots of RUN. Returns its path."""
    base = os.path.realpath(make_tmp())
    root = os.path.join(base, "ws one" if layout == "root" else "repo two")
    os.makedirs(root)
    if layout == "nested":
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    result = run_ws(["new", os.path.join(KIT, "plan.json"), "--dir", root], cwd=base)
    if result.returncode != 0:
        raise AssertionError(result.stdout + result.stderr)
    ws = root if layout == "root" else os.path.join(root, "werk")
    os.makedirs(os.path.join(ws, "footage"))
    if clips:
        for clip, fps in CLIPS.items():
            put(os.path.join(ws, "footage", clip), fake_media("mp4", width=1920, height=1080, fps=fps, frames=1000))
    write_run(ws)
    return ws


def write_run(ws, run=RUN, brief=None, shots=None):
    put(os.path.join(ws, "stages", "01_brief", "output", run, "brief.md"), brief or brief_text())
    put(os.path.join(ws, "stages", "03_storyboard", "output", run, "shots.md"), shots or shots_text())


def run_tool(ws, script, args, env=None, tools=None):
    """Run the workspace copy of script from ws; tools (default: fresh fakes) goes first on PATH."""
    tools = tools or fake_media_tools(os.path.join(make_tmp(), "fake bin"))
    full = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""))
    full.update(env or {})
    return subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", script)] + list(args), cwd=ws,
                          capture_output=True, text=True, env=full)


def logged(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def media_info(path):
    data = read_bytes(path)
    return json.loads(data[data.index(b"WERK-FAKE ") + len(b"WERK-FAKE "):].decode())


def footage_destination(ws, variant):
    """(the real folder kept in footage/, the path to link a destination to) for variant plain, capitals (the
    footage path spelled FOOTAGE) or linked (footage/ moved outside the workspace and linked back); None for
    capitals on a file system that keeps case apart."""
    footage = os.path.join(ws, "footage")
    if variant == "linked":
        outside = os.path.join(os.path.realpath(make_tmp()), "the clips")
        os.rename(footage, outside)
        make_dir_link(outside, footage)
    target = os.path.join(os.path.realpath(footage), "kept")
    os.makedirs(target)
    if variant == "capitals":
        if not os.path.isdir(os.path.join(ws, "FOOTAGE")):
            return None
        return target, os.path.join(ws, "FOOTAGE", "kept")
    return target, target


def second_protected(ws, name="vault"):
    """Add name to the protected list in _meta/workspace.json and make <ws>/<name>/kept; returns that folder."""
    path = os.path.join(ws, "_meta", "workspace.json")
    with open(path, encoding="utf-8") as handle:
        config = json.load(handle)
    config["protected"] = list(config.get("protected") or []) + [name]
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(config, handle)
    kept = os.path.join(ws, name, "kept")
    os.makedirs(kept)
    return kept


def link_into(ws, relative, target):
    """Move the folder relative (when it is there) into target and link relative to target."""
    source = os.path.join(ws, relative)
    if os.path.isdir(source):
        for name in os.listdir(source):
            os.rename(os.path.join(source, name), os.path.join(target, name))
        os.rmdir(source)
    os.makedirs(os.path.dirname(source), exist_ok=True)
    make_dir_link(target, source)


def scratch_files(ws):
    scratch = os.path.join(ws, "_scratch")
    return os.listdir(scratch) if os.path.isdir(scratch) else []


def record(ws, stage, name):
    with open(os.path.join(ws, "stages", stage, "output", RUN, name), encoding="utf-8") as handle:
        return handle.read()


class ContactTest(TmpCase):
    def sheet_list(self, ws, lines):
        path = os.path.join(ws, STORY, "list.tsv")
        put(path, "".join(line + "\n" for line in lines))
        return os.path.join(STORY, "list.tsv")

    def test_contact_same_bytes_twice(self):
        ws = video_workspace()
        put(os.path.join(ws, STORY, "frames", "s01.jpg"), fake_media("jpg", width=320, height=180))
        listing = self.sheet_list(ws, ["# made from shots.md abc", "s01\t%s/frames/s01.jpg\tone" % STORY,
                                       "s02\t\ttwo"])
        outs = [os.path.join(STORY, name) for name in ("sheet.html", "again.html")]
        for out in outs:
            result = run_tool(ws, "contact.py", [listing, out])
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertEqual(result.stdout, "%s: 2 pictures\n" % out.replace(os.sep, "/"))
        self.assertEqual(read_bytes(os.path.join(ws, outs[0])), read_bytes(os.path.join(ws, outs[1])))
        page = read_bytes(os.path.join(ws, outs[0])).decode()
        self.assertLess(page.index("<!-- made from shots.md abc -->"), page.index('<figure id="s01">'))
        self.assertLess(page.index('<figure id="s01">'), page.index('<figure id="s02">'))
        self.assertIn("<p>no preview</p>", page)
        self.assertIn("<title>Contact sheet</title>", page)
        result = run_tool(ws, "contact.py", [listing, os.path.join(STORY, "titled.html"), "--title", "A & B"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("<h1>A &amp; B</h1>", read_bytes(os.path.join(ws, STORY, "titled.html")).decode())
        self.assertEqual(scratch_files(ws), [])

    def test_contact_paths_relative_and_escaped(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = video_workspace(layout)
                if layout == "root":
                    self.assertTrue(ws.endswith(os.sep + "ws one"))
                put(os.path.join(ws, STORY, "frames", "s01.jpg"), fake_media("jpg", width=320, height=180))
                put(os.path.join(ws, "pics", "a b.jpg"), fake_media("jpg", width=320, height=180))
                listing = self.sheet_list(ws, ["<b>\t%s/frames/s01.jpg\t<i>caption</i> & more" % STORY,
                                               "s02\tpics/a b.jpg\tplain"])
                out = os.path.join(ws, STORY, "sheet.html")
                result = run_tool(ws, "contact.py", [listing, out])
                self.assertEqual(result.returncode, 0, result.stderr)
                page = read_bytes(out).decode()
                self.assertIn('<figure id="&lt;b&gt;">', page)
                self.assertIn("&lt;i&gt;caption&lt;/i&gt; &amp; more", page)
                self.assertNotIn("<b>", page)
                self.assertNotIn("<i>", page)
                self.assertNotIn(ws, page)
                sources = re.findall(r'<img loading="lazy" src="([^"]*)"', page)
                self.assertEqual(sources, ["frames/s01.jpg", "../../../../pics/a%20b.jpg"])
                for source in sources:
                    target = os.path.normpath(os.path.join(os.path.dirname(out), source.replace("%20", " ")))
                    self.assertTrue(os.path.isfile(target), target)

    def test_contact_refuses_a_picture_path_outside_the_workspace(self):
        for kit in ("video", "photo"):
            for how in ("absolute", "dot dot", "dot dot inside"):
                with self.subTest(kit=kit, how=how):
                    ws = video_workspace()
                    if kit == "photo":
                        shutil.copyfile(os.path.join(PLUGIN, "kits", "photo", "tools", "contact.py"),
                                        os.path.join(ws, "_tools", "contact.py"))
                    frame = os.path.join(ws, STORY, "frames", "s01.jpg")
                    put(frame, fake_media("jpg", width=320, height=180))
                    picture = {"absolute": frame, "dot dot": "../%s/%s/frames/s01.jpg" % (os.path.basename(ws), STORY),
                               "dot dot inside": "%s/../../../../../%s/%s/frames/s01.jpg"
                                                 % (STORY, os.path.basename(ws), STORY)}[how]
                    listing = self.sheet_list(ws, ["s01\t%s\tone" % picture])
                    result = run_tool(ws, "contact.py", [listing, os.path.join(STORY, "sheet.html")])
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertEqual(result.stderr, "Line 1 of %s names the picture %s, outside the workspace folder. "
                                     "Why: a picture is a path from the workspace folder, inside it. Next: make the "
                                     "list again with frames.py or thumbs.py\n" % (listing, picture))
                    self.assertFalse(os.path.exists(os.path.join(ws, STORY, "sheet.html")))
                    self.assertEqual(scratch_files(ws), [])

    def test_contact_refuses_existing_out_and_repeated_id(self):
        rows = [
            # (name, list lines, out, exit, stderr start)
            ("out exists", ["s01\t\tone"], "sheet.html", "exists",
             "%s/sheet.html is already there. Why: " % STORY.replace(os.sep, "/")),
            ("repeated id", ["s01\t\tone", "s01\t\tagain"], "sheet.html", None, "s01 appears twice in "),
            ("empty", ["# made from shots.md abc"], "sheet.html", None, "The list is empty. Why: "),
            ("not html", ["s01\t\tone"], "sheet.txt", None, "The out name is wrong. Why: "),
            ("two fields", ["s01\tone"], "sheet.html", None, "Line 1 of "),
            ("list missing", None, "sheet.html", None, "The list is missing. Why: "),
            ("folder missing", ["s01\t\tone"], "nowhere/sheet.html", None, "%s/nowhere is missing. Why: " % STORY.replace(os.sep, "/")),
        ]
        for name, lines, out, prepare, start in rows:
            with self.subTest(row=name):
                ws = video_workspace()
                listing = self.sheet_list(ws, lines) if lines is not None else os.path.join(STORY, "none.tsv")
                out = os.path.join(STORY, out)
                if prepare == "exists":
                    put(os.path.join(ws, out), b"mine")
                result = run_tool(ws, "contact.py", [listing, out])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertTrue(result.stderr.startswith(start), result.stderr)
                self.assertIn(". Next: ", result.stderr)
                if prepare == "exists":
                    self.assertEqual(read_bytes(os.path.join(ws, out)), b"mine")
                else:
                    self.assertFalse(os.path.exists(os.path.join(ws, out)))
                self.assertEqual(scratch_files(ws), [])


class FramesTest(TmpCase):
    def test_frames_times_and_captions(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = video_workspace(layout)
                log = os.path.join(make_tmp(), "log.jsonl")
                result = run_tool(ws, "frames.py", [RUN], {"FAKE_MEDIA_LOG": log})
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertEqual(result.stdout, "%s/sheet.tsv: 3 frames\n" % STORY.replace(os.sep, "/"))
                calls = [call for call in logged(log) if call[0] == "ffmpeg"]
                self.assertEqual([call[call.index("-ss") + 1] for call in calls], ["2.0", "2.0", "3.5"])
                for call, (_, clip, *_) in zip(calls, SHOTS):
                    self.assertEqual(call[1:9], ["-nostdin", "-hide_banner", "-v", "error", "-n", "-ss",
                                                 call[7], "-i"])
                    self.assertEqual(call[9], os.path.join(ws, "footage", clip))
                    self.assertEqual(call[10:15], ["-frames:v", "1", "-vf", "scale=320:-2", call[14]])
                    self.assertTrue(os.path.isabs(call[14]))
                story = os.path.join(ws, STORY)
                self.assertEqual(sorted(os.listdir(os.path.join(story, "frames"))), ["s01.jpg", "s02.jpg", "s03.jpg"])
                self.assertEqual(media_info(os.path.join(story, "frames", "s01.jpg"))["width"], 320)
                picture = "stages/03_storyboard/output/%s/frames/" % RUN
                self.assertEqual(read_bytes(os.path.join(story, "sheet.tsv")).decode(), "".join([
                    "# made from shots.md %s\n" % sha256(os.path.join(story, "shots.md")),
                    "s01\t%ss01.jpg\tday/a.mp4, from 1.0 s, 100 frames at x0.5: opening\n" % picture,
                    "s02\t%ss02.jpg\tday/b.mp4, from 0 s, 100 frames at x1: middle\n" % picture,
                    "s03\t%ss03.jpg\tday/c d.mp4, from 2.5 s, 100 frames at x0.5, blend: end\n" % picture]))
                self.assertEqual(scratch_files(ws), [])
                listing = "stages/03_storyboard/output/%s/sheet.tsv" % RUN
                result = run_tool(ws, "contact.py", [listing, listing[:-len(".tsv")] + ".html"])
                self.assertEqual(result.returncode, 0, result.stderr)
                page = read_bytes(os.path.join(story, "sheet.html")).decode()
                self.assertIn('<img loading="lazy" src="frames/s03.jpg"', page)

    def test_frames_of_a_short_shot_takes_its_first_frame(self):
        # day/b.mp4 holds 1000 frames at 25 fps; its last frame is at 39.96 s. The middle of a one-frame shot
        # there lies past it, where a seek gives nothing (as the fake and ffmpeg 9.1): the shot's first frame then.
        ws = video_workspace()
        write_run(ws, shots=shots_text([("s01", "day/b.mp4", "39.96", "1", "1", "-", "the last frame"),
                                        ("s02", "day/b.mp4", "0", "299", "1", "-", "the rest")]))
        log = os.path.join(make_tmp(), "log.jsonl")
        result = run_tool(ws, "frames.py", [RUN], {"FAKE_MEDIA_LOG": log})
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        calls = [call for call in logged(log) if call[0] == "ffmpeg"]
        self.assertEqual([call[call.index("-ss") + 1] for call in calls], ["39.98", "39.96", "5.98"])
        story = os.path.join(ws, STORY)
        self.assertEqual(sorted(os.listdir(os.path.join(story, "frames"))), ["s01.jpg", "s02.jpg"])
        self.assertEqual(media_info(os.path.join(story, "frames", "s01.jpg"))["width"], 320)
        self.assertEqual(scratch_files(ws), [])

    def test_frames_refuses_existing_frames(self):
        for existing in ("frames", "sheet.tsv"):
            with self.subTest(existing=existing):
                ws = video_workspace()
                story = os.path.join(ws, STORY)
                os.makedirs(os.path.join(ws, "_archive", "03_storyboard", RUN + "-1"))
                if existing == "frames":
                    os.makedirs(os.path.join(story, "frames"))
                else:
                    put(os.path.join(story, "sheet.tsv"), b"mine")
                result = run_tool(ws, "frames.py", [RUN])
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, "%s/%s is already there. Why: frames.py never writes over a sheet "
                                 "or its frames. Next: move frames/ and sheet.tsv to _archive/03_storyboard/%s-2/\n"
                                 % (STORY.replace(os.sep, "/"), existing, RUN))
                self.assertEqual(os.path.exists(os.path.join(story, "sheet.tsv")), existing == "sheet.tsv")
                self.assertEqual(os.path.exists(os.path.join(story, "frames")), existing == "frames")

    def test_frames_readers_equal_render_py(self):
        frames = load_tool(os.path.join(KIT, "tools", "frames.py"))
        render = load_tool(os.path.join(KIT, "tools", "render.py"))
        ours, theirs = readers_block(frames), readers_block(render)
        self.assertEqual(sorted(set(ours) - set(theirs)), [])
        for name in ("read_rows", "read_brief", "read_shots", "target_frames"):
            self.assertIn(name, ours)
        for name in ("versions", "newest_record"):
            self.assertNotIn(name, ours)
        for name in ours:
            with self.subTest(name=name):
                self.assertEqual(ours[name], theirs[name])


def readers_block(module):
    """Each top-level definition between the readers markers, by name, as source text."""
    source = inspect.getsource(module)
    lines = source.splitlines()
    begin = next(n for n, line in enumerate(lines, 1) if line.startswith("# readers: begin"))
    end = next(n for n, line in enumerate(lines, 1) if line.startswith("# readers: end"))
    found = {}
    for node in ast.parse(source).body:
        if begin < node.lineno < end:
            name = node.name if hasattr(node, "name") else node.targets[0].id
            found[name] = ast.get_source_segment(source, node)
    return found


class RenderTest(TmpCase):
    def render(self, ws, mode, env=None, tools=None):
        return run_tool(ws, "render.py", [mode, RUN], env, tools)

    def test_render_draft_and_full(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = video_workspace(layout)
                shots = sha256(os.path.join(ws, STORY, "shots.md"))
                for mode, name, size, stage, rec in (("draft", "trip-draft-v1.mp4", (640, 360), "04_assemble",
                                                      "draft-v1.md"),
                                                     ("full", "trip-v1.mp4", (1920, 1080), "05_render",
                                                      "render-v1.md")):
                    result = self.render(ws, mode)
                    self.assertEqual((result.returncode, result.stderr), (0, ""))
                    self.assertEqual(result.stdout, "renders/%s/%s: 300 frames, %d by %d, 25 fps\n"
                                     % ((RUN, name) + size))
                    path = os.path.join(ws, "renders", RUN, name)
                    info = media_info(path)
                    self.assertEqual((info["width"], info["height"], info["frames"], info["fps"]),
                                     size + (300, "25/1"))
                    self.assertEqual(record(ws, stage, rec), "".join([
                        "# %s v1 of %s\n\n" % ("draft" if mode == "draft" else "render", RUN),
                        "- file: renders/%s/%s\n" % (RUN, name),
                        "- sha256: %s\n" % sha256(path),
                        "- shots sha256: %s\n" % shots,
                        "- frames: 300\n", "- size: %d by %d\n" % size, "- fps: 25\n", "- sound: silent\n"]))
                self.assertEqual(scratch_files(ws), [])

    def test_render_never_over_a_file(self):
        ws = video_workspace()
        self.assertEqual(self.render(ws, "full").returncode, 0)
        first = os.path.join(ws, "renders", RUN, "trip-v1.mp4")
        first_record = os.path.join(ws, "stages", "05_render", "output", RUN, "render-v1.md")
        before = (read_bytes(first), os.stat(first).st_mtime_ns, read_bytes(first_record))
        time.sleep(0.05)
        result = self.render(ws, "full")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "renders/%s/trip-v2.mp4: 300 frames, 1920 by 1080, 25 fps\n" % RUN)
        self.assertEqual((read_bytes(first), os.stat(first).st_mtime_ns, read_bytes(first_record)), before)
        for path in (first, first_record, os.path.join(ws, "renders", RUN, "trip-v2.mp4"),
                     os.path.join(ws, "stages", "05_render", "output", RUN, "render-v2.md")):
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o444, path)

    def test_render_file_names_table(self):
        rows = [
            # (mode, media files there, records there, the new file)
            ("full", [], [], "trip-v1.mp4"),
            ("full", ["trip-v1.mp4"], ["render-v1.md"], "trip-v2.mp4"),
            ("full", [], ["render-v3.md"], "trip-v4.mp4"),
            ("full", ["trip-v9.mp4", "trip-v10.mp4"], [], "trip-v11.mp4"),
            ("full", ["trip-v2.mp4"], ["render-v7.md"], "trip-v8.mp4"),
            ("full", ["trip-draft-v5.mp4", "trip-v01.mp4", "trip-v3.mov", "trip-v4.mp4.old", "other-v6.mp4"],
             ["draft-v5.md", "render-v2.txt"], "trip-v1.mp4"),
            ("draft", ["trip-v4.mp4"], [], "trip-draft-v1.mp4"),
            ("draft", ["trip-draft-v2.mp4"], [], "trip-draft-v3.mp4"),
        ]
        tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
        for mode, files, records, new in rows:
            with self.subTest(mode=mode, files=files, records=records):
                ws = video_workspace()
                stage = "05_render" if mode == "full" else "04_assemble"
                for name in files:
                    put(os.path.join(ws, "renders", RUN, name), b"old")
                for name in records:
                    put(os.path.join(ws, "stages", stage, "output", RUN, name), "old\n")
                result = self.render(ws, mode, tools=tools)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(result.stdout.startswith("renders/%s/%s: " % (RUN, new)), result.stdout)
                for name in files:
                    self.assertEqual(read_bytes(os.path.join(ws, "renders", RUN, name)), b"old")
                number = new.rsplit("-v", 1)[1][:-len(".mp4")]
                rec = "%s-v%s.md" % ("render" if mode == "full" else "draft", number)
                self.assertIn("- file: renders/%s/%s\n" % (RUN, new), record(ws, stage, rec))

    def test_two_renders_at_once(self):
        ws = video_workspace()
        tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
        env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""), FAKE_FFMPEG_SLEEP="0.3")
        script = os.path.join(ws, "_tools", "render.py")
        both = [subprocess.Popen([sys.executable, "-I", script, "full", RUN], cwd=ws, env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        outs = [process.communicate(timeout=120) for process in both]
        self.assertEqual([process.returncode for process in both], [0, 0], outs)
        self.assertEqual(sorted(out.split(":")[0] for out, _ in outs),
                         ["renders/%s/trip-v1.mp4" % RUN, "renders/%s/trip-v2.mp4" % RUN])
        for number in (1, 2):
            path = os.path.join(ws, "renders", RUN, "trip-v%d.mp4" % number)
            text = record(ws, "05_render", "render-v%d.md" % number)
            self.assertIn("- file: renders/%s/trip-v%d.mp4\n- sha256: %s\n" % (RUN, number, sha256(path)), text)
        self.assertEqual(scratch_files(ws), [])

    def test_version_order(self):
        render = load_tool(os.path.join(KIT, "tools", "render.py"))
        folder = make_tmp()
        for name in ("trip-v1.mp4", "trip-v2.mp4", "trip-v9.mp4", "trip-v10.mp4", "trip-v01.mp4", "trip-v3.mov",
                     "other-v4.mp4", "trip-draft-v5.mp4", "render-v2.md", "render-v10.md", "render-v9.md"):
            put(os.path.join(folder, name), b"")
        self.assertEqual(render.versions(folder, "trip", "mp4"), [1, 2, 9, 10])
        self.assertEqual(render.versions(folder, "trip-draft", "mp4"), [5])
        self.assertEqual(render.versions(os.path.join(folder, "none"), "trip", "mp4"), [])
        self.assertEqual(render.newest_record(folder, "render"), (10, os.path.join(folder, "render-v10.md")))
        self.assertIsNone(render.newest_record(folder, "draft"))

    def test_render_selects_the_first_streams(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "music", "two.wav"),
            fake_media("wav", seconds=20, audio={"loudness": -20.0, "peak": -5.0}, audio_tracks=2))
        write_run(ws, brief=brief_text(sound="music/two.wav"))
        log = os.path.join(make_tmp(), "maps.jsonl")
        result = self.render(ws, "full", {"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        maps = [[call[n + 1] for n, word in enumerate(call) if word == "-map"] for call in logged(log)
                if call[0] == "ffmpeg" and "-map" in call]
        self.assertEqual(maps, [["0:v:0"]] * 3 + [["0:a:0"], ["0:v:0", "1:a:0"]])
        streams = media_info(os.path.join(ws, "renders", RUN, "trip-v1.mp4"))
        self.assertNotIn("audio_tracks", streams)

    def test_render_silent_has_no_audio_and_sound_is_normalised(self):
        ws = video_workspace()
        log = os.path.join(make_tmp(), "silent.jsonl")
        self.assertEqual(self.render(ws, "full", {"FAKE_MEDIA_LOG": log}).returncode, 0)
        self.assertFalse(any("-af" in call for call in logged(log)))
        self.assertIsNone(media_info(os.path.join(ws, "renders", RUN, "trip-v1.mp4"))["audio"])
        put(os.path.join(ws, "footage", "music", "beat.wav"),
            fake_media("wav", seconds=20, audio={"loudness": -20.0, "peak": -5.0}))
        os.chmod(os.path.join(ws, "stages", "01_brief", "output", RUN, "brief.md"), 0o644)
        put(os.path.join(ws, "stages", "01_brief", "output", RUN, "brief.md"), brief_text(sound="music/beat.wav"))
        log = os.path.join(make_tmp(), "sound.jsonl")
        result = self.render(ws, "full", {"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        filters = [call[call.index("-af") + 1] for call in logged(log) if "-af" in call]
        target = "apad,atrim=0:12,loudnorm=I=-14:TP=-2.5:LRA=11"
        self.assertEqual(filters, [target + ":print_format=json",
                                   target + ":measured_I=-20.00:measured_TP=-5.00:measured_LRA=0.00"
                                            ":measured_thresh=-30.00:offset=0.00:linear=true"])
        sound = os.path.join(ws, "footage", "music", "beat.wav")
        self.assertEqual(sum(1 for call in logged(log) if sound in call), 2)
        info = media_info(os.path.join(ws, "renders", RUN, "trip-v2.mp4"))
        self.assertEqual((info["audio"], info["frames"]), ({"loudness": -14.0, "peak": -2.5}, 300))
        self.assertIn("- sound: music/beat.wav\n", record(ws, "05_render", "render-v2.md"))

    def test_render_without_ffmpeg_fails(self):
        ws = video_workspace()
        empty = os.path.join(make_tmp(), "empty bin")
        os.makedirs(empty)
        for script, args in (("render.py", ["full", RUN]), ("frames.py", [RUN])):
            with self.subTest(script=script):
                result = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", script)] + args, cwd=ws,
                                        capture_output=True, text=True, env=dict(os.environ, PATH=empty))
                self.assertEqual(result.returncode, 1)
                self.assertTrue(result.stderr.startswith("ffmpeg was not found. Why: "), result.stderr)
                self.assertTrue(result.stderr.endswith(". Next: install ffmpeg with /werk:tools\n"), result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, "renders")))
        self.assertFalse(os.path.exists(os.path.join(ws, STORY, "frames")))

    def test_render_refuses_bad_input(self):
        rows = [
            # (name, brief, shots, exit, stderr start)
            ("no brief", "", None, "stages/01_brief/output/trip/brief.md is missing. Why: "),
            ("no row", brief_text(platform="cinema"), None,
             "brief.md: platform cinema is not a row of _shared/platform-specs.md. Why: "),
            ("frames short", None, shots_text(SHOTS[:2]),
             "shots.md: the shots add up to 200 frames; the brief asks 300 (12 s at 25 fps). Why: "),
            ("bad table", None, shots_text([SHOTS[0], ("s02", "day/b.mp4", "0", "x", "1", "-", "m")]),
             "shots.md: row 2 is not written as | id | clip | in | frames | speed | fill | why |. Why: "),
            ("twice", None, shots_text([SHOTS[0], SHOTS[0], SHOTS[1]]), "shots.md: s01 appears twice. Why: "),
            ("speed", None, shots_text([SHOTS[0][:4] + ("5",) + SHOTS[0][5:], SHOTS[1], SHOTS[2]]),
             "shots.md: s01: speed 5 is outside 0.1 to 4. Why: "),
            ("clip missing", None, shots_text([SHOTS[0], ("s02", "day/x.mp4") + SHOTS[1][2:], SHOTS[2]]),
             "shots.md: s02: the clip day/x.mp4 is not in footage/. Why: "),
            ("sound missing", brief_text(sound="music/beat.wav"), None,
             "brief.md: sound music/beat.wav is not in footage/. Why: "),
            ("not a clip", None, shots_text([SHOTS[0], ("s02", "day/notes.mp4") + SHOTS[1][2:], SHOTS[2]]),
             "s02: day/notes.mp4 is not a video ffmpeg can read. Why: ffmpeg exited 183: Error opening input "
             "files: Invalid data found when processing input. Next: "),
            ("not a sound", brief_text(sound="day/notes.wav"), None,
             "the sound day/notes.wav is not audio ffmpeg can read. Why: ffmpeg exited 183: Error opening input "
             "files: Invalid data found when processing input. Next: "),
        ]
        for name, brief, shots, start in rows:
            with self.subTest(row=name):
                ws = video_workspace()
                put(os.path.join(ws, "footage", "day", "notes.mp4"), "just text\n")
                put(os.path.join(ws, "footage", "day", "notes.wav"), "just text\n")
                if brief == "":
                    os.remove(os.path.join(ws, "stages", "01_brief", "output", RUN, "brief.md"))
                if brief or shots:
                    write_run(ws, brief=brief or None, shots=shots)
                for script, args in (("render.py", ["draft", RUN]), ("frames.py", [RUN])):
                    if name in ("sound missing", "not a sound") and script == "frames.py":
                        continue
                    result = run_tool(ws, script, args)
                    self.assertEqual(result.returncode, 1, (script, result.stdout))
                    self.assertTrue(result.stderr.startswith(start), (script, result.stderr))
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(scratch_files(ws), [])
                self.assertFalse(os.path.exists(os.path.join(ws, "renders", RUN)))


class AllScriptsTest(TmpCase):
    def test_scripts_refuse_a_passed_stage(self):
        listing = os.path.join(STORY, "sheet.tsv")
        rows = [("03_storyboard", "frames.py", [RUN]),
                ("03_storyboard", "contact.py", [listing, os.path.join(STORY, "sheet.html")]),
                ("04_assemble", "render.py", ["draft", RUN]),
                ("05_render", "render.py", ["full", RUN])]
        for layout in LAYOUTS:
            for stage, script, args in rows:
                with self.subTest(layout=layout, script=script, stage=stage):
                    ws = video_workspace(layout)
                    put(os.path.join(ws, listing), "s01\t\tone\n")
                    put(os.path.join(ws, "stages", stage, "output", RUN, "check.md"),
                        'pass\nowner | 2026-12-14 | "fine"\n')
                    result = run_tool(ws, script, args)
                    self.assertEqual((result.returncode, result.stderr), (1, PASSED % (stage, RUN, stage, RUN)))
                    self.assertFalse(os.path.exists(os.path.join(ws, "renders")))
                    self.assertFalse(os.path.exists(os.path.join(ws, STORY, "frames")))
                    self.assertFalse(os.path.exists(os.path.join(ws, STORY, "sheet.html")))

    def test_scripts_refuse_outside_a_workspace(self):
        for script, args in (("contact.py", ["list.tsv", "sheet.html"]), ("frames.py", [RUN]),
                             ("render.py", ["full", RUN])):
            with self.subTest(script=script):
                folder = make_tmp()
                put(os.path.join(folder, "list.tsv"), "s01\t\tone\n")
                result = subprocess.run([sys.executable, "-I", os.path.join(KIT, "tools", script)] + args,
                                        cwd=folder, capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertTrue(result.stderr.startswith("%s runs only inside a workspace. Why: " % script),
                                result.stderr)
                self.assertTrue(result.stderr.endswith("Next: run the workspace's copy in _tools/\n"))
                self.assertEqual(sorted(os.listdir(folder)), ["list.tsv"])
                self.assertFalse(os.path.exists(os.path.join(KIT, "_scratch")))

    def test_scratch_empty_after_each_run(self):
        ws = video_workspace()
        dead = subprocess.Popen(["true"])
        dead.wait()
        stale = os.path.join(ws, "_scratch", "render-%d-abc123" % dead.pid)
        put(os.path.join(stale, "cut-01.mp4"), b"old")
        other = os.path.join(ws, "_scratch", "keep me")
        os.makedirs(other)
        self.assertEqual(self.render_ok(ws), 0)
        self.assertEqual(sorted(scratch_files(ws)), ["keep me"])
        os.rmdir(other)
        write_run(ws, shots=shots_text([SHOTS[0], ("s02", "day/notes.mp4") + SHOTS[1][2:], SHOTS[2]]))
        put(os.path.join(ws, "footage", "day", "notes.mp4"), "text\n")
        result = run_tool(ws, "render.py", ["full", RUN])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(scratch_files(ws), [])
        write_run(ws)
        if os.name == "nt":
            return
        for script, args in (("render.py", ["full", RUN]), ("frames.py", [RUN])):
            with self.subTest(script=script):
                tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
                env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""), FAKE_FFMPEG_SLEEP="30")
                process = subprocess.Popen([sys.executable, "-I", os.path.join(ws, "_tools", script)] + args,
                                           cwd=ws, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                           text=True)
                deadline = time.time() + 30
                while not scratch_files(ws) and time.time() < deadline:
                    time.sleep(0.05)
                time.sleep(0.5)
                self.assertEqual(len(scratch_files(ws)), 1)
                started = time.time()
                process.send_signal(signal.SIGTERM)
                _, err = process.communicate(timeout=20)
                self.assertLess(time.time() - started, 10)
                self.assertEqual(process.returncode, 128 + signal.SIGTERM, err)
                self.assertEqual(err, "%s was stopped. Why: it got signal %d. Next: run it again\n"
                                 % (script, signal.SIGTERM))
                self.assertEqual(scratch_files(ws), [])
                self.assertFalse(os.path.exists(os.path.join(ws, STORY, "frames")))
                self.assertFalse(os.path.exists(os.path.join(ws, STORY, "sheet.tsv")))

    def render_ok(self, ws):
        result = run_tool(ws, "render.py", ["full", RUN])
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.returncode


class ReviewFixTest(TmpCase):
    def test_scripts_refuse_a_destination_inside_footage(self):
        rows = [("frames.py", [RUN], STORY, STORY), ("render.py", ["full", RUN], "renders", "renders/%s" % RUN),
                ("render.py", ["full", RUN], "_scratch", "_scratch/")]
        for layout in LAYOUTS:
            for variant in ("plain", "capitals", "linked"):
                for script, args, linked, shown in rows:
                    with self.subTest(layout=layout, variant=variant, script=script, linked=linked):
                        ws = video_workspace(layout)
                        found = footage_destination(ws, variant)
                        if found is None:
                            self.skipTest("this file system keeps case apart")
                        target, link_to = found
                        source = os.path.join(ws, linked)
                        if os.path.isdir(source):
                            for name in os.listdir(source):
                                os.rename(os.path.join(source, name), os.path.join(target, name))
                            os.rmdir(source)
                        before = sorted(os.listdir(target))
                        make_dir_link(link_to, source)
                        result = run_tool(ws, script, args)
                        self.assertEqual(result.returncode, 1, result.stdout)
                        self.assertTrue(result.stderr.startswith("%s is inside footage/. Why: "
                                                                 % shown.replace(os.sep, "/")), result.stderr)
                        self.assertEqual(sorted(os.listdir(target)), before)

    def test_scripts_refuse_a_destination_in_a_second_protected_folder(self):
        rows = [("frames.py", [RUN], STORY, STORY), ("render.py", ["full", RUN], "renders", "renders/%s" % RUN),
                ("render.py", ["draft", RUN], os.path.join("stages", "04_assemble", "output", RUN),
                 "stages/04_assemble/output/%s" % RUN),
                ("render.py", ["full", RUN], "_scratch", "_scratch/")]
        for layout in LAYOUTS:
            for script, args, linked, shown in rows:
                with self.subTest(layout=layout, script=script, linked=linked):
                    ws = video_workspace(layout)
                    target = second_protected(ws)
                    link_into(ws, linked, target)
                    before = sorted(os.listdir(target))
                    result = run_tool(ws, script, args)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertTrue(result.stderr.startswith("%s is inside vault/. Why: "
                                                             % shown.replace(os.sep, "/")), result.stderr)
                    self.assertEqual(sorted(os.listdir(target)), before)

    def test_producers_refuse_a_clip_or_sound_that_leaves_footage(self):
        rows = [("frames.py", [RUN], "clip file"), ("frames.py", [RUN], "clip folder"),
                ("render.py", ["draft", RUN], "clip file"), ("render.py", ["full", RUN], "clip folder"),
                ("render.py", ["full", RUN], "sound")]
        for script, args, how in rows:
            with self.subTest(script=script, how=how):
                ws = video_workspace()
                folder = os.path.join(os.path.realpath(make_tmp()), "elsewhere")
                os.makedirs(folder)
                put(os.path.join(folder, "x.mp4"), fake_media("mp4", width=1920, height=1080, fps="50/1", frames=1000))
                put(os.path.join(folder, "x.wav"), fake_media("wav", seconds=12, audio={"loudness": -20.0, "peak": -3.0}))
                if how == "clip file":
                    if os.name == "nt":
                        continue
                    os.symlink(os.path.join(folder, "x.mp4"), os.path.join(ws, "footage", "day", "out.mp4"))
                    clip, want = "day/out.mp4", "shots.md: s02: the clip day/out.mp4 is not in footage/. Why: "
                elif how == "clip folder":
                    make_dir_link(folder, os.path.join(ws, "footage", "day", "away"))
                    clip, want = "day/away/x.mp4", "shots.md: s02: the clip day/away/x.mp4 is not in footage/. Why: "
                else:
                    if os.name == "nt":
                        continue
                    os.makedirs(os.path.join(ws, "footage", "music"))
                    os.symlink(os.path.join(folder, "x.wav"), os.path.join(ws, "footage", "music", "out.wav"))
                    clip, want = SHOTS[1][1], "brief.md: sound music/out.wav is not in footage/. Why: "
                    write_run(ws, brief=brief_text(sound="music/out.wav"))
                write_run(ws, brief=brief_text(sound="music/out.wav") if how == "sound" else None,
                          shots=shots_text([SHOTS[0], ("s02", clip) + SHOTS[1][2:], SHOTS[2]]))
                result = run_tool(ws, script, args)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertTrue(result.stderr.startswith(want), result.stderr)
                self.assertFalse(os.path.exists(os.path.join(ws, "renders")))
                self.assertFalse(os.path.exists(os.path.join(ws, STORY, "frames")))
                self.assertEqual(scratch_files(ws), [])

    def test_footage_rule_same_in_producers_and_checks(self):
        found = {}
        for where, script in (("tools", "frames.py"), ("tools", "render.py"), ("checks", "03_storyboard.py"),
                              ("checks", "04_assemble.py")):
            source = inspect.getsource(load_tool(os.path.join(KIT, where, script)))
            node = next(n for n in ast.parse(source).body if getattr(n, "name", "") == "found_in_footage")
            found[script] = ast.get_source_segment(source, node)
        self.assertEqual(len(set(found.values())), 1, sorted(found))

    def test_scripts_refuse_a_linked_output_folder(self):
        rows = [("frames.py", [RUN], STORY), ("render.py", ["full", RUN], "renders"),
                ("render.py", ["full", RUN], os.path.join("stages", "05_render", "output", RUN))]
        for script, args, linked in rows:
            with self.subTest(script=script, linked=linked):
                ws = video_workspace()
                outside = os.path.join(os.path.realpath(make_tmp()), "elsewhere")
                where = os.path.join(ws, linked)
                if os.path.isdir(where):
                    os.rename(where, outside)
                else:
                    os.makedirs(outside)
                    os.makedirs(os.path.dirname(where), exist_ok=True)
                before = sorted(os.listdir(outside))
                make_dir_link(outside, where)
                result = run_tool(ws, script, args)
                self.assertEqual(result.returncode, 1, result.stdout)
                named = "renders/" + RUN if linked == "renders" else linked.replace(os.sep, "/")
                self.assertTrue(result.stderr.startswith("%s is outside the workspace. Why: " % named), result.stderr)
                self.assertEqual(sorted(os.listdir(outside)), before)
                self.assertFalse(os.path.exists(os.path.join(ws, "renders", RUN, "trip-v1.mp4")))

    def test_contact_lock_at_any_depth(self):
        ws = video_workspace()
        put(os.path.join(ws, STORY, "check.md"), "pass\n")
        put(os.path.join(ws, STORY, "list.tsv"), "s01\t\tone\n")
        os.makedirs(os.path.join(ws, STORY, "deep", "er"))
        result = run_tool(ws, "contact.py", [os.path.join(STORY, "list.tsv"),
                                             os.path.join(STORY, "deep", "er", "sheet.html")])
        self.assertEqual((result.returncode, result.stderr), (1, PASSED % ("03_storyboard", RUN, "03_storyboard", RUN)))

    def test_unreadable_check_md_is_locked(self):
        listing = os.path.join(STORY, "list.tsv")
        rows = [("03_storyboard", "frames.py", [RUN]),
                ("03_storyboard", "contact.py", [listing, os.path.join(STORY, "sheet.html")]),
                ("04_assemble", "render.py", ["draft", RUN])]
        for stage, script, args in rows:
            for kind in ("undecodable", "folder"):
                with self.subTest(script=script, kind=kind):
                    ws = video_workspace()
                    put(os.path.join(ws, listing), "s01\t\tone\n")
                    check = os.path.join(ws, "stages", stage, "output", RUN, "check.md")
                    if kind == "folder":
                        os.makedirs(check)
                        start = "%s of %s may have passed. Why: its check.md cannot be read" % (stage, RUN)
                    else:
                        put(check, b"pass\n\xff\xfe owner\n")
                        start = PASSED % (stage, RUN, stage, RUN)
                    result = run_tool(ws, script, args)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertTrue(result.stderr.startswith(start), result.stderr)

    def test_render_stops_on_a_short_cut(self):
        ws = video_workspace()
        put(os.path.join(ws, "footage", "day", "b.mp4"), fake_media("mp4", width=1920, height=1080, fps="25/1",
                                                                   frames=10))
        result = run_tool(ws, "render.py", ["draft", RUN])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(result.stderr.startswith("s02: the cut of day/b.mp4 has 10 frames, not 100. Why: "),
                        result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, "renders", RUN)))
        self.assertEqual(scratch_files(ws), [])

    def test_failure_after_the_claim_leaves_nothing(self):
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self.skipTest("requires POSIX non-root directory chmod 0o555")
        ws = video_workspace()
        records = os.path.join(ws, "stages", "05_render", "output", RUN)
        os.makedirs(records)
        os.chmod(records, 0o555)
        try:
            result = run_tool(ws, "render.py", ["full", RUN])
        finally:
            os.chmod(records, 0o755)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(os.listdir(os.path.join(ws, "renders", RUN)), [])
        self.assertEqual(os.listdir(records), [])
        self.assertEqual(scratch_files(ws), [])

    def test_target_rounds_as_call_24(self):
        for script in ("frames.py", "render.py"):
            module = load_tool(os.path.join(KIT, "tools", script))
            self.assertEqual(module.target_frames(module.Fraction("1.14"), module.Fraction(25)), 28)
        ws = video_workspace()
        write_run(ws, brief=brief_text(seconds="1.14"), shots=shots_text([SHOTS[0][:3] + ("28",) + SHOTS[0][4:]]))
        result = run_tool(ws, "render.py", ["draft", RUN])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.endswith(": 28 frames, 640 by 360, 25 fps\n"), result.stdout)


class ReviewFixTwoTest(TmpCase):
    def test_lock_line_endings_and_bytes(self):
        listing = os.path.join(STORY, "list.tsv")
        rows = [("03_storyboard", "frames.py", [RUN]),
                ("03_storyboard", "contact.py", [listing, os.path.join(STORY, "sheet.html")]),
                ("04_assemble", "render.py", ["draft", RUN])]
        for stage, script, args in rows:
            for data, code, start in ((b"pass\r\nowner\n", 1, PASSED % (stage, RUN, stage, RUN)),
                                      (b"\xff\xfepass\n", 1, "%s of %s may have passed. Why: " % (stage, RUN)),
                                      (b"fail: x\n", 0, "")):
                with self.subTest(script=script, data=data):
                    ws = video_workspace()
                    put(os.path.join(ws, listing), "s01\t\tone\n")
                    put(os.path.join(ws, "stages", stage, "output", RUN, "check.md"), data)
                    result = run_tool(ws, script, args)
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertTrue(result.stderr.startswith(start), result.stderr)

    def test_destination_swapped_after_the_first_check(self):
        for script, args, swapped in (("render.py", ["full", RUN], os.path.join("renders", RUN)),
                                      ("render.py", ["full", RUN], os.path.join("stages", "05_render", "output", RUN)),
                                      ("frames.py", [RUN], STORY)):
            with self.subTest(script=script):
                ws = video_workspace()
                where = os.path.join(ws, swapped)
                os.makedirs(where, exist_ok=True)
                outside = os.path.join(os.path.realpath(make_tmp()), "elsewhere")
                tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
                env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""), FAKE_FFMPEG_SLEEP="0.5")
                process = subprocess.Popen([sys.executable, "-I", os.path.join(ws, "_tools", script)] + args, cwd=ws,
                                           env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                deadline = time.time() + 30
                while not scratch_files(ws) and time.time() < deadline:
                    time.sleep(0.02)
                os.rename(where, outside)
                before = sorted(os.listdir(outside))
                make_dir_link(outside, where)
                _, err = process.communicate(timeout=60)
                self.assertEqual(process.returncode, 1, err)
                self.assertTrue(err.startswith("%s is outside the workspace. Why: " % swapped.replace(os.sep, "/")),
                                err)
                self.assertEqual(sorted(os.listdir(outside)), before)
                self.assertEqual(scratch_files(ws), [])

    def test_sigterm_mid_render_publishes_nothing(self):
        if os.name == "nt":
            self.skipTest("POSIX SIGTERM handling")
        ws = video_workspace()
        tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
        env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""), FAKE_FFMPEG_SLEEP="30")
        process = subprocess.Popen([sys.executable, "-I", os.path.join(ws, "_tools", "render.py"), "full", RUN],
                                   cwd=ws, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.time() + 30
        while not scratch_files(ws) and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.5)
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=20)
        self.assertEqual(process.returncode, 128 + signal.SIGTERM)
        self.assertEqual(os.listdir(os.path.join(ws, "renders", RUN)) if os.path.isdir(
            os.path.join(ws, "renders", RUN)) else [], [])
        records = os.path.join(ws, "stages", "05_render", "output", RUN)
        self.assertEqual(os.listdir(records) if os.path.isdir(records) else [], [])
        self.assertEqual(scratch_files(ws), [])

    def test_signal_held_during_publish(self):
        if os.name == "nt":
            self.skipTest("POSIX pthread_sigmask signal holding")
        for script in ("render.py", "frames.py"):
            with self.subTest(script=script):
                module = load_tool(os.path.join(KIT, "tools", script))
                ws = os.path.realpath(make_tmp())
                scratch = os.path.join(ws, "_scratch", "x")
                os.makedirs(scratch)
                real_link = os.link
                sent = []

                def link(src, dst, **kw):
                    if not sent:
                        sent.append(1)
                        os.kill(os.getpid(), signal.SIGTERM)
                    return real_link(src, dst, **kw)

                old = signal.signal(signal.SIGTERM, module.stop)
                try:
                    with mock.patch.object(module.os, "link", link):
                        with self.assertRaises(module.Stopped):
                            if script == "render.py":
                                video = os.path.join(scratch, "v.mp4")
                                put(video, b"v")

                                def record(number):
                                    path = os.path.join(scratch, "r%d.md" % number)
                                    put(path, "r\n")
                                    return path

                                for folder in ("renders", "records"):
                                    os.makedirs(os.path.join(ws, folder))
                                module.claim(ws, video, record, "renders", "trip", "records", "render")
                            else:
                                made = os.path.join(scratch, "frames")
                                os.makedirs(made)
                                sheet = os.path.join(scratch, "sheet.tsv")
                                put(sheet, "x\n")
                                module.place(ws, RUN, "story", made, sheet)
                finally:
                    signal.signal(signal.SIGTERM, old)
                if script == "render.py":
                    self.assertEqual((os.listdir(os.path.join(ws, "renders")), os.listdir(os.path.join(ws, "records"))),
                                     (["trip-v1.mp4"], ["render-v1.md"]))
                else:
                    self.assertEqual(sorted(os.listdir(os.path.join(ws, "story"))), ["frames", "sheet.tsv"])

    def test_swap_between_the_two_publish_steps(self):
        # The run folder becomes a link to an outside folder that holds files of its own, between the two
        # publish steps: the script exits 1 with the refusal and leaves every outside file as it was.
        for script in ("render.py", "frames.py"):
            with self.subTest(script=script):
                module = load_tool(os.path.join(KIT, "tools", script))
                ws = os.path.realpath(make_tmp())
                scratch = os.path.join(ws, "_scratch", "x")
                os.makedirs(scratch)
                outside = os.path.join(os.path.realpath(make_tmp()), "elsewhere")
                kept = {"sheet.tsv": b"theirs\n", "trip-v1.mp4": b"their video"}
                for name, data in kept.items():
                    put(os.path.join(outside, name), data)
                moved = os.path.join(os.path.realpath(make_tmp()), "moved")
                swapped = "records" if script == "render.py" else "story"
                real_link = os.link

                def link(src, dst, **kw):
                    done = real_link(src, dst, **kw)
                    if not os.path.islink(os.path.join(ws, swapped)) and not os.path.isdir(moved):
                        os.rename(os.path.join(ws, swapped), moved)
                        make_dir_link(outside, os.path.join(ws, swapped))
                    return done

                def publish(argv):
                    if script == "render.py":
                        video = os.path.join(scratch, "v.mp4")
                        put(video, b"v")

                        def record(number):
                            path = os.path.join(scratch, "r%d.md" % number)
                            put(path, "r\n")
                            return path

                        for folder in ("renders", "records"):
                            os.makedirs(os.path.join(ws, folder))
                        module.claim(ws, video, record, "renders", "trip", "records", "render")
                    else:
                        made = os.path.join(scratch, "frames")
                        os.makedirs(made)
                        sheet = os.path.join(scratch, "sheet.tsv")
                        put(sheet, "x\n")
                        module.place(ws, RUN, "story", made, sheet)
                    return 0

                entry = "render" if script == "render.py" else "frames"
                sigs = tuple(getattr(signal, name) for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name))
                old = {each: signal.getsignal(each) for each in sigs}
                err = io.StringIO()
                try:
                    with mock.patch.object(module.os, "link", link), mock.patch.object(module, entry, publish), \
                            mock.patch.object(module.sys, "argv", [script, RUN]), contextlib.redirect_stderr(err):
                        code = module.main()
                finally:
                    for each, handler in old.items():
                        signal.signal(each, handler)
                self.assertEqual(code, 1, err.getvalue())
                self.assertTrue(err.getvalue().startswith("%s is outside the workspace. Why: " % swapped),
                                err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual({name: read_bytes(os.path.join(outside, name)) for name in os.listdir(outside)}, kept)
                if script == "render.py":
                    self.assertEqual(os.listdir(os.path.join(ws, "renders")), [])
                else:
                    self.assertIn("sheet.tsv was already put in place", err.getvalue())
                    self.assertIn(outside, err.getvalue())
                    self.assertEqual(os.listdir(moved), ["sheet.tsv"])

class ContactProtectedTest(TmpCase):
    def test_contact_refuses_out_or_scratch_in_footage(self):
        for where in ("out", "scratch"):
            with self.subTest(where=where):
                ws = video_workspace()
                target = os.path.join(ws, "footage", "kept")
                os.makedirs(target)
                put(os.path.join(ws, STORY, "list.tsv"), "s01\t\tone\n")
                out = os.path.join(STORY, "sheet.html")
                if where == "out":
                    make_dir_link(target, os.path.join(ws, "linked"))
                    out = os.path.join("linked", "sheet.html")
                else:
                    make_dir_link(target, os.path.join(ws, "_scratch"))
                result = run_tool(ws, "contact.py", [os.path.join(STORY, "list.tsv"), out])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("is inside footage/. Why: ", result.stderr)
                self.assertEqual(os.listdir(target), [])
                self.assertFalse(os.path.exists(os.path.join(ws, STORY, "sheet.html")))

    def test_contact_refuses_a_missing_folder_in_out(self):
        ws = video_workspace()
        put(os.path.join(ws, STORY, "list.tsv"), "s01\t\tone\n")
        result = run_tool(ws, "contact.py", [os.path.join(STORY, "list.tsv"), "missing/../sheet.html"])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(result.stderr.startswith("missing/.. is missing. Why: "), result.stderr)
        found = [os.path.join(top, name) for top, _, names in os.walk(ws) for name in names if name == "sheet.html"]
        self.assertEqual(found, [])

    def test_contact_refuses_dotdot_through_a_link_into_footage(self):
        ws = video_workspace()
        target = os.path.join(ws, "footage", "kept")
        os.makedirs(os.path.join(target, "inner"))
        put(os.path.join(ws, STORY, "list.tsv"), "s01\t\tone\n")
        make_dir_link(os.path.join(target, "inner"), os.path.join(ws, "linked"))
        result = run_tool(ws, "contact.py", [os.path.join(STORY, "list.tsv"), "linked/../sheet.html"])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("is inside footage/. Why: ", result.stderr)
        self.assertEqual(os.listdir(target), ["inner"])
        self.assertFalse(os.path.exists(os.path.join(ws, "sheet.html")))


if __name__ == "__main__":
    import unittest

    unittest.main()
