import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from helpers import LAYOUTS, PLUGIN, SOFTWARE_STAGES, TmpCase, make_tmp, make_workspace, run_ws

BAD_CONFIGS = (("protected", None), ("protected", "footage"), ("run_folders", "no"), ("kit", "../x"))
PLAN = {
    "kit": "blank",
    "name": "Video notes",
    "purpose": "Turn raw footage notes into scripts.",
    "stages": [
        {"title": "Spec", "job": "Write what the change must do."},
        {"title": "Plan", "job": "Turn the spec into steps."},
    ],
    "protected": [],
    "answers": [],
    "existing_docs": [],
}


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def new_workspace(layout):
    """A workspace built by the real ws new. Returns (workspace, session_root, a sub-folder)."""
    base = os.path.realpath(make_tmp())
    plan = os.path.join(base, "plan one.json")
    with open(plan, "w", encoding="utf-8") as handle:
        json.dump(PLAN, handle)
    if layout == "root":
        root = os.path.join(base, "ws one")
        os.makedirs(root)
        ws, sub = root, os.path.join(root, "some notes")
    else:
        root = os.path.join(base, "repo two")
        os.makedirs(root)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
        ws, sub = os.path.join(root, "werk"), os.path.join(root, "src", "deep one")
    result = run_ws(["new", plan, "--dir", root], cwd=base)
    assert result.returncode == 0, result.stderr
    os.makedirs(sub)
    return ws, root, sub


def run_links(ws):
    return subprocess.run([sys.executable, "-I", os.path.join(ws, "_tools", "links.py"), ws],
                          capture_output=True, text=True)


