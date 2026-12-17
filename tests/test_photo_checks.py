"""The photo kit's five check scripts, each run as ws check runs it: python3 -I <script> <ws> <run folder>, with
the fake ffmpeg and exiftool first on PATH where a check needs them."""
import ast
import hashlib
import os
import shutil
import subprocess
import sys

from helpers import LAYOUTS, TmpCase, fake_media, fake_media_tools, load_tool, make_dir_link, make_tmp, run_ws
from test_photo_tools import (CULL, EDIT, EXPORT, INGEST, KIT, ORIGINALS, RUN, brief_text, edits_text, ingested,
                              manifest_rows, photo_workspace, picks_text, thumb_names, write_run)
from test_video_checks import readers_text
from test_video_tools import logged, put, read_bytes, readers_block, run_tool, sha256

CHECKS = os.path.join(KIT, "checks")
STAGES = ("01_brief", "02_ingest", "03_cull", "04_edit", "05_export")
RECORD_HEADER = "id\tfile\tbytes\tsha256\tlong_edge\tsource_sha256\n"
# Functions that share a name across the photo kit's scripts on purpose but not their text: each script's own main
# and judge, and session, whose contact.py copy is byte-equal with the video kit's and judges protected roots itself.
OWN = ("main", "judge", "session")
FAILED = "exiftool failed. Why: it exited 1: fake exiftool: the batch failed. Next: install exiftool with /werk:tools"
EXITED = "exiftool failed. Why: it exited 1. Next: install exiftool with /werk:tools"
GOOD_TAGS = {"Artist": "The owner", "Copyright": "2026 the owner"}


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


def run_check(ws, stage, run=RUN, tools=None, env=None):
    """(exit code, fact line, verdict line) of the plugin's check script for stage; tools (default: fresh
    fakes) is the only folder on PATH. Fails unless it printed exactly two lines and nothing on stderr."""
    tools = tools or fake_media_tools(os.path.join(make_tmp(), "fake bin"))
    result = subprocess.run([sys.executable, "-I", os.path.join(CHECKS, stage + ".py"), ws, folder_of(ws, stage, run)],
                            cwd=ws, capture_output=True, text=True, env=dict(os.environ, PATH=tools, **(env or {})),
                            timeout=120)
    lines = result.stdout.splitlines()
    if result.stderr or len(lines) != 2 or not all(line.strip() for line in lines):
        raise AssertionError("%s printed %r, stderr %r" % (stage, result.stdout, result.stderr))
    return result.returncode, lines[0], lines[1]


def last(ws, stage, **options):
    return run_check(ws, stage, **options)[0::2]


def no_programs():
    return tools_without("ffmpeg", "ffprobe", "exiftool")


def remove_file(path):
    if os.path.exists(path):
        os.chmod(path, 0o644)
    os.remove(path)


def replace(path, data):
    os.chmod(path, 0o644)
    put(path, data)


def size_text(number):
    for unit, size in (("GB", 10 ** 9), ("MB", 10 ** 6), ("kB", 10 ** 3)):
        if number >= size:
            return "%.1f %s" % (number / size, unit)
    return "%d bytes" % number


def make_sheet(test, ws):
    ingested(test, ws)
    for script, args in (("thumbs.py", [RUN]), ("contact.py", [CULL + "/sheet.tsv", CULL + "/sheet.html"])):
        result = run_tool(ws, script, args)
        test.assertEqual(result.returncode, 0, result.stderr)


def export(test, ws, code=0):
    result = run_tool(ws, "export.py", [RUN])
    test.assertEqual(result.returncode, code, result.stderr)


def version(ws, number, pictures, ext="jpg", long_edge=2048):
    """A version made by hand as export.py makes it: {id: bytes} as exports/<run>/<id>-vN.<ext> and the record,
    made from the edits.md of now and the originals of the manifest."""
    sources = {row[0]: row[3] for row in manifest_rows(ws)}
    lines = ["# made from edits.md %s\n" % sha256(os.path.join(ws, EDIT, "edits.md")), RECORD_HEADER]
    for ident, data in pictures.items():
        relative = "exports/%s/%s-v%d.%s" % (RUN, ident, number, ext)
        put(os.path.join(ws, relative), data)
        edge = long_edge[ident] if isinstance(long_edge, dict) else long_edge
        lines.append("%s\t%s\t%d\t%s\t%d\t%s\n" % (ident, relative, len(data), hashlib.sha256(data).hexdigest(),
                                                    edge, sources[ident]))
    put(os.path.join(folder_of(ws, "05_export"), "export-v%d.tsv" % number), "".join(lines))


def shown_picture(**info):
    """The fake export of p0001 (a.JPG, 6000 by 4000) on the web row, changed by info."""
    return fake_media("jpg", **dict({"width": 2048, "height": 1365, "tags": GOOD_TAGS}, **info))


def definitions(source):
    """{name: source text} of every top-level function and class, from its first decorator line on."""
    lines = source.splitlines()
    found = {}
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            start = min([decorator.lineno for decorator in node.decorator_list] + [node.lineno])
            found[node.name] = "\n".join(lines[start - 1:node.end_lineno])
    return found


