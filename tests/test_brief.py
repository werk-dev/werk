import contextlib
import errno
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from helpers import LAYOUTS, PLUGIN, SOFTWARE_STAGES, TmpCase, make_kits, make_workspace, run_ws

from werk import brief, paths


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def make_run(ws, stage, run, check=None, work=False):
    folder = os.path.join(ws, "stages", stage, "output", run)
    os.makedirs(folder, exist_ok=True)
    if check is not None:
        put(os.path.join(folder, "check.md"), check + "\n")
    if work:
        put(os.path.join(folder, "draft.md"), "work\n")
    return folder


def write_journal(ws, text):
    put(os.path.join(ws, "_meta", "journal", "2026-12-13.md"), text)


class BriefTest(TmpCase):
    def fixture(self, layout="root", **kwargs):
        return make_workspace(layout, **kwargs)[0]

    def kit_workspace(self, layout="root", **overrides):
        """A software-kit workspace and a fixture kits folder. Returns (ws, root, sub, kits)."""
        kits = make_kits(**overrides)
        ws, root, sub = make_workspace(layout, stages=SOFTWARE_STAGES)
        config_path = os.path.join(ws, "_meta", "workspace.json")
        with open(config_path, encoding="utf-8") as handle:
            config = json.load(handle)
        config["kit"] = "software"
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(config, handle)
        return ws, root, sub, kits

    def now_with_kits(self, ws, kits):
        with mock.patch.object(paths, "KITS_DIR", kits):
            return brief.build_now(ws)

    def ship_ready(self, ws, run="add-login"):
        for stage in SOFTWARE_STAGES[:4]:
            make_run(ws, stage, run, check="pass")
        make_run(ws, "05_ship", run, work=True)

    def test_review_stage_line_in_now(self):
        for layout in LAYOUTS:
            ws, root, sub, kits = self.kit_workspace(layout)
            self.ship_ready(ws)
            for where in (root, sub) if layout == "nested" else (root,):
                with self.subTest(layout=layout, where=where):
                    code = ("import sys; sys.path.insert(0, sys.argv[1]); from werk import paths; "
                            "paths.KITS_DIR = sys.argv[2]; from werk.cli import main; "
                            "sys.exit(main(['ws', 'brief']))")
                    result = subprocess.run([sys.executable, "-I", "-c", code,
                                             os.path.join(PLUGIN, "lib"), kits],
                                            cwd=where, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    needs = result.stdout.split("## Needs you\n")[1].split("\n\n")[0]
                    self.assertEqual(needs, "review 05_ship/add-login: open the pull request")

    def test_review_stage_line_not_shown_once_a_verdict_exists(self):
        ws, _, _, kits = self.kit_workspace()
        self.ship_ready(ws)
        put(os.path.join(ws, "_tools", "checks", "05_ship", "pr.py"), "import sys\nsys.exit(0)\n")
        self.assertIn("review 05_ship/add-login: open the pull request", self.now_with_kits(ws, kits))
        make_run(ws, "05_ship", "add-login", check="fail: no pull request")
        now = self.now_with_kits(ws, kits)
        self.assertNotIn("review 05_ship", now)
        self.assertIn("fix 05_ship/add-login: no pull request", now)

    def test_generic_review_line_gets_artifact(self):
        ws, _, _, kits = self.kit_workspace()
        make_run(ws, "01_spec", "add-login", work=True)
        self.assertIn("review 01_spec/add-login: open the pull request\n", self.now_with_kits(ws, kits))
        broken = make_kits(review_stage="99_nope")
        self.assertIn("review 01_spec/add-login\n", self.now_with_kits(ws, broken))

    def test_blank_review_lines_unchanged(self):
        ws = self.fixture(stages=("01_brief", "02_draft"))
        make_run(ws, "01_brief", "sample", check="pass")
        make_run(ws, "02_draft", "sample", work=True)
        now = brief.build_now(ws)
        self.assertEqual(now.split("## Needs you\n")[1].split("\n\n")[0], "review 02_draft/sample")

    def test_now_exact_for_two_runs(self):
        ws = self.fixture()
        make_run(ws, "01_spec", "alpha", check="pass")
        make_run(ws, "02_plan", "alpha", work=True)
        make_run(ws, "01_spec", "beta", check="fail: no scope")
        write_journal(ws, "# Journal 2026-12-13\n\n- 10:00 Stop | runs: none\n  next: write the plan\n")
        self.assertEqual(brief.build_now(ws), "\n".join([
            "# NOW", "", "## Needs you",
            "fix 01_spec/beta: no scope",
            "review 02_plan/alpha",
            "", "## Runs",
            "alpha: 02_plan | passed 1 of 2",
            "beta: 01_spec | passed 0 of 2",
            "", "## Next", "write the plan", ""]))

    def test_now_caps_at_20_lines_with_count(self):
        ws = self.fixture()
        for i in range(30):
            make_run(ws, "01_spec", "run-%02d" % i)
        lines = brief.build_now(ws).splitlines()
        self.assertEqual(len(lines), 20)
        self.assertIn("and 20 more", lines)
        self.assertEqual(lines[lines.index("and 20 more") - 1], "run-09: 01_spec | passed 0 of 2")
        self.assertEqual(lines[2:4], ["## Needs you", "Nothing."])

    def test_now_caps_needs_after_runs(self):
        ws = self.fixture()
        for i in range(30):
            make_run(ws, "01_spec", "run-%02d" % i, check="fail: no")
        lines = brief.build_now(ws).splitlines()
        self.assertEqual(len(lines), 20)
        self.assertEqual(lines[12:17], ["fix 01_spec/run-09: no", "and 20 more", "", "## Runs", "and 30 more"])

    def test_now_cap_counts_placeholder(self):
        ws = self.fixture()
        for i in range(12):
            make_run(ws, "01_spec", "run-%02d" % i)
        lines = brief.build_now(ws).splitlines()
        self.assertLessEqual(len(lines), 20)
        self.assertIn("Nothing.", lines)

    def test_now_cap_runs_and_fixes(self):
        ws = self.fixture()
        for i in range(30):
            make_run(ws, "01_spec", "run-%02d" % i, check="fail: no")
        self.assertLessEqual(len(brief.build_now(ws).splitlines()), 20)

    def test_order_line_for_finished_run(self):
        ws = self.fixture()
        make_run(ws, "01_spec", "a", work=True)
        make_run(ws, "02_plan", "a", check="pass")
        self.assertIn("order: 02_plan/a has work, 01_spec has no pass", brief.needs_you(ws))

    def test_hook_gives_diagnostic_when_status_fails(self):
        ws = self.fixture()
        out = io.StringIO()
        with mock.patch.object(brief, "needs_you", side_effect=OSError("disk gone")), \
                contextlib.redirect_stdout(out):
            self.assertEqual(brief.run(ws, True), 0)
        context = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"]
        self.assertTrue(context.startswith("Werk could not read the workspace status. Why: "))
        self.assertIn("disk gone", context)
        self.assertTrue(context.endswith(". Next: ws doctor"))

    def test_write_now_keeps_existing_mode(self):
        if os.name == "nt":
            self.skipTest("POSIX file modes")
        ws = self.fixture()
        path = os.path.join(ws, "NOW.md")
        put(path, "old\n")
        os.chmod(path, 0o600)
        brief.write_now(ws)
        with open(path, encoding="utf-8") as handle:
            self.assertNotEqual(handle.read(), "old\n")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_write_now_stops_on_stat_error(self):
        ws = self.fixture()
        path = os.path.join(ws, "NOW.md")
        put(path, "old\n")
        os.chmod(path, 0o600)
        real_stat = os.stat

        def stat(target, *args, **kwargs):
            if os.fspath(target) == path:
                raise OSError(errno.EIO, "I/O error")
            return real_stat(target, *args, **kwargs)

        with mock.patch("os.stat", side_effect=stat):
            with self.assertRaises(OSError):
                brief.write_now(ws)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "old\n")
        if os.name != "nt":
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(sorted(os.listdir(ws)), sorted(["NOW.md", "_meta", "stages", "some notes"]))

    def test_write_now_new_file_follows_umask(self):
        if os.name == "nt":
            self.skipTest("POSIX umask")
        ws = self.fixture()
        old = os.umask(0o077)
        try:
            brief.write_now(ws)
        finally:
            os.umask(old)
        self.assertEqual(os.stat(os.path.join(ws, "NOW.md")).st_mode & 0o777, 0o600)

    def test_plain_brief_fails_with_message_when_status_fails(self):
        ws = self.fixture()
        err = io.StringIO()
        with mock.patch.object(brief, "needs_you", side_effect=OSError("disk gone")), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(brief.run(ws, False), 1)
        self.assertIn("Why:", err.getvalue())

    def test_write_now_failure_keeps_old_snapshot(self):
        ws = self.fixture()
        path = os.path.join(ws, "NOW.md")
        put(path, "old\n")
        with mock.patch("os.replace", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                brief.write_now(ws)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "old\n")
        self.assertEqual(sorted(os.listdir(ws)), sorted(["NOW.md", "_meta", "stages", "some notes"]))

    def test_now_hides_finished_runs(self):
        ws = self.fixture()
        make_run(ws, "01_spec", "done", check="pass")
        make_run(ws, "02_plan", "done", check="pass")
        make_run(ws, "01_spec", "open")
        text = brief.build_now(ws)
        self.assertNotIn("done", text)
        self.assertIn("open: 01_spec | passed 0 of 2", text)

    def test_needs_you_order(self):
        ws = self.fixture(stages=("01_spec", "02_plan", "03_ship"))
        put(os.path.join(ws, "_meta", "workspace.json"), "{")
        make_run(ws, "01_spec", "a", check="garbled")
        make_run(ws, "02_plan", "a", work=True)
        make_run(ws, "01_spec", "b", check="fail: why")
        lines = brief.needs_you(ws)
        self.assertTrue(lines[0].startswith("workspace.json is unreadable: "))
        self.assertEqual(lines[1:], [
            "fix 01_spec/b: why",
            "review 02_plan/a",
            "order: 02_plan/a has work, 01_spec has no pass",
            "verdict: 01_spec/a has an unreadable first line",
        ])

    def test_file_at_any_depth_counts(self):
        ws = self.fixture()
        folder = make_run(ws, "01_spec", "a")
        put(os.path.join(folder, "notes", "a.md"), "x\n")
        self.assertIn("review 01_spec/a", brief.needs_you(ws))

    def test_empty_subfolder_has_no_files(self):
        ws = self.fixture()
        folder = make_run(ws, "01_spec", "a")
        os.makedirs(os.path.join(folder, "notes"))
        self.assertNotIn("review 01_spec/a", brief.needs_you(ws))

    def test_order_warning_line(self):
        ws = self.fixture(stages=("01_spec", "02_plan", "03_ship"))
        make_run(ws, "01_spec", "a", work=True)
        make_run(ws, "02_plan", "a", check="pass", work=True)
        self.assertIn("order: 02_plan/a has work, 01_spec has no pass", brief.needs_you(ws))

    def test_write_now_is_stable(self):
        ws = self.fixture()
        brief.write_now(ws)
        path = os.path.join(ws, "NOW.md")
        os.utime(path, (1000000, 1000000))
        brief.write_now(ws)
        self.assertEqual(os.path.getmtime(path), 1000000)
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))
        self.assertNotIn(ws, text)

    def test_brief_ends_with_closing_line(self):
        ws = self.fixture()
        text = brief.brief_text(ws)
        self.assertTrue(text.endswith(brief.CLOSING_LINE + "\n"))
        self.assertIn("## Last session\nNo journal yet.", text)
        self.assertNotIn("## Preferences", text)

    def test_brief_shows_preferences_after_heading(self):
        ws = self.fixture()
        put(os.path.join(ws, "_shared", "preferences.md"), "# Preferences\n\nShort replies.\n")
        self.assertIn("## Preferences\nShort replies.\n", brief.brief_text(ws))

    def test_brief_cut_at_9500(self):
        ws = self.fixture()
        put(os.path.join(ws, "_shared", "preferences.md"),
            "# Preferences\n" + ("x" * 99 + "\n") * 200)
        text = brief.brief_text(ws)
        self.assertLessEqual(len(text), 9500)
        lines = text.splitlines()
        self.assertEqual(lines[-1], brief.CLOSING_LINE)
        self.assertIn("(cut: run ws brief)", lines[:-1])
        self.assertTrue(lines[lines.index("(cut: run ws brief)") - 1].startswith("x"))

    def test_hook_json_shape(self):
        ws, root, sub = make_workspace("root")
        result = run_ws(["brief", "--hook"], sub)
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertEqual(set(data), {"hookSpecificOutput"})
        self.assertEqual(data["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertEqual(data["hookSpecificOutput"]["additionalContext"], brief.brief_text(ws))

    def test_runs_off_shows_unnamed_run_as_dash(self):
        ws = self.fixture(run_folders=False)
        make_run(ws, "01_spec", "", check="fail: thin")
        text = brief.build_now(ws)
        self.assertIn("fix 01_spec/-: thin", text)
        self.assertIn("-: 01_spec | passed 0 of 2", text)

    def test_broken_config_brief_says_so(self):
        ws = self.fixture()
        put(os.path.join(ws, "_meta", "workspace.json"), "not json")
        lines = brief.brief_text(ws).splitlines()
        self.assertTrue(lines[0].startswith("workspace.json is unreadable: _meta/workspace.json "), lines[0])
        self.assertEqual(lines[1], "# NOW")
        for args in (["brief"], ["brief", "--hook"]):
            result = run_ws(args, ws)
            self.assertEqual(result.returncode, 0, result.stderr)
            text = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"] \
                if "--hook" in args else result.stdout
            self.assertTrue(text.startswith("workspace.json is unreadable: "), text)
        with open(os.path.join(ws, "NOW.md"), encoding="utf-8") as handle:
            self.assertEqual(handle.readline(), "# NOW\n")

    def test_bad_config_values_named_first(self):
        ws = self.fixture()
        path = os.path.join(ws, "_meta", "workspace.json")
        with open(path, encoding="utf-8") as handle:
            config = json.load(handle)
        for key, value in (("protected", None), ("protected", "footage"), ("run_folders", "no"),
                           ("kit", "../x")):
            put(path, json.dumps(dict(config, **{key: value})))
            first = 'workspace.json is unreadable: "%s" in _meta/workspace.json must be ' % key
            self.assertTrue(brief.brief_text(ws).startswith(first), key)
            result = run_ws(["brief", "--hook"], ws)
            self.assertEqual((result.returncode, result.stderr), (0, ""), key)
            self.assertTrue(json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
                            .startswith(first), key)
            result = run_ws(["brief"], ws)
            self.assertEqual(result.returncode, 0, key)
            self.assertTrue(result.stdout.startswith(first), key)

    def test_runs_line_shows_passed_count(self):
        ws = self.fixture(stages=("01_a", "02_b", "03_c"))
        make_run(ws, "01_a", "r", check="pass")
        make_run(ws, "02_b", "r", check="pass")
        self.assertIn("r: 03_c | passed 2 of 3", brief.build_now(ws))

    def test_status_part_at_most_24_lines(self):
        ws = self.fixture()
        for i in range(30):
            make_run(ws, "01_spec", "run-%02d" % i, check="fail: no")
        write_journal(ws, "# Journal\n\n- 10:00 Stop | runs: x\n  next: go\n")
        lines = brief.brief_text(ws).splitlines()
        status = lines[:lines.index(brief.CLOSING_LINE) - 1]
        self.assertLessEqual(len(status), 24)
        self.assertEqual(status[-2:], ["- 10:00 Stop | runs: x", "  next: go"])

    def test_brief_both_layouts_and_subfolder(self):
        for layout in LAYOUTS:
            ws, root, sub = make_workspace(layout)
            for where in (root, sub):
                with self.subTest(layout=layout, where=where):
                    result = run_ws(["brief"], where)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(result.stdout.startswith("# NOW\n"))
                    self.assertTrue(os.path.isfile(os.path.join(ws, "NOW.md")))

    def test_hook_wrapper_from_root_and_subfolder(self):
        wrapper = os.path.join(PLUGIN, "bin", "ws-hook")
        cmd = [sys.executable, "-I", "-B", wrapper] if os.name == "nt" else [wrapper]
        for layout in LAYOUTS:
            ws, root, sub = make_workspace(layout)
            for where in (root, sub):
                with self.subTest(layout=layout, where=where):
                    result = subprocess.run(cmd + ["brief", "--hook"], cwd=where,
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
                    self.assertTrue(context.startswith("# NOW"))

    def test_now_is_built_and_written_under_the_lock(self):
        ws = self.fixture()
        held = []
        real = paths.locked
        real_build, real_write = brief.build_now, brief.write_now

        @contextlib.contextmanager
        def tracking(folder, required=False):
            self.assertFalse(required)
            with real(folder, required):
                held.append(folder)
                yield
                held.pop()

        for hook in (False, True):
            with self.subTest(hook=hook):
                seen = []

                def build(w):
                    seen.append(("build", list(held)))
                    return real_build(w)

                def write(w, now=None):
                    seen.append(("write", list(held)))
                    return real_write(w, now)

                with mock.patch.object(paths, "locked", tracking), \
                        mock.patch.object(brief, "build_now", side_effect=build), \
                        mock.patch.object(brief, "write_now", side_effect=write), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(brief.run(ws, hook), 0)
                self.assertEqual(seen, [("build", [ws]), ("write", [ws])])

    def test_hook_without_the_lock_still_writes(self):
        ws = self.fixture()

        @contextlib.contextmanager
        def unlocked(folder, required=False):
            yield

        out = io.StringIO()
        with mock.patch.object(paths, "locked", unlocked), contextlib.redirect_stdout(out):
            self.assertEqual(brief.run(ws, True), 0)
        self.assertTrue(os.path.isfile(os.path.join(ws, "NOW.md")))
        self.assertIn("additionalContext", out.getvalue())

    def test_hook_never_fails_when_the_lock_raises(self):
        ws = self.fixture()
        with mock.patch.object(paths, "locked", side_effect=RuntimeError("no lock")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(brief.run(ws, True), 0)

    def test_outside_workspace(self):
        from helpers import make_tmp
        empty = make_tmp()
        hook = run_ws(["brief", "--hook"], empty)
        self.assertEqual((hook.returncode, hook.stdout, hook.stderr), (0, "", ""))
        plain = run_ws(["brief"], empty)
        self.assertEqual(plain.returncode, 2)
        self.assertTrue(plain.stderr.startswith("No workspace here."))


if __name__ == "__main__":
    unittest.main()
