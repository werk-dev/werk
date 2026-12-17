"""The design kit's two scripts, shot.py and sheet.py, each run as the workspace copy in _tools/."""
import contextlib
import http.server
import io
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import threading
from unittest import mock

from helpers import LAYOUTS, PLUGIN, TmpCase, fake_browser, load_tool, make_dir_link, make_tmp, png_bytes, run_ws

KIT = os.path.join(PLUGIN, "kits", "design")
RUN = "sample"
FLAGS = ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check"]
PAGE = "<!doctype html><title>p</title><p>Hello</p>\n"


def design_workspace(layout="root"):
    """A workspace built by ws new from the design kit, with the run folder of 01_brief. Returns its path."""
    base = os.path.realpath(make_tmp())
    root = os.path.join(base, "ws one" if layout == "root" else "repo two")
    os.makedirs(root)
    if layout == "nested":
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    result = run_ws(["new", os.path.join(KIT, "plan.json"), "--dir", root], cwd=base)
    if result.returncode != 0:
        raise AssertionError(result.stdout + result.stderr)
    ws = root if layout == "root" else os.path.join(root, "werk")
    os.makedirs(os.path.join(ws, "stages", "01_brief", "output", RUN))
    return ws


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def run_tool(ws, script, args, env=None):
    return subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", script)] + list(args), cwd=ws,
                          capture_output=True, text=True, env=dict(os.environ, **(env or {})))


def scratch_files(ws):
    scratch = os.path.join(ws, "_scratch")
    return os.listdir(scratch) if os.path.isdir(scratch) else []


