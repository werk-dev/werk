import importlib.util
import json
import os
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
PLUGIN = os.path.join(ROOT, "plugins", "werk")
sys.path.insert(0, os.path.join(PLUGIN, "lib"))

_made = []


def run_ws(args, cwd, stdin="", env=None):
    """Run ws; env, when given, is merged over os.environ."""
    return subprocess.run(
        [sys.executable, "-I", os.path.join(PLUGIN, "bin", "ws")] + list(args),
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
        env=None if env is None else dict(os.environ, **env),
    )


def make_tmp():
    path = tempfile.mkdtemp(prefix="werk test ")
    _made.append(path)
    return path


LAYOUTS = ("root", "nested")

_SECTIONS = ("## Inputs", "## Process", "## Outputs", "## Check")


def _git(args, cwd):
    subprocess.run(["git"] + list(args), cwd=cwd, check=True, capture_output=True)


def make_workspace(layout, stages=("01_spec", "02_plan"), run_folders=True, protected=()):
    """Build a workspace by hand. Returns (workspace, session_root, a sub-folder)."""
    base = os.path.realpath(make_tmp())
    if layout == "root":
        root = os.path.join(base, "ws one")
        ws = root
        sub = os.path.join(root, "some notes")
    elif layout == "nested":
        root = os.path.join(base, "repo two")
        os.makedirs(root)
        _git(["init", "-q"], root)
        _git(["config", "user.name", "Werk Test"], root)
        _git(["config", "user.email", "test@example.com"], root)
        ws = os.path.join(root, "werk")
        sub = os.path.join(root, "src", "deep")
    else:
        raise ValueError("unknown layout: %s" % layout)
    os.makedirs(os.path.join(ws, "_meta"))
    config = {
        "werk_schema": 1,
        "kit": "blank",
        "created_with": "0.1.0",
        "run_folders": run_folders,
        "protected": list(protected),
    }
    with open(os.path.join(ws, "_meta", "workspace.json"), "w") as handle:
        json.dump(config, handle, indent=2)
        handle.write("\n")
    for name in stages:
        folder = os.path.join(ws, "stages", name)
        os.makedirs(folder)
        with open(os.path.join(folder, "CONTEXT.md"), "w") as handle:
            handle.write("# Stage %s\n\n" % name + "\n\n".join(_SECTIONS) + "\n")
    os.makedirs(sub, exist_ok=True)
    return ws, root, sub


class TmpCase(unittest.TestCase):
    def tearDown(self):
        while _made:
            shutil.rmtree(_made[-1])
            _made.pop()


SOFTWARE_KIT = {
    "name": "software",
    "run_word": "change",
    "questions": ["Which repository?"],
    "stages": [{"title": t, "job": "Do the %s work." % t.lower()}
               for t in ("Spec", "Plan", "Build", "Verify", "Ship")],
    "protected": [],
    "rendered": [],
    "review_artifact": "the pull request",
    "review_stage": "05_ship",
    "hard_rules": ["Never push to the default branch."],
    "tools": [{"name": "git", "probe": "command -v git", "required": True,
               "reason": "the kit works in a git repository",
               "install": {"macos": "brew install git"}}],
    "guard": [{"program": "git", "subcommand": "push", "value_options": ["-o"],
               "words": ["--force"], "prefixes": ["+"], "letters": "f",
               "what": "A force push", "why": "it rewrites shared history",
               "next": "git push"}],
}
SOFTWARE_STAGES = ("01_spec", "02_plan", "03_build", "04_verify", "05_ship")


