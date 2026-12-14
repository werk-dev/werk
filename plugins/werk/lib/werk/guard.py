"""The PreToolUse guard: refuses a few kinds of writes inside a workspace."""
import json
import os
import re
from typing import Optional

from werk import kitfile, paths, runs, shell

PREFIX = "WERK-GUARD: "
_CLUSTER = re.compile(r"-[A-Za-z]+")
_SPACE = re.compile(r"\s")


def _cluster(rule, word):
    # type: (dict, shell.Word) -> tuple
    """(refused, takes the next word) for a single-dash cluster: the -abc at the start of the
    resolved word, however it is quoted, read left to right up to the first short value option
    of the rule; whatever follows in the word is that option's value. A word with white space
    before that point is not an option."""
    start = _CLUSTER.match(word)
    if start is None:
        return False, False
    letters = start.group()[1:]
    values = [position for position, letter in enumerate(letters, 1) if "-" + letter in rule["value_options"]]
    if _SPACE.search(word[:values[0] + 1] if values else word):
        return False, False
    for position, letter in enumerate(letters, 1):
        if "-" + letter in rule["value_options"]:
            return False, position == len(word) - 1  # -am x: x is the value
        if letter in rule["letters"]:
            return True, False
    return False, False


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


class _Words(object):
    """The words of a command for one rule, read once, with the value of an option skipped."""

    def __init__(self, rule, words):
        self.rule, self.words, self.i = rule, words, 0

    def __iter__(self):
        return self

    def __next__(self):
        if self.i >= len(self.words):
            raise StopIteration
        self.i += 1
        return self.words[self.i - 1]

    def skip_value(self):
        """Skip the next word as an option's value, unless it is an unquoted blocked word."""
        if self.i < len(self.words):
            word = self.words[self.i]
            if word.quoted or word not in self.rule["words"]:
                self.i += 1


def rule_refusal(rule, words):
    # type: (dict, list) -> Optional[str]
    """The refusal reason when the command words match the kit guard rule, or None.

    The program is the basename of the first word; the subcommand is its first word that is
    not an option, the word after a value option skipped unless it is an unquoted entry of
    "words" (git rebase -m --no-verify). After it, a word refuses when it is in "words",
    starts with one of "prefixes", or starts with a cluster -abc holding one of "letters"
    before its first short value option. Words are judged by their resolved text, however
    quoted; a word holding white space is not an option. After a bare --, only "prefixes"
    apply. An unresolved word never matches.
    """
    if not words or words[0].unresolved or os.path.basename(words[0]) != rule["program"]:
        return None
    rest = _Words(rule, words[1:])
    for word in rest:
        if word in rule["value_options"]:
            rest.skip_value()
        elif not word.startswith("-"):
            if word.unresolved or (rule["subcommand"] and word != rule["subcommand"]):
                return None
            break
    else:
        return None
    for word in rest:
        if word == "--":
            return _after_dashes(rule, rest)
        if word.unresolved:
            continue
        if word in rule["value_options"]:
            rest.skip_value()
        elif word in rule["words"] or word.startswith(tuple(rule["prefixes"])):
            return _refuse(rule["what"], rule["why"], rule["next"])
        else:
            refused, takes_value = _cluster(rule, word)
            if refused:
                return _refuse(rule["what"], rule["why"], rule["next"])
            if takes_value:
                rest.skip_value()
    return None


def _after_dashes(rule, rest):
    # type: (dict, _Words) -> Optional[str]
    """After --, no word is an option, but a word that starts with one of "prefixes" (a forced
    refspec +main) still refuses."""
    for word in rest:
        if not word.unresolved and word.startswith(tuple(rule["prefixes"])):
            return _refuse(rule["what"], rule["why"], rule["next"])
    return None


def _kit_rules(config):
    # type: (dict) -> list
    """The guard rules of the workspace's kit; a kit that fails to load gives none."""
    try:
        return kitfile.load(config.get("kit"))["guard"]
    except Exception:
        return []


def _command_refusal(config, cmd):
    # type: (dict, str) -> Optional[str]
    commands = shell.command_words(cmd)
    rules = _kit_rules(config) if commands else []
    for words in commands:
        for rule in rules:
            reason = rule_refusal(rule, words)
            if reason:
                return reason
    return None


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
    if tool == "Bash":
        return _command_refusal(config, tool_input.get("command") or "")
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