class ShotTest(TmpCase):
    def setUp(self):
        self.bin = os.path.join(make_tmp(), "bin one")
        self.browser = fake_browser(self.bin)

    def shot(self, ws, args, **env):
        return run_tool(ws, "shot.py", args, dict({"WERK_BROWSER": self.browser}, **env))

    def test_shot_table(self):
        draft = "stages/02_drafts/output/%s/" % RUN
        rows = [
            # (name, args, env, prepare, exit code, stderr start, OUT written)
            ("ok", ["page.html", "390", draft + "a-390.png"], {}, None, 0, "", True),
            ("scratch made", ["page.html", "390", draft + "a-390.png"], {}, "no scratch", 0, "", True),
            ("browser off", ["page.html", "390", draft + "a-390.png"],
             {"WERK_BROWSER": "", "PATH": self.bin + os.pathsep + os.environ.get("PATH", "")}, None, 3,
             "No browser found. Why: WERK_BROWSER is set and empty, which turns the browser off. Next: install "
             "one with /werk:tools, or save the screenshot yourself as %sa-390-pasted.png" % draft, False),
            ("no program", ["page.html", "390", draft + "a-390.png"], {"WERK_BROWSER": "no-such-browser"}, None,
             1, "WERK_BROWSER names no program", False),
            ("no file", ["page.html", "390", draft + "a-390.png"], {"FAKE_BROWSER_NOFILE": "1"}, None, 1,
             "The browser wrote no screenshot", False),
            ("wrong size", ["page.html", "390", draft + "a-390.png"], {"FAKE_BROWSER_SIZE": "1024,800"}, None, 1,
             "The screenshot is the wrong size. Why: the browser wrote 1024 by 800, not 390 by 844", False),
            ("browser fails", ["page.html", "390", draft + "a-390.png"], {"FAKE_BROWSER_EXIT": "5"}, None, 1,
             "The browser failed", False),
            ("out exists", ["page.html", "390", draft + "a-390.png"], {}, "out exists", 1,
             draft + "a-390.png is already there. Why: shot.py never writes over a screenshot", None),
            ("out name", ["page.html", "390", draft + "a.png"], {}, None, 1, "The out name is wrong", False),
            ("width other", ["page.html", "390", draft + "a-1280.png"], {}, None, 1, "The out name is wrong", False),
            ("width small", ["page.html", "199", draft + "a-199.png"], {}, None, 1, "The width is wrong", False),
            ("width word", ["page.html", "wide", draft + "a-wide.png"], {}, None, 1, "The width is wrong", False),
            ("page missing", ["gone.html", "390", draft + "a-390.png"], {}, None, 1, "The page is missing", False),
            ("unknown run", ["page.html", "390", "stages/02_drafts/output/other/a-390.png"], {}, None, 1,
             "The folder of stages/02_drafts/output/other/a-390.png is missing", False),
            ("not a stage", ["page.html", "390", "stages/notes/output/%s/a-390.png" % RUN], {}, "notes", 1,
             "The folder of stages/notes/output/%s/a-390.png is missing" % RUN, False),
            ("first stage is a folder", ["page.html", "390", draft + "a-390.png"], {}, "00 file", 0, "", True),
            ("unwritable", ["page.html", "390", draft + "a-390.png"], {}, "read-only", 1,
             "The screenshot was not saved. Why: ", False),
            ("outside stages", ["page.html", "390", "pics/a-390.png"], {}, None, 1,
             "The folder of pics/a-390.png is missing", False),
            ("arguments", ["page.html", "390"], {}, None, 1, "shot.py needs PAGE WIDTH OUT", None),
        ]
        for layout in LAYOUTS:
            for name, args, env, prepare, code, start, written in rows:
                if os.name == "nt" and prepare == "read-only":
                    continue
                with self.subTest(layout=layout, row=name):
                    ws = design_workspace(layout)
                    put(os.path.join(ws, "page.html"), PAGE)
                    if prepare == "00 file":
                        put(os.path.join(ws, "stages", "00_notes"), b"not a stage")
                    if prepare == "notes":
                        os.makedirs(os.path.join(ws, "stages", "notes"))
                    if prepare == "read-only":
                        os.makedirs(os.path.join(ws, draft))
                        os.chmod(os.path.join(ws, draft), 0o555)
                    if prepare == "no scratch":
                        self.assertFalse(os.path.exists(os.path.join(ws, "_scratch")))
                    out = os.path.join(ws, args[-1]) if len(args) == 3 else None
                    if prepare == "out exists":
                        put(out, b"mine")
                    try:
                        result = self.shot(ws, args, **env)
                    finally:
                        if prepare == "read-only":
                            os.chmod(os.path.join(ws, draft), 0o755)
                    self.assertEqual(result.returncode, code, result.stderr)
                    if start:
                        self.assertTrue(result.stderr.startswith(start), result.stderr)
                    else:
                        self.assertEqual(result.stderr, "")
                    if code == 0:
                        self.assertEqual(result.stdout, "%s: 390 by 844\n" % args[-1])
                        self.assertEqual(read_bytes(out), png_bytes(390, 844))
                    elif written is False:
                        self.assertFalse(os.path.exists(out))
                    if prepare == "out exists":
                        self.assertEqual(read_bytes(out), b"mine")
                    self.assertEqual(scratch_files(ws), [])
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertFalse(os.path.exists(os.path.join(ws, "stages", "notes", "output")))

    def test_shot_passes_the_measured_flags(self):
        ws = design_workspace()
        self.assertTrue(ws.endswith(os.sep + "ws one"))
        put(os.path.join(ws, "stages", "04_build", "output", RUN, "screen.html"), PAGE)
        log = os.path.join(make_tmp(), "log.jsonl")
        page = "stages/04_build/output/%s/screen.html#empty" % RUN
        for name in ("a", "b"):
            out = "stages/05_review/output/%s/%s-1280.png" % (RUN, name)
            result = self.shot(ws, [page, "1280", out], FAKE_BROWSER_LOG=log)
            self.assertEqual(result.returncode, 0, result.stderr)
        with open(log, encoding="utf-8") as handle:
            calls = [json.loads(line) for line in handle]
        self.assertEqual(len(calls), 2)
        profiles = []
        for args in calls:
            self.assertEqual(args[:5], FLAGS)
            self.assertIn("--window-size=1280,800", args)
            profile = [arg.split("=", 1)[1] for arg in args if arg.startswith("--user-data-dir=")][0]
            self.assertTrue(profile.startswith(os.path.join(ws, "_scratch") + os.sep), profile)
            profiles.append(profile)
            url = args[-1]
            self.assertTrue(url.startswith("file:///"), url)
            self.assertIn("/ws%20one/", url)
            self.assertTrue(url.endswith("/stages/04_build/output/%s/screen.html#empty" % RUN), url)
        self.assertNotEqual(profiles[0], profiles[1])
        self.assertEqual(scratch_files(ws), [])

    def test_shot_height_option(self):
        ws = design_workspace()
        put(os.path.join(ws, "page.html"), PAGE)
        out = "stages/02_drafts/output/%s/long-390.png" % RUN
        result = self.shot(ws, ["page.html", "390", out, "--height", "2000"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "%s: 390 by 2000\n" % out)
        self.assertEqual(read_bytes(os.path.join(ws, out)), png_bytes(390, 2000))

    def test_shot_height_any_positive_number(self):
        ws = design_workspace()
        put(os.path.join(ws, "page.html"), PAGE)
        out = "stages/02_drafts/output/%s/tall-390.png" % RUN
        result = self.shot(ws, ["page.html", "390", out, "--height", "20000"], FAKE_BROWSER_SIZE="390,20000")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        result = self.shot(ws, ["page.html", "390", out.replace("tall", "flat"), "--height", "0"])
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("The height is wrong"), result.stderr)

    def test_shot_interrupt_leaves_scratch_empty(self):
        ws = design_workspace()
        put(os.path.join(ws, "page.html"), PAGE)
        shot = load_tool(os.path.join(ws, "_tools", "shot.py"))
        out = os.path.join(ws, "stages", "01_brief", "output", RUN, "a-390.png")
        with mock.patch.object(shot.subprocess, "run", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                shot.shoot([os.path.join(ws, "page.html"), "390", out], {"WERK_BROWSER": self.browser})
        self.assertEqual(scratch_files(ws), [])
        self.assertFalse(os.path.exists(out))

    def test_find_browser_order(self):
        shot = load_tool(os.path.join(KIT, "tools", "shot.py"))
        folder = os.path.join(make_tmp(), "path one")
        found = {name: fake_browser(folder, name) for name in shot.PATH_NAMES}
        env = {"PATH": folder}
        for name in shot.PATH_NAMES:
            with self.subTest(name=name):
                self.assertEqual(os.path.normcase(shot.find_browser(env, apps=())[0]), os.path.normcase(found[name]))
                os.remove(found[name])
        self.assertEqual(shot.find_browser(env, apps=())[0], None)
        mine = fake_browser(folder, "mine")
        chrome = fake_browser(folder, "google-chrome")
        self.assertEqual(os.path.normcase(shot.find_browser(dict(env, WERK_BROWSER=mine), apps=())[0]),
                         os.path.normcase(mine))
        self.assertEqual(os.path.normcase(shot.find_browser(dict(env, WERK_BROWSER="mine"), apps=())[0]),
                         os.path.normcase(mine))
        self.assertEqual(shot.find_browser(dict(env, WERK_BROWSER=""), apps=()),
                         (None, "WERK_BROWSER is set and empty, which turns the browser off"))
        with self.assertRaises(shot.Refusal):
            shot.find_browser(dict(env, WERK_BROWSER="no-such-browser"), apps=())
        app = os.path.join(make_tmp(), "Some Browser")
        put(app, b"")
        empty = {"PATH": os.path.join(make_tmp(), "nothing")}
        self.assertEqual(shot.find_browser(empty, apps=(app,), platform="darwin")[0], app)
        self.assertEqual(shot.find_browser(empty, apps=(app,), platform="linux")[0], None)
        self.assertEqual(shot.find_browser(empty, apps=(os.path.dirname(app),), platform="darwin")[0], None)
        self.assertEqual(os.path.normcase(shot.find_browser(env, apps=(app,), platform="darwin")[0]),
                         os.path.normcase(chrome))
        self.assertEqual(shot.find_browser(empty, apps=(app,), platform="win32")[0], app)
        # Windows default Chrome/Chromium/Edge discovery via LOCALAPPDATA / PROGRAMFILES
        win_root = make_tmp()
        edge = os.path.join(win_root, "Microsoft", "Edge", "Application", "msedge.exe")
        put(edge, b"")
        win_env = {"PATH": empty["PATH"], "LOCALAPPDATA": win_root,
                   "PROGRAMFILES": os.path.join(win_root, "none1"),
                   "PROGRAMFILES(X86)": os.path.join(win_root, "none2")}
        self.assertEqual(shot.find_browser(win_env, platform="win32")[0], edge)
        win_chrome = os.path.join(win_root, "Google", "Chrome", "Application", "chrome.exe")
        put(win_chrome, b"")
        self.assertEqual(shot.find_browser(win_env, platform="win32")[0], win_chrome)

    def test_png_size(self):
        shot = load_tool(os.path.join(KIT, "tools", "shot.py"))
        folder = make_tmp()
        cases = [("good.png", png_bytes(390, 844), (390, 844)),
                 ("photo.png", b"\xff\xd8\xff\xe0" + b"\x00" * 40, None),
                 ("short.png", png_bytes(390, 844)[:20], None),
                 ("empty.png", b"", None)]
        for name, data, size in cases:
            with self.subTest(name=name):
                put(os.path.join(folder, name), data)
                self.assertEqual(shot.png_size(os.path.join(folder, name)), size)
        self.assertIsNone(shot.png_size(os.path.join(folder, "missing.png")))

    def test_shot_outside_a_workspace_refuses(self):
        folder = make_tmp()
        put(os.path.join(folder, "page.html"), PAGE)
        result = subprocess.run([sys.executable, "-I", os.path.join(KIT, "tools", "shot.py"), "page.html", "390",
                                 "a-390.png"], cwd=folder, capture_output=True, text=True,
                                env=dict(os.environ, WERK_BROWSER=self.browser))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Next: run the workspace's copy in _tools/", result.stderr)
        self.assertEqual(sorted(os.listdir(folder)), ["page.html"])
        self.assertFalse(os.path.exists(os.path.join(KIT, "_scratch")))


class SheetTest(TmpCase):
    def drafts(self, ws, names=("a", "b", "c")):
        folder = os.path.join(ws, "stages", "02_drafts", "output", RUN)
        for name in names:
            put(os.path.join(folder, name + ".html"), PAGE)
        return folder

    def sheet(self, ws, out="stages/03_pick/output/%s/sheet.html" % RUN):
        return run_tool(ws, "sheet.py", ["stages/02_drafts/output/%s" % RUN, out])

    def test_sheet_same_bytes_twice(self):
        ws = design_workspace()
        folder = self.drafts(ws)
        put(os.path.join(folder, "a-390.png"), png_bytes(390, 844))
        for out in ("one", "two"):
            result = self.sheet(ws, "stages/03_pick/output/%s/%s.html" % (RUN, out))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "stages/03_pick/output/%s/%s.html: 3 drafts\n" % (RUN, out))
        pick = os.path.join(ws, "stages", "03_pick", "output", RUN)
        self.assertEqual(read_bytes(os.path.join(pick, "one.html")), read_bytes(os.path.join(pick, "two.html")))

    def test_sheet_labels_and_order(self):
        ws = design_workspace()
        folder = self.drafts(ws, ("c", "a", "b"))
        put(os.path.join(folder, "a-390.png"), png_bytes(390, 844))
        put(os.path.join(folder, "a-390-pasted.png"), png_bytes(780, 1688))
        put(os.path.join(folder, "a-1280.png"), png_bytes(1280, 800))
        put(os.path.join(folder, "b-390-pasted.jpg"), b"\xff\xd8\xff\xe0")
        put(os.path.join(folder, "notes.txt"), "x")
        sheet = load_tool(os.path.join(KIT, "tools", "sheet.py"))
        self.assertEqual(sheet.drafts(folder), ["a", "b", "c"])
        self.assertEqual(sheet.WIDTHS, (390, 1280))
        result = self.sheet(ws)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertTrue(text.startswith("<!doctype html>"))
        self.assertIn("<title>Drafts side by side</title>", text)
        narrow, wide = text.split("<section")[1:]
        self.assertIn("<h2>390 wide</h2>", narrow)
        self.assertIn("<h2>1280 wide</h2>", wide)
        for part in (narrow, wide):
            self.assertLess(part.index(">a<"), part.index(">b<"))
            self.assertLess(part.index(">b<"), part.index(">c<"))
        self.assertIn('src="../../../02_drafts/output/sample/a-390.png"', narrow)
        self.assertNotIn("a-390-pasted.png", text)
        self.assertIn('src="../../../02_drafts/output/sample/b-390-pasted.jpg"', narrow)
        self.assertEqual(narrow.count("no screenshot"), 1)
        self.assertEqual(wide.count("no screenshot"), 2)

    def test_sheet_paths_are_relative(self):
        for layout, name in (("root", "ws one"), ("nested", "repo two")):
            with self.subTest(layout=layout):
                ws = design_workspace(layout)
                self.assertIn(os.sep + name, ws)
                folder = self.drafts(ws, ("c", "d"))
                for draft in ("c", "d"):
                    for width in (390, 1280):
                        put(os.path.join(folder, "%s-%d.png" % (draft, width)), png_bytes(width, 10))
                result = self.sheet(ws)
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                with open(os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html"),
                          encoding="utf-8") as handle:
                    text = handle.read()
                sources = [part.split('"', 1)[0] for part in text.split('src="')[1:]]
                self.assertEqual(len(sources), 4)
                for source in sources:
                    self.assertTrue(source.startswith("../../../02_drafts/output/"), source)
                self.assertNotIn(ws, text)
                self.assertNotIn(name, text)

    def test_sheet_refuses_a_folder_that_is_not_a_stage(self):
        ws = design_workspace()
        self.drafts(ws, ("a", "b"))
        os.makedirs(os.path.join(ws, "stages", "notes"))
        result = self.sheet(ws, "stages/notes/output/%s/sheet.html" % RUN)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("The folder of stages/notes/output/%s/sheet.html is missing" % RUN),
                        result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, "stages", "notes", "output")))

    def test_sheet_skips_a_stage_shaped_file(self):
        ws = design_workspace()
        self.drafts(ws, ("a", "b"))
        put(os.path.join(ws, "stages", "00_notes"), b"not a stage")
        result = self.sheet(ws)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_sheet_leaves_an_out_that_appears_meanwhile(self):
        ws = design_workspace()
        self.drafts(ws, ("a", "b"))
        sheet = load_tool(os.path.join(ws, "_tools", "sheet.py"))
        out = os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html")
        render = sheet.render

        def racing(folder, path):
            put(out, b"theirs")
            return render(folder, path)

        err = io.StringIO()
        argv = ["sheet.py", os.path.join(ws, "stages", "02_drafts", "output", RUN), out]
        with mock.patch.object(sheet, "render", side_effect=racing), mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stderr(err):
            self.assertEqual(sheet.main(), 1)
        self.assertIn("Why: sheet.py never writes over a sheet", err.getvalue())
        self.assertEqual(read_bytes(out), b"theirs")
        self.assertEqual(scratch_files(ws), [])

    def test_sheet_mode_is_a_plain_file_mode(self):
        if os.name == "nt":
            self.skipTest("POSIX umask and 0o644 mode bits")
        ws = design_workspace()
        self.drafts(ws, ("a", "b"))
        mask = os.umask(0o022)
        try:
            result = self.sheet(ws)
        finally:
            os.umask(mask)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        mode = os.stat(os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html")).st_mode & 0o777
        self.assertEqual(mode, 0o644)

    def test_sheet_temporary_file_left_after_publishing_fails(self):
        ws = design_workspace()
        self.drafts(ws, ("a", "b"))
        sheet = load_tool(os.path.join(ws, "_tools", "sheet.py"))
        out = os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html")
        err = io.StringIO()
        argv = ["sheet.py", os.path.join(ws, "stages", "02_drafts", "output", RUN), out]
        with mock.patch.object(sheet.os, "remove", side_effect=PermissionError(13, "Permission denied")), \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
            self.assertEqual(sheet.main(), 1)
        self.assertTrue(err.getvalue().startswith("The temporary sheet was not removed. Why: "), err.getvalue())
        self.assertIn(". Next: remove it yourself", err.getvalue())
        self.assertTrue(os.path.isfile(out))

    def test_sheet_file_system_failures(self):
        ws = design_workspace()
        self.drafts(ws, ("a", "b"))
        pick = os.path.join(ws, "stages", "03_pick", "output", RUN)
        os.makedirs(pick)
        if os.name != "nt":
            os.chmod(pick, 0o555)
            try:
                result = self.sheet(ws)
            finally:
                os.chmod(pick, 0o755)
            self.assertEqual(result.returncode, 1)
            self.assertTrue(result.stderr.startswith("The sheet was not saved. Why: "), result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        sheet = load_tool(os.path.join(ws, "_tools", "sheet.py"))
        out = os.path.join(pick, "sheet.html")
        with mock.patch.object(sheet.os, "write", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(sheet.Refusal):
                sheet.build([os.path.join(ws, "stages", "02_drafts", "output", RUN), out])
        self.assertFalse(os.path.exists(out))
        self.assertEqual(scratch_files(ws), [])
        remove = os.remove

        def refuse_out(path, *args, **kwargs):
            if os.path.abspath(path) == out:
                raise PermissionError(13, "Permission denied", path)
            return remove(path, *args, **kwargs)

        with mock.patch.object(sheet.os, "write", side_effect=OSError(28, "No space left on device")), \
                mock.patch.object(sheet.os, "remove", side_effect=refuse_out), \
                mock.patch.object(sheet.os, "unlink", side_effect=refuse_out):
            with self.assertRaises(sheet.Refusal) as caught:
                sheet.build([os.path.join(ws, "stages", "02_drafts", "output", RUN), out])
        self.assertIn("No space left on device", str(caught.exception))
        self.assertFalse(os.path.exists(out))
        self.assertEqual(scratch_files(ws), [])
        result = self.sheet(ws)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_sheet_row_fits_the_window(self):
        ws = design_workspace()
        folder = self.drafts(ws, ("a", "b"))
        for name in ("a", "b"):
            put(os.path.join(folder, name + "-390.png"), png_bytes(390, 844))
            put(os.path.join(folder, name + "-1280.png"), png_bytes(1280, 800))
        result = self.sheet(ws)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn(".row{display:flex;gap:24px;align-items:flex-start}", text)
        self.assertIn("img{display:block;width:100%;height:auto;", text)
        self.assertNotIn("overflow-x", text)
        self.assertNotIn('width="', text)
        narrow, wide = text.split("<section")[1:]
        for part, width in ((narrow, 390), (wide, 1280)):
            self.assertEqual(part.count("<figure"), 2)
            self.assertEqual(part.count('<figure style="flex:0 1 %dpx;min-width:0">' % width), 2)
        images = re.findall(r'<img src="([^"]+)"', text)
        self.assertEqual(len(images), 4)
        for source in images:
            self.assertIn('<a href="%s"><img src="%s"' % (source, source), text)
        self.assertEqual(text.count("<a href="), 4)
        self.assertEqual(text.count("</a>"), 4)

    def test_sheet_long_label_wraps(self):
        ws = design_workspace()
        self.drafts(ws, ("a" * 60, "b"))
        result = self.sheet(ws)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("figcaption{font-weight:600;margin-bottom:8px;overflow-wrap:anywhere}", text)
        self.assertIn(".gap{box-sizing:border-box;width:100%;margin:0;padding:8px 0;border:0;"
                      "border-top:1px dashed #999;border-bottom:1px dashed #999;overflow-wrap:anywhere}", text)
        self.assertIn("<figcaption>%s</figcaption>" % ("a" * 60), text)

    def test_sheet_scratch_link_outside_refused(self):
        ws = design_workspace()
        self.drafts(ws, ("a", "b"))
        outside = make_tmp()
        make_dir_link(outside, os.path.join(ws, "_scratch"))
        result = self.sheet(ws)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("_scratch/ is outside the workspace. Why: "), result.stderr)
        self.assertEqual(os.listdir(outside), [])
        self.assertFalse(os.path.exists(os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html")))

    def test_sheet_refuses_one_draft_and_existing_out(self):
        ws = design_workspace()
        self.drafts(ws, ("a",))
        result = self.sheet(ws)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("Too few drafts"), result.stderr)
        self.drafts(ws, ("b",))
        out = os.path.join(ws, "stages", "03_pick", "output", RUN, "sheet.html")
        put(out, b"mine")
        result = self.sheet(ws)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Why: sheet.py never writes over a sheet", result.stderr)
        self.assertEqual(read_bytes(out), b"mine")
        result = self.sheet(ws, "stages/03_pick/output/%s/sheet.txt" % RUN)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("The out name is wrong"), result.stderr)
        result = self.sheet(ws, "stages/03_pick/output/other/sheet.html")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Next: ws make run other", result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, "stages", "03_pick", "output", "other")))


class Answering(http.server.BaseHTTPRequestHandler):
    """Answers every GET with the status and headers its server holds; counts the requests."""

    def do_GET(self):
        self.server.requests += 1
        self.send_response(self.server.status)
        for name, value in self.server.headers:
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def answering(status=200, headers=()):
    """A local http.server on 127.0.0.1 in a thread, closed in every case; yields it with .url."""
    server = http.server.HTTPServer(("127.0.0.1", 0), Answering)
    server.status, server.headers, server.requests = status, list(headers), 0
    server.url = "http://127.0.0.1:%d/screen" % server.server_address[1]
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def closed_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ShotFrameTest(TmpCase):
    def setUp(self):
        self.bin = os.path.join(make_tmp(), "bin one")
        self.browser = fake_browser(self.bin)
        self.keep = os.path.join(make_tmp(), "kept")
        self.log = os.path.join(make_tmp(), "log.jsonl")
        self.shotpy = load_tool(os.path.join(KIT, "tools", "shot.py"))

    def shot(self, ws, args, **env):
        """shot.py with no proxy from the environment (loopback stays direct); env goes on top."""
        base = {key: value for key, value in os.environ.items() if not key.lower().endswith("_proxy")}
        base.update(no_proxy="127.0.0.1", NO_PROXY="127.0.0.1", WERK_BROWSER=self.browser,
                    FAKE_BROWSER_KEEP=self.keep, FAKE_BROWSER_LOG=self.log)
        base.update(env)
        return subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", "shot.py")] + list(args), cwd=ws,
                              capture_output=True, text=True, env=base)

    def urls(self):
        if not os.path.isfile(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            return [json.loads(line)[-1] for line in handle]

    def kept(self):
        with open(os.path.join(self.keep, "page.html"), encoding="utf-8") as handle:
            return handle.read()

    def test_narrow_shot_goes_through_a_frame(self):
        self.assertEqual(self.shotpy.MIN_DIRECT, 500)
        ws = design_workspace()
        self.assertTrue(ws.endswith(os.sep + "ws one"))
        put(os.path.join(ws, "page.html"), PAGE)
        page = pathlib.Path(os.path.join(ws, "page.html")).as_uri() + "#empty"
        for height, args in ((844, []), (600, ["--height", "600"])):
            with self.subTest(height=height):
                out = "stages/01_brief/output/%s/h%d-390.png" % (RUN, height)
                result = self.shot(ws, ["page.html#empty", "390", out] + args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "%s: 390 by %d\n" % (out, height))
                url = self.urls()[-1]
                self.assertTrue(url.startswith(pathlib.Path(os.path.join(ws, "_scratch")).as_uri() + "/"), url)
                self.assertTrue(url.endswith("/frame.html"), url)
                text = self.kept()
                self.assertEqual(text, self.shotpy.frame_page(page, 390, height))
                self.assertIn("width:390px;height:%dpx" % height, text)
                self.assertIn('src="file://', text)
                self.assertIn("ws%20one", text)
                self.assertIn('#empty"', text)
                self.assertEqual(scratch_files(ws), [])

    def test_wide_shot_is_direct(self):
        ws = design_workspace()
        put(os.path.join(ws, "page.html"), PAGE)
        page = pathlib.Path(os.path.join(ws, "page.html")).as_uri()
        for width in (500, 1280):
            with self.subTest(width=width):
                result = self.shot(ws, ["page.html", str(width), "stages/01_brief/output/%s/a-%d.png" % (RUN, width)])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.urls()[-1], page)
                self.assertEqual(self.kept(), PAGE)
                self.assertFalse(any(url.endswith("frame.html") for url in self.urls()))

    def test_frame_page_escapes_the_url(self):
        self.assertEqual(
            self.shotpy.frame_page('http://h/a?x="1"&y=<b>', 390, 844),
            "<!doctype html>\n<meta charset=\"utf-8\">\n<title>frame</title>\n"
            "<style>html,body{margin:0;overflow:hidden;background:#fff}"
            "iframe{display:block;border:0;width:390px;height:844px}</style>\n"
            '<iframe src="http://h/a?x=&quot;1&quot;&amp;y=&lt;b&gt;"></iframe>\n')

    def test_narrow_http_page_headers(self):
        ws = design_workspace()
        draft = "stages/01_brief/output/%s/" % RUN
        rows = [
            ("x-frame-options", 200, [("X-Frame-Options", "DENY")], 3, "X-Frame-Options"),
            ("frame-ancestors", 200, [("Content-Security-Policy", "frame-ancestors 'none'")], 3,
             "Content-Security-Policy"),
            ("other policy", 200, [("Content-Security-Policy", "default-src 'self'")], 0, None),
            ("not found", 404, [], 0, None),
            ("refused with 403", 403, [("X-Frame-Options", "SAMEORIGIN")], 3, "X-Frame-Options"),
            ("redirect", 302, [("Location", "/elsewhere")], 3, ("redirect", 302, "/elsewhere")),
            ("redirect without location", 302, [], 3, ("redirect", 302, None)),
            ("moved for good", 301, [("Location", "http://127.0.0.1:1/final")], 3,
             ("redirect", 301, "http://127.0.0.1:1/final")),
            ("redirect that forbids", 302, [("Location", "/elsewhere"), ("X-Frame-Options", "DENY")], 3,
             "X-Frame-Options"),
            ("report uri", 200, [("Content-Security-Policy", "default-src 'self'; report-uri /csp/frame-ancestors")],
             0, None),
            ("redirect to a broken location", 302, [("Location", "http://["), ("X-Frame-Options", "DENY")], 3,
             "X-Frame-Options"),
            ("tab after the name", 200, [("Content-Security-Policy", "frame-ancestors\t'none'")], 3,
             "Content-Security-Policy"),
            ("second directive", 200, [("Content-Security-Policy", "default-src 'self';  Frame-Ancestors 'self'")],
             3, "Content-Security-Policy"),
        ]
        for name, status, headers, code, header in rows:
            with self.subTest(row=name):
                out = draft + "%s-390.png" % name.replace(" ", "-")
                with answering(status, headers) as server:
                    result = self.shot(ws, [server.url, "390", out])
                    self.assertEqual(server.requests, 1)
                self.assertEqual(result.returncode, code, result.stderr)
                if code == 3 and isinstance(header, tuple):
                    _, status_code, location = header
                    where = " and sends the browser to %s" % location if location else " with no Location"
                    self.assertEqual(result.stderr, (
                        "This page redirects. Why: the server answers %d%s, and one request cannot see the frame "
                        "policy of the page it leads to. Next: shoot the final address%s, or save the screenshot "
                        "yourself as %s-pasted.png\n"
                        % (status_code, where, " (%s)" % location if location else "", out[:-len(".png")])))
                    self.assertFalse(os.path.exists(os.path.join(ws, out)))
                elif code == 3:
                    self.assertEqual(result.stderr, (
                        "This page cannot be shot at 390 wide. Why: its server forbids frames (%s), and the browser "
                        "lays a page out no narrower than 500. Next: save the screenshot yourself as %s-pasted.png\n"
                        % (header, out[:-len(".png")])))
                    self.assertFalse(os.path.exists(os.path.join(ws, out)))
                else:
                    self.assertIn('<iframe src="%s"></iframe>' % server.url, self.kept())
                self.assertEqual(scratch_files(ws), [])
        url = "http://127.0.0.1:%d/screen" % closed_port()
        result = self.shot(ws, [url, "390", draft + "closed-390.png"])
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("The page did not answer. Why: "), result.stderr)
        self.assertTrue(result.stderr.endswith(
            "Next: start the project's own dev server, then run this again\n"), result.stderr)
        with answering(200, [("X-Frame-Options", "DENY")]) as server:
            result = self.shot(ws, [server.url, "1280", draft + "wide-1280.png"])
            self.assertEqual(server.requests, 0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.urls()[-1], server.url)

    def test_unparsable_url_did_not_answer(self):
        ws = design_workspace()
        result = self.shot(ws, ["http://[", "390", "stages/01_brief/output/%s/bad-390.png" % RUN])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(result.stderr.startswith("The page did not answer. Why: "), result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_header_request_honours_the_proxy(self):
        ws = design_workspace()
        with answering(200, [("X-Frame-Options", "DENY")]) as server:
            proxy = server.url.rsplit("/", 1)[0]
            result = self.shot(ws, ["http://page.invalid/screen", "390", "stages/01_brief/output/%s/p-390.png" % RUN],
                               http_proxy=proxy, HTTP_PROXY=proxy, no_proxy="", NO_PROXY="")
            self.assertEqual(server.requests, 1)
        self.assertEqual(result.returncode, 3, result.stderr)

    def test_malformed_answer_did_not_answer(self):
        ws = design_workspace()
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)

        def answer():
            connection, _ = listener.accept()
            with connection:
                connection.recv(4096)
                connection.sendall(b"garbage\r\n\r\n")

        listener.settimeout(15)
        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        try:
            url = "http://127.0.0.1:%d/screen" % listener.getsockname()[1]
            result = self.shot(ws, [url, "390", "stages/01_brief/output/%s/broken-390.png" % RUN])
        finally:
            thread.join(15)
            listener.close()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(result.stderr.startswith("The page did not answer. Why: "), result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_scratch_link_outside_refused(self):
        ws = design_workspace()
        put(os.path.join(ws, "page.html"), PAGE)
        outside = make_tmp()
        make_dir_link(outside, os.path.join(ws, "_scratch"))
        result = self.shot(ws, ["page.html", "390", "stages/01_brief/output/%s/a-390.png" % RUN])
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("_scratch/ is outside the workspace. Why: "), result.stderr)
        self.assertIn(". Next: ", result.stderr)
        self.assertEqual(os.listdir(outside), [])
        self.assertEqual(self.urls(), [])

    def test_out_outside_the_workspace_refused(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = design_workspace(layout)
                put(os.path.join(ws, "page.html"), PAGE)
                outside = make_tmp()
                make_dir_link(outside, os.path.join(ws, "pics"))
                for out in (os.path.join(outside, "a-390.png"), "pics/a-390.png"):
                    result = self.shot(ws, ["page.html", "390", out])
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stderr, (
                        "OUT is outside the workspace. Why: a screenshot lives in a run folder, and a trial shot in "
                        "_scratch/. Next: python3 -I _tools/shot.py \"page.html\" 390 \"_scratch/a-390.png\"\n"))
                    self.assertEqual(os.listdir(outside), [])
                self.assertFalse(os.path.exists(os.path.join(ws, "_scratch")))
                result = self.shot(ws, ["page.html", "390", "_scratch/trial-390.png"])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(read_bytes(os.path.join(ws, "_scratch", "trial-390.png")), png_bytes(390, 844))
                self.assertEqual(scratch_files(ws), ["trial-390.png"])


if __name__ == "__main__":
    import unittest
    unittest.main()
