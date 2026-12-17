import contextlib
import errno
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from helpers import PLUGIN, TmpCase, make_dir_link, make_kits, make_tmp, run_ws

from werk import VERSION, paths, scaffold
from werk.plan import validate_plan

PLAN = {
    "kit": "blank",
    "name": "Video notes",
    "purpose": "Turn raw footage notes into scripts.",
    "stages": [
        {"title": "Spec", "job": "Write what the change must do."},
        {"title": "Plan", "job": "Turn the spec into steps."},
    ],
    "protected": ["raw/"],
    "answers": [{"question": "Who reads the output?", "answer": "The editor."}],
    "existing_docs": [],
}

ROOT_FILES = [
    ".gitignore", "AGENTS.md", "CLAUDE.md", "CONTEXT.md", "NOW.md",
    "_meta/workspace.json", "_shared/preferences.md", "_shared/setup-answers.md",
    "_shared/werk.md", "_tools/index.py", "_tools/links.py",
    "stages/01_spec/CONTEXT.md", "stages/02_plan/CONTEXT.md",
]


def git(args, cwd):
    subprocess.run(["git"] + list(args), cwd=cwd, check=True, capture_output=True)


def make_repo(files=None):
    """A git repository named 'repo two' holding files, committed."""
    repo = os.path.join(os.path.realpath(make_tmp()), "repo two")
    os.makedirs(repo)
    git(["init", "-q"], repo)
    git(["config", "user.name", "Werk Test"], repo)
    git(["config", "user.email", "test@example.com"], repo)
    for rel, data in (files or {}).items():
        path = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
    git(["add", "-A"], repo)
    git(["commit", "-q", "--allow-empty", "-m", "start"], repo)
    return repo


def make_folder():
    folder = os.path.join(os.path.realpath(make_tmp()), "ws one")
    os.makedirs(folder)
    return folder


def write_plan(plan=None):
    path = os.path.join(os.path.realpath(make_tmp()), "plan one.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(plan or PLAN, handle)
    return path


def ws_new(folder, plan_path=None, *extra):
    args = ["new"] + ([plan_path] if plan_path else []) + ["--dir", folder] + list(extra)
    return run_ws(args, cwd=os.path.dirname(folder))


def tree(folder):
    """Every file under folder, outside .git, as {relative path: sha256}."""
    found = {}
    for here, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            path = os.path.join(here, name)
            with open(path, "rb") as handle:
                rel = os.path.relpath(path, folder).replace(os.sep, "/")
                found[rel] = hashlib.sha256(handle.read()).hexdigest()
    return found


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def run_links(ws):
    return subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", "links.py"), ws],
                          capture_output=True, text=True)


