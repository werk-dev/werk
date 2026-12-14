import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from helpers import LAYOUTS, PLUGIN, ROOT, TmpCase, make_kits, make_tmp

from werk import kitfile, paths, scaffold

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "blank-render-0.1.0.json")
BUILD_CHECK = os.path.join(PLUGIN, "kits", "software", "checks", "03_build.py")
TWO_CHECKS = [{"name": "test", "command": "npm test"}, {"name": "lint", "command": "npm run lint"}]
SOFTWARE_PLAN = {
    "kit": "software",
    "name": "Shop app",
    "purpose": "Ship changes to the shop.",
    "stages": [{"title": t, "job": "j"} for t in ("Spec", "Plan", "Build", "Verify", "Ship")],
    "protected": [],
    "answers": [],
    "existing_docs": [],
    "checks": TWO_CHECKS,
}


# The keys of render for the installed software kit on main before kits shipped tool scripts.
SOFTWARE_FILES_ROOT = [".gitignore", "AGENTS.md", "CLAUDE.md", "CONTEXT.md", "_meta/workspace.json", "_shared/checks.md", "_shared/lanes.md", "_shared/preferences.md", "_shared/review.md", "_shared/setup-answers.md", "_shared/werk.md", "_tools/index.py", "_tools/links.py",
                       "stages/01_spec/CONTEXT.md", "stages/02_plan/CONTEXT.md", "stages/03_build/CONTEXT.md", "stages/04_verify/CONTEXT.md", "stages/05_ship/CONTEXT.md"]
SOFTWARE_FILES_NESTED = sorted(set(SOFTWARE_FILES_ROOT) - {".gitignore", "CLAUDE.md"})
SCRIPT = "print('{{name}} stays')\n"


def blank_plan():
    with open(os.path.join(PLUGIN, "kits", "blank", "plan.json"), encoding="utf-8") as handle:
        return json.load(handle)


def write_file(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def fixture_kits(**overrides):
    """make_kits(**overrides) with two more shared files in the software kit."""
    kits = make_kits(**overrides)
    shared = os.path.join(kits, "software", "shared")
    write_file(os.path.join(shared, "review.md"), "# Review for {{name}}\n\n{{purpose}}\n")
    write_file(os.path.join(shared, "lanes.md"), "# Lanes\n")
    return kits


def render(plan, nested, kits=None):
    with mock.patch.object(paths, "KITS_DIR", kits or fixture_kits()):
        files = scaffold.render(plan, kitfile.load(plan["kit"]), nested)
    return {rel: data.decode("utf-8") for rel, data in files.items()}


def new_folder(layout):
    """An empty folder (root) or a git repository (nested), its name holding a space."""
    folder = os.path.join(os.path.realpath(make_tmp()), "ws one" if layout == "root" else "repo two")
    os.makedirs(folder)
    if layout == "nested":
        subprocess.run(["git", "init", "-q"], cwd=folder, check=True, capture_output=True)
    return folder


def ws_new(kits, plan, folder, dry_run=False):
    """ws new in this process, with KITS_DIR pointed at kits. Returns (exit code, output)."""
    plan_path = os.path.join(os.path.realpath(make_tmp()), "plan one.json")
    with open(plan_path, "w", encoding="utf-8") as handle:
        json.dump(plan, handle)
    out = io.StringIO()
    with mock.patch.object(paths, "KITS_DIR", kits), contextlib.redirect_stdout(out), \
            contextlib.redirect_stderr(out):
        code = scaffold.run(plan_path, folder, dry_run, False)
    return code, out.getvalue()


def tree(folder):
    found = {}
    for here, dirs, names in os.walk(folder):
        dirs[:] = [name for name in dirs if name != ".git"]
        for name in names:
            path = os.path.join(here, name)
            with open(path, "rb") as handle:
                found[os.path.relpath(path, folder)] = hashlib.sha256(handle.read()).hexdigest()
    return found


def load_build_check():
    spec = importlib.util.spec_from_file_location("software_check_03_build", BUILD_CHECK)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "dont_write_bytecode", True):  # no __pycache__ inside the kit
        spec.loader.exec_module(module)
    return module


