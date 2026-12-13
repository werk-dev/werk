"""The PreToolUse guard: refuses a few kinds of writes inside a workspace."""
import json
import os
from typing import Optional

from werk import paths, runs, shell

PREFIX = "WERK-GUARD: "


def _refuse(what, why, nxt):
    # type: (str, str, str) -> str
    return PREFIX + paths.fail(what, why, nxt)


def _inside(full, folder):
    # type: (str, str) -> bool
    """full is folder or below it; folder may be the root, /."""
    return full == folder or full.startswith(folder if folder.endswith(os.sep) else folder + os.sep)


def check_path(ws, config, full):
    # type: (str, dict, str) -> Optional[str]
    """full is a real path inside the workspace ws (a real path). Returns a refusal reason or None."""
    for entry in config.get("protected", []):
        name = str(entry).strip("/")
        if name and _inside(full, os.path.realpath(os.path.join(ws, name))):
            return _refuse("%s/ is protected" % name, "it is on the protected list of this workspace",
                           "write somewhere else, or ask the owner to change _meta/workspace.json")
    parts = os.path.relpath(full, ws).split(os.sep)
    if parts[0] == "_archive" and os.path.isfile(full):
        return _refuse("_archive files are not edited", "the archive is a record",
                       "copy the file out of _archive and edit the copy")
    if parts[0] != "stages":
        return None
    stage = parts[1] if len(parts) >= 3 else "<stage>"
    in_run = len(parts) >= 5 and parts[2] == "output"
    run = parts[3] if in_run else "<run>"
    if parts[-1] == runs.CHECK_FILE:
        words = ["ws", "check"] + [parts[1]] * (len(parts) >= 3) + [run] * in_run
        return _refuse("only ws check writes check.md", "a verdict comes from a check",
                       paths.command(words, *["<stage>"] * (len(parts) < 3) + ["<run>"] * (not in_run)))
    if not config.get("run_folders", True):
        return None
    if in_run and run not in _known_runs(ws, config, run):
        return _refuse("no run named %s" % run, "a run starts in the first stage",
                       paths.command(["ws", "make", "run", run]))
    if len(parts) >= 4 and parts[2] == "output":
        if len(parts) == 4 and not os.path.isdir(full):
            return None  # a loose file directly in output/
        found = [(parts[1], parts[3])] if _passed(ws, parts[1], parts[3]) else []
    else:
        found = _passed_runs(ws, full)
    return _passed_refusal(found)


def _passed_refusal(found):
    # type: (list) -> Optional[str]
    if not found:
        return None
    return _refuse("this run has passed", "a passed stage is locked",
                   paths.command(["ws", "check", found[0][0], found[0][1]], "--reopen",
                                 "\"<the owner's words>\""))


def _known_runs(ws, config, run):
    # type: (str, dict, str) -> list
    """The runs of the workspace; when the first stage cannot be listed, run is taken as known."""
    try:
        return runs.runs(ws, config)
    except OSError:
        return [run]


def _passed(ws, stage, name):
    # type: (str, str, str) -> bool
    """Read one run's verdict from its path; a verdict that cannot be read counts as not passed."""
    try:
        return runs.verdict(ws, stage, name) == "pass"
    except OSError:
        return False


def _passed_runs(ws, folder):
    # type: (str, str) -> list
    """(stage, run) for every passed run below folder, a folder above the run level.

    A stages/ or output/ folder that cannot be listed is skipped.
    """
    found = []
    for stage in _subfolders(os.path.join(ws, "stages")):
        for name in _subfolders(os.path.join(ws, "stages", stage, "output")):
            if _inside(runs.run_folder(ws, stage, name), folder) and _passed(ws, stage, name):
                found.append((stage, name))
    return found


def _subfolders(folder):
    # type: (str) -> list
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return sorted(n for n in names if os.path.isdir(os.path.join(folder, n)))


def decide(payload):
    # type: (dict) -> Optional[str]
    """The refusal reason for a PreToolUse payload, or None."""
    cwd = payload.get("cwd") or os.getcwd()
    ws = paths.find_workspace(cwd)
    if ws is None:
        return None
    config, problem = paths.read_config(ws)  # one read: the snapshot every check below uses
    if problem is not None:
        return None
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    targets = []
    if tool in ("Write", "Edit") and tool_input.get("file_path"):
        targets.append((tool_input["file_path"], cwd))
    elif tool == "Bash":
        targets += shell.bash_targets(tool_input.get("command") or "", cwd)
    for target, base in targets:
        try:
            full = os.path.realpath(os.path.join(base, os.path.expanduser(target)))
            if _inside(full, ws) and full != ws:
                reason = check_path(ws, config, full)
            elif _inside(ws, full) and config.get("run_folders", True):
                # the workspace root or a folder above it: refused when it holds a passed run
                reason = _passed_refusal(_passed_runs(ws, full))
            else:
                continue
        except (OSError, ValueError):
            continue
        if reason:
            return reason
    return None


def run(stdin):
    # type: (object) -> int
    """ws guard: read the payload from stdin, print a deny or nothing. Always 0."""
    try:
        payload = json.loads(stdin.read())
        reason = decide(payload) if isinstance(payload, dict) else None
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))
    return 0