def make_kits(tool_scripts=None, **overrides):
    """A temporary kits folder holding a copy of the blank kit and a fixture software kit
    (kit.json with overrides applied, a value of None removes the key, five contracts,
    shared/checks.md, and tools/<name> for each name: text of tool_scripts). Returns the kits folder."""
    kits = os.path.join(os.path.realpath(make_tmp()), "kits dir")
    shutil.copytree(os.path.join(PLUGIN, "kits", "blank"), os.path.join(kits, "blank"))
    software = os.path.join(kits, "software")
    os.makedirs(os.path.join(software, "contracts"))
    os.makedirs(os.path.join(software, "shared"))
    data = dict(SOFTWARE_KIT, **overrides)
    with open(os.path.join(software, "kit.json"), "w", encoding="utf-8") as handle:
        json.dump({key: value for key, value in data.items() if value is not None}, handle, indent=2)
    for stage in SOFTWARE_STAGES:
        with open(os.path.join(software, "contracts", stage + ".md"), "w", encoding="utf-8") as handle:
            handle.write("# {{title}}: %s\n" % stage)
    with open(os.path.join(software, "shared", "checks.md"), "w", encoding="utf-8") as handle:
        handle.write("# Checks\n\n{{checks}}\n")
    for name, text in (tool_scripts or {}).items():
        os.makedirs(os.path.join(software, "tools"), exist_ok=True)
        with open(os.path.join(software, "tools", name), "w", encoding="utf-8") as handle:
            handle.write(text)
    return kits


def load_tool(path):
    """Import a kit script as a module, writing no __pycache__ beside it."""
    name = "kit_tool_" + os.path.splitext(os.path.basename(path))[0].replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "dont_write_bytecode", True):
        spec.loader.exec_module(module)
    return module


def png_bytes(width, height):
    """A grey PNG of width by height pixels."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    rows = (b"\x00" + b"\x80" * width) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))


_FAKE_BROWSER = '''import json
import os
import shutil
import sys
from urllib.parse import urlsplit
from urllib.request import url2pathname

sys.dont_write_bytecode = True
sys.path.insert(0, %r)
from helpers import png_bytes

args = sys.argv[1:]
if os.environ.get("FAKE_BROWSER_LOG"):
    with open(os.environ["FAKE_BROWSER_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(args) + "\\n")
if os.environ.get("FAKE_BROWSER_KEEP"):
    for arg in args:
        if arg.startswith("file://"):
            os.makedirs(os.environ["FAKE_BROWSER_KEEP"], exist_ok=True)
            shutil.copyfile(url2pathname(urlsplit(arg).path), os.path.join(os.environ["FAKE_BROWSER_KEEP"], "page.html"))
if os.environ.get("FAKE_BROWSER_EXIT"):
    sys.exit(int(os.environ["FAKE_BROWSER_EXIT"]))
size = [arg.split("=", 1)[1] for arg in args if arg.startswith("--window-size=")][0]
out = [arg.split("=", 1)[1] for arg in args if arg.startswith("--screenshot=")][0]
width, height = (int(n) for n in os.environ.get("FAKE_BROWSER_SIZE", size).split(","))
if not os.environ.get("FAKE_BROWSER_NOFILE"):
    with open(out, "wb") as handle:
        handle.write(png_bytes(width, height))
'''


def fake_browser(folder, name="chromium"):
    """An executable named name in folder that acts as a headless browser: it reads --window-size=W,H
    and --screenshot=FILE and writes png_bytes(W, H) there. FAKE_BROWSER_SIZE=W,H writes that size,
    FAKE_BROWSER_NOFILE=1 writes nothing, FAKE_BROWSER_EXIT=N exits N, FAKE_BROWSER_LOG gets each
    argument list as a JSON line, FAKE_BROWSER_KEEP=FOLDER copies the file behind a file:// URL it is
    given to FOLDER/page.html. Returns its path."""
    os.makedirs(folder, exist_ok=True)
    script = os.path.join(folder, name + ".py")
    with open(script, "w", encoding="utf-8") as handle:
        handle.write(_FAKE_BROWSER % os.path.dirname(os.path.realpath(__file__)))
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexec %s -I %s \"$@\"\n" % (shlex.quote(sys.executable), shlex.quote(script)))
    os.chmod(path, 0o755)
    return path
