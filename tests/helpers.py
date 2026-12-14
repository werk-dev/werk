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


def make_kits(**overrides):
    """A temporary kits folder holding a copy of the blank kit and a fixture software kit
    (kit.json with overrides applied, a value of None removes the key, five contracts and
    shared/checks.md). Returns the kits folder."""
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
    return kits
