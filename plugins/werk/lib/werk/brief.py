"""The brief: the status a SessionStart hook gives the agent, and NOW.md for people."""
import json
import os
import sys
import tempfile

from werk import check, journal, kitfile, paths, runs

NOW_FILE = "NOW.md"
PREFERENCES = os.path.join("_shared", "preferences.md")
NOW_MAX_LINES = 20
STATUS_MAX_LINES = 24
TEXT_MAX_CHARS = 9500
CUT_LINE = "(cut: run ws brief)"
CLOSING_LINE = 'Before you end your work, run: ws journal --next "<what is next>"'
# "# NOW", the three section headings and the three blank lines between sections.
_FIXED_LINES = 7
UNREADABLE = "workspace.json is unreadable: %s"


def _shown(run):
    # type: (str) -> str
    return "-" if run == runs.UNNAMED else run


def _review_kit(ws):
    # type: (str) -> tuple
    """(review stage, review artifact) of the workspace's kit; ("", "") when it fails to load."""
    try:
        kit = kitfile.load(paths.load_config(ws).get("kit", ""))
    except Exception:
        return "", ""
    return kit["review_stage"], kit["review_artifact"]


def needs_you(ws):
    # type: (str) -> list
    problem = paths.config_problem(ws)
    lines = [UNREADABLE % problem] if problem else []
    stages = runs.stages(ws)
    all_runs = runs.runs(ws)
    unfinished = [run for run in all_runs if not runs.is_finished(ws, run)]
    review_stage, artifact = _review_kit(ws)
    tail = ": open %s" % artifact if artifact else ""
    for stage in stages:
        for run in all_runs:
            if runs.verdict(ws, stage, run) == "fail":
                lines.append("fix %s/%s: %s" % (stage, _shown(run), runs.verdict_why(ws, stage, run)))
    for stage in stages:
        for run in unfinished:
            if (runs.verdict(ws, stage, run) is None and runs.has_files(ws, stage, run)
                    and (not check.has_script_check(ws, stage)
                         or (stage == review_stage and runs.current_stage(ws, run) == stage))):
                lines.append("review %s/%s%s" % (stage, _shown(run), tail))
    for run in all_runs:
        for later, earlier in runs.out_of_order(ws, run):
            lines.append("order: %s/%s has work, %s has no pass" % (later, _shown(run), earlier))
    for stage in stages:
        for run in all_runs:
            if runs.verdict(ws, stage, run) == "bad":
                lines.append("verdict: %s/%s has an unreadable first line" % (stage, _shown(run)))
    return lines


def _runs_lines(ws):
    # type: (str) -> list
    stages = runs.stages(ws)
    lines = []
    for run in runs.runs(ws):
        if runs.is_finished(ws, run):
            continue
        passed = sum(1 for stage in stages if runs.verdict(ws, stage, run) == "pass")
        lines.append("%s: %s | passed %d of %d"
                     % (_shown(run), runs.current_stage(ws, run), passed, len(stages)))
    return lines


def _cut(lines, keep):
    # type: (list, int) -> list
    keep = max(keep, 0)
    return lines[:keep] + ["and %d more" % (len(lines) - keep)]


def _fit(needs, open_runs):
    """Cut the Runs list first, then Needs you, so NOW stays within its line cap."""
    budget = NOW_MAX_LINES - _FIXED_LINES - 1  # the Next line

    def shown(lines):
        return max(len(lines), 1)  # an empty section prints its placeholder

    if shown(needs) + shown(open_runs) <= budget:
        return needs, open_runs
    if open_runs:
        open_runs = _cut(open_runs, budget - shown(needs) - 1)
    if shown(needs) + shown(open_runs) > budget:
        needs = _cut(needs, budget - shown(open_runs) - 1)
    return needs, open_runs


def build_now(ws):
    # type: (str) -> str
    # stage and run names are folder names: one line each, whatever they hold
    needs, open_runs = _fit([paths.one_line(line) for line in needs_you(ws)],
                            [paths.one_line(line) for line in _runs_lines(ws)])
    lines = ["# NOW", "", "## Needs you"] + (needs or ["Nothing."])
    lines += ["", "## Runs"] + (open_runs or ["No unfinished runs."])
    lines += ["", "## Next", paths.one_line(journal.last_next(ws)) or "Nothing recorded."]
    return "\n".join(lines) + "\n"