class NewTest(TmpCase):
    def new_root(self, plan=None):
        folder = make_folder()
        result = ws_new(folder, write_plan(plan))
        self.assertEqual(result.returncode, 0, result.stderr)
        return folder

    def new_nested(self, plan=None, files=None):
        repo = make_repo(files)
        result = ws_new(repo, write_plan(plan))
        self.assertEqual(result.returncode, 0, result.stderr)
        return repo

    def test_same_plan_same_bytes(self):
        plan = write_plan()
        one, two = make_folder(), make_folder()
        self.assertEqual(ws_new(one, plan).returncode, 0)
        self.assertEqual(ws_new(two, plan).returncode, 0)
        self.assertEqual(tree(one), tree(two))
        r1, r2 = make_repo(), make_repo()
        self.assertEqual(ws_new(r1, plan).returncode, 0)
        self.assertEqual(ws_new(r2, plan).returncode, 0)
        self.assertEqual(tree(r1), tree(r2))

    def test_root_layout_file_list_exact(self):
        folder = make_folder()
        result = ws_new(folder, write_plan())
        self.assertEqual(sorted(tree(folder)), sorted(ROOT_FILES))
        self.assertEqual(result.stdout.splitlines(), sorted(ROOT_FILES) + ["Next: ws doctor"])

    def test_nested_layout_file_list_exact(self):
        repo = self.new_nested()
        expected = [".gitignore", "AGENTS.md", "CLAUDE.md"] + [
            "werk/" + rel for rel in ROOT_FILES if rel not in (".gitignore", "CLAUDE.md")
        ]
        self.assertEqual(sorted(tree(repo)), sorted(expected))

    def test_no_empty_folders(self):
        for folder in (self.new_root(), os.path.join(self.new_nested(), "werk")):
            for here, dirs, names in os.walk(folder):
                self.assertTrue(dirs or names, here)

    def test_claude_md_is_one_line(self):
        with open(os.path.join(self.new_root(), "CLAUDE.md"), "rb") as handle:
            self.assertEqual(handle.read(), b"@AGENTS.md\n")

    def test_workspace_json_exact(self):
        folder = self.new_root(dict(PLAN, protected=["raw/", "extra/", "raw/"]))
        expected = {"werk_schema": 1, "kit": "blank", "created_with": VERSION,
                    "run_folders": True, "protected": ["raw/", "extra/"]}
        text = read(os.path.join(folder, "_meta", "workspace.json"))
        self.assertEqual(text, json.dumps(expected, indent=2) + "\n")

    def test_ignore_block_root(self):
        text = read(os.path.join(self.new_root(), ".gitignore"))
        self.assertEqual(text, "# werk:start\n/NOW.md\n/_meta/journal/\n/raw/\n# werk:end\n")

    def test_ignore_block_nested_has_werk_prefix(self):
        repo = self.new_nested(files={".gitignore": b"node_modules/\n"})
        text = read(os.path.join(repo, ".gitignore"))
        self.assertEqual(text, "node_modules/\n\n# werk:start\n/werk/NOW.md\n/werk/_meta/journal/\n"
                               "/werk/raw/\n# werk:end\n")

    def test_no_date_or_absolute_path_in_any_file(self):
        for folder in (self.new_root(), self.new_nested()):
            base = os.path.dirname(folder)
            for rel in tree(folder):
                with open(os.path.join(folder, rel), "rb") as handle:
                    data = handle.read()
                self.assertNotIn(base.encode(), data, rel)
                self.assertNotIn(b"/private/", data, rel)
                self.assertNotIn(b"2026", data, rel)

    def test_stage_folders_numbered_from_01(self):
        plan = dict(PLAN, stages=[{"title": t, "job": "Do it."} for t in ("Spec", "Make It", "Ship")])
        folder = self.new_root(plan)
        self.assertEqual(sorted(os.listdir(os.path.join(folder, "stages"))),
                         ["01_spec", "02_make-it", "03_ship"])
        later = read(os.path.join(folder, "stages", "02_make-it", "CONTEXT.md"))
        self.assertIn("`../01_spec/output/<run>/`", later)
        first = read(os.path.join(folder, "stages", "01_spec", "CONTEXT.md"))
        self.assertIn("brief", first)
        self.assertNotIn("/output/<run>/`", first.split("## Inputs")[1].split("## Process")[0])

    def test_agents_md_under_70_lines(self):
        plan = dict(PLAN, stages=[{"title": "Stage %d" % n, "job": "Do it."} for n in range(9)])
        self.assertLess(len(read(os.path.join(self.new_root(plan), "AGENTS.md")).splitlines()), 70)

    def test_links_script_passes_on_fresh_workspace(self):
        for ws in (self.new_root(), os.path.join(self.new_nested(), "werk")):
            result = run_links(ws)
            self.assertEqual(result.returncode, 0, result.stdout)

    def test_refuses_existing_werk_folder(self):
        repo = make_repo()
        os.makedirs(os.path.join(repo, "werk"))
        before = tree(repo)
        result = ws_new(repo, write_plan())
        self.assertEqual(result.returncode, 2)
        self.assertIn("folder named werk", result.stderr)
        self.assertIn("Next: ", result.stderr)
        self.assertEqual(tree(repo), before)
        self.assertEqual(os.listdir(os.path.join(repo, "werk")), [])

    def test_refuses_non_empty_plain_folder(self):
        folder = make_folder()
        with open(os.path.join(folder, "notes.txt"), "w") as handle:
            handle.write("hi\n")
        result = ws_new(folder, write_plan())
        self.assertEqual(result.returncode, 2)
        self.assertIn("not empty", result.stderr)
        self.assertEqual(os.listdir(folder), ["notes.txt"])

    def test_ds_store_does_not_count(self):
        folder = make_folder()
        open(os.path.join(folder, ".DS_Store"), "w").close()
        self.assertEqual(ws_new(folder, write_plan()).returncode, 0)

    def test_refuses_second_run(self):
        plan = write_plan()
        for folder in (self.new_root(), self.new_nested()):
            before = tree(folder)
            result = ws_new(folder, plan)
            self.assertEqual(result.returncode, 2)
            self.assertIn("workspace already exists", result.stderr)
            self.assertEqual(tree(folder), before)

    def test_refuses_dirty_instruction_file(self):
        repo = make_repo({"CLAUDE.md": b"# Team\n"})
        with open(os.path.join(repo, "CLAUDE.md"), "ab") as handle:
            handle.write(b"Unsaved line\n")
        before = tree(repo)
        result = ws_new(repo, write_plan())
        self.assertEqual(result.returncode, 2)
        self.assertIn("CLAUDE.md", result.stderr)
        self.assertEqual(tree(repo), before)

    def test_dry_run_writes_nothing(self):
        folder, repo = make_folder(), make_repo({"CLAUDE.md": b"# Team\n"})
        outputs = []
        for target in (folder, repo):
            before, names = tree(target), sorted(os.listdir(target))
            result = ws_new(target, write_plan(), "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("AGENTS.md", result.stdout)
            self.assertEqual(tree(target), before)
            self.assertEqual(sorted(os.listdir(target)), names)
            outputs.append(result.stdout)
        self.assertIn("claude", outputs[1])
        self.assertIn("@werk/AGENTS.md", outputs[1])

    def test_failure_leaves_no_partial_tree(self):
        if os.name != "nt":
            folder = make_folder()
            os.chmod(folder, stat.S_IRUSR | stat.S_IXUSR)
            try:
                result = ws_new(folder, write_plan())
            finally:
                os.chmod(folder, stat.S_IRWXU)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(os.listdir(folder), [])
        # A failure after the tree moved in: a read-only .gitignore in a repository.
        repo = make_repo({".gitignore": b"node_modules/\n"})
        os.chmod(os.path.join(repo, ".gitignore"), stat.S_IRUSR)
        before = tree(repo)
        result = ws_new(repo, write_plan())
        self.assertEqual(result.returncode, 1)
        self.assertIn("Next: ", result.stderr)
        self.assertEqual(tree(repo), before)
        self.assertFalse(os.path.exists(os.path.join(repo, "werk")))
        self.assertEqual([n for n in os.listdir(repo) if n.startswith(".werk")], [])

    def test_validate_plan_problems(self):
        repo = make_repo({"docs/adr/0001.md": b"# One\n"})
        self.assertEqual(validate_plan(dict(PLAN, existing_docs=["docs/adr"]), repo), [])
        cases = [
            (dict(PLAN, kit="nope"), "kit"),
            (dict(PLAN, name=""), "name"),
            (dict(PLAN, stages=[]), "stage"),
            (dict(PLAN, stages=[{"title": "S%d" % n, "job": "j"} for n in range(10)]), "9"),
            (dict(PLAN, existing_docs=["docs/missing"]), "docs/missing"),
            (dict(PLAN, stages=[{"title": "!!!", "job": "j"}]), "!!!"),
            (dict(PLAN, stages=[{"title": "Spec", "job": "j"}, {"title": "spec", "job": "j"}]), "spec"),
        ]
        for plan, word in cases:
            problems = validate_plan(plan, repo)
            self.assertEqual(len(problems), 1, (plan, problems))
            self.assertIn(word, problems[0])
            self.assertIn("Next: ", problems[0])
        folder = make_folder()
        result = ws_new(folder, write_plan(dict(PLAN, name="", stages=[])))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(len(result.stderr.splitlines()), 2)
        self.assertEqual(os.listdir(folder), [])

    def test_brief_works_right_after_new(self):
        for ws in (self.new_root(), os.path.join(self.new_nested(), "werk")):
            result = run_ws(["brief"], cwd=ws)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("## Needs you", result.stdout)

    def test_existing_docs_linked_and_untouched(self):
        files = {"docs/adr/0001-start.md": b"# Start\n", "docs/guide.md": b"# Guide\n"}
        repo = make_repo(files)
        before = tree(os.path.join(repo, "docs"))
        result = ws_new(repo, write_plan(dict(PLAN, existing_docs=["docs/adr", "docs/guide.md"])))
        self.assertEqual(result.returncode, 0, result.stderr)
        agents = read(os.path.join(repo, "werk", "AGENTS.md"))
        self.assertIn("](../docs/adr)", agents)
        self.assertIn("](../docs/guide.md)", agents)
        self.assertEqual(tree(os.path.join(repo, "docs")), before)
        links = run_links(os.path.join(repo, "werk"))
        self.assertEqual(links.returncode, 0, links.stdout)

    def test_agents_md_has_where_to_look_hard_rules_and_werk_md_link(self):
        agents = read(os.path.join(self.new_root(), "AGENTS.md"))
        for heading in ("## Where things live", "## Route by what just happened",
                        "## Where to look", "## Hard rules"):
            self.assertIn(heading, agents)
        self.assertIn("](_shared/werk.md)", agents)
        self.assertIn("scan `stages/*/output/*/check.md`", agents)
        self.assertNotIn("setup/", agents)
        rules = agents.split("## Hard rules\n\n", 1)[1].split("\n\n")[0].splitlines()
        self.assertEqual(len(rules), 3)

    def test_agents_md_has_the_no_plugin_line(self):
        agents = read(os.path.join(self.new_root(), "AGENTS.md"))
        self.assertIn("Without the Werk plugin: follow these rules by hand and skip the /werk: commands.",
                      agents.splitlines())

    def test_every_generated_markdown_file_starts_with_a_heading_naming_it(self):
        folder = self.new_root()
        names = {"AGENTS.md": PLAN["name"], "CONTEXT.md": PLAN["name"], "NOW.md": "now",
                 "_shared/preferences.md": "preferences", "_shared/setup-answers.md": "setup answers",
                 "_shared/werk.md": "werk", "stages/01_spec/CONTEXT.md": "01_spec",
                 "stages/02_plan/CONTEXT.md": "02_plan"}
        for rel in tree(folder):
            if not rel.endswith(".md") or rel == "CLAUDE.md":
                continue
            first = read(os.path.join(folder, rel)).splitlines()[0]
            self.assertTrue(first.startswith("# "), rel)
            self.assertIn(names[rel].lower(), first.lower(), rel)


class AdoptTest(TmpCase):
    def make_icm(self):
        folder = make_folder()
        os.makedirs(os.path.join(folder, "stages", "01_draft", "output"))
        for rel, text in (("stages/01_draft/CONTEXT.md", "# 01_draft\n"),
                          ("stages/01_draft/output/draft.md", "# Draft\n"),
                          ("AGENTS.md", "# Mine\n"), (".gitignore", "*.tmp\n")):
            with open(os.path.join(folder, rel), "w", newline="\n") as handle:
                handle.write(text)
        return folder

    def test_adopt_writes_two_things_only(self):
        folder = self.make_icm()
        before = tree(folder)
        with open(os.path.join(folder, ".gitignore"), "rb") as handle:
            ignore = handle.read()
        result = ws_new(folder, None, "--adopt")
        self.assertEqual(result.returncode, 0, result.stderr)
        after = tree(folder)
        self.assertEqual(sorted(set(after) - set(before)), ["_meta/workspace.json"])
        for rel in before:
            if rel != ".gitignore":
                self.assertEqual(after[rel], before[rel], rel)
        with open(os.path.join(folder, ".gitignore"), "rb") as handle:
            self.assertEqual(handle.read(), ignore + b"\n# werk:start\n/NOW.md\n/_meta/journal/\n# werk:end\n")
        config = json.loads(read(os.path.join(folder, "_meta", "workspace.json")))
        self.assertEqual(config, {"werk_schema": 1, "kit": "blank", "created_with": VERSION,
                                  "run_folders": False, "protected": []})
        self.assertEqual(result.stdout.splitlines(),
                         [".gitignore", "_meta/workspace.json", "Next: ws doctor"])

    def test_adopt_refuses_plain_folder(self):
        folder = make_folder()
        with open(os.path.join(folder, "notes.md"), "w") as handle:
            handle.write("# Notes\n")
        result = ws_new(folder, None, "--adopt")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Next: /werk:new, or icm-architect's Restructure mode for a folder with content",
                      result.stderr)
        self.assertEqual(os.listdir(folder), ["notes.md"])
        adopted = self.make_icm()
        self.assertEqual(ws_new(adopted, None, "--adopt").returncode, 0)
        before = tree(adopted)
        self.assertEqual(ws_new(adopted, None, "--adopt").returncode, 2)
        self.assertEqual(tree(adopted), before)


