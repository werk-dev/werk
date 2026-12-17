import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from datetime import datetime

from helpers import PLUGIN, ROOT, TmpCase, make_tmp, make_workspace

from werk import VERSION, brief, cli, guard, journal

INSTALL = os.path.join(ROOT, "scripts", "install.sh")
INSTALL_PS1 = os.path.join(ROOT, "scripts", "install.ps1")
HOOK = os.path.join(PLUGIN, "bin", "ws-hook")


def _hook_cmd(hook_path, *args):
    if os.name == "nt":
        return [sys.executable, "-I", "-B", hook_path] + list(args)
    return [hook_path] + list(args)


def _ws_cmd(ws_path, *args):
    if os.name == "nt":
        return [sys.executable, "-I", "-B", ws_path] + list(args)
    return [ws_path] + list(args)


class HarnessManifestsTest(unittest.TestCase):
    def test_codex_manifest_and_marketplace(self):
        with open(os.path.join(ROOT, ".agents", "plugins", "marketplace.json"), encoding="utf-8") as handle:
            market = json.load(handle)
        self.assertEqual(market["name"], "werk")
        self.assertEqual(market["plugins"][0]["source"]["path"], "./plugins/werk")

        with open(os.path.join(PLUGIN, ".codex-plugin", "plugin.json"), encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual(manifest["name"], "werk")
        self.assertEqual(manifest["version"], VERSION)
        self.assertEqual(manifest["skills"], "./skills/")
        self.assertEqual(manifest["hooks"], "./hooks/hooks-codex.json")
        self.assertTrue(os.path.isfile(os.path.join(PLUGIN, "hooks", "hooks-codex.json")))
        self.assertTrue(os.path.isfile(os.path.join(PLUGIN, "agents", "reviewer.toml")))

    def test_antigravity_manifest_hooks_and_rules(self):
        with open(os.path.join(PLUGIN, ".antigravity-plugin", "plugin.json"), encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual(manifest["name"], "werk")
        self.assertEqual(manifest["version"], VERSION)

        hooks_path = os.path.join(PLUGIN, "hooks.json")
        self.assertTrue(os.path.isfile(hooks_path), "native Antigravity plugins need hooks.json at plugin root")
        with open(hooks_path, encoding="utf-8") as handle:
            hooks = json.load(handle)
        werk_hooks = hooks["werk"]
        self.assertEqual(sorted(werk_hooks), ["PreToolUse", "SessionStart", "Stop"])
        self.assertIn("run_command", werk_hooks["PreToolUse"][0]["matcher"])
        self.assertIn("write_file", werk_hooks["PreToolUse"][0]["matcher"])
        self.assertTrue(os.path.isfile(os.path.join(PLUGIN, "rules", "AGENTS.md")))

    def test_grok_manifest_and_hooks(self):
        with open(os.path.join(PLUGIN, ".grok-plugin", "plugin.json"), encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual(manifest["name"], "werk")
        self.assertEqual(manifest["version"], VERSION)
        with open(os.path.join(PLUGIN, "hooks", "hooks-grok.json"), encoding="utf-8") as handle:
            hooks = json.load(handle)
        self.assertIn("bash", hooks["hooks"]["PreToolUse"][0]["matcher"])
        self.assertIn("write", hooks["hooks"]["PreToolUse"][0]["matcher"])

    def test_no_em_dash_in_new_manifests(self):
        paths_to_check = [
            os.path.join(ROOT, ".agents", "plugins", "marketplace.json"),
            os.path.join(PLUGIN, ".codex-plugin", "plugin.json"),
            os.path.join(PLUGIN, ".antigravity-plugin", "plugin.json"),
            os.path.join(PLUGIN, ".grok-plugin", "plugin.json"),
            os.path.join(PLUGIN, "hooks.json"),
            os.path.join(PLUGIN, "hooks", "hooks-codex.json"),
            os.path.join(PLUGIN, "hooks", "hooks-grok.json"),
            os.path.join(PLUGIN, "agents", "reviewer.toml"),
            os.path.join(PLUGIN, "rules", "AGENTS.md"),
        ]
        for path in paths_to_check:
            with self.subTest(path=path), open(path, encoding="utf-8") as handle:
                self.assertNotIn("\u2014", handle.read())


class MultiHarnessGuardTest(TmpCase):
    def test_antigravity_write_file_and_run_command_refused(self):
        ws, _, _ = make_workspace("root", protected=["footage"])
        write_payload = {
            "hookEventName": "PreToolUse",
            "cwd": ws,
            "toolCall": {
                "id": "toolu_1",
                "name": "write_file",
                "args": {"Path": os.path.join(ws, "footage", "clip.mp4")},
            },
        }
        reason = guard.decide(write_payload)
        self.assertTrue(reason and "footage/ is protected" in reason, reason)

        shell_payload = {
            "hookEventName": "PreToolUse",
            "workspacePaths": [ws],
            "toolCall": {
                "id": "toolu_2",
                "name": "run_command",
                "args": {"CommandLine": "rm -rf footage"},
            },
        }
        reason = guard.decide(shell_payload)
        self.assertTrue(reason and "footage/ is protected" in reason, reason)

    def test_antigravity_guard_output_format(self):
        ws, _, _ = make_workspace("root", protected=["footage"])
        env = dict(os.environ,
                   PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
                   PLUGIN_ROOT=PLUGIN)
        env.pop("CLAUDE_PLUGIN_ROOT", None)
        deny_payload = {
            "hookEventName": "PreToolUse",
            "cwd": ws,
            "toolCall": {
                "id": "t1",
                "name": "edit_file",
                "args": {"Path": os.path.join(ws, "stages", "check.md")},
            },
        }
        # Run from PLUGIN (as Antigravity does), not from ws!
        result = subprocess.run(_hook_cmd(HOOK, "guard"), cwd=PLUGIN, env=env, input=json.dumps(deny_payload),
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("only ws check writes check.md", out["reason"])

        allow_payload = {
            "hookEventName": "PreToolUse",
            "cwd": ws,
            "toolCall": {
                "id": "t2",
                "name": "write_file",
                "args": {"Path": os.path.join(ws, "notes.md")},
            },
        }
        result = subprocess.run(_hook_cmd(HOOK, "guard"), cwd=PLUGIN, env=env, input=json.dumps(allow_payload),
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {})

    def test_antigravity_session_start_and_stop_hooks(self):
        ws, _, _ = make_workspace("root")
        env = dict(os.environ,
                   PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""),
                   PLUGIN_ROOT=PLUGIN)
        env.pop("CLAUDE_PLUGIN_ROOT", None)
        start_payload = {"hookEventName": "SessionStart", "workspacePaths": [ws]}
        result = subprocess.run(_hook_cmd(HOOK, "brief", "--hook"), cwd=PLUGIN, env=env, input=json.dumps(start_payload),
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        injected = data["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("# NOW", injected)

        stop_payload = {"hookEventName": "Stop", "cwd": ws}
        result = subprocess.run(_hook_cmd(HOOK, "journal"), cwd=PLUGIN, env=env, input=json.dumps(stop_payload),
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {})
        self.assertIn("Stop", " ".join(journal.last_entry(ws)))

        outside_payload = {"hookEventName": "SessionStart", "cwd": make_tmp()}
        result = subprocess.run(_hook_cmd(HOOK, "brief", "--hook"), cwd=PLUGIN, env=env, input=json.dumps(outside_payload),
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual((result.returncode, json.loads(result.stdout)), (0, {}))

    def test_codex_tools_and_apply_patch_refused(self):
        ws, _, _ = make_workspace("root", protected=["originals"])
        shell_payload = {"tool_name": "exec_command", "cwd": ws, "tool_input": {"cmd": "touch originals/a.jpg"}}
        self.assertIn("originals/ is protected", guard.decide(shell_payload) or "")

        patch_text = "*** Begin Patch\n*** Update File: stages/check.md\n@@\n+pass\n*** End Patch\n"
        patch_payload = {"tool_name": "apply_patch", "cwd": ws, "tool_input": {"input": patch_text}}
        self.assertIn("only ws check writes check.md", guard.decide(patch_payload) or "")

    def test_grok_lowercase_tools_refused(self):
        ws, _, _ = make_workspace("root", protected=["footage"])
        self.assertIn("footage/ is protected",
                      guard.decide({"tool_name": "write", "cwd": ws,
                                    "tool_input": {"path": os.path.join(ws, "footage", "x")}}) or "")
        self.assertIn("footage/ is protected",
                      guard.decide({"tool_name": "bash", "cwd": ws,
                                    "tool_input": {"command": "rm -rf footage"}}) or "")

    def test_ws_and_hook_never_write_bytecode_into_plugin_dir(self):
        ws, _, _ = make_workspace("root")
        plugin_copy = os.path.join(make_tmp(), "plugin")
        shutil.copytree(PLUGIN, plugin_copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        env = dict(os.environ,
                   PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""))
        hook = os.path.join(plugin_copy, "bin", "ws-hook")
        ws_bin = os.path.join(plugin_copy, "bin", "ws")

        hook_run = subprocess.run(_hook_cmd(hook, "brief", "--hook"), cwd=ws, env=env, input="{}",
                                  capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(hook_run.returncode, 0, hook_run.stderr)

        cli_run = subprocess.run(_ws_cmd(ws_bin, "brief"), cwd=ws, env=env, capture_output=True,
                                 text=True, encoding="utf-8")
        self.assertEqual(cli_run.returncode, 0, cli_run.stderr)

        doc_run = subprocess.run(_ws_cmd(ws_bin, "doctor"), cwd=ws, env=env, capture_output=True,
                                 text=True, encoding="utf-8")
        self.assertIn(doc_run.returncode, (0, 1), doc_run.stderr)

        bytecode = []
        for base, dirs, files in os.walk(plugin_copy):
            if "__pycache__" in dirs:
                bytecode.append(os.path.join(base, "__pycache__"))
            bytecode.extend(os.path.join(base, name) for name in files if name.endswith(".pyc"))
        self.assertEqual(bytecode, [])


class InstallerScriptTest(TmpCase):
    def test_powershell_installer_exists(self):
        self.assertTrue(os.path.isfile(INSTALL_PS1))

    @unittest.skipIf(os.name == "nt", "bash installer is for macOS/Linux")
    def test_install_dry_run_install_and_uninstall(self):
        home = make_tmp()
        env = {
            "HOME": home,
            "PATH": os.environ.get("PATH", ""),
        }
        dry = subprocess.run(["bash", INSTALL, "--all", "--dry-run"], env=env, capture_output=True, text=True)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("would link:", dry.stdout)
        self.assertFalse(os.path.exists(os.path.join(home, ".local", "bin", "ws")))

        real = subprocess.run(["bash", INSTALL, "--all"], env=env, capture_output=True, text=True)
        self.assertEqual(real.returncode, 0, real.stderr)
        self.assertTrue(os.path.islink(os.path.join(home, ".local", "bin", "ws")))
        self.assertTrue(os.path.islink(os.path.join(home, ".gemini", "config", "plugins", "werk")))
        self.assertTrue(os.path.islink(os.path.join(home, ".grok", "plugins", "werk")))
        self.assertTrue(os.path.islink(os.path.join(home, ".agents", "skills", "werk-new")))
        self.assertTrue(os.path.islink(os.path.join(home, ".codex", "agents", "werk-reviewer.toml")))

        # Verify installed ws binary actually works
        ver = subprocess.run([os.path.join(home, ".local", "bin", "ws"), "version"], capture_output=True, text=True)
        self.assertEqual((ver.returncode, ver.stdout.strip()), (0, VERSION))

        removed = subprocess.run(["bash", INSTALL, "--all", "--uninstall"], env=env, capture_output=True, text=True)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(os.path.lexists(os.path.join(home, ".local", "bin", "ws")))
        self.assertFalse(os.path.lexists(os.path.join(home, ".gemini", "config", "plugins", "werk")))
        self.assertFalse(os.path.lexists(os.path.join(home, ".grok", "plugins", "werk")))
        self.assertFalse(os.path.lexists(os.path.join(home, ".agents", "skills", "werk-new")))

    @unittest.skipUnless(os.name == "nt", "PowerShell installer is for Windows")
    def test_windows_install_ps1_dry_run_install_and_uninstall(self):
        shell = shutil.which("pwsh") or shutil.which("powershell")
        self.assertIsNotNone(shell, "PowerShell must be available on Windows")
        home = make_tmp()
        bin_dir = os.path.join(home, "bin")
        env = dict(os.environ, USERPROFILE=home, HOME=home, WERK_BIN_DIR=bin_dir,
                   CODEX_SKILLS_DIR=os.path.join(home, ".agents", "skills"),
                   CODEX_HOME=os.path.join(home, ".codex"),
                   ANTIGRAVITY_CONFIG_DIR=os.path.join(home, ".gemini", "config"),
                   GROK_HOME=os.path.join(home, ".grok"),
                   PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", ""))
        dry = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", INSTALL_PS1,
                              "-All", "-DryRun"], env=env, capture_output=True, text=True)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("would link:", dry.stdout)
        self.assertFalse(os.path.exists(os.path.join(bin_dir, "ws.cmd")))

        real = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", INSTALL_PS1, "-All"],
                              env=env, capture_output=True, text=True)
        self.assertEqual(real.returncode, 0, real.stderr)
        ws_cmd = os.path.join(bin_dir, "ws.cmd")
        self.assertTrue(os.path.isfile(ws_cmd))
        self.assertTrue(os.path.isdir(os.path.join(home, ".gemini", "config", "plugins", "werk")))
        self.assertTrue(os.path.isdir(os.path.join(home, ".grok", "plugins", "werk")))
        self.assertTrue(os.path.isdir(os.path.join(home, ".agents", "skills", "werk-new")))
        self.assertTrue(os.path.isfile(os.path.join(home, ".codex", "agents", "werk-reviewer.toml")))

        ver = subprocess.run(["cmd", "/c", ws_cmd, "version"], env=env, capture_output=True, text=True)
        self.assertEqual((ver.returncode, ver.stdout.strip()), (0, VERSION))

        removed = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", INSTALL_PS1,
                                  "-All", "-Uninstall"], env=env, capture_output=True, text=True)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(os.path.lexists(ws_cmd))
        self.assertFalse(os.path.lexists(os.path.join(home, ".gemini", "config", "plugins", "werk")))
        self.assertFalse(os.path.lexists(os.path.join(home, ".grok", "plugins", "werk")))
        self.assertFalse(os.path.lexists(os.path.join(home, ".agents", "skills", "werk-new")))


if __name__ == "__main__":
    unittest.main()