class BriefCheckTest(TmpCase):
    def test_brief_pass(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                for n in range(24):
                    put(os.path.join(ws, "originals", "harbour", "day %d" % (n % 2), "p%d.jpg" % n),
                        fake_media("jpg"))
                put(os.path.join(ws, "originals", "harbour", ".DS_Store"), b"x")
                put(os.path.join(ws, "originals", "harbour", "notes.txt"), b"x")
                write_run(ws, brief=brief_text("harbour", "10-15"))
                code, fact, line = run_check(ws, "01_brief", tools=no_programs())
                self.assertEqual((code, line), (0, "brief: 24 pictures in originals/harbour, picks 10-15, export web"))
                self.assertEqual(fact, "originals: %s" % os.path.realpath(os.path.join(ws, "originals")))

    def test_brief_pass_with_linked_originals(self):
        ws = photo_workspace()
        outside = os.path.join(os.path.realpath(make_tmp()), "the photos")
        shutil.move(os.path.join(ws, "originals"), outside)
        make_dir_link(outside, os.path.join(ws, "originals"))
        write_run(ws, brief=brief_text(".", "2"))
        self.assertEqual(run_check(ws, "01_brief"), (0, "originals: %s" % outside,
                                                     "brief: 3 pictures in originals/, picks 2, export web"))

    def test_brief_originals_missing(self):
        ws = photo_workspace()
        shutil.rmtree(os.path.join(ws, "originals"))
        want = ('originals/ is missing: link the photos with cmd /c mklink /J originals "<folder>"'
                if os.name == "nt" else 'originals/ is missing: link the photos with ln -s "<folder>" originals')
        self.assertEqual(last(ws, "01_brief"), (1, want))

    def test_brief_originals_dangling(self):
        ws = photo_workspace()
        shutil.rmtree(os.path.join(ws, "originals"))
        gone = os.path.join(os.path.realpath(make_tmp()), "drive", "photos")
        make_dir_link(gone, os.path.join(ws, "originals"))
        code, line = last(ws, "01_brief")
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("originals/ points to ") and line.endswith(", which is not there"), line)

    def test_brief_originals_holds_workspace(self):
        for target in ("workspace", "above"):
            with self.subTest(target=target):
                ws = photo_workspace()
                shutil.rmtree(os.path.join(ws, "originals"))
                real = os.path.realpath(ws if target == "workspace" else os.path.dirname(ws))
                make_dir_link(real, os.path.join(ws, "originals"))
                self.assertEqual(last(ws, "01_brief"),
                                 (1, "originals/ points to %s, which holds this workspace" % real))

    def test_brief_no_shoot_section(self):
        ws = photo_workspace()
        write_run(ws, brief="# Brief\n\n## Notes\n\nA day out.\n")
        self.assertEqual(last(ws, "01_brief"), (1, "brief.md has no ## Shoot section"))

    def test_brief_folder_not_in_originals(self):
        for how in ("missing", "a file", "a link out", "dangling"):
            with self.subTest(how=how):
                ws = photo_workspace()
                where = os.path.join(ws, "originals", "harbour")
                if how == "a file":
                    put(where, fake_media("jpg"))
                elif how == "a link out":
                    outside = os.path.join(os.path.realpath(make_tmp()), "elsewhere")
                    put(os.path.join(outside, "p.jpg"), fake_media("jpg"))
                    make_dir_link(outside, where)
                elif how == "dangling":
                    make_dir_link(os.path.join(os.path.realpath(make_tmp()), "gone"), where)
                write_run(ws, brief=brief_text("harbour"))
                self.assertEqual(last(ws, "01_brief"), (1, "brief.md: the folder harbour is not in originals/"))

    def test_brief_folder_holds_no_photo(self):
        ws = photo_workspace()
        put(os.path.join(ws, "originals", "harbour", "notes.txt"), b"x")
        put(os.path.join(ws, "originals", "harbour", ".hidden.jpg"), fake_media("jpg"))
        if os.name != "nt":
            os.symlink(os.path.join(os.path.realpath(make_tmp()), "gone.jpg"),
                       os.path.join(ws, "originals", "harbour", "gone.jpg"))
        write_run(ws, brief=brief_text("harbour"))
        self.assertEqual(last(ws, "01_brief"), (1, "brief.md: the folder harbour holds no photo"))

    def test_brief_bad_picks(self):
        ws = photo_workspace()
        write_run(ws, brief=brief_text(picks="0"))
        self.assertEqual(last(ws, "01_brief"),
                         (1, "brief.md: picks 0 is not a whole number from 1 or a range such as 10-20"))

    def test_brief_export_not_a_row(self):
        ws = photo_workspace()
        write_run(ws, brief=brief_text(export="poster"))
        self.assertEqual(last(ws, "01_brief"), (1, "brief.md: export poster is not a row of _shared/export-specs.md"))

    def test_brief_inputs_missing(self):
        for name in ("brief.md", "export-specs.md"):
            with self.subTest(name=name):
                ws = photo_workspace()
                path = (os.path.join(folder_of(ws, "01_brief"), name) if name == "brief.md"
                        else os.path.join(ws, "_shared", name))
                os.chmod(path, 0o644)
                os.remove(path)
                os.mkdir(path)
                self.assertEqual(last(ws, "01_brief"), (1, "%s is missing" % name))