def quiet(function, *args):
    """Call function with stdout and stderr captured; return (result, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        result = function(*args)
    return result, out.getvalue(), err.getvalue()


class FixRoundOneTest(TmpCase):
    def test_staging_sits_beside_the_target(self):
        folder, repo = make_folder(), make_repo()
        for target, parent in ((folder, os.path.dirname(folder)), (repo, repo)):
            with mock.patch.object(scaffold.tempfile, "mkdtemp", wraps=tempfile.mkdtemp) as spy:
                code, _, err = quiet(scaffold.run, write_plan(), target, False, False)
            self.assertEqual(code, 0, err)
            self.assertEqual(spy.call_args[1]["dir"], parent)
            self.assertEqual([n for n in os.listdir(parent) if n.startswith(".werk-new-")], [])

    def test_staging_removed_after_a_failed_move(self):
        if os.name == "nt":
            self.skipTest("POSIX directory chmod permissions")
        folder = make_folder()
        os.chmod(folder, stat.S_IRUSR | stat.S_IXUSR)
        try:
            result = ws_new(folder, write_plan())
        finally:
            os.chmod(folder, stat.S_IRWXU)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(os.listdir(folder), [])
        parent = os.path.dirname(folder)
        self.assertEqual([n for n in os.listdir(parent) if n.startswith(".werk-new-")], [])

    def test_adopt_dry_run_writes_nothing(self):
        folder = AdoptTest.make_icm(self)
        before = tree(folder)
        result = ws_new(folder, None, "--adopt", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("_meta/workspace.json", result.stdout)
        self.assertIn(".gitignore", result.stdout)
        self.assertEqual(tree(folder), before)
        self.assertFalse(os.path.exists(os.path.join(folder, "_meta")))

    def test_adopt_refusals_end_with_the_brief_next(self):
        folder = AdoptTest.make_icm(self)
        with open(os.path.join(folder, ".gitignore"), "a") as handle:
            handle.write("# werk:start\nNOW.md\n# werk:end\n")
        result = ws_new(folder, None, "--adopt")
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.rstrip().endswith(
            "Next: /werk:new, or icm-architect's Restructure mode for a folder with content"), result.stderr)

    def test_move_never_replaces_an_existing_entry(self):
        folder = make_folder()
        mine = os.path.join(folder, "AGENTS.md")
        with open(mine, "w") as handle:
            handle.write("mine\n")
        with self.assertRaises(scaffold.ScaffoldError) as caught:
            scaffold.commit(folder, {".gitignore": b"x\n", "AGENTS.md": b"new\n"}, "", [])
        self.assertIn("AGENTS.md", str(caught.exception))
        self.assertEqual(read(mine), "mine\n")
        self.assertEqual(os.listdir(folder), ["AGENTS.md"])
        parent = os.path.dirname(folder)
        self.assertEqual([n for n in os.listdir(parent) if n.startswith(".werk-new-")], [])

    def test_malformed_plans_give_plan_problems(self):
        bad = [
            dict(PLAN, answers=5),
            dict(PLAN, answers=[{"question": "q"}]),
            dict(PLAN, answers=[{"question": "q", "answer": 3}]),
            dict(PLAN, stages=[{"title": "Spec", "job": 3}]),
            dict(PLAN, stages=[{"title": "Spec", "job": "j", "colour": "red"}]),
            dict(PLAN, protected=[None]),
            dict(PLAN, protected=[""]),
            dict(PLAN, existing_docs=[7]),
            dict(PLAN, name=5),
            dict(PLAN, purpose=7),
            dict(PLAN, kit=["blank"]),
            dict(PLAN, colour="red"),
        ]
        for plan in bad:
            problems = validate_plan(plan, make_folder())
            self.assertEqual(len(problems), 1, (plan, problems))
            folder = make_folder()
            result = ws_new(folder, write_plan(plan))
            self.assertEqual(result.returncode, 2, (plan, result.stderr))
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(os.listdir(folder), [])

    def test_unreadable_instruction_file_is_refused(self):
        if os.name == "nt":
            self.skipTest("POSIX chmod(0) permissions")
        repo = make_repo({"CLAUDE.md": b"# Team\n"})
        path = os.path.join(repo, "CLAUDE.md")
        os.chmod(path, 0)
        try:
            result = ws_new(repo, write_plan())
        finally:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("CLAUDE.md", result.stderr)
        self.assertIn("Next: ", result.stderr)
        self.assertFalse(os.path.exists(os.path.join(repo, "werk")))

    def test_failed_git_status_is_refused(self):
        repo = make_repo({"CLAUDE.md": b"# Team\n"})
        with open(os.path.join(repo, ".git", "index"), "wb") as handle:
            handle.write(b"not an index")
        result = ws_new(repo, write_plan())
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Could not read the git status. Why: ", result.stderr)
        self.assertTrue(result.stderr.rstrip().endswith("Next: git status"), result.stderr)
        self.assertFalse(os.path.exists(os.path.join(repo, "werk")))

    def test_doc_paths_with_space_and_hash_are_linked(self):
        repo = make_repo({"my docs/adr #1.md": b"# One\n", "my docs/a%b.md": b"# Two\n"})
        docs = ["my docs", "my docs/adr #1.md", "my docs/a%b.md"]
        result = ws_new(repo, write_plan(dict(PLAN, existing_docs=docs)))
        self.assertEqual(result.returncode, 0, result.stderr)
        agents = read(os.path.join(repo, "werk", "AGENTS.md"))
        self.assertIn("](<../my docs>)", agents)
        self.assertIn("](<../my docs/adr %231.md>)", agents)
        self.assertIn("](<../my docs/a%25b.md>)", agents)
        links = run_links(os.path.join(repo, "werk"))
        self.assertEqual(links.returncode, 0, links.stdout)
        self.assertIn("0 broken", links.stdout)


class SubFolderTest(TmpCase):
    def test_root_layout_from_a_sub_folder_of_the_parent(self):
        folder = make_folder()
        sub = os.path.join(os.path.dirname(folder), "some notes", "deep")
        os.makedirs(sub)
        result = run_ws(["new", write_plan(), "--dir", folder], cwd=sub)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(tree(folder)), sorted(ROOT_FILES))
        self.assertEqual(os.listdir(sub), [])

    def test_nested_layout_from_a_sub_folder_of_the_repository(self):
        repo = make_repo()
        sub = os.path.join(repo, "src", "deep")
        os.makedirs(sub)
        result = run_ws(["new", write_plan(), "--dir", os.path.join("..", "..")], cwd=sub)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.path.isfile(os.path.join(repo, "werk", "_meta", "workspace.json")))
        self.assertEqual(os.listdir(sub), [])
        self.assertIn("werk/AGENTS.md", result.stdout.splitlines())

    def test_nested_layout_from_the_repository_root_without_dir(self):
        repo = make_repo()
        result = run_ws(["new", write_plan()], cwd=repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.path.isfile(os.path.join(repo, "werk", "_meta", "workspace.json")))
        self.assertEqual(read(os.path.join(repo, "CLAUDE.md")), "@AGENTS.md\n")



class FixRoundTwoTest(TmpCase):
    def test_two_builds_at_once_one_wins_cleanly(self):
        plan = write_plan()
        reference = make_folder()
        self.assertEqual(ws_new(reference, plan).returncode, 0)
        command = [sys.executable, "-I", os.path.join(PLUGIN, "bin", "ws"), "new", plan, "--dir"]
        for _ in range(5):
            folder = make_folder()
            procs = [subprocess.Popen(command + [folder], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True) for _ in range(2)]
            results = [(p.wait(), p.stdout.read(), p.stderr.read()) for p in procs]
            for p in procs:
                p.stdout.close()
                p.stderr.close()
            codes = sorted(code for code, _, _ in results)
            self.assertEqual(codes, [0, 2], results)
            loser = [err for code, _, err in results if code == 2][0]
            self.assertIn("already exists", loser)
            self.assertEqual(tree(folder), tree(reference))

    def test_broken_git_config_is_refused(self):
        repo = make_repo({"CLAUDE.md": b"# Team\n"})
        with open(os.path.join(repo, ".git", "config"), "w") as handle:
            handle.write("[[[ not a config\n")
        result = ws_new(repo, write_plan())
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Could not read the git status. Why: ", result.stderr)
        self.assertTrue(result.stderr.rstrip().endswith("Next: git status"), result.stderr)
        self.assertFalse(os.path.exists(os.path.join(repo, "werk")))

    def test_missing_git_is_refused_in_a_work_tree_only(self):
        no_git = {"PATH": os.path.realpath(make_tmp())}
        repo = make_repo()
        folder = os.path.join(os.path.realpath(make_tmp()), "repo three")
        os.makedirs(folder)
        with open(os.path.join(folder, "package.json"), "w") as handle:
            handle.write("{}\n")
        command = [sys.executable, "-I", os.path.join(PLUGIN, "bin", "ws"), "new", write_plan(), "--dir"]
        refused = subprocess.run(command + [repo], capture_output=True, text=True, env=no_git)
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn("Why: git is not installed. Next: git status", refused.stderr)
        built = subprocess.run(command + [folder], capture_output=True, text=True, env=no_git)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertTrue(os.path.isfile(os.path.join(folder, "werk", "_meta", "workspace.json")))

    def test_empty_or_missing_job_and_purpose_still_build(self):
        plan = dict(PLAN, purpose="", stages=[{"title": "Spec", "job": ""}, {"title": "Plan"}])
        self.assertEqual(validate_plan(plan), [])
        folder = make_folder()
        result = ws_new(folder, write_plan(plan))
        self.assertEqual(result.returncode, 0, result.stderr)
        first = read(os.path.join(folder, "stages", "01_spec", "CONTEXT.md"))
        self.assertIn("One job: Spec.", first)
        second = read(os.path.join(folder, "stages", "02_plan", "CONTEXT.md"))
        self.assertIn("One job: Plan.", second)
        no_purpose = dict(PLAN)
        del no_purpose["purpose"]
        self.assertEqual(validate_plan(no_purpose), [])



class FixRoundThreeTest(TmpCase):
    def test_a_file_that_appears_before_placing_is_never_replaced(self):
        folder = make_folder()
        target = os.path.join(folder, "AGENTS.md")
        real_open, real_rename = open, os.rename

        def plant(path):
            if path == target and not os.path.lexists(target):
                with real_open(target, "wb") as handle:
                    handle.write(b"foreign\n")

        def hooked_open(path, *args, **kwargs):
            plant(path)
            return real_open(path, *args, **kwargs)

        def hooked_rename(src, dst):
            plant(dst)
            return real_rename(src, dst)

        real_link = os.link

        def hooked_link(src, dst):
            plant(dst)
            return real_link(src, dst)

        with mock.patch("werk.scaffold.open", hooked_open, create=True), \
                mock.patch.object(scaffold.os, "rename", hooked_rename), \
                mock.patch.object(scaffold.os, "link", hooked_link):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 1, err)
        self.assertIn("AGENTS.md", err)
        self.assertIn("Next: ", err)
        with open(target, "rb") as handle:
            self.assertEqual(handle.read(), b"foreign\n")
        self.assertEqual(os.listdir(folder), ["AGENTS.md"])
        parent = os.path.dirname(folder)
        self.assertEqual([n for n in os.listdir(parent) if n.startswith(".werk-new-")], [])

    def test_placed_files_keep_their_mode(self):
        folder = make_folder()
        self.assertEqual(ws_new(folder, write_plan()).returncode, 0)
        umask = os.umask(0)
        os.umask(umask)
        mode = os.stat(os.path.join(folder, "_tools", "links.py")).st_mode & 0o777
        self.assertEqual(mode, 0o666 & ~umask)

    def test_git_dir_and_work_tree_from_the_environment_are_checked(self):
        base = os.path.realpath(make_tmp())
        folder = os.path.join(base, "repo two")
        os.makedirs(folder)
        for name, text in (("package.json", "{}\n"), ("CLAUDE.md", "# Team\n")):
            with open(os.path.join(folder, name), "w") as handle:
                handle.write(text)
        env = dict(os.environ, GIT_DIR=os.path.join(base, "store one.git"), GIT_WORK_TREE=folder)
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.name=Werk Test", "-c", "user.email=test@example.com",
                      "commit", "-q", "-m", "start"]):
            subprocess.run(["git"] + args, cwd=folder, env=env, check=True, capture_output=True)
        with open(os.path.join(folder, "CLAUDE.md"), "a") as handle:
            handle.write("Unsaved line\n")
        before = tree(folder)
        command = [sys.executable, "-I", os.path.join(PLUGIN, "bin", "ws"), "new", write_plan(), "--dir", folder]
        result = subprocess.run(command, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Uncommitted changes in CLAUDE.md", result.stderr)
        self.assertEqual(tree(folder), before)

    def test_a_failed_lock_goes_on_without_it(self):
        if os.name == "nt":
            self.skipTest("uses fcntl.flock")
        import fcntl

        folder = make_folder()
        with mock.patch.object(fcntl, "flock", side_effect=OSError(9, "Bad file descriptor")):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(tree(folder)), sorted(ROOT_FILES))


TOP_FOLDERS = ["_meta", "_shared", "_tools", "stages"]
TOP_FILES = [".gitignore", "AGENTS.md", "CLAUDE.md", "CONTEXT.md", "NOW.md"]


def staging_left(parent):
    return [n for n in os.listdir(parent) if n.startswith(".werk-new-")]


@contextlib.contextmanager
def placing_spy(folder, hook=None):
    """Record every os.rename and os.link into folder as (call, source, destination); hook(call,
    source, destination) runs before the real call."""
    calls = []
    real = {"rename": os.rename, "link": os.link}

    def wrap(name):
        def call(src, dst, *args, **kwargs):
            if os.path.dirname(dst) == folder:
                calls.append((name, src, dst))
                if hook is not None:
                    hook(name, src, dst)
            return real[name](src, dst, *args, **kwargs)
        return call

    with mock.patch.object(scaffold.os, "rename", wrap("rename")), \
            mock.patch.object(scaffold.os, "link", wrap("link")):
        yield calls


class PlacingContractTest(TmpCase):
    """task-7-placing-contract.md, point by point."""

    # 1. Staging beside the target, removed on every path out.
    def test_1_staging_removed_on_every_path_out(self):
        for make in ("ok", "refused", "failed"):
            folder = make_folder()
            if make == "refused":
                hook = mock.patch.object(scaffold.brief, "write_now",
                                         side_effect=lambda ws: os.mkdir(os.path.join(folder, "stages")))
            elif make == "failed":
                hook = mock.patch.object(scaffold.os, "link", side_effect=FileExistsError(17, "File exists"))
            else:
                hook = contextlib.ExitStack()
            with hook:
                code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
            self.assertEqual(code, {"ok": 0, "refused": 2, "failed": 1}[make], err)
            self.assertEqual(staging_left(os.path.dirname(folder)), [], make)

    # 2. The lock: from before the preflight checks until placing is done; never an error.
    def test_2_lock_held_from_preflight_until_placing_is_done(self):
        if os.name == "nt":
            self.skipTest("uses fcntl.flock")
        import fcntl

        folder = make_folder()
        events, locked = [], []
        real_flock, real_close = fcntl.flock, os.close
        real_refusal, real_commit = scaffold.refusal, scaffold.commit

        def flock(fd, op):
            locked.append(fd)
            events.append("lock")
            return real_flock(fd, op)

        def close(fd):
            if fd in locked:
                events.append("unlock")
            return real_close(fd)

        def refusal(*args):
            events.append("preflight")
            return real_refusal(*args)

        def commit(*args):
            result = real_commit(*args)
            events.append("placed")
            return result

        with mock.patch.object(fcntl, "flock", flock), mock.patch.object(scaffold.os, "close", close), \
                mock.patch.object(scaffold, "refusal", refusal), mock.patch.object(scaffold, "commit", commit):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 0, err)
        self.assertEqual(events, ["lock", "preflight", "placed", "unlock"])

    def test_2_no_fcntl_goes_on_without_the_lock(self):
        folder = make_folder()
        with mock.patch.dict(sys.modules, {"fcntl": None}):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(sorted(tree(folder)), sorted(ROOT_FILES))

    def test_2_a_folder_that_cannot_be_opened_goes_on_without_the_lock(self):
        folder = make_folder()
        real_open = os.open

        def no_folder(path, flags, *args, **kwargs):
            if path == folder:
                raise PermissionError(13, "Permission denied", path)
            return real_open(path, flags, *args, **kwargs)

        with mock.patch.object(scaffold.os, "open", no_folder):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(sorted(tree(folder)), sorted(ROOT_FILES))

    # 3. Every destination is checked before placing; an existing one is the refusal.
    def test_3_an_existing_destination_is_refused_and_nothing_is_placed(self):
        folder = make_folder()
        mine = os.path.join(folder, "stages", "mine.txt")
        real_write_now = scaffold.brief.write_now

        def write_now(ws):
            real_write_now(ws)
            os.mkdir(os.path.dirname(mine))
            with open(mine, "w", newline="\n") as handle:
                handle.write("mine\n")

        with mock.patch.object(scaffold.brief, "write_now", write_now), placing_spy(folder) as calls:
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 2, err)
        self.assertIn("stages", err)
        self.assertRegex(err, r"\. Why: .*\. Next: ")
        self.assertEqual(calls, [])
        self.assertEqual(tree(folder), {"stages/mine.txt": hashlib.sha256(b"mine\n").hexdigest()})
        self.assertEqual(staging_left(os.path.dirname(folder)), [])

    # 4. One atomic step per top-level entry that cannot replace data.
    def test_4_folders_are_renamed_and_files_linked(self):
        folder = make_folder()
        with placing_spy(folder) as calls:
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 0, err)
        placed = sorted((call, os.path.basename(dst)) for call, _, dst in calls)
        self.assertEqual(placed, sorted([("rename", n) for n in TOP_FOLDERS] +
                                        [("link", n) for n in TOP_FILES]))
        for call, src, _ in calls:
            self.assertEqual(os.path.basename(src), os.path.basename(_))
        self.assertEqual(sorted(tree(folder)), sorted(ROOT_FILES))

    def test_4_without_links_files_are_created_exclusively_and_moded_by_descriptor(self):
        if not hasattr(os, "fchmod"):
            self.skipTest("requires os.fchmod")
        folder, reference = make_folder(), make_folder()
        self.assertEqual(ws_new(reference, write_plan()).returncode, 0)
        real_chmod, real_fchmod = os.chmod, os.fchmod
        fchmods = []

        def chmod(path, *args, **kwargs):
            if str(path).startswith(folder + os.sep):
                raise AssertionError("path-based chmod on %s" % path)
            return real_chmod(path, *args, **kwargs)

        def fchmod(fd, mode):
            fchmods.append(mode)
            return real_fchmod(fd, mode)

        with mock.patch.object(scaffold.os, "link", side_effect=OSError(errno.ENOTSUP, "Not supported")), \
                mock.patch.object(scaffold.os, "chmod", chmod), mock.patch.object(scaffold.os, "fchmod", fchmod):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 0, err)
        self.assertEqual(tree(folder), tree(reference))
        self.assertEqual(len(fchmods), len(TOP_FILES))
        for name in TOP_FILES:
            self.assertEqual(os.stat(os.path.join(folder, name)).st_mode & 0o7777,
                             os.stat(os.path.join(reference, name)).st_mode & 0o7777, name)
        self.assertEqual(staging_left(os.path.dirname(folder)), [])

    def test_4_without_links_an_existing_file_is_never_replaced(self):
        folder = make_folder()
        target = os.path.join(folder, "AGENTS.md")
        real_open = os.open

        def plant_then_open(path, flags, *args, **kwargs):
            if path == target and flags & os.O_EXCL:
                with open(target, "wb") as handle:
                    handle.write(b"foreign\n")
            return real_open(path, flags, *args, **kwargs)

        with mock.patch.object(scaffold.os, "link", side_effect=OSError(errno.ENOTSUP, "Not supported")), \
                mock.patch.object(scaffold.os, "open", plant_then_open):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 1, err)
        self.assertIn("AGENTS.md", err)
        self.assertEqual(os.listdir(folder), ["AGENTS.md"])
        self.assertEqual(read(target), "foreign\n")

    def test_4_a_folder_with_content_is_never_replaced(self):
        folder = make_folder()
        mine = os.path.join(folder, "stages", "mine.txt")

        def plant(call, src, dst):
            if os.path.basename(dst) == "stages":
                os.mkdir(dst)
                with open(mine, "w", newline="\n") as handle:
                    handle.write("mine\n")

        with placing_spy(folder, plant):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 1, err)
        self.assertIn("stages", err)
        self.assertEqual(tree(folder), {"stages/mine.txt": hashlib.sha256(b"mine\n").hexdigest()})

    # 5. werk/ and stages/ appear complete or not at all; _meta is placed last.
    def test_5_meta_is_placed_last(self):
        folder = make_folder()
        with placing_spy(folder) as calls:
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 0, err)
        order = [os.path.basename(dst) for _, _, dst in calls]
        self.assertEqual(sorted(order), sorted(TOP_FOLDERS + TOP_FILES))
        self.assertEqual(order[-1], "_meta")

    def test_5_nested_werk_appears_complete_in_one_step(self):
        repo = make_repo()
        expected = sorted(rel for rel in ROOT_FILES if rel not in (".gitignore", "CLAUDE.md"))
        seen = []

        def check(call, src, dst):
            self.assertFalse(os.path.lexists(dst))
            seen.append(sorted(tree(src)))

        with placing_spy(repo, check) as calls:
            code, _, err = quiet(scaffold.run, write_plan(), repo, False, False)
        self.assertEqual(code, 0, err)
        self.assertEqual([(call, os.path.basename(dst)) for call, _, dst in calls], [("rename", "werk")])
        self.assertEqual(seen, [expected])

    # 6. An error during placing removes only this run's entries, in reverse order; exit 1.
    def test_6_an_error_mid_placing_removes_only_what_this_run_placed(self):
        folder = make_folder()
        open(os.path.join(folder, ".DS_Store"), "w").close()
        removed = []
        real = {"rmdir": os.rmdir, "unlink": os.unlink, "remove": os.remove}

        def fail_on_stages(call, src, dst):
            if os.path.basename(dst) == "stages":
                raise OSError(errno.EIO, "Input/output error", dst)

        def spy(name):
            def call(path, *args, **kwargs):
                fd = kwargs.get("dir_fd")
                if fd is None and os.path.dirname(path) == folder:
                    removed.append(os.path.basename(path))
                elif fd is not None and os.path.samestat(os.fstat(fd), os.stat(folder)):
                    removed.append(path)
                return real[name](path, *args, **kwargs)
            return call

        with placing_spy(folder, fail_on_stages) as calls, \
                mock.patch.object(scaffold.os, "rmdir", spy("rmdir")), \
                mock.patch.object(scaffold.os, "unlink", spy("unlink")), \
                mock.patch.object(scaffold.os, "remove", spy("remove")):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 1, err)
        self.assertRegex(err, r"^The workspace was not written\. Why: .*Input/output error.*\. Next: ")
        placed = [os.path.basename(dst) for _, _, dst in calls][:-1]
        self.assertTrue(placed)
        self.assertEqual(removed, placed[::-1])
        self.assertEqual(os.listdir(folder), [".DS_Store"])
        self.assertEqual(staging_left(os.path.dirname(folder)), [])

    # 7. What a killed run leaves behind is refused by name.
    def test_7_leftovers_of_a_killed_run_are_named(self):
        reference = make_folder()
        self.assertEqual(ws_new(reference, write_plan()).returncode, 0)
        folder = make_folder()
        shutil.copy2(os.path.join(reference, "AGENTS.md"), folder)
        shutil.copytree(os.path.join(reference, "stages"), os.path.join(folder, "stages"))
        before = tree(folder)
        result = ws_new(folder, write_plan())
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("AGENTS.md", result.stderr)
        self.assertIn("stages", result.stderr)
        self.assertEqual(tree(folder), before)
        repo = make_repo()
        shutil.copytree(os.path.join(reference, "stages"), os.path.join(repo, "werk", "stages"))
        before = tree(repo)
        result = ws_new(repo, write_plan())
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("folder named werk", result.stderr)
        self.assertEqual(tree(repo), before)


class FixRoundFiveTest(TmpCase):
    def test_rollback_leaves_what_another_process_added_inside_a_placed_folder(self):
        folder = make_folder()
        foreign = os.path.join(folder, "_shared", "notes", "foreign.txt")
        real_rmtree = shutil.rmtree
        rmtrees = []

        def add_then_fail(call, src, dst):
            if os.path.basename(dst) == "stages":
                os.makedirs(os.path.dirname(foreign))
                with open(foreign, "w", newline="\n") as handle:
                    handle.write("foreign\n")
                raise OSError(errno.EIO, "Input/output error", dst)

        def rmtree(path, *args, **kwargs):
            rmtrees.append(path)
            return real_rmtree(path, *args, **kwargs)

        with placing_spy(folder, add_then_fail), mock.patch.object(scaffold.shutil, "rmtree", rmtree):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 1, err)
        self.assertRegex(err, r"^The workspace was not written\. Why: .*\. Next: ")
        self.assertEqual(tree(folder), {"_shared/notes/foreign.txt": hashlib.sha256(b"foreign\n").hexdigest()})
        self.assertEqual(os.listdir(folder), ["_shared"])
        self.assertEqual(os.listdir(os.path.join(folder, "_shared")), ["notes"])
        parent = os.path.dirname(folder)
        self.assertEqual([p for p in rmtrees if not os.path.basename(p).startswith(".werk-new-")], [])
        self.assertEqual(staging_left(parent), [])


class FinalFixTest(TmpCase):
    """The final review's fixes to the ignore block and to placing (contract point 6)."""

    def test_ignore_line_is_anchored_and_literal(self):
        self.assertEqual(scaffold.ignore_line("NOW.md"), "/NOW.md")
        self.assertEqual(scaffold.ignore_line("werk/_meta/journal/"), "/werk/_meta/journal/")
        self.assertEqual(scaffold.ignore_line("footage [raw]"), "/footage \\[raw\\]")
        self.assertEqual(scaffold.ignore_line("#a*b?\\c  "), "/\\#a\\*b\\?\\\\c\\ \\ ")
        self.assertEqual(scaffold.ignore_line("!keep"), "/\\!keep")

    def check_ignore(self, repo, rel):
        return subprocess.run(["git", "check-ignore", "-q", "--", rel], cwd=repo).returncode == 0

    def test_git_reads_the_block_literally(self):
        plan = dict(PLAN, protected=["footage [raw]", "a*b/"])
        folder = make_folder()
        self.assertEqual(ws_new(folder, write_plan(plan)).returncode, 0)
        git(["init", "-q"], folder)
        repo = make_repo()
        self.assertEqual(ws_new(repo, write_plan(plan)).returncode, 0)
        for where, prefix in ((folder, ""), (repo, "werk/")):
            for rel in ("footage [raw]/a.mov", "a*b/x.md", "NOW.md", "_meta/journal/2026-12-13.md"):
                self.assertTrue(self.check_ignore(where, prefix + rel), prefix + rel)
            for rel in ("footage r/a.mov", "axb/x.md", "stages/01_x/output/r/NOW.md",
                        "stages/01_x/output/r/_meta/journal/a.md"):
                self.assertFalse(self.check_ignore(where, prefix + rel), prefix + rel)
        self.assertFalse(self.check_ignore(repo, "src/NOW.md"))

    def test_plan_protected_entries_are_relative_paths(self):
        for entry in ("../x", "/abs", "a//b", "a/../b", "a/.."):
            problems = validate_plan(dict(PLAN, protected=[entry]))
            self.assertEqual(len(problems), 1, entry)
            self.assertIn('Entry 1 of "protected" is not a relative path', problems[0])
        for entry in ("raw/", "footage [raw]", "a/b"):
            self.assertEqual(validate_plan(dict(PLAN, protected=[entry])), [], entry)

    def fail_at_stages(self, folder, before=None):
        """ws new into folder, with before(folder) run and an error raised when stages/ is placed."""
        def hook(call, src, dst):
            if os.path.basename(dst) == "stages":
                if before is not None:
                    before(folder)
                raise OSError(errno.EIO, "Input/output error", dst)

        with placing_spy(folder, hook):
            return quiet(scaffold.run, write_plan(), folder, False, False)

    @unittest.skipIf(os.name == "nt", "Windows forbids unlinking an open file descriptor")
    def test_adopt_records_its_file_from_the_descriptor(self):
        """A file swapped in right after the exclusive create is another writer's: it stays."""
        folder = AdoptTest.make_icm(self)
        config = os.path.join(folder, "_meta", "workspace.json")
        real_open, real_fdopen = open, os.fdopen

        class Failing(object):
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.handle.close()

            def write(self, data):
                raise OSError(errno.ENOSPC, "No space left on device", config)

        def swap():
            os.unlink(config)
            with real_open(config, "w") as handle:
                handle.write("theirs\n")

        def fake_open(path, mode="r", *args, **kwargs):
            handle = real_open(path, mode, *args, **kwargs)
            if path == config and "x" in mode:
                swap()
                return Failing(handle)
            return handle

        def fake_fdopen(fd, *args, **kwargs):
            handle = real_fdopen(fd, *args, **kwargs)
            if os.path.exists(config) and os.path.samestat(os.fstat(fd), os.stat(config)):
                swap()
                return Failing(handle)
            return handle

        with mock.patch.object(scaffold, "open", fake_open, create=True), \
                mock.patch.object(scaffold.os, "fdopen", fake_fdopen):
            code, _, err = quiet(scaffold.run, None, folder, False, True)
        self.assertEqual(code, 1, err)
        self.assertEqual(read(config), "theirs\n")

    def test_adopt_removes_its_own_half_written_workspace_json(self):
        folder = AdoptTest.make_icm(self)
        config = os.path.join(folder, "_meta", "workspace.json")

        class Short(object):
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.handle.close()

            def write(self, data):
                self.handle.write(data[:5])
                self.handle.flush()
                raise OSError(errno.ENOSPC, "No space left on device", config)

        real_fdopen = os.fdopen

        def short_fdopen(fd, *args, **kwargs):
            handle = real_fdopen(fd, *args, **kwargs)
            mine = os.path.exists(config) and os.path.samestat(os.fstat(fd), os.stat(config))
            return Short(handle) if mine else handle

        with mock.patch.object(scaffold.os, "fdopen", short_fdopen):
            code, _, err = quiet(scaffold.run, None, folder, False, True)
        self.assertEqual(code, 1, err)
        self.assertNotIn("by hand", err)
        self.assertFalse(os.path.lexists(config))
        code, _, err = quiet(scaffold.run, None, folder, False, True)
        self.assertEqual(code, 0, err)

    def test_protected_entry_with_a_control_character_is_a_plan_error(self):
        for entry in ("raw\n/x", "a\tb", "x\x7f"):
            problems = validate_plan(dict(PLAN, protected=[entry]))
            self.assertEqual(len(problems), 1, repr(entry))

    def test_rollback_checks_a_folder_again_before_rmdir(self):
        folder = make_folder()
        aside = os.path.join(os.path.realpath(make_tmp()), "aside")
        real_unlink = os.unlink

        def unlink(path, *args, **kwargs):
            real_unlink(path, *args, **kwargs)
            is_links = ((path == "links.py" and kwargs.get("dir_fd") is not None)
                        or (os.name == "nt" and os.path.basename(path) == "links.py"))
            if is_links and not os.path.exists(aside):
                os.rename(os.path.join(folder, "_tools"), aside)  # swapped while rollback walks it
                os.mkdir(os.path.join(folder, "_tools"))

        with mock.patch.object(scaffold.os, "unlink", unlink):
            code, _, err = self.fail_at_stages(folder)
        self.assertEqual(code, 1, err)
        self.assertTrue(os.path.isdir(os.path.join(folder, "_tools")))  # the foreign folder stays
        self.assertEqual(os.listdir(folder), ["_tools"])

    def test_a_listing_error_stops_the_build_before_placing(self):
        folder = make_folder()
        real_walk = os.walk

        def walk(top, onerror=None, **kwargs):
            if onerror is scaffold._raise:
                onerror(PermissionError(errno.EACCES, "Permission denied", top))
                return iter(())
            return real_walk(top, onerror=onerror, **kwargs)

        with placing_spy(folder) as calls, mock.patch.object(scaffold.os, "walk", walk):
            code, _, err = quiet(scaffold.run, write_plan(), folder, False, False)
        self.assertEqual(code, 1, err)
        self.assertIn("Permission denied", err)
        self.assertEqual(calls, [])
        self.assertEqual(os.listdir(folder), [])
        self.assertEqual(staging_left(os.path.dirname(folder)), [])

    def test_a_foreign_file_swapped_in_survives_rollback(self):
        folder = make_folder()

        def swap(folder):
            for rel in ("AGENTS.md", os.path.join("_shared", "werk.md")):
                os.remove(os.path.join(folder, rel))
                with open(os.path.join(folder, rel), "w", newline="\n") as handle:
                    handle.write("foreign\n")

        code, _, err = self.fail_at_stages(folder, swap)
        self.assertEqual(code, 1, err)
        sha = hashlib.sha256(b"foreign\n").hexdigest()
        self.assertEqual(tree(folder), {"AGENTS.md": sha, "_shared/werk.md": sha})

    def test_a_foreign_file_that_reuses_the_inode_survives_rollback(self):
        """On Linux a new file can get the inode number of one just deleted: the foreign file
        here reports the placed file's device and inode, but its own size and time."""
        import types

        folder = make_folder()
        reused = {}
        real_stat = os.stat

        def swap(folder):
            path = os.path.join(folder, "AGENTS.md")
            info = os.lstat(path)
            reused["AGENTS.md"] = (info.st_dev, info.st_ino)
            os.remove(path)
            with open(path, "w", newline="\n") as handle:
                handle.write("foreign\n")

        def stat_reusing(path, *args, **kwargs):
            info = real_stat(path, *args, **kwargs)
            if kwargs.get("dir_fd") is None or path not in reused:
                return info
            fake = types.SimpleNamespace(**{key: getattr(info, key) for key in dir(info)
                                            if key.startswith("st_")})
            fake.st_dev, fake.st_ino = reused[path]
            return fake

        with mock.patch.object(scaffold.os, "stat", stat_reusing):
            code, _, err = self.fail_at_stages(folder, swap)
        self.assertEqual(code, 1, err)
        self.assertEqual(tree(folder), {"AGENTS.md": hashlib.sha256(b"foreign\n").hexdigest()})

    def test_a_placed_folder_swapped_for_a_link_leaves_its_target_alone(self):
        folder = make_folder()
        other = os.path.join(os.path.realpath(make_tmp()), "other tools")
        os.makedirs(other)
        for name in ("index.py", "links.py"):
            with open(os.path.join(other, name), "w") as handle:
                handle.write("theirs\n")
        aside = os.path.join(os.path.realpath(make_tmp()), "aside")

        def swap(folder):
            os.rename(os.path.join(folder, "_tools"), aside)
            make_dir_link(other, os.path.join(folder, "_tools"))

        code, _, err = self.fail_at_stages(folder, swap)
        self.assertEqual(code, 1, err)
        self.assertEqual(sorted(os.listdir(other)), ["index.py", "links.py"])
        self.assertEqual(read(os.path.join(other, "index.py")), "theirs\n")
        if os.name != "nt":
            self.assertTrue(os.path.islink(os.path.join(folder, "_tools")))
        self.assertEqual(os.listdir(folder), ["_tools"])

    def test_an_instruction_file_edited_after_the_append_keeps_the_edit(self):
        repo = make_repo({"CLAUDE.md": b"# Mine\n", ".gitignore": b"node_modules/\n"})
        real = scaffold.append_block

        def append_then_edit(path, block, *args):
            result = real(path, block, *args)
            if os.path.basename(path) == "CLAUDE.md":
                with open(path, "ab") as handle:
                    handle.write(b"my edit\n")
                raise OSError(errno.EIO, "Input/output error", path)
            return result

        with mock.patch.object(scaffold, "append_block", append_then_edit):
            code, _, err = quiet(scaffold.run, write_plan(), repo, False, False)
        self.assertEqual(code, 1, err)
        text = read(os.path.join(repo, "CLAUDE.md"))
        self.assertTrue(text.startswith("# Mine\n\n<!-- werk:start -->\n"), text)
        self.assertTrue(text.endswith("<!-- werk:end -->\nmy edit\n"), text)
        self.assertIn("remove it by hand", err)
        self.assertIn(os.path.join(repo, "CLAUDE.md"), err)
        self.assertEqual(read(os.path.join(repo, ".gitignore")), "node_modules/\n")
        self.assertFalse(os.path.exists(os.path.join(repo, "werk")))

    def test_an_untouched_instruction_file_is_cut_back(self):
        repo = make_repo({"CLAUDE.md": b"# Mine\n"})
        real = scaffold.append_block

        def append_then_fail(path, block, *args):
            result = real(path, block, *args)
            if os.path.basename(path) == "CLAUDE.md":
                raise OSError(errno.EIO, "Input/output error", path)
            return result

        with mock.patch.object(scaffold, "append_block", append_then_fail):
            code, _, err = quiet(scaffold.run, write_plan(), repo, False, False)
        self.assertEqual(code, 1, err)
        self.assertNotIn("by hand", err)
        self.assertEqual(read(os.path.join(repo, "CLAUDE.md")), "# Mine\n")
        self.assertFalse(os.path.exists(os.path.join(repo, ".gitignore")))

    def test_adopt_creates_workspace_json_exclusively_under_the_lock(self):
        from werk import paths

        folder = AdoptTest.make_icm(self)
        config = os.path.join(folder, "_meta", "workspace.json")
        with open(os.path.join(folder, ".gitignore"), "rb") as handle:
            ignore = handle.read()
        real_mark, events = scaffold.has_mark, []

        def mark_then_race(path, mark):
            os.makedirs(os.path.dirname(config), exist_ok=True)
            with open(config, "w") as handle:
                handle.write("theirs\n")
            return real_mark(path, mark)

        real_locked = paths.locked

        @contextlib.contextmanager
        def locked(target, required=False):
            events.append(target)
            with real_locked(target, required):
                yield

        with mock.patch.object(scaffold, "has_mark", mark_then_race), \
                mock.patch.object(scaffold.paths, "locked", locked):
            code, _, err = quiet(scaffold.run, None, folder, False, True)
        self.assertEqual(code, 1, err)
        self.assertEqual(events, [folder])
        self.assertEqual(read(config), "theirs\n")
        with open(os.path.join(folder, ".gitignore"), "rb") as handle:
            self.assertEqual(handle.read(), ignore)



