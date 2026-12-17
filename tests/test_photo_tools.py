"""The photo kit's scripts, ingest.py, thumbs.py and export.py, each run as the workspace copy in _tools/ with the
fake ffmpeg and exiftool first on PATH."""
import ast
import inspect
import json
import os
import signal
import stat
import subprocess
import sys
import time
from unittest import mock
import unittest

from helpers import LAYOUTS, PLUGIN, TmpCase, fake_media, fake_media_tools, load_tool, make_dir_link, make_tmp, run_ws
from test_video_tools import link_into, second_protected, logged, media_info, put, read_bytes, readers_block, run_tool, scratch_files, sha256

KIT = os.path.join(PLUGIN, "kits", "photo")
RUN = "beach"
INGEST = "stages/02_ingest/output/" + RUN
CULL = "stages/03_cull/output/" + RUN
EDIT = "stages/04_edit/output/" + RUN
EXPORT = "stages/05_export/output/" + RUN
PASSED = "%s of %s has passed. Why: a passed stage is locked. Next: ws check %s %s --reopen '<words>'\n"
TAGS = {"Artist": "The owner", "Copyright": "2026 the owner", "GPSLatitude": 38.7, "GPSLongitude": -9.1,
        "ICC_Profile": "wide gamut"}
ORIGINALS = {
    "b.jpg": fake_media("jpg", width=600, height=400),
    "a.JPG": fake_media("jpg", width=6000, height=4000, tags=TAGS),
    "sub dir/c.nef": fake_media("nef", width=6000, height=4000, preview={"width": 1620, "height": 1080},
                                tags={"Orientation": 8, "Artist": "The owner"}),
    ".hidden.jpg": fake_media("jpg", width=60, height=40),
    "notes.txt": "notes\n",
}
EDITS_HEADER = "| id | action | file |\n| --- | --- | --- |\n"
MANIFEST_HEADER = "id\tfile\tbytes\tsha256\n"


def brief_text(folder=".", picks="1-3", export="web"):
    return "# Brief\n\n## Shoot\n\n- folder: %s\n- picks: %s\n- export: %s\n" % (folder, picks, export)


def picks_text(ids):
    return "# Picks\n\n## Picks\n\n" + "".join("- %s\n" % ident for ident in ids)


def edits_text(rows):
    return "# Edits\n\n## Edits\n\n" + EDITS_HEADER + "".join("| %s | %s | %s |\n" % row for row in rows)


def photo_workspace(layout="root", originals=True):
    """A workspace built by ws new from the photo kit, with originals/ (a real folder holding ORIGINALS when
    originals) and the brief, picks (p0001) and edits (p0001 as shot) of RUN. Returns its path."""
    base = os.path.realpath(make_tmp())
    root = os.path.join(base, "ws one" if layout == "root" else "repo two")
    os.makedirs(root)
    if layout == "nested":
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    result = run_ws(["new", os.path.join(KIT, "plan.json"), "--dir", root], cwd=base)
    if result.returncode != 0:
        raise AssertionError(result.stdout + result.stderr)
    ws = root if layout == "root" else os.path.join(root, "werk")
    os.makedirs(os.path.join(ws, "originals"))
    if originals:
        for name, data in ORIGINALS.items():
            put(os.path.join(ws, "originals", name), data)
    write_run(ws)
    return ws


def write_run(ws, brief=None, picks=None, edits=None):
    put(os.path.join(ws, "stages", "01_brief", "output", RUN, "brief.md"), brief or brief_text())
    put(os.path.join(ws, CULL, "picks.md"), picks or picks_text(["p0001"]))
    put(os.path.join(ws, EDIT, "edits.md"), edits or edits_text([("p0001", "as shot", "-")]))


def manifest_rows(ws, relative=INGEST + "/manifest.tsv"):
    with open(os.path.join(ws, relative), encoding="utf-8") as handle:
        lines = handle.read().split("\n")
    return [line.split("\t") for line in lines[1:-1]]


def thumb_names(ws):
    """id -> the thumbnail name thumbs.py gives it: <id>-<first 12 characters of the sha256>.jpg."""
    return {row[0]: "%s-%s.jpg" % (row[0], row[3][:12]) for row in manifest_rows(ws)}


def ingested(test, ws):
    result = run_tool(ws, "ingest.py", [RUN])
    test.assertEqual(result.returncode, 0, result.stderr)
    return result


def run_tool_timeout(ws, script, args, seconds):
    """run_tool with a timeout, so a script that blocks fails the test instead of hanging it."""
    tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
    env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""))
    return subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", script)] + list(args), cwd=ws,
                          capture_output=True, text=True, env=env, timeout=seconds)


def no_tools_bin():
    """A folder holding the fake ffmpeg and ffprobe but no exiftool."""
    tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
    os.remove(os.path.join(tools, "exiftool.cmd" if os.name == "nt" else "exiftool"))
    return tools


