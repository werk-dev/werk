"""ws make: generators for a stage, a run, a check script, a decision record and a skill."""
import json
import os
import re
import shlex
import subprocess
import sys

from werk import kitfile, paths, runs, scaffold

TEMPLATES = scaffold.TEMPLATES
DECISIONS = os.path.join("_shared", "decisions")
# The plugin's own indexer: ws make never runs code from the workspace.
INDEXER = os.path.join(paths.PLUGIN_ROOT, "vendor", "icm-architect", "index.py")
PREFERENCES = os.path.join("_shared", "preferences.md")
DECISION_RE = r"^([0-9]{4})-"
STAGE_JOB = "not written yet."
RUNS_OFF_NEXT = 'move the old outputs to _archive and set "run_folders": true in _meta/workspace.json'


class MakeError(Exception):
    pass


class _NotUtf8(Exception):
    """A template at path that is not UTF-8 text."""

    def __init__(self, path):
        Exception.__init__(self, path)
        self.path = path


def template(ws, name):
    # type: (str, str) -> str
    """<ws>/_templates/<name> when it exists, else the plugin's."""
    own = os.path.join(ws, "_templates", name)
    return own if os.path.isfile(own) else os.path.join(TEMPLATES, name)


def _render(ws, template_name, **values):
    # type: (str, str, **str) -> str
    path = template(ws, template_name)
    try:
        with open(path, encoding="utf-8") as handle:
            return scaffold.fill(handle.read(), **values)
    except UnicodeDecodeError:
        raise _NotUtf8(path)


def _slug(text, kind):
    # type: (str, str) -> str
    slug = runs.slugify(text)
    if not slug:
        raise MakeError(paths.fail("No slug in %r" % text, "a %s name needs a letter or a digit" % kind,
                                   paths.command(["ws", "make", kind], "<a name with letters or digits>")))
    return slug


def _absent(path, shown, words):
    # type: (str, str, list) -> None
    """words: the make arguments before the name, such as ["check", "01_spec"]."""
    if os.path.lexists(path):
        raise MakeError(paths.fail("%s already exists" % shown, "ws make never replaces a file",
                                   paths.command(["ws", "make"] + words, "<another name>")))


def _write(path, text):
    # type: (str, str) -> None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _stage_numbers(ws):
    # type: (str) -> list
    found = []
    for rel in ("stages", "_archive", os.path.join("_archive", "stages")):
        folder = os.path.join(ws, rel)
        if os.path.isdir(folder):
            found += [int(name[:2]) for name in os.listdir(folder)
                      if runs.is_stage_name(name) and os.path.isdir(os.path.join(folder, name))]
    return found


def make_stage(ws, title):
    # type: (str, str) -> str
    slug = _slug(title, "stage")
    kit = paths.load_config(ws).get("kit", "")
    if kit and os.path.isdir(os.path.join(kitfile.folder(kit), "contracts")):
        raise MakeError(paths.fail("No new stage in a %s workspace" % kit,
                                   "the %s kit's stages are fixed" % kit,
                                   "put the work in one of its stages"))
    with paths.locked(ws, required=True):
        return _make_stage(ws, title, slug)


def _make_stage(ws, title, slug):
    # type: (str, str, str) -> tuple
    number = max(_stage_numbers(ws) or [0]) + 1
    if number > 99:
        raise MakeError(paths.fail("No stage number left", "stage numbers stop at 99 and are never reused",
                                   "merge stages by hand"))
    folder = "%02d_%s" % (number, slug)
    existing = runs.stages(ws)
    path = os.path.join(ws, "stages", folder, "CONTEXT.md")
    _absent(os.path.dirname(path), "stages/" + folder, ["stage"])
    run_folders = paths.load_config(ws).get("run_folders", True)
    _write(path, _render(ws, "stage-CONTEXT.md", folder=folder, title=title.strip(), job=STAGE_JOB,
                         **scaffold.stage_values(existing[-1] if existing else "", run_folders,
                                                 os.path.isfile(os.path.join(ws, PREFERENCES)))))
    return path, "Next: add one line for %s to CONTEXT.md" % folder