class IngestCheckTest(TmpCase):
    def test_ingest_pass(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                ingested(self, ws)
                total = sum(len(ORIGINALS[name]) for name in ("a.JPG", "b.jpg", "sub dir/c.nef"))
                self.assertEqual(run_check(ws, "02_ingest", tools=no_programs()),
                                 (0, "manifest: 3 photos", "ingest: 3 originals, %s, every hash matches"
                                  % size_text(total)))

    def test_ingest_pass_with_linked_originals(self):
        ws = photo_workspace()
        outside = os.path.join(os.path.realpath(make_tmp()), "the photos")
        shutil.move(os.path.join(ws, "originals"), outside)
        make_dir_link(outside, os.path.join(ws, "originals"))
        for folder in (".", "sub dir"):
            with self.subTest(folder=folder):
                write_run(ws, brief=brief_text(folder))
                ingested(self, ws)
                self.assertEqual(last(ws, "02_ingest", tools=no_programs())[0], 0)

    def test_ingest_inputs_missing(self):
        ws = photo_workspace()
        ingested(self, ws)
        os.remove(os.path.join(folder_of(ws, "01_brief"), "brief.md"))
        self.assertEqual(last(ws, "02_ingest", tools=no_programs()), (1, "brief.md is missing"))

    def test_ingest_manifest_missing(self):
        for how in ("gone", "a folder"):
            with self.subTest(how=how):
                ws = photo_workspace()
                if how == "a folder":
                    os.makedirs(os.path.join(ws, INGEST, "manifest.tsv"))
                self.assertEqual(last(ws, "02_ingest", tools=no_programs()),
                                 (1, "manifest.tsv is missing: run python3 -I _tools/ingest.py %s" % RUN))

    def test_ingest_original_missing(self):
        kinds = ["gone", "folder"] + (["fifo"] if hasattr(os, "mkfifo") else [])
        for kind in kinds:
            with self.subTest(kind=kind):
                ws = photo_workspace()
                ingested(self, ws)
                path = os.path.join(ws, "originals", "sub dir", "c.nef")
                os.remove(path)
                if kind == "folder":
                    os.makedirs(path)
                elif kind == "fifo":
                    os.mkfifo(path)
                self.assertEqual(last(ws, "02_ingest", tools=no_programs()),
                                 (1, "sub dir/c.nef is in the manifest but missing from originals/"))

    def test_ingest_original_changed(self):
        ws = photo_workspace()
        ingested(self, ws)
        path = os.path.join(ws, "originals", "b.jpg")
        data = read_bytes(path)
        put(path, data[:-1] + (b"x" if data[-1:] != b"x" else b"y"))
        self.assertEqual(last(ws, "02_ingest", tools=no_programs()), (1, "b.jpg changed since ingest (sha256 differs)"))

    def test_ingest_photo_not_in_manifest(self):
        ws = photo_workspace()
        ingested(self, ws)
        put(os.path.join(ws, "originals", "sub dir", "d.png"), fake_media("png"))
        self.assertEqual(last(ws, "02_ingest", tools=no_programs()),
                         (1, "sub dir/d.png is in originals/ but not in the manifest"))

    def test_ingest_manifest_row_outside_the_shoot(self):
        ws = photo_workspace()
        ingested(self, ws)
        write_run(ws, brief=brief_text(folder="sub dir"))
        self.assertEqual(last(ws, "02_ingest", tools=no_programs()),
                         (1, "manifest lists a.JPG, which is not in sub dir"))

    def test_ingest_not_a_jpeg(self):
        ws = photo_workspace()
        put(os.path.join(ws, "originals", "e.jpg"), b"just text\n")
        ingested(self, ws)
        self.assertEqual(last(ws, "02_ingest", tools=no_programs()), (1, "e.jpg does not start like a JPEG file"))


class CullCheckTest(TmpCase):
    def ready(self, picks=None, brief=None):
        ws = photo_workspace()
        write_run(ws, brief=brief, picks=picks)
        make_sheet(self, ws)
        return ws

    def test_cull_exits_4(self):
        ws = self.ready(picks_text(["p0001", "p0003"]))
        self.assertEqual(run_check(ws, "03_cull", tools=no_programs()),
                         (4, "manifest: 3 photos", "cull: 2 picks of 3; the person decides on the contact sheet"))

    def test_cull_pick_not_in_manifest(self):
        ws = self.ready(picks_text(["p0001", "p0099"]))
        self.assertEqual(last(ws, "03_cull", tools=no_programs()), (1, "picks.md: p0099 is not in the manifest"))

    def test_cull_pick_twice(self):
        ws = self.ready(picks_text(["p0003", "p0001", "p0003"]))
        self.assertEqual(last(ws, "03_cull", tools=no_programs()), (1, "picks.md: p0003 is named twice"))

    def test_cull_count_outside_the_brief(self):
        for picks, brief, line in ((["p0001", "p0002"], brief_text(picks="3-5"),
                                    "picks.md: 2 picks; the brief asks 3-5"),
                                   (["p0001", "p0002"], brief_text(picks="1"), "picks.md: 2 picks; the brief asks 1")):
            with self.subTest(brief=brief):
                ws = self.ready(picks_text(picks), brief)
                self.assertEqual(last(ws, "03_cull", tools=no_programs()), (1, line))

    def test_cull_sheet_missing(self):
        ws = photo_workspace()
        ingested(self, ws)
        self.assertEqual(last(ws, "03_cull", tools=no_programs()),
                         (1, "sheet.html is missing: run thumbs.py, then contact.py"))

    def test_cull_sheet_without_picture(self):
        for how in ("thumb gone", "thumb a folder", "no preview", "no figure", "commented"):
            with self.subTest(how=how):
                ws = self.ready()
                sheet = os.path.join(ws, CULL, "sheet.html")
                page = read_bytes(sheet).decode()
                thumb = os.path.join(ws, "renders", RUN, "thumbs", thumb_names(ws)["p0002"])
                start = page.index('<figure id="p0002">')
                end = page.index("</figure>", start) + len("</figure>")
                if how == "thumb gone":
                    remove_file(thumb)
                elif how == "thumb a folder":
                    remove_file(thumb)
                    os.makedirs(thumb)
                elif how == "no preview":
                    figure = page[start:end]
                    img = figure[figure.index("<img"):figure.index(">", figure.index("<img")) + 1]
                    replace(sheet, page[:start] + figure.replace(img, "<p>no preview</p>") + page[end:])
                elif how == "no figure":
                    replace(sheet, page.replace('<figure id="p0002">', '<figure id="p2">'))
                else:
                    replace(sheet, page[:start] + "<!-- " + page[start:end] + " -->" + page[end:])
                self.assertEqual(last(ws, "03_cull", tools=no_programs()), (1, "sheet.html has no picture for p0002"))

    def test_cull_sheet_shows_another_picture(self):
        for how, ident in (("swapped", "p0001"), ("absolute", "p0002"), ("outside", "p0002"), ("http", "p0002"),
                           ("file", "p0002"), ("host", "p0002"), ("link", "p0002"), ("broken", "p0002"),
                           ("drive", "p0002"), ("query dots", "p0002"), ("fragment dots", "p0002"),
                           ("dot slash", "p0002"), ("query", "p0002")):
            with self.subTest(how=how):
                ws = self.ready()
                sheet = os.path.join(ws, CULL, "sheet.html")
                page = read_bytes(sheet).decode()
                names = thumb_names(ws)
                if how == "swapped":
                    page = (page.replace(names["p0001"], "SWAP").replace(names["p0002"], names["p0001"])
                            .replace("SWAP", names["p0002"]))
                elif how == "absolute":
                    page = page.replace('src="../../../../renders/%s/thumbs/%s"' % (RUN, names["p0002"]),
                                        'src="%s"' % os.path.join(ws, "renders", RUN, "thumbs", names["p0002"]))
                elif how in ("http", "file", "host"):
                    start = {"http": "http://localhost/", "file": "file:", "host": "//localhost/"}[how]
                    page = page.replace('src="../../../../renders/%s/thumbs/%s"' % (RUN, names["p0002"]),
                                        'src="%s../../../../renders/%s/thumbs/%s"' % (start, RUN, names["p0002"]))
                elif how in ("broken", "drive"):
                    page = page.replace('src="../../../../renders/%s/thumbs/%s"' % (RUN, names["p0002"]),
                                        'src="%s"' % ("https://[broken" if how == "broken" else "C:\\x.jpg"))
                elif how in ("query dots", "fragment dots", "dot slash", "query"):
                    # Each names the thumbnail once joined to the folder as a path, but a browser loads another
                    # address: unused? and unused# end the path, ?x=1 asks another URL, ./ is another text.
                    source = "../../../../renders/%s/thumbs/%s" % (RUN, names["p0002"])
                    other = {"query dots": "unused?/../" + source, "fragment dots": "unused#/../" + source,
                             "dot slash": "./" + source, "query": source + "?x=1"}[how]
                    page = page.replace('src="%s"' % source, 'src="%s"' % other)
                elif how == "link":
                    if os.name == "nt":
                        continue
                    thumb = os.path.join(ws, "renders", RUN, "thumbs", names["p0002"])
                    remove_file(thumb)
                    os.symlink(names["p0001"], thumb)
                    page += "\n"
                else:
                    copy = os.path.join(os.path.dirname(ws), names["p0002"])
                    shutil.copyfile(os.path.join(ws, "renders", RUN, "thumbs", names["p0002"]), copy)
                    page = page.replace('src="../../../../renders/%s/thumbs/%s"' % (RUN, names["p0002"]),
                                        'src="../../../../../%s"' % names["p0002"])
                self.assertNotEqual(page, read_bytes(sheet).decode())
                replace(sheet, page)
                self.assertEqual(last(ws, "03_cull", tools=no_programs()),
                                 (1, "sheet.html shows another picture for %s" % ident))

    def test_cull_two_addresses_on_one_picture(self):
        ws = self.ready()
        sheet = os.path.join(ws, CULL, "sheet.html")
        page = read_bytes(sheet).decode()
        names = thumb_names(ws)
        source = 'src="../../../../renders/%s/thumbs/%s"' % (RUN, names["p0002"])
        self.assertIn(source, page)
        replace(sheet, page.replace(source, source + ' src="../../../../renders/%s/thumbs/%s"' % (RUN, names["p0001"])))
        self.assertEqual(last(ws, "03_cull", tools=no_programs()), (1, "sheet.html: two addresses on one picture for p0002"))

    def test_cull_passes_with_a_space_and_a_hash(self):
        # The sheet thumbs.py and contact.py really write passes, in a workspace whose folder and whose shoot
        # folder hold a space and a #.
        base = os.path.realpath(make_tmp())
        ws = photo_workspace(originals=False)
        moved = os.path.join(base, "shoot #1 ws")
        os.rename(ws, moved)
        ws = moved
        for name, data in ORIGINALS.items():
            put(os.path.join(ws, "originals", "day #1 a", name), data)
        write_run(ws, brief=brief_text(folder="day #1 a"))
        make_sheet(self, ws)
        self.assertEqual(last(ws, "03_cull", tools=no_programs()),
                         (4, "cull: 1 pick of 3; the person decides on the contact sheet"))

    def test_cull_inputs_missing(self):
        for name in ("brief.md", "picks.md", "manifest.tsv"):
            with self.subTest(name=name):
                ws = self.ready()
                stage = {"brief.md": "01_brief", "picks.md": "03_cull", "manifest.tsv": "02_ingest"}[name]
                path = os.path.join(folder_of(ws, stage), name)
                os.chmod(path, 0o644)
                os.remove(path)
                line = ("manifest.tsv is missing: run python3 -I _tools/ingest.py %s" % RUN
                        if name == "manifest.tsv" else "%s is missing" % name)
                self.assertEqual(last(ws, "03_cull", tools=no_programs()), (1, line))

    def test_cull_raw_without_preview_shows_a_placeholder(self):
        ws = photo_workspace()
        put(os.path.join(ws, "originals", "sub dir", "d.cr3"), fake_media("cr3", width=6000, height=4000))
        make_sheet(self, ws)
        self.assertIn("<p>no preview</p>", read_bytes(os.path.join(ws, CULL, "sheet.html")).decode())
        self.assertEqual(last(ws, "03_cull", tools=no_programs()),
                         (4, "cull: 1 pick of 4; the person decides on the contact sheet"))

    def test_cull_sheet_from_older_manifest(self):
        ws = self.ready()
        put(os.path.join(ws, "originals", "d.png"), fake_media("png"))
        ingested(self, ws)
        self.assertEqual(last(ws, "03_cull", tools=no_programs()),
                         (1, "sheet.html was made from an older manifest.tsv: archive the sheet, run thumbs.py again"))

    def test_cull_exits_4_and_review_line(self):
        for layout in LAYOUTS:
            for where in ("workspace", "sub-folder"):
                with self.subTest(layout=layout, where=where):
                    ws = photo_workspace(layout)
                    make_sheet(self, ws)
                    cwd = ws if where == "workspace" else os.path.join(
                        ws if layout == "root" else os.path.dirname(ws), "some notes")
                    os.makedirs(cwd, exist_ok=True)
                    for stage in ("01_brief", "02_ingest"):
                        result = run_ws(["check", stage, RUN], cwd=cwd)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    result = run_ws(["check", "03_cull", RUN], cwd=cwd)
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn("cull: 1 pick of 3; the person decides on the contact sheet",
                                  result.stdout + result.stderr)
                    nexts = [line for line in (result.stdout + result.stderr).splitlines() if "Next:" in line]
                    self.assertTrue(nexts and "--pass" in nexts[-1].split("Next:", 1)[1], result.stderr)
                    self.assertFalse(os.path.exists(os.path.join(ws, CULL, "check.md")))
                    brief = run_ws(["brief"], cwd=cwd)
                    self.assertEqual(brief.returncode, 0, brief.stderr)
                    self.assertIn("review 03_cull/%s: open the contact sheet, sheet.html in the 03_cull run folder"
                                  % RUN, brief.stdout)


class EditCheckTest(TmpCase):
    def ready(self, picks, edits, extra=None):
        ws = photo_workspace()
        put(os.path.join(ws, "originals", "x.jpg"), extra or fake_media("jpg", width=6000, height=4000))
        ingested(self, ws)
        write_run(ws, brief=brief_text(picks="1-%d" % max(len(picks), 1)), picks=picks_text(picks),
                  edits=edits_text(edits))
        return ws

    def test_edit_pass(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = photo_workspace(layout)
                put(os.path.join(ws, "originals", "x.jpg"), fake_media("jpg", width=6000, height=4000))
                ingested(self, ws)
                put(os.path.join(ws, "edited", RUN, "p0003.tif"), fake_media("tif", width=6000, height=4000))
                write_run(ws, brief=brief_text(picks="4"), picks=picks_text(["p0001", "p0002", "p0003", "p0004"]),
                          edits=edits_text([("p0001", "as shot", "-"), ("p0002", "as shot", "-"),
                                            ("p0004", "crop 3000x2000+10+10", "-"),
                                            ("p0003", "edited", "edited/%s/p0003.tif" % RUN)]))
                self.assertEqual(run_check(ws, "04_edit"), (0, "picks: 4, rows: 4",
                                                            "edit: 4 picks: 2 as shot, 1 crop, 1 edited"))

    def test_edit_pass_counts_rotations(self):
        ws = self.ready(["p0001", "p0002", "p0004"], [("p0001", "rotate 90", "-"), ("p0002", "rotate 180", "-"),
                                                      ("p0004", "crop 100x100+0+0", "-")])
        self.assertEqual(last(ws, "04_edit"), (0, "edit: 3 picks: 2 rotated, 1 crop"))

    def test_edit_pick_without_row(self):
        ws = self.ready(["p0001", "p0002"], [("p0001", "as shot", "-")])
        self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0002 is a pick but has no row"))

    def test_edit_row_not_a_pick(self):
        ws = self.ready(["p0001"], [("p0001", "as shot", "-"), ("p0002", "as shot", "-")])
        self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0002 is not a pick"))

    def test_edit_pick_not_in_manifest(self):
        ws = self.ready(["p0001", "p0099"], [("p0001", "as shot", "-"), ("p0099", "as shot", "-")])
        self.assertEqual(last(ws, "04_edit"), (1, "picks.md: p0099 is not in the manifest"))

    def test_edit_bad_rotation(self):
        ws = self.ready(["p0001"], [("p0001", "rotate 45", "-")])
        self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0001: rotate 45 is not an action: as shot, rotate "
                                                  "90|180|270, crop <w>x<h>+<x>+<y> or edited"))

    def test_edit_crop_outside(self):
        ws = self.ready(["p0001"], [("p0001", "crop 7000x4000+0+0", "-")])
        self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0001: the crop 7000x4000+0+0 is outside the picture "
                                                  "(6000 by 4000 as shown)"))

    def test_edit_orientation_table(self):
        for value in range(1, 9):
            turned = value >= 5
            for crop, fits in (("4000x6000+0+0", turned), ("6000x4000+0+0", not turned)):
                with self.subTest(orientation=value, crop=crop):
                    ws = self.ready(["p0004"], [("p0004", "crop " + crop, "-")],
                                    fake_media("jpg", width=6000, height=4000, tags={"Orientation": value}))
                    if fits:
                        self.assertEqual(last(ws, "04_edit"), (0, "edit: 1 pick: 1 crop"))
                    else:
                        self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0004: the crop %s is outside the "
                                                                  "picture (%s as shown)" % (
                                                                      crop, "4000 by 6000" if turned else
                                                                      "6000 by 4000")))

    def test_edit_edited_missing(self):
        kinds = ["gone", "folder"] + (["dangling"] if os.name != "nt" else []) + (["fifo"] if hasattr(os, "mkfifo") else [])
        for kind in kinds:
            with self.subTest(kind=kind):
                ws = self.ready(["p0001"], [("p0001", "edited", "edited/%s/p0001.jpg" % RUN)])
                path = os.path.join(ws, "edited", RUN, "p0001.jpg")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if kind == "folder":
                    os.makedirs(path)
                elif kind == "dangling":
                    os.symlink(os.path.join(os.path.realpath(make_tmp()), "gone.jpg"), path)
                elif kind == "fifo":
                    os.mkfifo(path)
                self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0001: edited/%s/p0001.jpg is missing" % RUN))

    def test_edit_edited_outside_its_folder(self):
        ws = self.ready(["p0001"], [("p0001", "edited", "edited/%s/p0001.jpg" % RUN)])
        if os.name != "nt":
            outside = os.path.join(os.path.realpath(make_tmp()), "elsewhere.jpg")
            put(outside, fake_media("jpg"))
            os.makedirs(os.path.join(ws, "edited", RUN))
            os.symlink(outside, os.path.join(ws, "edited", RUN, "p0001.jpg"))
            self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0001: edited/%s/p0001.jpg is not in edited/%s/"
                                                      % (RUN, RUN)))
        write_run(ws, picks=picks_text(["p0001"]), edits=edits_text([("p0001", "edited", "edited/other/p0001.jpg")]))
        put(os.path.join(ws, "edited", "other", "p0001.jpg"), fake_media("jpg"))
        self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0001: edited/other/p0001.jpg is not in edited/%s/"
                                                  % RUN))

    def test_edit_edited_not_a_picture(self):
        for data in (b"just text\n", fake_media("png")):
            with self.subTest(data=data[:4]):
                ws = self.ready(["p0001"], [("p0001", "edited", "edited/%s/p0001.jpg" % RUN)])
                put(os.path.join(ws, "edited", RUN, "p0001.jpg"), data)
                self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0001: edited/%s/p0001.jpg is not a JPEG, PNG "
                                                          "or TIFF file" % RUN))

    def test_edit_raw_not_edited(self):
        ws = self.ready(["p0003"], [("p0003", "as shot", "-")])
        self.assertEqual(last(ws, "04_edit"), (1, "edits.md: p0003 is a camera RAW or HEIC file; save an edited JPEG, "
                                                  "PNG or TIFF in edited/%s/ and mark it edited" % RUN))

    def test_edit_inputs_missing(self):
        for name, stage in (("edits.md", "04_edit"), ("picks.md", "03_cull"), ("manifest.tsv", "02_ingest")):
            with self.subTest(name=name):
                ws = self.ready(["p0001"], [("p0001", "as shot", "-")])
                path = os.path.join(folder_of(ws, stage), name)
                os.chmod(path, 0o644)
                os.remove(path)
                line = ("manifest.tsv is missing: run python3 -I _tools/ingest.py %s" % RUN
                        if name == "manifest.tsv" else "%s is missing" % name)
                self.assertEqual(last(ws, "04_edit"), (1, line))

    def test_edit_exiftool_cannot_read(self):
        for env in ({"FAKE_EXIFTOOL_ERROR": "a.JPG"}, {"FAKE_EXIFTOOL_FAIL": "1"}):
            with self.subTest(env=env):
                ws = self.ready(["p0001"], [("p0001", "as shot", "-")])
                line = FAILED if "FAKE_EXIFTOOL_FAIL" in env else "originals/a.JPG is not a picture exiftool can read"
                self.assertEqual(last(ws, "04_edit", env=env), (1, line))

    def test_edit_exiftool_exits_non_zero(self):
        for env in ({"FAKE_EXIFTOOL_EXIT": "1"}, {"FAKE_EXIFTOOL_BARE": "1"}):
            with self.subTest(env=env):
                ws = self.ready(["p0001"], [("p0001", "as shot", "-")])
                self.assertEqual(last(ws, "04_edit", env=env), (1, EXITED))

    def test_edit_exiftool_does_not_run(self):
        if os.name == "nt":
            self.skipTest("tests broken POSIX #! interpreter")
        ws = self.ready(["p0001"], [("p0001", "as shot", "-")])
        tools = tools_without("exiftool")
        put(os.path.join(tools, "exiftool"), "#!/no/such/interpreter\n")
        os.chmod(os.path.join(tools, "exiftool"), 0o755)
        code, _, line = run_check(ws, "04_edit", tools=tools)
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("exiftool did not run. Why: "), line)
        self.assertTrue(line.endswith(". Next: install exiftool with /werk:tools"), line)

    def test_edit_reads_tags_in_batches(self):
        ws = photo_workspace(originals=False)
        for n in range(1, 202):
            put(os.path.join(ws, "originals", "%03d.jpg" % n), fake_media("jpg"))
        ingested(self, ws)
        picks = ["p%04d" % n for n in range(1, 202)]
        write_run(ws, brief=brief_text(picks="201"), picks=picks_text(picks),
                  edits=edits_text([(ident, "as shot", "-") for ident in picks]))
        log = os.path.join(make_tmp(), "log.jsonl")
        self.assertEqual(last(ws, "04_edit", env={"FAKE_MEDIA_LOG": log}), (0, "edit: 201 picks: 201 as shot"))
        calls = [call for call in logged(log) if call[0] == "exiftool"]
        self.assertEqual([len([arg for arg in call if arg.endswith(".jpg")]) for call in calls], [200, 1])