class MakeTest(TmpCase):
    layout = "root"

    def make(self, args, cwd):
        return run_ws(["make"] + list(args), cwd=cwd)

    def ok(self, args, cwd, rel):
        result = self.make(args, cwd)
        self.assertEqual(result.returncode, 0, result.stderr)
        after = ""
        if args[0] == "stage":
            after = "Next: add one line for %s to CONTEXT.md\n" % rel.split("/")[-2]
        self.assertEqual(result.stdout, rel + "\n" + after)
        self.assertEqual(result.stderr, "")
        return result

    def refused(self, args, cwd, start):
        result = self.make(args, cwd)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertTrue(result.stderr.startswith(start), result.stderr)
        self.assertIn(". Why: ", result.stderr)
        self.assertIn(". Next: ", result.stderr)
        return result

    def prefix(self, ws, root):
        return os.path.relpath(ws, root).replace(os.sep, "/") + "/" if ws != root else ""

    # --- template ----------------------------------------------------------

    def test_template_plugin_default(self):
        from werk import make

        ws, _, _ = make_workspace(self.layout)
        self.assertEqual(make.template(ws, "decision.md"),
                         os.path.join(make.TEMPLATES, "decision.md"))

    def test_workspace_template_wins(self):
        from werk import make

        ws, root, sub = make_workspace(self.layout)
        os.makedirs(os.path.join(ws, "_templates"))
        with open(os.path.join(ws, "_templates", "check.py"), "w") as handle:
            handle.write("# mine {{stage}}\n")
        self.assertEqual(make.template(ws, "check.py"), os.path.join(ws, "_templates", "check.py"))
        self.ok(["check", "01", "Word count"], sub, self.prefix(ws, root) + "_tools/checks/01_spec/word-count.py")
        self.assertEqual(read(os.path.join(ws, "_tools/checks/01_spec/word-count.py")), "# mine 01_spec\n")
        with open(os.path.join(ws, "_templates", "check.py"), "w") as handle:
            handle.write("# {{name}} {{slug}}\n")
        self.assertEqual(self.make(["check", "01", "Line {{slug}} count"], sub).returncode, 0)
        self.assertEqual(read(os.path.join(ws, "_tools/checks/01_spec/line-slug-count.py")),
                         "# Line {{slug}} count line-slug-count\n")

    # --- stage -------------------------------------------------------------

    def test_make_stage_next_number(self):
        ws, root, sub = new_workspace(self.layout)
        self.ok(["stage", "Final Cut"], sub, self.prefix(ws, root) + "stages/03_final-cut/CONTEXT.md")
        text = read(os.path.join(ws, "stages/03_final-cut/CONTEXT.md"))
        self.assertTrue(text.startswith("# 03_final-cut - Final Cut\n"), text)
        self.assertIn("One job: not written yet", text)
        self.assertIn("`../02_plan/output/<run>/`", text)
        self.assertIn("ws check 03_final-cut <run>", text)

    def test_stage_number_not_reused_after_archive(self):
        ws, root, sub = make_workspace(self.layout, stages=("01_spec", "02_plan", "03_ship"))
        os.makedirs(os.path.join(ws, "_archive", "stages"))
        os.rename(os.path.join(ws, "stages", "03_ship"), os.path.join(ws, "_archive", "stages", "03_ship"))
        os.makedirs(os.path.join(ws, "_archive", "05_old"))
        self.ok(["stage", "Review"], sub, self.prefix(ws, root) + "stages/06_review/CONTEXT.md")

    def test_make_stage_refuses_past_99(self):
        ws, _, sub = make_workspace(self.layout, stages=("01_spec", "99_last"))
        self.refused(["stage", "More"], sub, "No stage number left")
        self.assertEqual(sorted(os.listdir(os.path.join(ws, "stages"))), ["01_spec", "99_last"])

    def set_kit(self, ws, name):
        path = os.path.join(ws, "_meta", "workspace.json")
        config = json.loads(read(path))
        config["kit"] = name
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(config, handle)

    def test_make_stage_refused_when_the_kit_has_fixed_stages(self):
        ws, _, sub = make_workspace(self.layout, stages=SOFTWARE_STAGES)
        self.set_kit(ws, "software")
        before = sorted(os.listdir(os.path.join(ws, "stages")))
        result = self.refused(["stage", "Deploy"], sub, "No new stage in a software workspace. Why: ")
        self.assertEqual(result.stdout, "")
        self.assertEqual(sorted(os.listdir(os.path.join(ws, "stages"))), before)

    def test_make_stage_when_the_kit_is_not_installed(self):
        ws, root, sub = make_workspace(self.layout)
        self.set_kit(ws, "gone")
        self.ok(["stage", "Deploy"], sub, self.prefix(ws, root) + "stages/03_deploy/CONTEXT.md")

    def test_make_stage_refuses_bad_slug(self):
        _, _, sub = make_workspace(self.layout)
        self.refused(["stage", "!!!"], sub, "No slug in")

    # --- run ---------------------------------------------------------------

    def test_make_run_creates_gitkeep(self):
        ws, root, sub = make_workspace(self.layout)
        self.ok(["run", "teaser"], sub, self.prefix(ws, root) + "stages/01_spec/output/teaser")
        self.assertEqual(os.listdir(os.path.join(ws, "stages/01_spec/output/teaser")), [".gitkeep"])

    def test_make_run_refuses_unslugged(self):
        ws, _, sub = make_workspace(self.layout)
        self.refused(["run", "My Teaser"], sub, "My Teaser is not a slug")
        self.refused(["run", ""], sub, " is not a slug")
        self.assertFalse(os.path.exists(os.path.join(ws, "stages/01_spec/output")))

    def test_make_run_refuses_existing(self):
        _, _, sub = make_workspace(self.layout)
        self.assertEqual(self.make(["run", "teaser"], sub).returncode, 0)
        self.refused(["run", "teaser"], sub, "A run named teaser already exists")

    def test_make_run_refuses_run_folders_off(self):
        ws, _, sub = make_workspace(self.layout, run_folders=False)
        result = self.refused(["run", "teaser"], sub, "Run folders are off")
        self.assertIn('Next: move the old outputs to _archive and set "run_folders": true in '
                      '_meta/workspace.json', result.stderr)
        self.assertFalse(os.path.exists(os.path.join(ws, "stages/01_spec/output")))

    def test_make_run_then_guard_allows_later_stage_write(self):
        ws, _, sub = make_workspace(self.layout)
        self.assertEqual(self.make(["run", "teaser"], sub).returncode, 0)
        target = os.path.join(ws, "stages/02_plan/output/teaser/draft.md")
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": sub,
                   "tool_input": {"file_path": target, "content": "x"}}
        result = run_ws(["guard"], cwd=sub, stdin=json.dumps(payload))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    # --- check -------------------------------------------------------------

    def test_make_check_from_template(self):
        ws, root, sub = make_workspace(self.layout)
        self.ok(["check", "02", "Has Steps"], sub, self.prefix(ws, root) + "_tools/checks/02_plan/has-steps.py")
        script = os.path.join(ws, "_tools/checks/02_plan/has-steps.py")
        run = os.path.join(ws, "stages/02_plan/output/teaser")
        self.ok(["check", "02", 'Check """quotes"""'], sub,
                self.prefix(ws, root) + "_tools/checks/02_plan/check-quotes.py")
        compile(read(os.path.join(ws, "_tools/checks/02_plan/check-quotes.py")), "check-quotes.py", "exec")
        result = subprocess.run([sys.executable, "-I", script, ws, run], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("not written yet", result.stdout)
        self.assertEqual(len(result.stdout.strip().splitlines()), 1)
        self.assertEqual(result.stderr, "")

    def test_make_check_refuses_existing_and_unknown_stage(self):
        _, _, sub = make_workspace(self.layout)
        self.assertEqual(self.make(["check", "01", "x"], sub).returncode, 0)
        self.refused(["check", "01", "x"], sub, "_tools/checks/01_spec/x.py already exists")
        self.refused(["check", "07", "x"], sub, "No stage named 07")

    # --- decision ----------------------------------------------------------

    def test_make_decision_numbers_and_headings(self):
        ws, root, sub = new_workspace(self.layout)
        self.ok(["decision", "Use Postgres"], sub, self.prefix(ws, root) + "_shared/decisions/0001-use-postgres.md")
        self.ok(["decision", "Drop: the cache"], sub, self.prefix(ws, root) + "_shared/decisions/0002-drop-the-cache.md")
        text = read(os.path.join(ws, "_shared/decisions/0001-use-postgres.md"))
        for heading in ("## Status", "## Context", "## Decision", "## Consequences"):
            self.assertIn("\n" + heading + "\n", text)
        self.assertNotRegex(text, r"20[0-9][0-9]-[0-9][0-9]")

    def test_make_decision_refuses_bad_slug(self):
        _, _, sub = make_workspace(self.layout)
        self.refused(["decision", "???"], sub, "No slug in")

    def test_decision_index_is_built(self):
        ws, _, sub = new_workspace(self.layout)
        self.assertEqual(self.make(["decision", "Drop: the \"cache\""], sub).returncode, 0)
        index = read(os.path.join(ws, "_shared/decisions/_index.md"))
        self.assertIn('- [Drop: the "cache"](0001-drop-the-cache.md)', index)

    def test_decision_index_failure_reported(self):
        ws, root, sub = make_workspace(self.layout)
        os.makedirs(os.path.join(ws, "_shared", "decisions", "_index.md"))  # the index cannot be written
        result = self.make(["decision", "Use tabs"], sub)
        rel = self.prefix(ws, root) + "_shared/decisions/0001-use-tabs.md"
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, rel + "\n")
        self.assertTrue(result.stderr.startswith("The decision index was not built. Why: "), result.stderr)
        if os.name == "nt":
            self.assertTrue("IsADirectoryError" in result.stderr or "PermissionError" in result.stderr, result.stderr)
        else:
            self.assertIn("IsADirectoryError", result.stderr)
        self.assertTrue(os.path.isfile(os.path.join(root, rel)))
        nxt = result.stderr.split("Next: ", 1)[1].strip()
        parsed_nxt = [p.strip("'\"") for p in shlex.split(nxt, posix=os.name != "nt")]
        self.assertEqual(parsed_nxt[:3],
                         ["python3", "-I", os.path.join(PLUGIN, "vendor", "icm-architect", "index.py")])
        os.rmdir(os.path.join(ws, "_shared", "decisions", "_index.md"))
        if os.name == "nt":
            parts = shlex.split(nxt, posix=False)
            parts = [p.strip('"').strip("'") for p in parts]
            again = subprocess.run([sys.executable] + parts[1:], cwd=sub, capture_output=True, text=True)
        else:
            again = subprocess.run(nxt, shell=True, cwd=sub, capture_output=True, text=True)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("Use tabs", read(os.path.join(ws, "_shared/decisions/_index.md")))

    def test_decision_never_runs_the_workspace_index_script(self):
        ws, root, sub = new_workspace(self.layout)
        marker = os.path.join(os.path.dirname(root), "ran workspace code")
        with open(os.path.join(ws, "_tools", "index.py"), "w") as handle:
            handle.write("open(%r, 'w').close()\n" % marker)
        self.assertEqual(self.make(["decision", "Use tabs"], sub).returncode, 0)
        self.assertFalse(os.path.exists(marker))
        self.assertIn("- [Use tabs](0001-use-tabs.md)", read(os.path.join(ws, "_shared/decisions/_index.md")))

    def test_decision_index_runs_under_the_lock(self):
        from werk import make, paths

        ws, _, _ = new_workspace(self.layout)
        events = []
        real_locked, real_run = paths.locked, subprocess.run

        @contextlib.contextmanager
        def locked(folder, required=False):
            events.append(("lock", required))
            with real_locked(folder, required):
                yield
            events.append("unlock")

        def run(*args, **kwargs):
            events.append("index")
            return real_run(*args, **kwargs)

        with mock.patch.object(paths, "locked", locked), mock.patch.object(make.subprocess, "run", run):
            make.make_decision(ws, "Use tabs")
        self.assertEqual(events, [("lock", True), "index", "unlock"])

    def no_lock(self, kind, args):
        """ws make in this process with file locking failing. Returns (exit code, stdout, stderr)."""
        from werk import make

        ws, _, _ = new_workspace(self.layout)
        out, err = io.StringIO(), io.StringIO()
        if os.name == "nt":
            import msvcrt

            patcher = mock.patch.object(msvcrt, "locking", side_effect=OSError(9, "Bad file descriptor"))
        else:
            import fcntl

            patcher = mock.patch.object(fcntl, "flock", side_effect=OSError(9, "Bad file descriptor"))
        with patcher, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = make.run(ws, kind, args)
        return ws, code, out.getvalue(), err.getvalue()

    def test_stage_and_decision_numbers_need_the_lock(self):
        ws, code, out, err = self.no_lock("stage", ["Ship it"])
        self.assertEqual((code, out), (2, ""))
        if os.name == "nt":
            self.assertTrue(err.startswith("Could not lock the workspace. Why: "), err)
            self.assertIn("Bad file descriptor", err)
            self.assertIn("Next: ws make stage", err)
        else:
            self.assertEqual(err, "Could not lock the workspace. Why: flock failed on %s: Bad file descriptor. "
                                  "Next: ws make stage 'Ship it'\n" % ws)
        self.assertEqual(sorted(os.listdir(os.path.join(ws, "stages"))), ["01_spec", "02_plan"])
        ws, code, out, err = self.no_lock("decision", ["Use tabs"])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("Could not lock the workspace. Why: "), err)
        if os.name == "nt":
            self.assertIn("Next: ws make decision", err)
        else:
            self.assertTrue(err.endswith("Next: ws make decision 'Use tabs'\n"), err)
        self.assertFalse(os.path.exists(os.path.join(ws, "_shared", "decisions")))

    def test_stage_in_an_adopted_workspace_keeps_doctor_healthy(self):
        from test_doctor import icm_workspace

        from werk import doctor

        folder = icm_workspace()
        self.assertEqual(run_ws(["new", "--adopt", "--dir", folder], cwd=folder).returncode, 0)
        result = self.make(["stage", "Review"], folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = read(os.path.join(folder, "stages", "03_review", "CONTEXT.md"))
        self.assertNotIn("<run>", text)
        self.assertNotIn("preferences.md", text)
        self.assertIn("`output/`", text)
        self.assertIn("`ws check 03_review`", text)
        self.assertIn("`../02_y/output/`", text)
        self.assertEqual([t for t in doctor.findings(folder) if t[0] == "stops work"], [])
        with open(os.path.join(folder, "_shared", "preferences.md"), "w") as handle:
            handle.write("# Preferences\n")
        self.assertEqual(self.make(["stage", "Ship"], folder).returncode, 0)
        self.assertIn("- Reference: `../../_shared/preferences.md`",
                      read(os.path.join(folder, "stages", "04_ship", "CONTEXT.md")))
        self.assertEqual([t for t in doctor.findings(folder) if t[0] == "stops work"], [])

    def test_bad_config_refused(self):
        ws, root, sub = make_workspace(self.layout)
        path = os.path.join(ws, "_meta", "workspace.json")
        with open(path) as handle:
            config = json.load(handle)
        for key, value in BAD_CONFIGS:
            with open(path, "w") as handle:
                json.dump(dict(config, **{key: value}), handle)
            for args in (["stage", "x"], ["run", "x"], ["check", "01", "x"], ["decision", "x"], ["skill", "x"]):
                result = self.make(args, sub)
                self.assertEqual((result.returncode, result.stdout), (2, ""), (key, args))
                self.assertTrue(result.stderr.startswith(
                    'workspace.json is not usable. Why: "%s" in _meta/workspace.json must be ' % key), result.stderr)
                self.assertTrue(result.stderr.endswith(". Next: ws doctor\n"), result.stderr)
        self.assertEqual(sorted(os.listdir(os.path.join(ws, "stages"))), ["01_spec", "02_plan"])
        self.assertFalse(os.path.exists(os.path.join(root, ".claude")))

    # --- skill -------------------------------------------------------------

    def test_make_skill_headings(self):
        ws, root, sub = make_workspace(self.layout)
        self.ok(["skill", "Cut Video"], sub, ".claude/skills/cut-video/SKILL.md")
        text = read(os.path.join(root, ".claude/skills/cut-video/SKILL.md"))
        self.assertTrue(text.startswith("---\nname: cut-video\ndescription: "), text)
        for heading in ("## Reads", "## Produces", "## Done when", "## Stop and ask when"):
            self.assertIn("\n" + heading + "\n", text)
        self.refused(["skill", "Cut Video"], sub, ".claude/skills/cut-video already exists")

    def test_make_skill_frontmatter_parses(self):
        _, root, sub = make_workspace(self.layout)
        self.assertEqual(self.make(["skill", 'a: "b" #c'], sub).returncode, 0)
        lines = read(os.path.join(root, ".claude/skills/a-b-c/SKILL.md")).splitlines()
        self.assertEqual(lines[0], "---")
        self.assertEqual(lines[1], "name: a-b-c")
        self.assertTrue(lines[2].startswith("description: \""), lines[2])
        value = lines[2][len("description: "):]
        self.assertTrue(value.endswith('"'), value)
        self.assertIsInstance(json.loads(value), str)
        self.assertEqual(lines[3], "---")

    def test_file_error_is_a_message(self):
        ws, _, sub = make_workspace(self.layout)
        with open(os.path.join(ws, "stages/01_spec/output"), "w") as handle:
            handle.write("x")
        result = self.make(["run", "teaser"], sub)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("Could not create the run. Why: "), result.stderr)
        self.assertIn("output", result.stderr)
        nxt = result.stderr.split("Next: ", 1)[1].strip()
        self.assertTrue(nxt.startswith("ls -la "), nxt)
        shown = subprocess.run(nxt, shell=True, cwd=sub, capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_bad_template_is_a_message(self):
        ws, _, sub = make_workspace(self.layout)
        os.makedirs(os.path.join(ws, "_templates"))
        with open(os.path.join(ws, "_templates", "check.py"), "wb") as handle:
            handle.write(b"\xff\xfe bad\n")
        result = self.make(["check", "01", "x"], sub)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("Could not create the check. Why: "), result.stderr)
        why = result.stderr.split("Why: ", 1)[1]
        self.assertTrue(why.startswith(os.path.join(ws, "_templates", "check.py")
                                       + " is not UTF-8 text; save it as UTF-8 first. Next: "), why)
        nxt = result.stderr.split("Next: ", 1)[1].strip()
        self.assertEqual(nxt, "ws make check 01 x")
        with open(os.path.join(ws, "_templates", "check.py"), "w", encoding="utf-8") as handle:
            handle.write("# fixed\n")
        again = run_ws(shlex.split(nxt)[1:], cwd=sub)
        self.assertEqual(again.returncode, 0, again.stderr)

    def parallel(self, kind, cwd):
        procs = [subprocess.Popen([sys.executable, "-I", os.path.join(PLUGIN, "bin", "ws"), "make", kind,
                                   "name %d" % n], cwd=cwd, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) for n in range(8)]
        outs = [p.communicate() for p in procs]
        self.assertEqual([p.returncode for p in procs], [0] * 8, outs)
        return [out.splitlines()[0] for out, _ in outs]

    def test_parallel_stages_get_different_numbers(self):
        ws, _, sub = make_workspace(self.layout)
        made = self.parallel("stage", sub)
        numbers = sorted(line.split("stages/")[1][:2] for line in made)
        self.assertEqual(numbers, ["%02d" % n for n in range(3, 11)])

    def test_parallel_decisions_get_different_numbers(self):
        ws, _, sub = new_workspace(self.layout)
        made = self.parallel("decision", sub)
        numbers = sorted(line.split("decisions/")[1][:4] for line in made)
        self.assertEqual(numbers, ["%04d" % n for n in range(1, 9)])

    def test_make_skill_nested_goes_to_repo_root(self):
        ws, root, sub = make_workspace("nested")
        self.ok(["skill", "cut"], sub, ".claude/skills/cut/SKILL.md")
        self.assertTrue(os.path.isfile(os.path.join(root, ".claude/skills/cut/SKILL.md")))
        self.assertFalse(os.path.exists(os.path.join(ws, ".claude")))

    # --- all ---------------------------------------------------------------

    def test_links_script_still_passes_after_each_make(self):
        ws, _, sub = new_workspace(self.layout)
        for args in (["stage", "Ship It"], ["run", "teaser"], ["check", "01", "Words"],
                     ["decision", "Use tabs"], ["skill", "Cut"]):
            self.assertEqual(self.make(args, sub).returncode, 0, args)
            result = run_links(ws)
            self.assertEqual(result.returncode, 0, (args, result.stdout))

    def test_make_both_layouts_and_subfolder(self):
        ws, root, sub = new_workspace(self.layout)
        self.assertIn(" ", os.path.basename(sub))
        p = self.prefix(ws, root)
        self.assertEqual(p, "" if self.layout == "root" else "werk/")
        for n, cwd in enumerate((root, sub), 3):
            folder = "%02d_ship-%d" % (n, n)
            self.ok(["stage", "Ship %d" % n], cwd, p + "stages/%s/CONTEXT.md" % folder)
            self.ok(["run", "a%d" % n], cwd, p + "stages/01_spec/output/a%d" % n)
            self.ok(["check", folder, "ok"], cwd, p + "_tools/checks/%s/ok.py" % folder)
            self.ok(["decision", "D %d" % n], cwd, p + "_shared/decisions/%04d-d-%d.md" % (n - 2, n))
            self.ok(["skill", "s%d" % n], cwd, ".claude/skills/s%d/SKILL.md" % n)

    def test_outside_workspace_refused(self):
        outside = make_tmp()
        for args in (["stage", "x"], ["run", "x"], ["check", "01", "x"], ["decision", "x"], ["skill", "x"]):
            result = self.make(args, outside)
            self.assertEqual(result.returncode, 2)
            self.assertTrue(result.stderr.startswith("No workspace here. Why: "), result.stderr)


class MakeNestedTest(MakeTest):
    layout = "nested"


if __name__ == "__main__":
    unittest.main()
