import json
import os
import re
import subprocess
import unittest

from helpers import LAYOUTS, PLUGIN, MediaKitTests, TmpCase, make_tmp, run_ws

from werk import kitfile, paths, plan, scaffold

KIT = os.path.join(PLUGIN, "kits", "photo")
STAGES = ["01_brief", "02_ingest", "03_cull", "04_edit", "05_export"]
HEADINGS = ["## Inputs", "## Process", "## Outputs", "## Check"]
FIRST_QUESTION = "Where are the original photos?"
SHARED = ["export-specs.md", "versions.md"]
ROWS = ["| name | long edge | format | largest | gps |",
        "| --- | --- | --- | --- | --- |",
        "| web | 2048 | jpg | 1500000 | remove |",
        "| small | 1080 | jpg | 400000 | remove |",
        "| full | 8000 | jpg | 25000000 | keep |"]
CONTACT = ('python3 -I _tools/contact.py "stages/03_cull/output/<run>/sheet.tsv" '
           '"stages/03_cull/output/<run>/sheet.html"')
ALLOWED = ("ws make run <slug>", "ws check {{folder}}{{run}}", "ws check 03_cull <run> --pass '<words>'",
           "ws check <stage> <run> --reopen '<words>'", "python3 -I _tools/ingest.py <run>",
           "python3 -I _tools/thumbs.py <run>", CONTACT, "python3 -I _tools/export.py <run>",
           'ln -s "<folder>" originals', "mkdir originals")
COMMAND_STARTS = ("ws ", "python3 ", "ln ", "mkdir ", "ffmpeg ", "ffprobe ", "exiftool ", "git ", "cp ", "mv ", "rm ",
                  "sh ", "bash ", "chmod ", "touch ", "cat ", "open ")
BRANDS = ("youtube", "instagram", "tiktok", "facebook", "vimeo", "snapchat", "twitter", "linkedin", "reels",
          "flickr", "pinterest", "lightroom", "photoshop",
          "gopro", "dji", "sony", "canon", "nikon", "fujifilm", "olympus", "panasonic", "leica", "iphone")


def unlisted_commands(text):
    """Backticked commands in text that the allow list does not hold."""
    return [command for command in re.findall(r"`([^`]*)`", text)
            if command.startswith(COMMAND_STARTS) and command not in ALLOWED]


def read(*parts):
    with open(os.path.join(KIT, *parts), encoding="utf-8") as handle:
        return handle.read()


def contract(stage):
    return read("contracts", stage + ".md")


def section(text, heading):
    rest = text.split(heading + "\n", 1)[1]
    return rest.split("\n## ", 1)[0]


def kit_json():
    return json.loads(read("kit.json"))


def kit_texts():
    """(name, text) of new.md, each contract and each shared file."""
    names = ["new.md"] + ["contracts/%s.md" % stage for stage in STAGES] + ["shared/" + name for name in SHARED]
    return [(name, read(*name.split("/"))) for name in names]