class ChecksPlanTest(TmpCase):
    """The plan key checks, and the fixed stages of a kit that ships contracts/."""

    def software_plan(self, **changes):
        plan = dict(PLAN, kit="software",
                    stages=[{"title": t, "job": "j"} for t in ("Spec", "Plan", "Build", "Verify", "Ship")],
                    checks=[{"name": "test", "command": 'npm test -- --grep "a|b" || true'},
                            {"name": "lint", "command": "npm run lint"}])
        plan.update(changes)
        return plan

    def problems(self, plan):
        with mock.patch.object(paths, "KITS_DIR", make_kits()):
            return validate_plan(plan)

    def one(self, plan, words):
        problems = self.problems(plan)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(words, problems[0])
        self.assertIn("Next: ", problems[0])

    def test_checks_valid(self):
        self.assertEqual(self.problems(self.software_plan()), [])

    def test_checks_name_not_a_slug(self):
        self.one(self.software_plan(checks=[{"name": "Unit Tests", "command": "npm test"}]),
                 "Unit Tests")

    def test_checks_duplicate_name(self):
        self.one(self.software_plan(checks=[{"name": "test", "command": "a"},
                                            {"name": "test", "command": "b"}]), "test")

    def test_checks_command_with_backtick(self):
        self.one(self.software_plan(checks=[{"name": "test", "command": "echo `date`"}]),
                 "backtick")

    def test_checks_command_with_line_break(self):
        self.one(self.software_plan(checks=[{"name": "test", "command": "npm test\nnpm run lint"}]),
                 "one line")

    def test_ten_checks_refused(self):
        checks = [{"name": "c%d" % n, "command": "true"} for n in range(10)]
        self.one(self.software_plan(checks=checks), "9")

    def test_checks_with_blank_kit_refused(self):
        self.one(dict(PLAN, checks=[{"name": "test", "command": "true"}]),
                 "the blank kit has no checks table")
        self.assertEqual(self.problems(dict(PLAN, checks=[])), [])

    def test_checks_required_for_software(self):
        for plan in (self.software_plan(checks=[]), self.software_plan(checks=None)):
            plan = {key: value for key, value in plan.items() if value is not None}
            self.one(plan, "the software kit needs at least one command")

    def test_software_plan_with_dropped_stage_refused(self):
        stages = [{"title": t, "job": "j"} for t in ("Spec", "Plan", "Build", "Ship")]
        self.one(self.software_plan(stages=stages),
                 "the software kit's stages are fixed: 01_spec, 02_plan, 03_build, 04_verify, 05_ship")

    def test_software_plan_with_renamed_stage_refused(self):
        stages = [{"title": t, "job": "j"} for t in ("Spec", "Design", "Build", "Verify", "Ship")]
        self.one(self.software_plan(stages=stages), "the software kit's stages are fixed")

    def test_checks_wrong_type_refused(self):
        for value in (None, False, 0, "", {}):
            with self.subTest(checks=value):
                self.one(dict(PLAN, checks=value), '"checks"')
        self.assertEqual(self.problems(dict(PLAN, checks=[])), [])
        self.assertEqual(self.problems({k: v for k, v in PLAN.items() if k != "checks"}), [])