def _mode_for(path):
    # type: (str) -> int
    """The mode of the existing file, or what open() gives a new file under the umask."""
    try:
        return os.stat(path).st_mode & 0o7777
    except FileNotFoundError:
        umask = os.umask(0)
        os.umask(umask)
        return 0o666 & ~umask


def write_now(ws, now=None):
    # type: (str, object) -> None
    """Replace NOW.md atomically, only when its bytes change."""
    path = os.path.join(ws, NOW_FILE)
    data = (build_now(ws) if now is None else now).encode("utf-8")
    try:
        with open(path, "rb") as handle:
            if handle.read() == data:
                return
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(prefix=".NOW.", suffix=".tmp", dir=ws)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp, _mode_for(path))
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def refresh_now(ws):
    # type: (str) -> None
    """Rebuild NOW.md after a verdict or a journal entry; never fails the command that called it."""
    try:
        write_now(ws)
    except Exception:
        pass


def _preferences(ws):
    # type: (str) -> object
    """The lines of the preferences file after its heading, or None when it is missing."""
    try:
        with open(os.path.join(ws, PREFERENCES), encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    if lines and lines[0].startswith("#"):
        lines = lines[1:]
    while lines and not lines[0].strip():
        lines = lines[1:]
    return lines


def brief_text(ws, now=None):
    # type: (str, object) -> str
    status = (build_now(ws) if now is None else now).splitlines()
    status += ["", "## Last session"] + ([paths.one_line(line) for line in journal.last_entry(ws)]
                                         or ["No journal yet."])
    lines = status[:STATUS_MAX_LINES]
    problem = paths.config_problem(ws)
    if problem:  # named first, before # NOW; NOW.md itself still starts with # NOW
        lines = [UNREADABLE % problem] + lines
    preferences = _preferences(ws)
    if preferences is not None:
        lines += ["", "## Preferences"] + preferences
    body = "\n".join(lines + [""]) + "\n"
    ending = CLOSING_LINE + "\n"
    if len(body) + len(ending) <= TEXT_MAX_CHARS:
        return body + ending
    room = TEXT_MAX_CHARS - len(ending) - len(CUT_LINE) - 1
    return body[:room].rsplit("\n", 1)[0] + "\n" + CUT_LINE + "\n" + ending


def hook_json(text, antigravity=False):
    # type: (str, bool) -> str
    if antigravity:
        return json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": text}}]})
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                              "additionalContext": text}})


def _status_failed(error):
    # type: (Exception) -> str
    return paths.fail("Werk could not read the workspace status",
                      "%s: %s" % (type(error).__name__, error), "ws doctor")


def run(ws, hook, antigravity=False):
    # type: (object, bool, bool) -> int
    """ws brief. NOW.md is built and written under the workspace lock, never required: without
    it, the same as before. With hook, never fails and stays silent outside a workspace."""
    if hook:
        if ws is None:
            if antigravity:
                sys.stdout.write("{}\n")
            return 0
        try:
            with paths.locked(ws):  # as ws check and ws journal: the last writer has the latest state
                try:
                    now = build_now(ws)
                    text = brief_text(ws, now)
                except Exception as error:
                    now, text = None, _status_failed(error)
                if now is not None:
                    try:
                        write_now(ws, now)
                    except Exception:
                        pass
            sys.stdout.write(hook_json(text, antigravity=antigravity) + "\n")
        except Exception:
            if antigravity:
                sys.stdout.write("{}\n")
        return 0
    with paths.locked(ws):
        try:
            now = build_now(ws)
            text = brief_text(ws, now)
        except Exception as error:
            sys.stderr.write(paths.fail("The status was not read", "%s: %s" % (type(error).__name__, error),
                                        "ws doctor") + "\n")
            return 1
        try:
            write_now(ws, now)
        except OSError as error:
            sys.stderr.write(paths.fail("NOW.md was not written", str(error), "ws doctor") + "\n")
            return 1
    sys.stdout.write(text)
    return 0