def make_run(ws, slug):
    # type: (str, str) -> str
    if not slug or slug != runs.slugify(slug):
        raise MakeError(paths.fail("%s is not a slug" % slug, "a run name is lower-case letters, digits and "
                                   "dashes", paths.command(["ws", "make", "run", runs.slugify(slug)])
                                   if runs.slugify(slug) else paths.command(["ws", "make", "run"], "<slug>")))
    if not paths.load_config(ws).get("run_folders", True):
        raise MakeError(paths.fail("Run folders are off", "this workspace keeps one output per stage",
                                   RUNS_OFF_NEXT))
    found = runs.stages(ws)
    if not found:
        raise MakeError(paths.fail("No stage here", "a run starts in the first stage", "ws make stage <name>"))
    folder = runs.run_folder(ws, found[0], slug)
    if os.path.lexists(folder):
        raise MakeError(paths.fail("A run named %s already exists" % slug, "ws make never replaces a run",
                                   paths.command(["ws", "make", "run"], "<another slug>")))
    _write(os.path.join(folder, ".gitkeep"), "")
    return folder


def make_check(ws, stage_arg, name):
    # type: (str, str, str) -> str
    try:
        stage = runs.find_stage(ws, stage_arg)
    except runs.RunError as error:
        raise MakeError(str(error))
    slug = _slug(name, "check")
    rel = "_tools/checks/%s/%s.py" % (stage, slug)
    path = os.path.join(ws, *rel.split("/"))
    _absent(path, rel, ["check", stage])
    _write(path, _render(ws, "check.py", stage=stage, name=name.strip(), slug=slug))
    return path


def _next_decision(folder):
    # type: (str) -> int
    names = os.listdir(folder) if os.path.isdir(folder) else []
    return max([int(m.group(1)) for m in (re.match(DECISION_RE, n) for n in names) if m] or [0]) + 1


def _index_failed(why, folder):
    # type: (str, str) -> str
    return paths.fail("The decision index was not built", why.rstrip("."),
                      paths.command(["python3", "-I", INDEXER, folder]))


def make_decision(ws, title):
    # type: (str, str) -> str
    slug = _slug(title, "decision")
    folder = os.path.join(ws, DECISIONS)
    title = title.strip()
    # The lock covers the number, the file and the index, so the index a run leaves is current.
    with paths.locked(ws, required=True):
        number = "%04d" % _next_decision(folder)
        path = os.path.join(folder, "%s-%s.md" % (number, slug))
        _absent(path, "_shared/decisions/%s-%s.md" % (number, slug), ["decision"])
        _write(path, _render(ws, "decision.md", number=number, title=title,
                             title_json=json.dumps(title, ensure_ascii=False)))
        try:
            result = subprocess.run([sys.executable, "-I", "-B", INDEXER, folder], cwd=ws,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except OSError as error:
            return path, _index_failed(str(error), folder)
    if result.returncode != 0:
        said = os.fsdecode(result.stdout).strip().splitlines()
        return path, _index_failed(said[-1] if said else "index.py exited %d" % result.returncode,
                                   folder)
    return path, None


def make_skill(ws, name):
    # type: (str, str) -> str
    slug = _slug(name, "skill")
    folder = os.path.join(paths.session_root(ws), ".claude", "skills", slug)
    _absent(folder, ".claude/skills/" + slug, ["skill"])
    path = os.path.join(folder, "SKILL.md")
    _write(path, _render(ws, "SKILL.md", name=slug))
    return path


def _nearest_folder(path):
    # type: (str) -> str
    """The nearest folder that exists above path."""
    folder = os.path.dirname(path)
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    return folder


def run(ws, kind, args):
    # type: (str, str, list) -> int
    makers = {"stage": make_stage, "run": make_run, "check": make_check,
              "decision": make_decision, "skill": make_skill}
    try:
        made = makers[kind](ws, *args)
    except MakeError as error:
        sys.stderr.write(str(error) + "\n")
        return 2
    except paths.LockError as error:
        sys.stderr.write(paths.fail("Could not lock the workspace", str(error),
                                    paths.command(["ws", "make", kind] + list(args))) + "\n")
        return 2
    except _NotUtf8 as error:
        sys.stderr.write(paths.fail("Could not create the %s" % kind,
                                    "%s is not UTF-8 text; save it as UTF-8 first" % error.path,
                                    paths.command(["ws", "make", kind] + list(args))) + "\n")
        return 1
    except OSError as error:
        path = os.fsdecode(error.filename or ws)
        why = error.strerror or str(error)
        sys.stderr.write(paths.fail("Could not create the %s" % kind, "%s: %s" % (path, why),
                                    "ls -la %s" % shlex.quote(_nearest_folder(path))) + "\n")
        return 1
    path, note = made if isinstance(made, tuple) else (made, None)
    print(os.path.relpath(path, paths.session_root(ws)).replace(os.sep, "/"))
    if kind == "decision" and note:
        sys.stderr.write(note + "\n")
        return 1
    if note:
        print(note)
    return 0