def copied_plugin():
    """A copy of the plugin whose kits folder can be broken. Returns its root."""
    root = os.path.join(os.path.realpath(make_tmp()), "plugin copy")
    shutil.copytree(PLUGIN, root, ignore=shutil.ignore_patterns("__pycache__"))
    return root


def ws_in(plugin, args, cwd):
    return subprocess.run([sys.executable, "-I", os.path.join(plugin, "bin", "ws")] + list(args),
                          cwd=cwd, capture_output=True, text=True)


def layout_folder(layout):
    return make_folder() if layout == "root" else make_repo()


class BrokenKitTest(TmpCase):
    """A kit that fails its checks is refused in the failure shape, never a traceback."""

    def assert_refused(self, result, words):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn(words, result.stderr)
        self.assertRegex(result.stderr.splitlines()[0], r"\. Why: .+\. Next: \S")

    def test_new_with_a_broken_kit_is_refused(self):
        plugin = copied_plugin()
        kit = os.path.join(plugin, "kits", "blank", "kit.json")
        with open(kit, encoding="utf-8") as handle:
            data = json.load(handle)
        with open(kit, "w", encoding="utf-8") as handle:
            json.dump(dict(data, stage=[]), handle)
        plan = write_plan()
        for layout in ("root", "nested"):
            with self.subTest(layout=layout):
                folder = layout_folder(layout)
                self.assert_refused(ws_in(plugin, ["new", plan, "--dir", folder], os.path.dirname(folder)),
                                    '"stage"')

    def test_adopt_with_a_broken_kit_is_refused(self):
        plugin = copied_plugin()
        with open(os.path.join(plugin, "kits", "blank", "kit.json"), "w", encoding="utf-8") as handle:
            handle.write("{")
        for layout in ("root", "nested"):
            with self.subTest(layout=layout):
                folder = layout_folder(layout)
                context = os.path.join(folder, "stages", "01_spec", "CONTEXT.md")
                os.makedirs(os.path.dirname(context))
                with open(context, "w", encoding="utf-8") as handle:
                    handle.write("# Spec\n")
                self.assert_refused(ws_in(plugin, ["new", "--adopt", "--dir", folder], os.path.dirname(folder)),
                                    "not valid JSON")

    def test_kit_that_breaks_after_validation_is_refused(self):
        folder = make_folder()
        error = paths.KitError(paths.fail("kit.json has a problem", "it broke", "fix kits/blank/kit.json"))
        err = io.StringIO()
        with mock.patch.object(scaffold, "read_plan", return_value=(dict(PLAN), [])), \
                mock.patch.object(scaffold.kitfile, "load", side_effect=error), \
                contextlib.redirect_stderr(err):
            code = scaffold.run(write_plan(), folder, False, False)
        self.assertEqual(code, 2)
        self.assertEqual(err.getvalue(), str(error) + "\n")
        self.assertEqual(os.listdir(folder), [])


if __name__ == "__main__":
    import unittest

    unittest.main()