class ExportCheckTest(TmpCase):
    def exported(self, layout="root", brief=None):
        ws = photo_workspace(layout)
        if brief:
            write_run(ws, brief=brief)
        ingested(self, ws)
        export(self, ws)
        return ws

    def test_export_pass(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws = self.exported(layout)
                self.assertEqual(run_check(ws, "05_export"), (0, "record: export-v1.tsv", "export: v1, 1 picture, "
                                                              "web, no GPS, every original unchanged"))

    def test_export_pass_keep_row_and_newest(self):
        ws = self.exported(brief=brief_text(export="full"))
        export(self, ws)
        self.assertEqual(run_check(ws, "05_export"), (0, "record: export-v2.tsv", "export: v2, 1 picture, full, GPS "
                                                      "kept, every original unchanged"))

    def test_export_none_yet(self):
        ws = photo_workspace()
        ingested(self, ws)
        self.assertEqual(last(ws, "05_export"), (1, "no export yet: run python3 -I _tools/export.py %s" % RUN))

    def test_export_no_picture_for_a_pick(self):
        ws = self.exported()
        write_run(ws, picks=picks_text(["p0001", "p0002"]),
                  edits=edits_text([("p0001", "as shot", "-"), ("p0002", "as shot", "-")]))
        self.assertEqual(last(ws, "05_export"), (1, "export v1 has no picture for p0002"))

    def test_export_picture_not_a_pick(self):
        ws = self.exported()
        write_run(ws, picks=picks_text(["p0002"]), edits=edits_text([("p0002", "as shot", "-")]))
        self.assertEqual(last(ws, "05_export"), (1, "export v1 has no picture for p0002"))
        version(ws, 2, {"p0002": fake_media("jpg", width=600, height=400), "p0001": shown_picture()})
        self.assertEqual(last(ws, "05_export"), (1, "export v2 holds p0001, which is not a pick"))

    def test_export_changed_after_it_was_made(self):
        ws = self.exported()
        path = os.path.join(ws, "exports", RUN, "p0001-v1.jpg")
        data = read_bytes(path)
        replace(path, data + b" ")
        self.assertEqual(last(ws, "05_export"),
                         (1, "export v1: exports/%s/p0001-v1.jpg changed after it was made" % RUN))

    def test_export_missing(self):
        kinds = ["gone", "folder"] + (["fifo"] if hasattr(os, "mkfifo") else [])
        for kind in kinds:
            with self.subTest(kind=kind):
                ws = self.exported()
                path = os.path.join(ws, "exports", RUN, "p0001-v1.jpg")
                remove_file(path)
                if kind == "folder":
                    os.makedirs(path)
                elif kind == "fifo":
                    os.mkfifo(path)
                self.assertEqual(last(ws, "05_export"), (1, "export v1: exports/%s/p0001-v1.jpg is missing" % RUN))

    def test_export_not_a_record(self):
        ws = self.exported()
        replace(os.path.join(folder_of(ws, "05_export"), "export-v1.tsv"), "id\tfile\n")
        self.assertEqual(last(ws, "05_export"), (1, "export v1: export-v1.tsv is not a record export.py wrote"))

    def test_export_measured(self):
        rows = (({"width": 2048, "height": 1365}, "png", "p0001-v1.png is PNG; web asks jpg"),
                ({"width": 2048, "height": 1365}, "png under jpg", "p0001-v1.jpg is PNG; web asks jpg"),
                ({"tags": dict(GOOD_TAGS, GPSAltitude=12)}, "jpg", "p0001-v1.jpg holds GPS tags; web removes them"),
                ({"width": 1800, "height": 1200}, "jpg", "p0001-v1.jpg has a long edge of 1800; expected 2048"),
                ({"width": 1365, "height": 2048}, "jpg", "p0001-v1.jpg is 1365 by 2048; the edits ask a picture wider "
                                                         "than tall"),
                ({"tags": dict(GOOD_TAGS, GPSLatitude=38.7)}, "jpg", "p0001-v1.jpg holds GPS tags; web removes them"),
                ({"tags": {"Copyright": "2026 the owner"}}, "jpg", "p0001-v1.jpg has no Artist; the original has one"),
                ({"tags": {"Artist": "The owner"}}, "jpg", "p0001-v1.jpg has no Copyright; the original has one"),
                ({"tags": dict(GOOD_TAGS, Artist="Someone")}, "jpg",
                 "p0001-v1.jpg has another Artist than its original"),
                ({"tags": dict(GOOD_TAGS, Orientation=6)}, "jpg",
                 "p0001-v1.jpg holds Orientation 6; an export is upright"))
        for info, ext, line in rows:
            with self.subTest(line=line):
                ws = photo_workspace()
                ingested(self, ws)
                data = (fake_media("png", **dict({"width": 2048, "height": 1365, "tags": GOOD_TAGS}, **info))
                        if ext.startswith("png") else shown_picture(**info))
                version(ws, 1, {"p0001": data}, "png" if ext == "png" else "jpg")
                self.assertEqual(last(ws, "05_export"), (1, line))

    def test_export_too_large(self):
        ws = photo_workspace()
        ingested(self, ws)
        data = shown_picture()
        version(ws, 1, {"p0001": data + b" " * (2400000 - len(data))})
        self.assertEqual(last(ws, "05_export"), (1, "p0001-v1.jpg is 2400000 bytes; web allows 1500000"))

    def test_export_keep_row_lost_gps(self):
        gps = {"GPSLatitude": 38.7, "GPSLongitude": -9.1}
        for name, tags in (("lost", GOOD_TAGS), ("one lost", dict(GOOD_TAGS, GPSLatitude=38.7)),
                           ("moved", dict(GOOD_TAGS, GPSLatitude=40.1, GPSLongitude=-9.1))):
            with self.subTest(name=name):
                ws = photo_workspace()
                write_run(ws, brief=brief_text(export="full"))
                ingested(self, ws)
                version(ws, 1, {"p0001": shown_picture(width=6000, height=4000, tags=tags)}, long_edge=6000)
                self.assertEqual(last(ws, "05_export"), (1, "p0001-v1.jpg does not hold the GPS tags of its original; "
                                                            "full keeps them"))
        version(ws, 2, {"p0001": shown_picture(width=6000, height=4000, tags=dict(GOOD_TAGS, **gps))},
                long_edge=6000)
        self.assertEqual(last(ws, "05_export")[0], 0)

    def test_export_fault_before_a_changed_original(self):
        ws = photo_workspace()
        ingested(self, ws)
        version(ws, 1, {"p0001": shown_picture(width=1800, height=1200)})
        path = os.path.join(ws, "originals", "a.JPG")
        put(path, b"changed")
        self.assertEqual(last(ws, "05_export"), (1, "p0001-v1.jpg has a long edge of 1800; expected 2048"))

    def test_export_exiftool_cannot_read(self):
        for env in ({"FAKE_EXIFTOOL_ERROR": "p0001-v1"}, {"FAKE_EXIFTOOL_FAIL": "1"}):
            with self.subTest(env=env):
                ws = self.exported()
                self.assertEqual(last(ws, "05_export", env=env), (1, FAILED if "FAKE_EXIFTOOL_FAIL" in env else
                                                                  "exports/%s/p0001-v1.jpg is not a picture exiftool "
                                                                  "can read" % RUN))

    def test_export_exiftool_exits_non_zero(self):
        for env in ({"FAKE_EXIFTOOL_EXIT": "1"}, {"FAKE_EXIFTOOL_BARE": "1"}):
            with self.subTest(env=env):
                ws = self.exported()
                self.assertEqual(last(ws, "05_export", env=env), (1, EXITED))

    def test_export_huge_number_in_record(self):
        ws = self.exported()
        record = os.path.join(folder_of(ws, "05_export"), "export-v1.tsv")
        lines = read_bytes(record).decode().split("\n")
        cells = lines[2].split("\t")
        cells[4] = "9" * 5000
        lines[2] = "\t".join(cells)
        replace(record, "\n".join(lines))
        self.assertEqual(last(ws, "05_export"), (1, "export v1: export-v1.tsv is not a record export.py wrote"))

    def test_export_intact_pick_judged_before_a_changed_original(self):
        for sound in (False, True):
            with self.subTest(sound=sound):
                ws = photo_workspace()
                put(os.path.join(ws, "originals", "x.jpg"), fake_media("jpg", width=600, height=400, tags=GOOD_TAGS))
                write_run(ws, brief=brief_text(export="full"), picks=picks_text(["p0001", "p0004"]),
                          edits=edits_text([("p0001", "as shot", "-"), ("p0004", "as shot", "-")]))
                ingested(self, ws)
                version(ws, 1, {"p0001": shown_picture(width=6000, height=4000),
                                "p0004": fake_media("jpg", width=600, height=400,
                                                    tags=GOOD_TAGS if sound else {"Copyright": "2026 the owner"})},
                        long_edge={"p0001": 6000, "p0004": 600})
                put(os.path.join(ws, "originals", "a.JPG"), b"changed")
                self.assertEqual(last(ws, "05_export"), (1, "a.JPG changed since ingest (sha256 differs)" if sound
                                                         else "p0004-v1.jpg has no Artist; the original has one"))

    def test_export_inputs_missing(self):
        for name, stage in (("brief.md", "01_brief"), ("picks.md", "03_cull"), ("edits.md", "04_edit"),
                            ("manifest.tsv", "02_ingest"), ("export-specs.md", None)):
            with self.subTest(name=name):
                ws = self.exported()
                path = os.path.join(folder_of(ws, stage), name) if stage else os.path.join(ws, "_shared", name)
                os.chmod(path, 0o644)
                os.remove(path)
                line = ("manifest.tsv is missing: run python3 -I _tools/ingest.py %s" % RUN
                        if name == "manifest.tsv" else "%s is missing" % name)
                self.assertEqual(last(ws, "05_export"), (1, line))

    def test_export_made_from_older_edits(self):
        for edits in ([("p0001", "rotate 180", "-")], [("p0001", "crop 1000x800+0+0", "-")],
                      [("p0001", "rotate 90", "-")]):
            with self.subTest(edits=edits):
                ws = self.exported()
                write_run(ws, edits=edits_text(edits))
                self.assertEqual(last(ws, "05_export"),
                                 (1, "export v1 was made from an older edits.md: run export.py again"))

    def test_export_made_from_another_edited_file(self):
        ws = photo_workspace()
        ingested(self, ws)
        edited = os.path.join(ws, "edited", RUN, "p0001.png")
        put(edited, fake_media("png", width=1000, height=800, tags={"Artist": "One"}))
        write_run(ws, edits=edits_text([("p0001", "edited", "edited/%s/p0001.png" % RUN)]))
        export(self, ws)
        put(edited, fake_media("png", width=1000, height=800, tags={"Artist": "Two"}))
        self.assertEqual(last(ws, "05_export"),
                         (1, "export v1: p0001 was made from another edited/%s/p0001.png: run export.py again" % RUN))

    def test_export_fails_after_a_correction(self):
        for name, brief, line in (
                ("smaller row", brief_text(export="small"), "p0001-v1.jpg has a long edge of 2048; expected 1080"),
                ("larger row", brief_text(export="full"), "p0001-v1.jpg has a long edge of 2048; expected 6000")):
            with self.subTest(correction=name):
                ws = self.exported()
                write_run(ws, brief=brief)
                self.assertEqual(last(ws, "05_export"), (1, line))

    def test_export_shape_against_the_edits(self):
        ws = photo_workspace()
        ingested(self, ws)
        version(ws, 1, {"p0001": shown_picture(width=1365, height=2048)})
        self.assertEqual(last(ws, "05_export"),
                         (1, "p0001-v1.jpg is 1365 by 2048; the edits ask a picture wider than tall"))

    def test_export_edited_source_missing(self):
        ws = photo_workspace()
        ingested(self, ws)
        put(os.path.join(ws, "edited", RUN, "p0001.png"), fake_media("png", width=1000, height=800))
        write_run(ws, edits=edits_text([("p0001", "edited", "edited/%s/p0001.png" % RUN)]))
        export(self, ws)
        self.assertEqual(last(ws, "05_export"), (0, "export: v1, 1 picture, web, no GPS, every original unchanged"))
        os.remove(os.path.join(ws, "edited", RUN, "p0001.png"))
        self.assertEqual(last(ws, "05_export"), (1, "edits.md: p0001: edited/%s/p0001.png is missing" % RUN))


class AllChecksTest(TmpCase):
    def test_changed_original_fails_02_and_05(self):
        for name, how, line in (("b.jpg", "changed", "b.jpg changed since ingest (sha256 differs)"),
                                ("b.jpg", "gone", "b.jpg is in the manifest but missing from originals/"),
                                ("a.JPG", "changed", "a.JPG changed since ingest (sha256 differs)"),
                                ("a.JPG", "not a picture now", "a.JPG changed since ingest (sha256 differs)"),
                                ("a.JPG", "gone", "a.JPG is in the manifest but missing from originals/")):
            with self.subTest(name=name, how=how):
                ws = photo_workspace()
                ingested(self, ws)
                export(self, ws)
                path = os.path.join(ws, "originals", name)
                if how == "not a picture now":
                    put(path, b"just text\n")
                    how = "done"
                if how == "changed":
                    put(path, read_bytes(path) + b" ")
                elif how == "gone":
                    os.remove(path)
                self.assertEqual(last(ws, "02_ingest", tools=no_programs()), (1, line))
                self.assertEqual(last(ws, "05_export"), (1, line))

    def test_checks_fail_without_exiftool(self):
        for stage, why in (("04_edit", "04_edit reads the size and orientation of every pick with it"),
                           ("05_export", "05_export reads the size, type and tags of every export with it")):
            with self.subTest(stage=stage):
                ws = photo_workspace()
                ingested(self, ws)
                export(self, ws)
                self.assertEqual(last(ws, stage, tools=tools_without("exiftool")),
                                 (1, "exiftool was not found. Why: %s. Next: install exiftool with /werk:tools" % why))

    def test_readers_equal_tools(self):
        export_py = os.path.join(KIT, "tools", "export.py")
        theirs = readers_block(load_tool(export_py))
        block = readers_text(export_py)
        for stage in STAGES:
            with self.subTest(stage=stage):
                path = os.path.join(CHECKS, stage + ".py")
                self.assertEqual(readers_text(path), block)
                self.assertEqual(readers_block(load_tool(path)), theirs)

    def test_definitions_keep_decorators(self):
        body = "def f():\n    return 1\n"
        self.assertNotEqual(definitions("@one\n" + body), definitions("@two\n" + body))
        self.assertNotEqual(definitions("@one\n" + body), definitions(body))
        self.assertEqual(definitions("@one\n" + body), definitions("@one\n" + body))

    def test_copied_functions_equal(self):
        sources = {}
        for folder in (CHECKS, os.path.join(KIT, "tools")):
            for name in sorted(os.listdir(folder)):
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as handle:
                        sources[os.path.join(os.path.basename(folder), name)] = handle.read()
        seen = {}
        for path, source in sources.items():
            for name, text in definitions(source).items():
                if name not in OWN:
                    seen.setdefault(name, []).append((path, text))
        for name, copies in sorted(seen.items()):
            with self.subTest(name=name):
                self.assertEqual(len({text for _, text in copies}), 1, [path for path, _ in copies])

    def test_checks_are_self_contained(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                with open(os.path.join(CHECKS, stage + ".py"), encoding="utf-8") as handle:
                    source = handle.read()
                self.assertNotIn("import werk", source)
                self.assertNotIn("from werk", source)
                self.assertTrue(source.startswith("#!/usr/bin/env python3\n"))