class PhotoKitDataTest(unittest.TestCase):
    def test_kit_loads_clean(self):
        self.assertEqual(kitfile.problems(paths.load_kit("photo"), "photo"), [])
        kit = kitfile.load("photo")
        self.assertEqual((kit["name"], kit["run_word"]), ("photo", "shoot"))
        self.assertEqual(len(kit["questions"]), 2)
        self.assertTrue(kit["questions"][0].startswith(FIRST_QUESTION))
        self.assertEqual(len(kit["hard_rules"]), 2)
        self.assertEqual(kitfile.shared_files("photo"), SHARED)
        self.assertEqual(kit["protected"], ["originals"])
        self.assertEqual(kit["rendered"], ["renders/", "exports/", "edited/", "_scratch/"])
        self.assertEqual(kit["review_artifact"], "the contact sheet, sheet.html in the 03_cull run folder")
        self.assertNotIn("guard", kit_json())
        self.assertEqual(kitfile.tool_scripts("photo"), ["contact.py", "export.py", "ingest.py", "thumbs.py"])
        self.assertEqual(kit["questions"][1], "Where do finished photos go: which long edge, format and largest file size?")
        self.assertEqual(kit["hard_rules"], [
            "The originals are read only: never write, move or delete anything in originals/ or the folder it points to.",
            "Make exports only with `_tools/export.py`; the picks are the person's words, never yours."])

    def test_contact_script_same_bytes_in_both_kits(self):
        with open(os.path.join(KIT, "tools", "contact.py"), "rb") as handle:
            ours = handle.read()
        with open(os.path.join(PLUGIN, "kits", "video", "tools", "contact.py"), "rb") as handle:
            self.assertEqual(ours, handle.read())

    def test_five_fixed_stages_and_review_stage(self):
        kit = kitfile.load("photo")
        self.assertEqual(kitfile.stage_folders(kit["stages"]), STAGES)
        self.assertEqual(kit["review_stage"], "03_cull")
        self.assertEqual(sorted(os.listdir(os.path.join(KIT, "contracts"))), [s + ".md" for s in STAGES])

    def test_contracts_have_four_headings(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                text = contract(stage)
                self.assertEqual([line for line in text.splitlines() if line.startswith("## ")], HEADINGS)
                self.assertTrue(section(text, "## Check").strip().endswith("`ws check {{folder}}{{run}}`."))
                for run_folders in (True, False):
                    values = dict(scaffold.stage_values("", run_folders), folder=stage, title="T", job="J.")
                    self.assertNotIn("{{", scaffold.fill(text, **values))

    def test_contract_inputs_are_backticked_run_paths(self):
        expected = {
            "01_brief": ["`../../_shared/export-specs.md`"],
            "02_ingest": ["`../01_brief/output/<run>/brief.md`"],
            "03_cull": ["`../01_brief/output/<run>/brief.md`", "`../02_ingest/output/<run>/manifest.tsv`"],
            "04_edit": ["`../02_ingest/output/<run>/manifest.tsv`", "`../03_cull/output/<run>/picks.md`"],
            "05_export": ["`../01_brief/output/<run>/brief.md`", "`../03_cull/output/<run>/picks.md`",
                          "`../04_edit/output/<run>/edits.md`", "`../../_shared/export-specs.md`"],
        }
        for stage in STAGES:
            with self.subTest(stage=stage):
                inputs = section(contract(stage), "## Inputs")
                self.assertNotIn("](", inputs)
                for path in expected[stage]:
                    self.assertIn(path, inputs)
                for line in inputs.splitlines():
                    if "/" in line and line.startswith("- ") and "{{" not in line:
                        self.assertRegex(line, r"`\.\./[^` ]+`", line)

    def test_export_table_rows(self):
        text = read("shared", "export-specs.md")
        self.assertTrue(text.startswith("# Export rows of {{name}}\n"))
        self.assertIn("Edit a row or add one; a brief names one row.", text)
        rows = [line for line in section(text, "## Rows").splitlines() if line.startswith("|")]
        self.assertEqual(rows, ROWS)
        self.assertNotIn("{{", scaffold.fill(text, name="n", purpose="p", checks=""))

    def test_kit_text_names_allowed_commands_only(self):
        found = []
        for name, text in kit_texts():
            for command in re.findall(r"`([^`]*)`", text):
                if command.startswith(COMMAND_STARTS):
                    found.append(command)
                    with self.subTest(file=name, command=command):
                        self.assertIn(command, ALLOWED)
            self.assertEqual(unlisted_commands(text), [], name)
            self.assertNotIn("git add -A", text)
        self.assertEqual(set(found), set(ALLOWED))

    def test_allow_list_check_reports_a_planted_command(self):
        text = contract("03_cull") + "\n- `cp a b`\n"
        self.assertEqual(unlisted_commands(text), ["cp a b"])
        self.assertEqual(unlisted_commands(contract("03_cull")), [])

    def test_new_md_under_5000_bytes(self):
        with open(os.path.join(KIT, "new.md"), "rb") as handle:
            data = handle.read()
        self.assertLess(len(data), 5000)
        text = data.decode("utf-8")
        self.assertIn("empty folder by default", text)
        self.assertIn("only when the person named the photo kit", text)
        self.assertIn("`werk/`", text)
        self.assertIn("They are fixed", text)
        self.assertIn("ffmpeg", text)
        self.assertIn("exiftool", text)
        self.assertLess(text.index("After doctor"), text.index('ln -s "<folder>" originals'))
        self.assertLess(text.index('ln -s "<folder>" originals'), text.index("`ws make run <slug>`"))
        self.assertIn("`mkdir originals`", text)
        self.assertNotIn("Glob", text)
        self.assertIn("`python3 -I _tools/ingest.py <run>` lists the photos", text)

    def test_kit_text_has_no_space_before_a_comma(self):
        for name, text in kit_texts():
            with self.subTest(name=name):
                self.assertNotIn(" ,", text)

    def test_plan_json_is_valid_and_matches_kit_stages(self):
        data = json.loads(read("plan.json"))
        self.assertEqual(plan.validate_plan(data), [])
        self.assertEqual(data["kit"], "photo")
        self.assertTrue(data["name"] and data["purpose"])
        self.assertEqual(data["stages"], kit_json()["stages"])
        self.assertEqual(kitfile.stage_folders(data["stages"]), STAGES)
        self.assertEqual((data["protected"], data["answers"], data["existing_docs"]), ([], [], []))
        self.assertNotIn("checks", data)

    def test_every_tool_has_probe_reason_and_install(self):
        tools = kit_json()["tools"]
        self.assertEqual([(t["name"], t["required"]) for t in tools],
                         [("python3", True), ("ffmpeg", True), ("exiftool", True)])
        self.assertEqual(tools[0], paths.load_kit("blank")["tools"][0])
        self.assertEqual(tools[1]["probe"], "command -v ffmpeg && command -v ffprobe")
        self.assertEqual(tools[1]["reason"], "thumbnails and exports")
        self.assertEqual(tools[1]["install"], {"macos": "brew install ffmpeg", "linux": "sudo apt install ffmpeg",
                                               "windows": "winget install Gyan.FFmpeg"})
        self.assertEqual(tools[2]["probe"], "command -v exiftool")
        self.assertEqual(tools[2]["reason"],
                         "reads sizes, orientation and tags, and copies or removes tags on exports")
        self.assertEqual(tools[2]["install"],
                         {"macos": "brew install exiftool", "linux": "sudo apt install libimage-exiftool-perl",
                          "windows": "winget install OliverBetz.ExifTool"})
        for tool in tools:
            with self.subTest(tool=tool["name"]):
                self.assertTrue(tool["probe"])
                self.assertTrue(tool["reason"])
                self.assertTrue({"macos", "linux"} <= set(tool["install"]))

    def test_no_em_dash(self):
        for root, _, names in os.walk(KIT):
            for name in names:
                with self.subTest(name=name):
                    with open(os.path.join(root, name), encoding="utf-8") as handle:
                        self.assertNotIn("\N{EM DASH}", handle.read())

    def test_names_no_brand_or_person(self):
        for root, _, names in os.walk(KIT):
            for name in names:
                with open(os.path.join(root, name), encoding="utf-8") as handle:
                    words = set(re.findall(r"\w+", handle.read().lower()))
                for brand in BRANDS:
                    with self.subTest(name=name, brand=brand):
                        self.assertNotIn(brand, words)

    def test_01_brief_accepts_a_copied_originals_folder(self):
        step = section(contract("01_brief"), "## Process").splitlines()[1]
        self.assertNotIn("is not a link", step)
        self.assertIn("A real `originals/` folder with files in it is fine", step)
        for stop in ("missing", "points to nothing", "the workspace or a folder above it"):
            self.assertIn(stop, step)

    def test_01_brief_names_the_shoot_items(self):
        process = section(contract("01_brief"), "## Process")
        for item in ("`## Shoot`", "`- folder: <path under originals/, or .>`", "`- picks: <n>`",
                     "`<n>-<m>`", "`- export: <row>`"):
            self.assertIn(item, process)

    def test_03_cull_check_writes_no_verdict(self):
        text = contract("03_cull")
        self.assertNotIn("Until a verdict exists", text)
        self.assertIn("On exit 4 ws check writes nothing", section(text, "## Check"))
        self.assertIn("only with the person's words", text)
        self.assertIn("never pick", text)
        self.assertIn("`## Picks`", text)

    def test_03_cull_archives_before_every_new_sheet(self):
        process = section(contract("03_cull"), "## Process")
        self.assertIn("Every time you make the sheet again, after a failed check or a rejection, first move "
                      "`sheet.tsv` and `sheet.html` into `_archive/03_cull/<run>-<n>/`", process)
        fail_step = [line for line in process.splitlines() if "when it fails" in line][0]
        self.assertIn("archive", fail_step)

    def test_raw_and_heic_picks_export_only_from_an_edited_file(self):
        rule = "Every RAW or HEIC pick is exported only from an edited JPEG, PNG or TIFF in `edited/<run>/`, preview or not"
        self.assertIn(rule, section(contract("03_cull"), "## Process"))
        self.assertIn(rule, section(contract("04_edit"), "## Process"))
        self.assertIn("a RAW or HEIC pick is not `edited`", section(contract("04_edit"), "## Check"))

    def test_05_export_checks_gps_on_both_rows(self):
        check = section(contract("05_export"), "## Check")
        self.assertIn("it keeps GPS against a `remove` row", check)
        self.assertIn("on a row that keeps GPS, an export of an original with GPS tags has lost them", check)

    def test_04_edit_names_the_actions_and_waits(self):
        process = section(contract("04_edit"), "## Process")
        self.assertIn("`| id | action | file |`", process)
        for action in ("`as shot`", "`rotate 90|180|270`", "`crop <w>x<h>+<x>+<y>`", "`edited`",
                       "`edited/<run>/<id>.<jpg|png|tif>`"):
            self.assertIn(action, process)
        self.assertIn("wait", process)

    def test_versions_md_states_the_next_number(self):
        text = read("shared", "versions.md")
        self.assertIn("one more than the highest number found on any export file or record", text)
        self.assertIn("A gap is never filled.", text)
        self.assertIn("claims the files and then the record", text)
        self.assertNotIn("next free number", text)

    def test_export_never_edits_a_version(self):
        check = section(contract("05_export"), "## Check")
        self.assertNotIn("edit the output in place", check)
        self.assertIn("A failed check is fixed at its cause; then export.py runs again and writes the next "
                      "version. An export or a record is never edited, renamed or deleted.", check)
        self.assertIn("`exports/<run>/`", contract("05_export"))

    def test_long_runs_have_a_timeout(self):
        for stage in ("02_ingest", "05_export"):
            with self.subTest(stage=stage):
                self.assertIn("Bash timeout of 600000 ms, or in the background", contract(stage))


class PhotoKitBuildTest(TmpCase):
    def built(self, layout):
        base = os.path.realpath(make_tmp())
        root = os.path.join(base, "ws one" if layout == "root" else "repo two")
        os.makedirs(root)
        if layout == "nested":
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        result = run_ws(["new", os.path.join(KIT, "plan.json"), "--dir", root], cwd=base)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return root, root if layout == "root" else os.path.join(root, "werk")

    def test_ignore_block_holds_originals_and_rendered(self):
        prefix = {"root": "/", "nested": "/werk/"}
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                root, _ = self.built(layout)
                with open(os.path.join(root, ".gitignore"), encoding="utf-8") as handle:
                    block = handle.read()
                for entry in ("originals", "renders/", "exports/", "edited/", "_scratch/"):
                    line = prefix[layout] + entry
                    self.assertIn("\n%s\n" % line, block)
                    self.assertLess(block.index(line), block.index("# werk:end"))

    def test_workspace_json_protects_originals(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                _, ws = self.built(layout)
                with open(os.path.join(ws, "_meta", "workspace.json"), encoding="utf-8") as handle:
                    self.assertEqual(json.load(handle)["protected"], ["originals"])


CULL = "stages/03_cull/output/sample"


class PhotoKitSampleTest(MediaKitTests, TmpCase):
    KIT, WORD, REVIEW, LOCKED, MISSING = KIT, "shoot", "03_cull", "picks.md", ("ffmpeg", "exiftool")
    GOOD = (("check", "01_brief"), ("check", "02_ingest"), ("tool", "thumbs.py", "sample"),
            ("tool", "contact.py", CULL + "/sheet.tsv", CULL + "/sheet.html"), ("review",), ("check", "04_edit"),
            ("tool", "export.py", "sample"), ("check", "05_export"))
    # 01: a folder that holds no photo, by a controller ruling (an unknown export row would also fail 05; that
    # case is a unit test in test_photo_checks.py).
    BAD = {
        "01_brief": "brief.md: the folder empty holds no photo",
        "02_ingest": "harbour/p4.jpg is in the manifest but missing from originals/",
        "03_cull": "picks.md: 2 picks; the brief asks 3-5",
        "04_edit": "edits.md: p0001: the crop 7000x4000+0+0 is outside the picture (6000 by 4000 as shown)",
        "05_export": "p0002-v1.jpg holds GPS tags; web removes them",
    }

    def test_bad_sample_fails(self):
        self.bad_sample_fails()


if __name__ == "__main__":
    unittest.main()
