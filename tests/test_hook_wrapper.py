import json
import os
import shutil
import subprocess
import sys

from helpers import PLUGIN, TmpCase, make_tmp, make_workspace

HOOK = os.path.join(PLUGIN, "bin", "ws-hook")
MISSING = "Werk: Python 3 is missing. Run /werk:tools.\n"


class HookWrapperTest(TmpCase):
    def bare_path(self):
        folder = os.path.join(make_tmp(), "bare bin")
        os.makedirs(folder)
        for tool in ("sh", "dirname"):
            os.symlink(shutil.which(tool), os.path.join(folder, tool))
        return folder

    def no_python(self, args, cwd):
        folder = self.bare_path()
        return subprocess.run(["/usr/bin/env", "-i", "PATH=" + folder, "sh", HOOK] + args,
                              cwd=cwd, capture_output=True, text=True)

    def test_outside_brief_without_python_is_silent(self):
        r = self.no_python(["brief", "--hook"], make_tmp())
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_outside_guard_without_python_is_silent(self):
        r = self.no_python(["guard"], make_tmp())
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_inside_brief_without_python_names_the_fix(self):
        _, _, sub = make_workspace("nested")
        r = self.no_python(["brief", "--hook"], sub)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, MISSING, ""))

    def test_inside_guard_and_journal_without_python_are_silent(self):
        ws, _, _ = make_workspace("root")
        for cmd in ("guard", "journal"):
            r = self.no_python([cmd], ws)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""), cmd)

    def test_passes_arguments_on(self):
        ws, _, _ = make_workspace("root", protected=["footage"])
        env = {"PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")}
        r = subprocess.run([HOOK, "version"], cwd=ws, capture_output=True, text=True, env=env)
        self.assertEqual((r.returncode, r.stdout), (0, "0.2.0\n"))
        payload = {"tool_name": "Write", "cwd": ws,
                   "tool_input": {"file_path": os.path.join(ws, "footage", "x")}}
        r = subprocess.run([HOOK, "guard"], cwd=ws, capture_output=True, text=True, env=env,
                           input=json.dumps(payload))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_hooks_json_has_four_events_and_no_onfailure(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json")) as f:
            text = f.read()
        data = json.loads(text)
        self.assertEqual(list(data), ["hooks"])
        events = data["hooks"]
        self.assertEqual(sorted(events), ["PreCompact", "PreToolUse", "SessionEnd", "SessionStart"])
        self.assertNotIn("onFailure", text)
        root = '"${CLAUDE_PLUGIN_ROOT}"/bin/ws-hook '
        want = {"SessionStart": root + "brief --hook", "PreToolUse": root + "guard",
                "SessionEnd": root + "journal", "PreCompact": root + "journal"}
        for name, command in want.items():
            groups = events[name]
            self.assertEqual(len(groups), 1)
            self.assertEqual(groups[0]["hooks"], [{"type": "command", "command": command}])
            if name == "PreToolUse":
                self.assertEqual(groups[0]["matcher"], "Write|Edit|Bash")
            else:
                self.assertNotIn("matcher", groups[0])