class IngestTest(TmpCase):
    def test_ingest_ids_and_hashes(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                result = run_tool(ws, "ingest.py", [RUN])
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                names = ["a.JPG", "b.jpg", "sub dir/c.nef"]
                paths = [os.path.join(ws, "originals", name) for name in names]
                total = sum(os.path.getsize(path) for path in paths)
                self.assertEqual(result.stdout, "%s/manifest.tsv: 3 originals, %d bytes; 2 other files skipped\n"
                                 % (INGEST, total))
                manifest = os.path.join(ws, INGEST, "manifest.tsv")
                self.assertEqual(read_bytes(manifest).decode(), MANIFEST_HEADER + "".join(
                    "p%04d\t%s\t%d\t%s\n" % (n, name, os.path.getsize(path), sha256(path))
                    for n, (name, path) in enumerate(zip(names, paths), 1)))
                self.assertEqual(stat.S_IMODE(os.stat(manifest).st_mode), 0o444)
                self.assertEqual(scratch_files(ws), [])
        ingest = load_tool(os.path.join(KIT, "tools", "ingest.py"))
        self.assertEqual([ingest.size_text(n) for n in (999, 1500, 2500000, 6100000000)],
                         ["999 bytes", "1.5 kB", "2.5 MB", "6.1 GB"])

    def test_ingest_many_files(self):
        ws = photo_workspace(originals=False)
        for n in range(3000):
            put(os.path.join(ws, "originals", "many", "%04d.jpg" % n), b"\xff\xd8\xff %d" % n)
        log = os.path.join(make_tmp(), "log.jsonl")
        result = run_tool(ws, "ingest.py", [RUN], {"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("%s/manifest.tsv: 3000 originals, " % INGEST), result.stdout)
        rows = manifest_rows(ws)
        self.assertEqual([row[0] for row in rows], ["p%04d" % n for n in range(1, 3001)])
        self.assertEqual(rows[-1][1], "many/2999.jpg")
        self.assertFalse(os.path.exists(log))

    def test_ingest_never_over_a_manifest(self):
        ws = photo_workspace()
        ingested(self, ws)
        manifest = os.path.join(ws, INGEST, "manifest.tsv")
        first = read_bytes(manifest)
        put(os.path.join(ws, "originals", "d.png"), fake_media("png", width=10, height=10))
        ingested(self, ws)
        self.assertEqual(read_bytes(os.path.join(ws, "_archive", "02_ingest", RUN + "-1", "manifest.tsv")), first)
        second = read_bytes(manifest)
        self.assertIn(b"\td.png\t", second)
        os.makedirs(os.path.join(ws, "_archive", "02_ingest", RUN + "-2"))
        ingested(self, ws)
        self.assertEqual(read_bytes(os.path.join(ws, "_archive", "02_ingest", RUN + "-3", "manifest.tsv")), second)
        self.assertEqual(os.listdir(os.path.join(ws, "_archive", "02_ingest", RUN + "-2")), [])
        self.assertEqual(stat.S_IMODE(os.stat(manifest).st_mode), 0o444)
        self.assertEqual(scratch_files(ws), [])

    def test_ingest_keeps_ids(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                ingested(self, ws)
                put(os.path.join(ws, "originals", "a0.jpg"), fake_media("jpg", width=10, height=10))
                os.remove(os.path.join(ws, "originals", "b.jpg"))
                ingested(self, ws)
                self.assertEqual([row[:2] for row in manifest_rows(ws)],
                                 [["p0001", "a.JPG"], ["p0003", "sub dir/c.nef"], ["p0004", "a0.jpg"]])
                put(os.path.join(ws, "originals", "b.jpg"), ORIGINALS["b.jpg"])
                ingested(self, ws)
                self.assertEqual([row[:2] for row in manifest_rows(ws)],
                                 [["p0001", "a.JPG"], ["p0003", "sub dir/c.nef"], ["p0004", "a0.jpg"],
                                  ["p0005", "b.jpg"]])

    def test_ingest_refuses_tab_in_name(self):
        if os.name == "nt":
            self.skipTest("NTFS forbids tab and newline characters in filenames")
        for name in ("a\tb.jpg", "line\nbreak.jpg"):
            with self.subTest(name=name):
                ws = photo_workspace()
                put(os.path.join(ws, "originals", name), fake_media("jpg", width=10, height=10))
                result = run_tool(ws, "ingest.py", [RUN])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertTrue(result.stderr.startswith("originals/%s has a tab or a line break in its name. Why: "
                                                         % name.replace("\t", " ").replace("\n", " ")),
                                result.stderr)
                self.assertFalse(os.path.exists(os.path.join(ws, INGEST, "manifest.tsv")))
                self.assertEqual(scratch_files(ws), [])

    def test_ingest_refuses_bad_folder(self):
        rows = [("missing", brief_text(folder="nowhere"), "nowhere is not a folder in originals/. Why: "),
                ("outside", brief_text(folder="../stages"), "brief.md: folder ../stages is not a path under "),
                ("empty", brief_text(folder="sub dir/empty"), "originals/sub dir/empty holds no photo. Why: ")]
        for name, brief, start in rows:
            with self.subTest(row=name):
                ws = photo_workspace()
                os.makedirs(os.path.join(ws, "originals", "sub dir", "empty"))
                write_run(ws, brief=brief)
                result = run_tool(ws, "ingest.py", [RUN])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertTrue(result.stderr.startswith(start), result.stderr)


class MagicTest(TmpCase):
    def test_magic_table(self):
        heads = {"jpg": b"\xff\xd8\xff\xe0\x00\x10JFIF", "jpeg": b"\xff\xd8\xff\xe1\x00\x10Exif",
                 "png": b"\x89PNG\r\n\x1a\n\x00\x00", "tif": b"II*\x00\x08\x00\x00\x00", "tiff": b"MM\x00*\x00\x00",
                 "dng": b"II*\x00\x08\x00\x00\x00", "cr2": b"II*\x00\x10\x00\x00\x00CR\x02\x00",
                 "nef": b"MM\x00*\x00\x00\x00\x08", "arw": b"II*\x00\x08\x00\x00\x00",
                 "webp": b"RIFF\x24\x00\x00\x00WEBPVP8 ", "heic": b"\x00\x00\x00\x18ftypheic",
                 "heif": b"\x00\x00\x00\x18ftypmif1", "cr3": b"\x00\x00\x00\x18ftypcrx ",
                 "raf": b"FUJIFILMCCD-RAW 0201", "rw2": b"IIU\x00\x18\x00\x00\x00", "orf": b"IIRO\x08\x00\x00\x00"}
        kinds = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "tif": "tiff", "tiff": "tiff", "dng": "tiff",
                 "cr2": "tiff", "nef": "tiff", "arw": "tiff", "webp": "webp", "heic": "isobmff", "heif": "isobmff",
                 "cr3": "isobmff", "raf": "raf", "rw2": "rw2", "orf": "orf"}
        export = load_tool(os.path.join(KIT, "tools", "export.py"))
        self.assertEqual(export.KINDS, kinds)
        for ext, head in heads.items():
            with self.subTest(ext=ext):
                self.assertEqual(export.magic_kind(head), kinds[ext])
        for head in (b"IIRS\x08\x00", b"MMOR\x00\x00"):
            self.assertEqual(export.magic_kind(head), "orf")
        for head in (b"just text\n", b"", b"RIFF\x24\x00\x00\x00WAVEfmt "):
            self.assertIsNone(export.magic_kind(head))
        self.assertEqual([export.shown_size(6000, 4000, n) for n in (1, 3, 6, 8)],
                         [(6000, 4000), (6000, 4000), (4000, 6000), (4000, 6000)])

    def test_photo_readers_equal_export_py(self):
        export = readers_block(load_tool(os.path.join(KIT, "tools", "export.py")))
        for name in ("read_rows", "read_brief", "read_manifest", "read_picks", "read_edits", "magic_kind", "KINDS",
                     "sha256_file", "shown_size"):
            self.assertIn(name, export)
        for script, used in (("ingest.py", ("read_brief", "read_manifest", "KINDS", "sha256_file")),
                             ("thumbs.py", ("read_manifest", "magic_kind", "KINDS", "shown_size"))):
            ours = readers_block(load_tool(os.path.join(KIT, "tools", script)))
            for name in used:
                self.assertIn(name, ours, script)
            for name in ours:
                with self.subTest(script=script, name=name):
                    self.assertEqual(ours[name], export[name])


class ThumbsTest(TmpCase):
    def test_thumbs_preview_and_placeholder(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                put(os.path.join(ws, "originals", "sub dir", "d.cr3"), fake_media("cr3", width=6000, height=4000))
                ingested(self, ws)
                log = os.path.join(make_tmp(), "log.jsonl")
                result = run_tool(ws, "thumbs.py", [RUN], {"FAKE_MEDIA_LOG": log})
                self.assertEqual((result.returncode, result.stderr), (0, ""))
                self.assertEqual(result.stdout, "%s/sheet.tsv: 4 photos, 1 with no preview\n" % CULL)
                thumbs = os.path.join(ws, "renders", RUN, "thumbs")
                names = thumb_names(ws)
                self.assertEqual(sorted(os.listdir(thumbs)), [names[n] for n in ("p0001", "p0002", "p0003")])
                self.assertEqual(media_info(os.path.join(thumbs, names["p0001"]))["width"], 320)
                self.assertEqual(media_info(os.path.join(thumbs, names["p0003"]))["height"], 320)
                where = "renders/%s/thumbs/" % RUN
                self.assertEqual(read_bytes(os.path.join(ws, CULL, "sheet.tsv")).decode(), "".join([
                    "# made from manifest.tsv %s\n" % sha256(os.path.join(ws, INGEST, "manifest.tsv")),
                    "p0001\t%s%s\ta.JPG, 6000 by 4000\n" % (where, names["p0001"]),
                    "p0002\t%s%s\tb.jpg, 600 by 400\n" % (where, names["p0002"]),
                    "p0003\t%s%s\tsub dir/c.nef, 4000 by 6000\n" % (where, names["p0003"]),
                    "p0004\t\tsub dir/d.cr3, no preview\n"]))
                calls = logged(log)
                reads = [call for call in calls if call[:3] == ["exiftool", "-json", "-n"]]
                self.assertEqual(len(reads), 1)
                self.assertEqual(reads[0][3:7], ["-ImageWidth", "-ImageHeight", "-Orientation", "-FileType"])
                self.assertEqual(len(reads[0]), 11)
                stills = [call for call in calls if call[0] == "ffmpeg"]
                self.assertEqual(len(stills), 3)
                self.assertIn("-noautorotate", stills[2])
                self.assertEqual(stills[2][stills[2].index("-vf") + 1],
                                 "transpose=2,scale=w=320:h=320:force_original_aspect_ratio=decrease")
                self.assertEqual(scratch_files(ws), [])
                listing = CULL + "/sheet.tsv"
                result = run_tool(ws, "contact.py", [listing, CULL + "/sheet.html"])
                self.assertEqual(result.returncode, 0, result.stderr)
                page = read_bytes(os.path.join(ws, CULL, "sheet.html")).decode()
                self.assertIn('src="../../../../renders/%s/thumbs/%s"' % (RUN, names["p0003"]), page)
                self.assertIn("<p>no preview</p>", page)

    def test_thumbs_resume_keeps_existing(self):
        ws = photo_workspace()
        ingested(self, ws)
        kept = os.path.join(ws, "renders", RUN, "thumbs", thumb_names(ws)["p0001"])
        put(kept, fake_media("jpg", width=320, height=213))
        before = read_bytes(kept)
        log = os.path.join(make_tmp(), "log.jsonl")
        result = run_tool(ws, "thumbs.py", [RUN], {"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read_bytes(kept), before)
        sources = [call[call.index("-i") + 1] for call in logged(log) if call[0] == "ffmpeg"]
        self.assertEqual(len(sources), 2)
        self.assertNotIn(os.path.join(ws, "originals", "a.JPG"), sources)
        self.assertIn("p0001\trenders/%s/thumbs/%s\ta.JPG, 6000 by 4000\n" % (RUN, thumb_names(ws)["p0001"]),
                      read_bytes(os.path.join(ws, CULL, "sheet.tsv")).decode())

    def test_thumbs_refuses_old_sheet_and_unreadable_photo(self):
        ws = photo_workspace()
        ingested(self, ws)
        put(os.path.join(ws, CULL, "sheet.tsv"), b"mine")
        result = run_tool(ws, "thumbs.py", [RUN])
        self.assertEqual((result.returncode, result.stderr),
                         (1, "%s/sheet.tsv is already there. Why: thumbs.py never writes over a sheet. Next: move "
                             "sheet.tsv and sheet.html to _archive/03_cull/%s-1/\n" % (CULL, RUN)))
        self.assertEqual(read_bytes(os.path.join(ws, CULL, "sheet.tsv")), b"mine")
        os.remove(os.path.join(ws, CULL, "sheet.tsv"))
        os.chmod(os.path.join(ws, "originals", "b.jpg"), 0o644)
        put(os.path.join(ws, "originals", "b.jpg"), b"\xff\xd8\xff broken\n")
        ingested(self, ws)  # the manifest names the new bytes; a changed original stops thumbs.py first
        result = run_tool(ws, "thumbs.py", [RUN])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(result.stderr.startswith("originals/b.jpg is not a photo ffmpeg can read. Why: ffmpeg "
                                                 "exited 183: Error opening input files: "), result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, CULL, "sheet.tsv")))
        self.assertEqual(scratch_files(ws), [])


class ThumbsChangedTest(TmpCase):
    def test_thumbs_stops_on_an_original_changed_since_ingest(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                ingested(self, ws)
                with open(os.path.join(ws, "originals", "b.jpg"), "ab") as handle:
                    handle.write(b"x")
                result = run_tool(ws, "thumbs.py", [RUN])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stderr, "originals/b.jpg changed since ingest (sha256 differs). Why: the "
                                 "manifest names other bytes, so its thumbnail would show another photo. Next: run "
                                 "ingest.py again\n")
                self.assertFalse(os.path.exists(os.path.join(ws, "renders", RUN, "thumbs")))
                self.assertFalse(os.path.exists(os.path.join(ws, CULL, "sheet.tsv")))
                self.assertEqual(scratch_files(ws), [])


class ExportTest(TmpCase):
    def exported(self, ws, code=0, env=None):
        result = run_tool(ws, "export.py", [RUN], env)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_export_web_row(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                ingested(self, ws)
                result = self.exported(ws)
                self.assertEqual((result.stdout, result.stderr), ("exports/%s: 1 picture, v1, web\n" % RUN, ""))
                path = os.path.join(ws, "exports", RUN, "p0001-v1.jpg")
                info = media_info(path)
                self.assertEqual((info["width"], info["height"]), (2048, 1365))
                self.assertEqual(info["tags"], {"Artist": "The owner", "Copyright": "2026 the owner",
                                                "ICC_Profile": "wide gamut"})
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o444)
                record = os.path.join(ws, EXPORT, "export-v1.tsv")
                self.assertEqual(read_bytes(record).decode(), "# made from edits.md %s\n"
                                 "id\tfile\tbytes\tsha256\tlong_edge\tsource_sha256\n"
                                 "p0001\texports/%s/p0001-v1.jpg\t%d\t%s\t2048\t%s\n"
                                 % (sha256(os.path.join(ws, EDIT, "edits.md")), RUN, os.path.getsize(path),
                                    sha256(path), sha256(os.path.join(ws, "originals", "a.JPG"))))
                self.assertEqual(stat.S_IMODE(os.stat(record).st_mode), 0o444)
                self.assertEqual(scratch_files(ws), [])

    def test_export_keep_row_keeps_gps(self):
        ws = photo_workspace()
        write_run(ws, brief=brief_text(export="full"))
        ingested(self, ws)
        result = self.exported(ws)
        self.assertEqual(result.stdout, "exports/%s: 1 picture, v1, full\n" % RUN)
        info = media_info(os.path.join(ws, "exports", RUN, "p0001-v1.jpg"))
        self.assertEqual((info["width"], info["height"]), (6000, 4000))
        self.assertEqual(info["tags"], TAGS)

    def test_export_crop_and_rotate_filters(self):
        ws = photo_workspace()
        put(os.path.join(ws, "originals", "sub dir", "e.jpg"), fake_media("jpg", width=6000, height=4000,
                                                               tags={"Orientation": 6, "Artist": "The owner"}))
        ingested(self, ws)
        edited = os.path.join(ws, "edited", RUN, "p0003.png")
        put(edited, fake_media("png", width=1000, height=800, tags={"ICC_Profile": "edited"}))
        write_run(ws, picks=picks_text(["p0004", "p0002", "p0003"]),
                  edits=edits_text([("p0004", "crop 3000x6000+0+0", "-"), ("p0002", "rotate 90", "-"),
                                    ("p0003", "edited", "edited/%s/p0003.png" % RUN)]))
        log = os.path.join(make_tmp(), "log.jsonl")
        result = self.exported(ws, env={"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.stdout, "exports/%s: 3 pictures, v1, web\n" % RUN)
        stills = [call for call in logged(log) if call[0] == "ffmpeg"]
        self.assertEqual([call[call.index("-i") + 1] for call in stills],
                         [os.path.join(ws, "originals", "sub dir", "e.jpg"), os.path.join(ws, "originals", "b.jpg"), edited])
        for call in stills:
            self.assertEqual(call[call.index("-i") - 1], "-noautorotate")
        self.assertEqual([call[call.index("-vf") + 1] for call in stills],
                         ["transpose=1,crop=3000:6000:0:0:exact=1,scale=w=2048:h=2048:force_original_aspect_ratio=decrease",
                          "transpose=1,scale=w=600:h=600:force_original_aspect_ratio=decrease",
                          "scale=w=1000:h=1000:force_original_aspect_ratio=decrease"])
        folder = os.path.join(ws, "exports", RUN)
        self.assertEqual(sorted(os.listdir(folder)), ["p0002-v1.jpg", "p0003-v1.jpg", "p0004-v1.jpg"])
        self.assertEqual(media_info(os.path.join(folder, "p0004-v1.jpg"))["height"], 2048)
        self.assertEqual(media_info(os.path.join(folder, "p0003-v1.jpg"))["tags"],
                         {"Artist": "The owner", "ICC_Profile": "edited"})
        self.assertEqual([row.split("\t")[0] for row in read_bytes(os.path.join(ws, EXPORT, "export-v1.tsv"))
                          .decode().splitlines()[2:]], ["p0004", "p0002", "p0003"])
        self.assertEqual([row.split("\t")[5] for row in read_bytes(os.path.join(ws, EXPORT, "export-v1.tsv"))
                          .decode().splitlines()[2:]],
                         [sha256(os.path.join(ws, "originals", "sub dir", "e.jpg")),
                          sha256(os.path.join(ws, "originals", "b.jpg")), sha256(edited)])

    def test_export_next_batch_is_v2(self):
        ws = photo_workspace()
        ingested(self, ws)
        self.exported(ws)
        first = os.path.join(ws, "exports", RUN, "p0001-v1.jpg")
        before = (read_bytes(first), read_bytes(os.path.join(ws, EXPORT, "export-v1.tsv")))
        result = self.exported(ws)
        self.assertEqual(result.stdout, "exports/%s: 1 picture, v2, web\n" % RUN)
        self.assertEqual((read_bytes(first), read_bytes(os.path.join(ws, EXPORT, "export-v1.tsv"))), before)
        self.assertTrue(os.path.isfile(os.path.join(ws, "exports", RUN, "p0001-v2.jpg")))
        put(os.path.join(ws, EXPORT, "export-v9.tsv"), "id\n")
        self.assertEqual(self.exported(ws).stdout, "exports/%s: 1 picture, v10, web\n" % RUN)

    def test_export_too_large_exits_3(self):
        ws = photo_workspace()
        os.chmod(os.path.join(ws, "originals", "a.JPG"), 0o644)
        put(os.path.join(ws, "originals", "a.JPG"), fake_media("jpg", width=6000, height=4000, tags=TAGS,
                                                               min_bytes=2000000))
        ingested(self, ws)
        log = os.path.join(make_tmp(), "log.jsonl")
        result = self.exported(ws, code=3, env={"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.stdout, "exports/%s: 1 picture, v1, web\n" % RUN)
        path = os.path.join(ws, "exports", RUN, "p0001-v1.jpg")
        self.assertEqual(result.stderr, "exports/%s/p0001-v1.jpg holds %d bytes, more than the 1500000 the row web "
                         "allows. Why: even -q:v 9 left it too large. Next: choose a row that allows more, or a "
                         "smaller crop, then run export.py again\n" % (RUN, os.path.getsize(path)))
        self.assertEqual([call[call.index("-q:v") + 1] for call in logged(log) if call[0] == "ffmpeg"],
                         ["2", "4", "6", "9"])
        self.assertTrue(os.path.isfile(os.path.join(ws, EXPORT, "export-v1.tsv")))

    def test_export_refuses_raw_not_edited(self):
        rows = [
            ("raw", picks_text(["p0003"]), edits_text([("p0003", "as shot", "-")]),
             "p0003: originals/sub dir/c.nef is RAW or HEIC and its row is not edited. Why: "),
            ("no row", picks_text(["p0001", "p0002"]), None, "edits.md: p0002 has no row. Why: "),
            ("bad action", None, edits_text([("p0001", "spin 45", "-")]),
             "edits.md: p0001: spin 45 is not an action: as shot, rotate 90|180|270, crop <w>x<h>+<x>+<y> or "
             "edited. Why: "),
            ("not in manifest", picks_text(["p0009"]), None, "picks.md: p0009 is not in manifest.tsv. Why: "),
            ("crop outside", None, edits_text([("p0001", "crop 7000x10+0+0", "-")]),
             "edits.md: p0001: crop 7000x10+0+0 falls outside the photo, 6000 by 4000. Why: "),
            ("edited missing", None, edits_text([("p0001", "edited", "edited/%s/p0001.jpg" % RUN)]),
             "edited/%s/p0001.jpg is missing. Why: " % RUN),
        ]
        for name, picks, edits, start in rows:
            with self.subTest(row=name):
                ws = photo_workspace()
                ingested(self, ws)
                write_run(ws, picks=picks, edits=edits)
                log = os.path.join(make_tmp(), "log.jsonl")
                result = run_tool(ws, "export.py", [RUN], {"FAKE_MEDIA_LOG": log})
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertTrue(result.stderr.startswith(start), result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual([call for call in logged(log) if call[0] == "ffmpeg"], [])
                self.assertFalse(os.path.exists(os.path.join(ws, "exports")))
                self.assertFalse(os.path.exists(os.path.join(ws, EXPORT, "export-v1.tsv")))
                self.assertEqual(scratch_files(ws), [])


class AllPhotoScriptsTest(TmpCase):
    def test_scripts_refuse_a_passed_stage(self):
        rows = [("02_ingest", "ingest.py"), ("03_cull", "thumbs.py"), ("05_export", "export.py")]
        for layout in LAYOUTS:
            for stage, script in rows:
                for data in (b'pass\nowner | 2026-12-14 | "fine"\n', b"pass\r\nowner\n"):
                    with self.subTest(layout=layout, script=script, data=data):
                        ws = photo_workspace(layout)
                        if script != "ingest.py":
                            ingested(self, ws)
                        put(os.path.join(ws, "stages", stage, "output", RUN, "check.md"), data)
                        result = run_tool(ws, script, [RUN])
                        self.assertEqual((result.returncode, result.stderr), (1, PASSED % (stage, RUN, stage, RUN)))
                        self.assertFalse(os.path.exists(os.path.join(ws, "renders")))
                        self.assertFalse(os.path.exists(os.path.join(ws, "exports")))
                        self.assertFalse(os.path.exists(os.path.join(ws, CULL, "sheet.tsv")))
                        self.assertEqual(os.path.exists(os.path.join(ws, INGEST, "manifest.tsv")),
                                         script != "ingest.py")
        ws = photo_workspace()
        put(os.path.join(ws, INGEST, "check.md"), b"\xff\xfepass\n")
        result = run_tool(ws, "ingest.py", [RUN])
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("02_ingest of %s may have passed. Why: " % RUN), result.stderr)

    def test_photo_scripts_without_exiftool_fail(self):
        ws = photo_workspace()
        ingested(self, ws)
        tools = no_tools_bin()
        for script in ("thumbs.py", "export.py"):
            with self.subTest(script=script):
                result = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", script), RUN], cwd=ws,
                                        capture_output=True, text=True, env=dict(os.environ, PATH=tools))
                self.assertEqual(result.returncode, 1)
                self.assertTrue(result.stderr.startswith("exiftool was not found. Why: %s " % script), result.stderr)
                self.assertTrue(result.stderr.endswith(". Next: install exiftool with /werk:tools\n"), result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, "renders")))
        self.assertFalse(os.path.exists(os.path.join(ws, "exports")))

    def test_scripts_refuse_outside_a_workspace(self):
        for script in ("ingest.py", "thumbs.py", "export.py"):
            with self.subTest(script=script):
                folder = make_tmp()
                result = subprocess.run([sys.executable, "-I", os.path.join(KIT, "tools", script), RUN], cwd=folder,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertTrue(result.stderr.startswith("%s runs only inside a workspace. Why: " % script),
                                result.stderr)
                self.assertEqual(os.listdir(folder), [])

    def test_scripts_refuse_a_destination_inside_originals(self):
        rows = [("ingest.py", INGEST), ("thumbs.py", "renders"), ("export.py", "exports")]
        for script, linked in rows:
            with self.subTest(script=script):
                ws = photo_workspace()
                if script != "ingest.py":
                    ingested(self, ws)
                target = os.path.join(ws, "originals", "kept")
                os.makedirs(target)
                where = os.path.join(ws, linked)
                if os.path.isdir(where):
                    os.rename(where, os.path.join(make_tmp(), "moved"))
                os.makedirs(os.path.dirname(where), exist_ok=True)
                make_dir_link(target, where)
                result = run_tool(ws, script, [RUN])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("is inside originals/. Why: ", result.stderr)
                self.assertEqual(os.listdir(target), [])
                self.assertEqual(scratch_files(ws), [])

    def test_scripts_refuse_a_destination_in_a_second_protected_folder(self):
        rows = [("ingest.py", INGEST, INGEST), ("thumbs.py", "renders", "renders/" + RUN + "/thumbs"),
                ("thumbs.py", CULL, CULL), ("export.py", "exports", "exports/" + RUN), ("export.py", EXPORT, EXPORT),
                ("export.py", "_scratch", "_scratch")]
        for layout in LAYOUTS:
            for script, linked, shown in rows:
                with self.subTest(layout=layout, script=script, linked=linked):
                    ws = photo_workspace(layout)
                    if script != "ingest.py":
                        ingested(self, ws)
                    target = second_protected(ws)
                    link_into(ws, linked, target)
                    before = sorted(os.listdir(target))
                    result = run_tool(ws, script, [RUN])
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(" is inside vault/. Why: ", result.stderr)
                    self.assertEqual(sorted(os.listdir(target)), before)

    def test_export_refuses_an_edited_file_linked_out_of_its_folder(self):
        if os.name == "nt":
            self.skipTest("file symlinks require developer mode or admin on Windows")
        for target in ("outside", "other run"):
            with self.subTest(target=target):
                ws = photo_workspace()
                ingested(self, ws)
                write_run(ws, edits=edits_text([("p0001", "edited", "edited/%s/p0001.jpg" % RUN)]))
                if target == "outside":
                    away = os.path.join(os.path.realpath(make_tmp()), "elsewhere.jpg")
                else:
                    away = os.path.join(ws, "edited", "other", "p0001.jpg")
                put(away, fake_media("jpg", width=3000, height=2000))
                os.makedirs(os.path.join(ws, "edited", RUN))
                os.symlink(away, os.path.join(ws, "edited", RUN, "p0001.jpg"))
                result = run_tool(ws, "export.py", [RUN])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertTrue(result.stderr.startswith("edits.md: p0001: edited/%s/p0001.jpg is not in edited/%s/. "
                                                         "Why: " % (RUN, RUN)), result.stderr)
                self.assertFalse(os.path.exists(os.path.join(ws, "exports")))
                self.assertFalse(os.path.exists(os.path.join(ws, EXPORT)))
                self.assertEqual(scratch_files(ws), [])

    def test_writers_share_one_protected_rule(self):
        names = {}
        for kit, scripts in (("video", ("clips.py", "frames.py", "render.py")),
                             ("photo", ("ingest.py", "thumbs.py", "export.py"))):
            for script in scripts:
                source = inspect.getsource(load_tool(os.path.join(PLUGIN, "kits", kit, "tools", script)))
                node = next(n for n in ast.parse(source).body if getattr(n, "name", "") == "protected_place")
                names[script] = ast.get_source_segment(source, node)
        self.assertEqual(len(set(names.values())), 1, sorted(names))

    def test_export_and_photo_checks_share_lies_in(self):
        found = {}
        for where, script in (("tools", "export.py"), ("checks", "04_edit.py"), ("checks", "05_export.py"),
                              ("checks", "03_cull.py")):
            source = inspect.getsource(load_tool(os.path.join(KIT, where, script)))
            node = next(n for n in ast.parse(source).body if getattr(n, "name", "") == "lies_in")
            found[script] = ast.get_source_segment(source, node)
        self.assertEqual(len(set(found.values())), 1, sorted(found))

    def test_sigterm_before_the_publish_leaves_nothing(self):
        if os.name == "nt":
            self.skipTest("POSIX SIGTERM handling")
        for script in ("thumbs.py", "export.py"):
            with self.subTest(script=script):
                ws = photo_workspace()
                ingested(self, ws)
                tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
                env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""), FAKE_FFMPEG_SLEEP="30")
                process = subprocess.Popen([sys.executable, "-I", os.path.join(ws, "_tools", script), RUN], cwd=ws,
                                           env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                deadline = time.time() + 30
                while not scratch_files(ws) and time.time() < deadline:
                    time.sleep(0.05)
                time.sleep(0.5)
                process.send_signal(signal.SIGTERM)
                _, err = process.communicate(timeout=20)
                self.assertEqual(process.returncode, 128 + signal.SIGTERM, err)
                self.assertEqual(err, "%s was stopped. Why: it got signal %d. Next: run it again\n"
                                 % (script, signal.SIGTERM))
                self.assertEqual(scratch_files(ws), [])
                self.assertFalse(os.path.exists(os.path.join(ws, "renders", RUN, "thumbs")))
                self.assertFalse(os.path.exists(os.path.join(ws, CULL, "sheet.tsv")))
                self.assertFalse(os.path.exists(os.path.join(ws, "exports")))
                self.assertFalse(os.path.exists(os.path.join(ws, EXPORT, "export-v1.tsv")))

    def test_failure_after_the_claim_leaves_nothing(self):
        ws = photo_workspace()
        ingested(self, ws)
        records = os.path.join(ws, EXPORT)
        os.makedirs(records)
        if os.name == "nt":
            self.skipTest("POSIX directory chmod permissions")
        os.chmod(records, 0o555)
        try:
            result = run_tool(ws, "export.py", [RUN])
        finally:
            os.chmod(records, 0o755)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(os.listdir(os.path.join(ws, "exports", RUN)), [])
        self.assertEqual(os.listdir(records), [])
        self.assertEqual(scratch_files(ws), [])


class ReviewFixTest(TmpCase):
    def test_contact_refuses_out_or_scratch_in_originals(self):
        for where in ("out", "scratch"):
            with self.subTest(where=where):
                ws = photo_workspace()
                target = os.path.join(ws, "originals", "kept")
                os.makedirs(target)
                put(os.path.join(ws, CULL, "list.tsv"), "p0001\t\tone\n")
                out = CULL + "/sheet.html"
                if where == "out":
                    make_dir_link(target, os.path.join(ws, "linked"))
                    out = "linked/sheet.html"
                else:
                    make_dir_link(target, os.path.join(ws, "_scratch"))
                result = run_tool(ws, "contact.py", [CULL + "/list.tsv", out])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("is inside originals/. Why: ", result.stderr)
                self.assertEqual(os.listdir(target), [])

    def test_contact_refuses_a_missing_folder_in_out(self):
        ws = photo_workspace()
        put(os.path.join(ws, CULL, "list.tsv"), "p0001\t\tone\n")
        result = run_tool(ws, "contact.py", [os.path.join(CULL, "list.tsv"), "missing/../sheet.html"])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(result.stderr.startswith("missing/.. is missing. Why: "), result.stderr)
        found = [os.path.join(top, name) for top, _, names in os.walk(ws) for name in names if name == "sheet.html"]
        self.assertEqual(found, [])

    def test_contact_refuses_dotdot_through_a_link_into_originals(self):
        ws = photo_workspace()
        target = os.path.join(ws, "originals", "kept")
        os.makedirs(os.path.join(target, "inner"))
        put(os.path.join(ws, CULL, "list.tsv"), "p0001\t\tone\n")
        make_dir_link(os.path.join(target, "inner"), os.path.join(ws, "linked"))
        result = run_tool(ws, "contact.py", [CULL + "/list.tsv", "linked/../sheet.html"])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("is inside originals/. Why: ", result.stderr)
        self.assertEqual(os.listdir(target), ["inner"])
        self.assertFalse(os.path.exists(os.path.join(ws, "sheet.html")))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no named pipes here")
    def test_thumbs_refuses_a_fifo_manifest(self):
        ws = photo_workspace()
        os.makedirs(os.path.join(ws, INGEST))
        os.mkfifo(os.path.join(ws, INGEST, "manifest.tsv"))
        result = run_tool_timeout(ws, "thumbs.py", [RUN], 20)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(result.stderr.startswith(INGEST + "/manifest.tsv is missing. Why: "), result.stderr)

    def test_thumbs_name_follows_the_original(self):
        ws = photo_workspace()
        ingested(self, ws)
        self.assertEqual(run_tool(ws, "thumbs.py", [RUN]).returncode, 0)
        old_sha = manifest_rows(ws)[0][3]
        thumbs = os.path.join(ws, "renders", RUN, "thumbs")
        old = os.path.join(thumbs, "p0001-%s.jpg" % old_sha[:12])
        before = read_bytes(old)
        original = os.path.join(ws, "originals", "a.JPG")
        os.chmod(original, 0o644)
        put(original, fake_media("jpg", width=3000, height=2000, tags=TAGS))
        ingested(self, ws)
        new_sha = manifest_rows(ws)[0][3]
        self.assertEqual(manifest_rows(ws)[0][:2], ["p0001", "a.JPG"])
        archive = os.path.join(ws, "_archive", "03_cull", RUN + "-1")
        os.makedirs(archive)
        os.rename(os.path.join(ws, CULL, "sheet.tsv"), os.path.join(archive, "sheet.tsv"))
        result = run_tool(ws, "thumbs.py", [RUN])
        self.assertEqual(result.returncode, 0, result.stderr)
        new = "renders/%s/thumbs/p0001-%s.jpg" % (RUN, new_sha[:12])
        self.assertTrue(os.path.isfile(os.path.join(ws, new)))
        self.assertEqual(read_bytes(old), before)
        self.assertIn("p0001\t%s\ta.JPG, 3000 by 2000\n" % new, read_bytes(os.path.join(ws, CULL, "sheet.tsv")).decode())

    def test_lock_read_again_before_publish(self):
        ws = photo_workspace()
        ingested(self, ws)
        tools = fake_media_tools(os.path.join(make_tmp(), "fake bin"))
        env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get("PATH", ""), FAKE_FFMPEG_SLEEP="2")
        process = subprocess.Popen([sys.executable, "-I", os.path.join(ws, "_tools", "export.py"), RUN], cwd=ws,
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.time() + 30
        while not scratch_files(ws) and time.time() < deadline:
            time.sleep(0.02)
        put(os.path.join(ws, EXPORT, "check.md"), "pass\n")
        _, err = process.communicate(timeout=60)
        self.assertEqual((process.returncode, err), (1, PASSED % ("05_export", RUN, "05_export", RUN)))
        self.assertFalse(os.path.exists(os.path.join(ws, "exports", RUN, "p0001-v1.jpg")))
        self.assertEqual(scratch_files(ws), [])
        ws = photo_workspace()
        module = load_tool(os.path.join(ws, "_tools", "ingest.py"))
        real = module.sha256_file

        def slow(path):
            put(os.path.join(ws, INGEST, "check.md"), "pass\n")
            return real(path)

        with mock.patch.object(module, "sha256_file", slow):
            with self.assertRaises(module.Refusal) as caught:
                module.ingest([RUN])
        self.assertEqual(str(caught.exception) + "\n", PASSED % ("02_ingest", RUN, "02_ingest", RUN))
        self.assertFalse(os.path.exists(os.path.join(ws, INGEST, "manifest.tsv")))
        self.assertEqual(scratch_files(ws), [])

    def test_thumbs_exiftool_in_batches(self):
        ws = photo_workspace(originals=False)
        for n in range(450):
            put(os.path.join(ws, "originals", "%03d.jpg" % n), b"not a picture %d\n" % n)
        ingested(self, ws)
        log = os.path.join(make_tmp(), "log.jsonl")
        result = run_tool(ws, "thumbs.py", [RUN], {"FAKE_MEDIA_LOG": log})
        self.assertEqual(result.returncode, 0, result.stderr)
        reads = [call for call in logged(log) if call[:3] == ["exiftool", "-json", "-n"]]
        self.assertEqual([len(call) - 7 for call in reads], [200, 200, 50])
        self.assertEqual(len(read_bytes(os.path.join(ws, CULL, "sheet.tsv")).decode().splitlines()), 451)


if __name__ == "__main__":
    unittest.main()
