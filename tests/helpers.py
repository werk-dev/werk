import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
PLUGIN = os.path.join(ROOT, "plugins", "werk")
sys.path.insert(0, os.path.join(PLUGIN, "lib"))

_made = []


def run_ws(args, cwd, stdin=""):
    return subprocess.run(
        [sys.executable, "-I", os.path.join(PLUGIN, "bin", "ws")] + list(args),
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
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