class KitRenderTest(TmpCase):
    def test_blank_render_bytes_unchanged(self):
        with open(FIXTURE, encoding="utf-8") as handle:
            golden = json.load(handle)
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                files = scaffold.render(blank_plan(), kitfile.load("blank"), layout == "nested")
                files.pop("_meta/workspace.json")
                found = {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()}
                self.assertEqual(found, golden[layout])

    def test_kit_contract_replaces_template(self):
        kits = make_kits()
        write_file(os.path.join(kits, "mini", "kit.json"), json.dumps({"name": "mini"}))
        write_file(os.path.join(kits, "mini", "contracts", "02_b.md"), "Contract of {{folder}}\n")
        plan = dict(blank_plan(), kit="mini", stages=[{"title": "A", "job": "Do a."},
                                                      {"title": "B", "job": "Do b."}])
        files = render(plan, False, kits)
        self.assertEqual(files["stages/02_b/CONTEXT.md"], "Contract of 02_b\n")
        self.assertTrue(files["stages/01_a/CONTEXT.md"].startswith("# 01_a - A\n"))
        self.assertIn("ws check 01_a <run>", files["stages/01_a/CONTEXT.md"])

    def test_shared_files_copied_and_filled(self):
        files = render(SOFTWARE_PLAN, False)
        self.assertEqual(files["_shared/checks.md"],
                         "# Checks\n\n| test | `npm test` |\n| lint | `npm run lint` |\n\n")
        self.assertEqual(files["_shared/review.md"], "# Review for Shop app\n\nShip changes to the shop.\n")
        self.assertEqual(files["_shared/lanes.md"], "# Lanes\n")
        self.assertEqual(files["stages/03_build/CONTEXT.md"], "# Build: 03_build\n")

    def test_rendered_contracts_hold_no_placeholder(self):
        files = render(SOFTWARE_PLAN, False)
        for stage in ("01_spec", "02_plan", "03_build", "04_verify", "05_ship"):
            self.assertNotIn("{{", files["stages/%s/CONTEXT.md" % stage])

    def kit_problems(self, file_name):
        kits = fixture_kits()
        write_file(os.path.join(kits, "software", "shared", file_name), "x\n")
        with mock.patch.object(paths, "KITS_DIR", kits):
            found = kitfile.problems(paths.load_kit("software"), "software")
            with self.assertRaises(paths.KitError):
                kitfile.load("software")
        return found

    def test_shared_file_name_must_be_plain(self):
        for bad in ("a b.md", "x#y.md", "Upper.md", "-dash.md"):
            with self.subTest(name=bad):
                found = self.kit_problems(bad)
                self.assertEqual(len(found), 1, found)
                self.assertIn(bad, found[0])
                self.assertIn("Next: ", found[0])

    def test_shared_file_may_not_replace_a_built_in_file(self):
        for built_in in kitfile.BUILT_IN_SHARED:
            with self.subTest(name=built_in):
                found = self.kit_problems(built_in)
                self.assertEqual(len(found), 1, found)
                self.assertIn(built_in, found[0])

    def test_built_in_shared_list_is_what_render_writes(self):
        files = render(blank_plan(), False, make_kits())
        self.assertEqual(sorted(rel[len("_shared/"):] for rel in files if rel.startswith("_shared/")),
                         sorted(kitfile.BUILT_IN_SHARED))

    def test_render_refuses_to_write_a_path_twice(self):
        kits = fixture_kits()
        with mock.patch.object(paths, "KITS_DIR", kits):
            kit = kitfile.load("software")
            write_file(os.path.join(kits, "software", "shared", "werk.md"), "x\n")
            with self.assertRaises(ValueError):
                scaffold.render(SOFTWARE_PLAN, kit, False)

    def test_checks_table_exact(self):
        self.assertEqual(scaffold.checks_table(TWO_CHECKS),
                         "| test | `npm test` |\n| lint | `npm run lint` |\n")
        self.assertEqual(scaffold.checks_table([{"name": "t", "command": "a | b"}]), "| t | `a \\| b` |\n")
        self.assertEqual(scaffold.checks_table([]), "")

    def test_checks_table_round_trip(self):
        checks = [{"name": "test", "command": 'npm test -- --grep "a|b" || true'},
                  {"name": "lint", "command": "npm run lint -- --name 'José café'"}]
        table = "| Name | Command |\n|---|---|\n" + scaffold.checks_table(checks)
        self.assertEqual(load_build_check().read_checks(table),
                         [(check["name"], check["command"]) for check in checks])

    def test_agents_md_kit_rules_are_items_4_and_5(self):
        text = render(SOFTWARE_PLAN, False, fixture_kits(hard_rules=["Rule one.", "Rule two."]))["AGENTS.md"]
        self.assertIn("3. The real source beats notes.\n4. Rule one.\n5. Rule two.\n\nHow this", text)
        one = render(SOFTWARE_PLAN, False, fixture_kits(hard_rules=["Only rule."]))["AGENTS.md"]
        self.assertIn("3. The real source beats notes.\n4. Only rule.\n\nHow this", one)

    def test_agents_md_kit_refs_are_item_5_of_where_to_look(self):
        text = render(SOFTWARE_PLAN, False)["AGENTS.md"]
        self.assertIn("in `_shared/decisions/`.\n5. The kit's references: [checks.md](_shared/checks.md), "
                      "[lanes.md](_shared/lanes.md), [review.md](_shared/review.md).\n\nWhen a note", text)
        self.assertEqual(scaffold.agents_values({"run_word": "run", "hard_rules": []}, []),
                         {"run_word": "run", "kit_rules": "", "kit_refs": ""})

    def test_agents_md_run_word(self):
        text = render(SOFTWARE_PLAN, False)["AGENTS.md"]
        self.assertIn("| starting a new change | [01_spec](stages/01_spec/CONTEXT.md) |", text)

    def test_same_plan_same_bytes_with_kit_files(self):
        kits = fixture_kits()
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                one, two = new_folder(layout), new_folder(layout)
                self.assertEqual(ws_new(kits, SOFTWARE_PLAN, one)[0], 0)
                self.assertEqual(ws_new(kits, SOFTWARE_PLAN, two)[0], 0)
                self.assertEqual(tree(one), tree(two))

    def test_dry_run_lists_shared_files(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                folder = new_folder(layout)
                code, out = ws_new(fixture_kits(), SOFTWARE_PLAN, folder, dry_run=True)
                self.assertEqual(code, 0, out)
                prefix = "werk/" if layout == "nested" else ""
                for name in ("checks.md", "lanes.md", "review.md"):
                    self.assertIn("  %s_shared/%s\n" % (prefix, name), out)
                self.assertEqual(os.listdir(folder), [".git"] if layout == "nested" else [])

    def test_links_pass_with_kit_files(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                folder = new_folder(layout)
                code, out = ws_new(fixture_kits(), SOFTWARE_PLAN, folder)
                self.assertEqual(code, 0, out)
                ws = os.path.join(folder, "werk") if layout == "nested" else folder
                self.assertTrue(os.path.isfile(os.path.join(ws, "_shared", "review.md")))
                links = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", "links.py"), ws],
                                       capture_output=True, text=True)
                self.assertEqual(links.returncode, 0, links.stdout + links.stderr)


    def test_software_render_file_list_unchanged(self):
        for layout, expected in (("root", SOFTWARE_FILES_ROOT), ("nested", SOFTWARE_FILES_NESTED)):
            with self.subTest(layout=layout):
                files = scaffold.render(SOFTWARE_PLAN, kitfile.load("software"), layout == "nested")
                self.assertEqual(sorted(files), expected)

    def test_kit_scripts_copied_byte_for_byte(self):
        kits = fixture_kits(tool_scripts={"shot.py": SCRIPT, "contact-sheet.py": "# sheet\n"})
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                folder = new_folder(layout)
                code, out = ws_new(kits, SOFTWARE_PLAN, folder)
                self.assertEqual(code, 0, out)
                ws = os.path.join(folder, "werk") if layout == "nested" else folder
                for name in ("shot.py", "contact-sheet.py"):
                    with open(os.path.join(ws, "_tools", name), "rb") as copy, \
                            open(os.path.join(kits, "software", "tools", name), "rb") as original:
                        self.assertEqual(copy.read(), original.read())

    def test_dry_run_lists_kit_scripts(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                folder = new_folder(layout)
                code, out = ws_new(fixture_kits(tool_scripts={"shot.py": SCRIPT}), SOFTWARE_PLAN, folder,
                                   dry_run=True)
                self.assertEqual(code, 0, out)
                self.assertIn("  %s_tools/shot.py\n" % ("werk/" if layout == "nested" else ""), out)
                self.assertEqual(os.listdir(folder), [".git"] if layout == "nested" else [])

    def test_kit_with_bad_script_name_refused_before_writing(self):
        for layout in LAYOUTS:
            for bad in ("links.py", "Shot.py", "notes.txt", "lib"):
                with self.subTest(layout=layout, name=bad):
                    folder = new_folder(layout)
                    before = tree(folder)
                    if bad == "lib":
                        kits = fixture_kits()
                        os.makedirs(os.path.join(kits, "software", "tools", "lib"))
                    else:
                        kits = fixture_kits(tool_scripts={bad: "x\n"})
                    code, out = ws_new(kits, SOFTWARE_PLAN, folder)
                    self.assertEqual(code, 2, out)
                    self.assertIn("rename kits/software/tools/%s" % bad, out)
                    self.assertEqual(tree(folder), before)

    def test_links_pass_with_kit_scripts(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                folder = new_folder(layout)
                code, out = ws_new(fixture_kits(tool_scripts={"shot.py": SCRIPT}), SOFTWARE_PLAN, folder)
                self.assertEqual(code, 0, out)
                ws = os.path.join(folder, "werk") if layout == "nested" else folder
                links = subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", "links.py"), ws],
                                       capture_output=True, text=True)
                self.assertEqual(links.returncode, 0, links.stdout + links.stderr)


if __name__ == "__main__":
    unittest.main()
