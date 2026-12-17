import json
import os
import subprocess
import sys
import unittest

from helpers import PLUGIN, TmpCase, make_tmp, make_workspace

from werk import VERSION

HOOK = os.path.join(PLUGIN, "bin", "ws-hook")
HOOK_CMD = os.path.join(PLUGIN, "bin", "ws-hook.cmd")
WS_CMD = os.path.join(PLUGIN, "bin", "ws.cmd")
MISSING = "Werk: Python 3 is missing. Run /werk:tools.\n"


def _run_hook(args, cwd, env=None, stdin=""):
    cmd = [sys.executable, "-I", "-B", HOOK] + list(args) if os.name == "nt" else [HOOK] + list(args)
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, input=stdin)


class HookWrapperTest(TmpCase):
    def test_outside_brief_and_guard_are_silent(self):
        outside = make_tmp()
        for args in (["brief", "--hook"], ["guard"], ["journal"]):
            r = _run_hook(args, outside)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""), args)

    def test_passes_arguments_on(self):
        ws, _, _ = make_workspace("root", protected=["footage"])
        env = dict(os.environ, PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""))
        r = _run_hook(["version"], ws, env=env)
        self.assertEqual((r.returncode, r.stdout), (0, VERSION + "\n"))
        payload = {"tool_name": "Write", "cwd": ws,
                   "tool_input": {"file_path": os.path.join(ws, "footage", "x")}}
        r = _run_hook(["guard"], ws, env=env, stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_nested_subfolder_finds_workspace(self):
        ws, _, sub = make_workspace("nested", protected=["footage"])
        r = _run_hook(["version"], sub)
        self.assertEqual((r.returncode, r.stdout), (0, VERSION + "\n"))

    def test_windows_launchers_exist(self):
        self.assertTrue(os.path.isfile(WS_CMD))
        self.assertTrue(os.path.isfile(HOOK_CMD))

    @unittest.skipUnless(os.name == "nt", "Windows batch launchers")
    def test_windows_ws_cmd_and_hook_cmd(self):
        ws, _, sub = make_workspace("nested", protected=["footage"])
        env = dict(os.environ, PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""))
        r = subprocess.run(["cmd", "/c", WS_CMD, "version"], cwd=ws, capture_output=True, text=True, env=env)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, VERSION))
        # Non-zero exit code is preserved through ws.cmd -> ws
        r = subprocess.run(["cmd", "/c", WS_CMD, "doctor"], cwd=make_tmp(), capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 2)
        # ws-hook.cmd outside workspace is silent
        r = subprocess.run(["cmd", "/c", HOOK_CMD, "brief", "--hook"], cwd=make_tmp(),
                           capture_output=True, text=True, env=env)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        # ws-hook.cmd without Python prints missing message inside workspace for brief
        empty_path = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        no_py_env = {"PATH": empty_path, "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows")}
        r = subprocess.run(["cmd", "/c", HOOK_CMD, "brief", "--hook"], cwd=sub,
                           capture_output=True, text=True, env=no_py_env)
        self.assertEqual((r.returncode, r.stdout), (0, MISSING))
        r = subprocess.run(["cmd", "/c", HOOK_CMD, "guard"], cwd=ws,
                           capture_output=True, text=True, env=no_py_env)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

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


if __name__ == "__main__":
    unittest.main()
