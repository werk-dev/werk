"""The journal: one line per session end or compaction."""
import json
import os
import re
import subprocess
import sys
from datetime import datetime

from werk import paths, runs

JOURNAL_DIR = os.path.join("_meta", "journal")
NEXT_PREFIX = "  next: "
EVENT_RE = r"[A-Za-z][A-Za-z0-9_-]{0,39}"
DAY_FILE_RE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.md"
# The cut-off for "verdicts since the last entry": touched only by the hook entries, after their
# line is written, so ws journal --next does not move it.
MARKER = ".last-summary"


def _journal_dir(ws):
    # type: (str) -> str
    return os.path.join(ws, JOURNAL_DIR)


def _journal_files(ws):
    # type: (str) -> list
    folder = _journal_dir(ws)
    if not os.path.isdir(folder):
        return []
    return sorted(
        os.path.join(folder, name) for name in os.listdir(folder)
        if re.fullmatch(DAY_FILE_RE, name) and os.path.isfile(os.path.join(folder, name))
    )


def _shown(run):
    # type: (str) -> str
    return "-" if run == runs.UNNAMED else run


def _runs_part(ws):
    # type: (str) -> str
    open_runs = ["%s@%s" % (_shown(run), runs.current_stage(ws, run))
                 for run in runs.runs(ws) if not runs.is_finished(ws, run)]
    return ", ".join(open_runs) or "none"


def _mtime(path):
    # type: (str) -> object
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def _verdicts_part(ws):
    # type: (str) -> str
    since = _mtime(os.path.join(_journal_dir(ws), MARKER))  # no marker: every verdict counts
    found = []
    for stage in runs.stages(ws):
        for run in runs.runs(ws):
            result = runs.verdict(ws, stage, run)
            if result not in ("pass", "fail"):
                continue
            changed = _mtime(os.path.join(runs.run_folder(ws, stage, run), runs.CHECK_FILE))
            if changed is not None and (since is None or changed > since):
                found.append("%s/%s %s" % (stage, _shown(run), result))
    return ", ".join(found) or "none"


def _changed_count(ws):
    # type: (str) -> object
    """Lines of git status --short at the session root (the whole repository), or None outside a
    git work tree. This workspace's NOW.md is left out: Werk rebuilds it, it is never a change.
    With only an exclude pathspec, git status still covers the whole repository."""
    try:
        root = paths.session_root(ws)
        now_md = os.path.relpath(os.path.join(ws, "NOW.md"), root).replace("\\", "/")
        result = subprocess.run(["git", "status", "--short", "--", ":(exclude,literal)" + now_md],
                                cwd=root, capture_output=True)
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return len(result.stdout.splitlines())


def entry_line(ws, event, now):
    # type: (str, str, datetime) -> str
    parts = ["- %s %s" % (now.strftime("%H:%M"), event),
             "runs: " + _runs_part(ws),
             "verdicts: " + _verdicts_part(ws)]
    changed = _changed_count(ws)
    if changed is not None:
        parts.append("changed: %d" % changed)
    return paths.one_line(" | ".join(parts))  # run and stage names on one line


def next_line(text):
    # type: (str) -> str
    return NEXT_PREFIX + paths.one_line(" ".join(text.splitlines()))


def append(ws, line, now):
    # type: (str, str, datetime) -> str
    folder = _journal_dir(ws)
    os.makedirs(folder, exist_ok=True)
    day = now.strftime("%Y-%m-%d")
    path = os.path.join(folder, day + ".md")
    data = (line + "\n").encode("utf-8")
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, 0o644)
    msvcrt_held = False
    try:
        try:
            import fcntl
        except ImportError:
            fcntl = None
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            try:
                import msvcrt  # noqa: F401
            except ImportError:
                msvcrt = None
            if msvcrt is not None:
                paths._msvcrt_lock(fd)
                msvcrt_held = True
        if os.fstat(fd).st_size == 0:
            data = ("# Journal %s\n\n" % day).encode("utf-8") + data
        os.lseek(fd, 0, os.SEEK_END)
        written = os.write(fd, data)
        if written != len(data):
            raise OSError("only %d of %d bytes were written to %s" % (written, len(data), path))
    finally:
        if msvcrt_held:
            paths._msvcrt_unlock(fd)
        os.close(fd)
    return path


def _lines(path):
    # type: (str) -> list
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read().splitlines()


def last_entry(ws):
    # type: (str) -> list
    files = _journal_files(ws)
    if not files:
        return []
    lines = _lines(files[-1])
    starts = [i for i, line in enumerate(lines) if line.startswith("- ")]
    if not starts:
        return []
    entry = [lines[starts[-1]]]
    for line in lines[starts[-1] + 1:]:
        if line.startswith(NEXT_PREFIX):
            entry.append(line)
            break
    return entry


def last_next(ws):
    # type: (str) -> str
    for path in reversed(_journal_files(ws)):
        for line in reversed(_lines(path)):
            if line.startswith(NEXT_PREFIX):
                return line[len(NEXT_PREFIX):]
    return ""


def _event_from_data(data):
    """hook_event_name or hookEventName from a parsed hook dict, or manual."""
    if not isinstance(data, dict):
        return "manual"
    event = data.get("hook_event_name") or data.get("hookEventName")
    return event if _is_event_name(event) else "manual"


def _event(stdin):
    """hook_event_name (or Antigravity hookEventName) from JSON on stdin, or manual."""
    try:
        if stdin.isatty():
            return "manual"
        data = json.loads(stdin.read())
    except (OSError, ValueError, RecursionError):
        return "manual"
    return _event_from_data(data)


def _is_event_name(text):
    """A hook event name is an identifier."""
    return isinstance(text, str) and re.fullmatch(EVENT_RE, text) is not None


def mark_summary(ws):
    # type: (str) -> None
    """Move the cut-off of the next entry's verdicts to now."""
    path = os.path.join(_journal_dir(ws), MARKER)
    with open(path, "a"):
        pass
    os.utime(path, None)


def _refresh_now(ws):
    # type: (str) -> None
    """Rebuild NOW.md under the workspace lock that ws check holds when it does the same, so the
    last writer publishes the latest state. Without the lock it still rebuilds."""
    from werk import brief  # brief imports this module
    try:
        with paths.locked(ws):
            brief.refresh_now(ws)
    except Exception:
        pass


def run(ws, stdin, next_text, now, payload=None, antigravity=False):
    # type: (str, object, object, datetime, object, bool) -> int
    """ws journal. now is the time of the entry; the command line passes the real one."""
    if next_text is not None:
        try:
            append(ws, next_line(next_text), now)
        except (OSError, UnicodeEncodeError) as error:
            sys.stderr.write(paths.fail("The journal was not written", str(error), "ws doctor") + "\n")
            return 1
        _refresh_now(ws)
        return 0
    event = _event_from_data(payload) if payload is not None else _event(stdin)
    try:
        append(ws, entry_line(ws, event, now), now)
    except OSError:
        if antigravity:
            sys.stdout.write("{}\n")
        return 0
    try:
        mark_summary(ws)
    except OSError:
        pass
    _refresh_now(ws)
    if antigravity:
        sys.stdout.write("{}\n")
    return 0
