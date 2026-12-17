"""ws new: build a workspace from a plan file, or adopt an icm-architect workspace."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from werk import VERSION, brief, kitfile, paths, runs
from werk.instruction import (BLOCK_MARK, CLAUDE_IMPORT, INSTRUCTION_FILES, ScaffoldError,
                              append_block, has_mark, instruction_case, planned_append)
from werk.plan import read_plan

TEMPLATES = os.path.join(paths.PLUGIN_ROOT, "templates")
VENDOR = os.path.join(paths.PLUGIN_ROOT, "vendor", "icm-architect")
NESTED = "werk"
META = "_meta"
NOT_CONTENT = (".DS_Store",)
GITIGNORE = ".gitignore"
IGNORE_MARK = b"# werk:start"
AGAIN_NEXT = "fix the cause, then run ws new again"
ADOPT_NEXT = "/werk:new, or icm-architect's Restructure mode for a folder with content"


def _join(base, rel):
    # type: (str, str) -> str
    return os.path.join(base, *rel.split("/"))


def _unique(items):
    # type: (list) -> list
    return list(dict.fromkeys(items))


# --- what is written -------------------------------------------------------

def fill(text, **values):
    # type: (str, **str) -> str
    """text with each {{key}} replaced by its value, in one pass: a value is plain text."""
    return re.sub(r"\{\{(\w+)\}\}", lambda match: values.get(match.group(1), match.group(0)), text)


def _template(template, **values):
    # type: (str, **str) -> str
    with open(os.path.join(TEMPLATES, template), encoding="utf-8") as handle:
        return fill(handle.read(), **values)


def stage_input(previous, run_folders=True):
    # type: (str, bool) -> str
    """The working input line of a stage: the brief for the first, else the previous output."""
    if not run_folders:
        return ("Working: `../%s/output/`" % previous) if previous else "Working: the person's brief"
    if not previous:
        return "Working (this run): the person's brief for this run"
    return "Working (this run): `../%s/output/<run>/`" % previous


def stage_values(previous, run_folders=True, preferences=True):
    # type: (str, bool, bool) -> dict
    """The layout values of stage-CONTEXT.md: run folders or one output per stage, and the
    preferences reference only when that file exists."""
    reference = ""
    if preferences:
        reference = "- Reference%s: `../../_shared/preferences.md`\n" % (" (every run)" if run_folders else "")
    return {"input": stage_input(previous, run_folders), "reference": reference,
            "output": "output/<run>/" if run_folders else "output/",
            "run": " <run>" if run_folders else ""}


def _vendor(name):
    # type: (str) -> bytes
    with open(os.path.join(VENDOR, name), "rb") as handle:
        return handle.read()


def stage_folders(plan):
    # type: (dict) -> list
    return ["%02d_%s" % (number, runs.slugify(stage["title"]))
            for number, stage in enumerate(plan["stages"], 1)]


def _job(stage):
    # type: (dict) -> str
    job = stage.get("job", "").strip() or stage["title"].strip()
    return job if job.endswith((".", "!", "?")) else job + "."


def config_json(kit, protected, run_folders):
    # type: (str, list, bool) -> bytes
    config = {"werk_schema": 1, "kit": kit, "created_with": VERSION,
              "run_folders": run_folders, "protected": protected}
    return (json.dumps(config, indent=2) + "\n").encode("utf-8")


def ignore_line(path):
    # type: (str) -> str
    """A .gitignore line that matches path and nothing else: anchored with a leading / and
    literal, with \\ * ? [ ] escaped, a leading # or ! escaped and trailing spaces kept."""
    text = "".join("\\" + char if char in "\\*?[]" else char for char in path)
    if text[:1] in ("#", "!"):
        text = "\\" + text
    kept = text.rstrip(" ")
    return "/" + kept + "\\ " * (len(text) - len(kept))


def ignore_block(kit, protected, prefix):
    # type: (dict, list, str) -> bytes
    entries = _unique(["NOW.md", "_meta/journal/"] + protected + list(kit.get("rendered", [])))
    lines = ["# werk:start"] + [ignore_line(prefix + entry) for entry in entries] + ["# werk:end"]
    return ("\n".join(lines) + "\n").encode("utf-8")


def protected_paths(kit, plan):
    # type: (dict, dict) -> list
    """The kit's protected paths, then the plan's, without repeats."""
    return _unique(list(kit.get("protected", [])) + list(plan.get("protected", [])))


def link_target(path):
    # type: (str) -> str
    """A Markdown link destination for path: %, #, < and > encoded, in angle brackets when it
    holds a space or a parenthesis."""
    for char, code in (("%", "%25"), ("#", "%23"), ("<", "%3C"), (">", "%3E")):
        path = path.replace(char, code)
    return "<%s>" % path if any(char in path for char in " ()") else path


def _sources(docs, to_repo):
    # type: (list, str) -> str
    if not docs:
        return ": the code, files or material the work is about."
    links = ["   - [%s](%s)" % (doc, link_target(to_repo + doc)) for doc in docs]
    return ": the code or material itself, and these docs:\n" + "\n".join(links)


def _setup_answers(answers):
    # type: (list) -> str
    lines = ["# Setup answers", ""]
    for item in answers:
        lines += ["## %s" % item["question"], item["answer"], ""]
    if not answers:
        lines += ["No setup questions were asked.", ""]
    return "\n".join(lines)


def checks_table(checks):
    # type: (list) -> str
    """The rows of the checks table, one per check, with each | in a command written \\|."""
    return "".join("| %s | `%s` |\n" % (check["name"], check["command"].replace("|", "\\|"))
                   for check in checks)


def agents_values(kit, shared):
    # type: (dict, list) -> dict
    """The kit's values of AGENTS.md: the run word, its hard rules as items 4 and 5, and its
    shared files as item 5 of "Where to look"."""
    rules = "".join("%d. %s\n" % (number, rule) for number, rule in enumerate(kit["hard_rules"], 4))
    refs = ""
    if shared:
        refs = "5. The kit's references: %s.\n" % ", ".join(
            "[%s](_shared/%s)" % (name, name) for name in sorted(shared))
    return {"run_word": kit["run_word"], "kit_rules": rules, "kit_refs": refs}


def render(plan, kit, nested):
    # type: (dict, dict, bool) -> dict
    """{path relative to the workspace: bytes} for every file but NOW.md."""
    name, purpose = plan["name"].strip(), plan.get("purpose", "").strip()
    folders = stage_folders(plan)
    protected = protected_paths(kit, plan)
    shared = kitfile.shared_files(kit["name"])
    files = {
        "AGENTS.md": _template("AGENTS.md", name=name, purpose=purpose, first_stage=folders[0],
                               sources=_sources(plan.get("existing_docs", []),
                                                "../" if nested else ""),
                               **agents_values(kit, shared)),
        "CONTEXT.md": _template("CONTEXT.md", name=name, purpose=purpose, stages="\n".join(
            "%d. [%s](stages/%s/CONTEXT.md): %s" % (number, folder, folder, _job(stage))
            for number, (folder, stage) in enumerate(zip(folders, plan["stages"]), 1))),
    }
    built_in = {"preferences.md": _template("preferences.md"), "werk.md": _template("werk.md"),
                "setup-answers.md": _setup_answers(plan.get("answers", []))}
    for shared_name in kitfile.BUILT_IN_SHARED:
        files["_shared/" + shared_name] = built_in[shared_name]
    for index, (folder, stage) in enumerate(zip(folders, plan["stages"])):
        values = dict(stage_values(folders[index - 1] if index else ""), folder=folder,
                      title=stage["title"].strip(), job=_job(stage))
        contract = kitfile.contract(kit["name"], folder)
        files["stages/%s/CONTEXT.md" % folder] = (
            _template("stage-CONTEXT.md", **values) if contract is None else fill(contract, **values))
    checks = checks_table(plan.get("checks", []))
    for shared_name in shared:
        with open(os.path.join(kitfile.folder(kit["name"]), "shared", shared_name), encoding="utf-8") as handle:
            rel = "_shared/" + shared_name
            if rel in files:
                raise ValueError("render would write %s twice" % rel)
            files[rel] = fill(handle.read(), name=name, purpose=purpose, checks=checks)
    if not nested:
        files["CLAUDE.md"] = CLAUDE_IMPORT
        files[GITIGNORE] = ignore_block(kit, protected, "")
    files = {rel: data if isinstance(data, bytes) else data.encode("utf-8")
             for rel, data in files.items()}
    files["_tools/links.py"] = _vendor("links.py")
    files["_tools/index.py"] = _vendor("index.py")
    for script in kitfile.tool_scripts(kit["name"]):
        rel = "_tools/" + script
        if rel in files:
            raise ValueError("render would write %s twice" % rel)
        with open(os.path.join(kitfile.folder(kit["name"]), "tools", script), "rb") as handle:
            files[rel] = handle.read()
    files["_meta/workspace.json"] = config_json(plan["kit"], protected, True)
    return files


# --- the developer's instruction file --------------------------------------

# --- refusals --------------------------------------------------------------

def _in_git_tree(folder):
    # type: (str) -> bool
    """A .git entry in folder or any folder above it."""
    while True:
        if os.path.lexists(os.path.join(folder, ".git")):
            return True
        parent = os.path.dirname(folder)
        if parent == folder:
            return False
        folder = parent


def _git(repo, args):
    """The finished git process, or None when git is not installed."""
    try:
        return subprocess.run(["git"] + args, cwd=repo, capture_output=True)
    except OSError:
        return None


def _git_unread(result):
    # type: (object) -> str
    if result is None:
        why = "git is not installed"
    else:
        said = os.fsdecode(result.stderr).strip().splitlines()
        why = said[0].rstrip(".") if said else "git exited %d" % result.returncode
    return paths.fail("Could not read the git status", why, "git status")


def _git_refusal(repo, rels):
    # type: (str, list) -> object
    """Why the files in rels block ws new in a git work tree, or None. Git decides what a work
    tree is (GIT_DIR and GIT_WORK_TREE included); when it cannot say, a .git entry up the tree
    means a work tree whose state cannot be read."""
    probe = _git(repo, ["rev-parse", "--is-inside-work-tree"])
    if probe is None or probe.returncode != 0 or probe.stdout.strip() != b"true":
        return _git_unread(probe) if _in_git_tree(repo) else None
    status = _git(repo, ["status", "--porcelain", "--"] + rels)
    if status is None or status.returncode != 0:
        return _git_unread(status)
    dirty = [line[3:] for line in os.fsdecode(status.stdout).splitlines() if line]
    if dirty:
        return paths.fail("Uncommitted changes in %s" % ", ".join(dirty),
                          "Werk appends to these files and its change should stand on its own",
                          "commit or stash them, then run ws new again")
    return None


def refusal(folder, nested):
    # type: (str, bool) -> object
    """The reason ws new must not write into folder, or None."""
    if not os.path.isdir(folder):
        return paths.fail("No folder at %s" % folder, "ws new writes into a folder that exists",
                          "create the folder, then run ws new again")
    found = paths.find_workspace(folder)
    if found is not None:
        return paths.fail("A workspace already exists here", "%s holds _meta/workspace.json" % found,
                          "ws doctor")
    if os.path.lexists(os.path.join(folder, NESTED)):
        return paths.fail("A folder named werk already exists",
                          "Werk puts its workspace in werk/ and uses no other name",
                          "move or rename werk/, then run ws new again")
    if not nested:
        content = sorted(n for n in os.listdir(folder) if n not in NOT_CONTENT)
        if content:
            shown = ", ".join(content[:5]) + (" and %d more" % (len(content) - 5) if content[5:] else "")
            return paths.fail("The folder is not empty: %s" % shown,
                              "it is not a code repository, so the workspace would sit among its files",
                              paths.command(["ws", "new"], "<plan file>", "--dir", "<an empty folder>"))
        return None
    if has_mark(os.path.join(folder, GITIGNORE), IGNORE_MARK):
        return paths.fail(".gitignore already holds a Werk block", "# werk:start is in it",
                          "remove that block, then run ws new again")
    for rel in INSTRUCTION_FILES:
        if has_mark(_join(folder, rel), BLOCK_MARK):
            return paths.fail("%s already holds a Werk block" % rel, "<!-- werk:start --> is in it",
                              "remove that block, then run ws new again")
    return _git_refusal(folder, list(INSTRUCTION_FILES) + [GITIGNORE])


# --- writing ---------------------------------------------------------------

class InTheWay(ScaffoldError):
    """Entries that already exist where the staged tree would go."""

    def __init__(self, names):
        ScaffoldError.__init__(self, "already there: %s" % ", ".join(names))
        self.names = names


def _raise(error):
    raise error


def _identity_of(info):
    # type: (os.stat_result) -> tuple
    """What identifies a path this run made. A folder: (device, inode); a folder's times change
    as entries come and go, and a folder is only ever removed with rmdir, which cannot remove
    content. A file: (device, inode, size, modification time in ns), because a file system may
    give a deleted file's inode number to the next new file at once (Linux ext4 does)."""
    if stat.S_ISDIR(info.st_mode):
        return (info.st_dev, info.st_ino)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def _node(info):
    # type: (os.stat_result) -> list
    return [_identity_of(info), {} if stat.S_ISDIR(info.st_mode) else None]


def _manifest(source):
    # type: (str) -> tuple
    """The identity tree of source, read with lstat once every staged file is complete and
    before anything is placed: a node is (identity, {name: node} for a folder or None for a
    file). A folder that cannot be listed raises, so the build stops before anything is placed.
    Placing keeps every part of a file's identity: os.rename and os.link move no data and
    change no modification time."""
    def node(path):
        return _node(os.lstat(path))

    root = node(source)
    if root[1] is None:
        return root
    for here, dirs, names in os.walk(source, onerror=_raise):
        rel = os.path.relpath(here, source)
        parent = root
        for part in ([] if rel == os.curdir else rel.split(os.sep)):
            parent = parent[1][part]
        for name in dirs + names:
            parent[1][name] = node(os.path.join(here, name))
    return root


def _place_file(source, destination, placed, name, identity):
    # type: (str, str, list, str, tuple) -> None
    try:
        os.link(source, destination)
    except FileExistsError:
        raise
    except OSError:  # no links on this file system: an exclusive create, moded by descriptor
        mode = os.stat(source).st_mode & 0o7777
        with open(source, "rb") as handle:
            data = memoryview(handle.read())
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), mode)
        tree = _node(os.fstat(fd))
        placed.append((name, tree))
        try:
            while data:
                data = data[os.write(fd, data):]
            if hasattr(os, "fchmod"):
                os.fchmod(fd, mode)
        finally:
            try:  # from the descriptor, after the last write: what this run left, even half written
                tree[0] = _identity_of(os.fstat(fd))
            finally:
                os.close(fd)
        return
    placed.append((name, identity))
    os.unlink(source)
    # Fully in place: read it again, but keep it only while it is still the staged file.
    try:
        info = os.lstat(destination)
    except OSError:
        return
    if _identity_of(info)[:2] == identity[0][:2]:
        identity[0] = _identity_of(info)


# Placing (task-7-placing-contract.md): the staged tree sits beside the target, under the lock.
# The identity of every staged file and folder is read first; a listing error stops the build.
# Every destination is checked; one that exists is a refusal and nothing is placed.
# Each top-level entry then takes one atomic step that cannot replace data: os.rename for a
# folder, os.link for a file (an O_EXCL create and fchmod without links); _meta goes last.
# An error removes only what this run placed, by identity, in reverse order; a kill can leave
# entries behind.
def _place_all(staging, folder, placed):
    # type: (str, str, list) -> None
    """Place each entry of staging into folder. Every entry placed is recorded in placed as
    (name, its identity tree)."""
    entries = sorted(os.listdir(staging), key=lambda name: (name == META, name))
    trees = {name: _manifest(os.path.join(staging, name)) for name in entries}
    in_the_way = [name for name in entries if os.path.lexists(os.path.join(folder, name))]
    if in_the_way:
        raise InTheWay(in_the_way)
    for name in entries:
        source, destination = os.path.join(staging, name), os.path.join(folder, name)
        try:
            if trees[name][1] is not None:
                os.rename(source, destination)
                placed.append((name, trees[name]))
            else:
                _place_file(source, destination, placed, name, trees[name])
        except OSError:
            mine = [entry for entry, _ in placed]
            if name not in mine and os.path.lexists(destination):
                raise ScaffoldError("%s appeared while ws new ran" % destination)
            raise


_NO_FOLLOW_DIR = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
_USE_DIR_FD = (
    os.name != "nt"
    and os.open in os.supports_dir_fd
    and os.stat in os.supports_dir_fd
    and os.unlink in os.supports_dir_fd
    and os.rmdir in os.supports_dir_fd
)


def _same(info, tree):
    # type: (os.stat_result, list) -> bool
    """info shows the path this run recorded as tree: the one identity check of rollback."""
    return stat.S_ISDIR(info.st_mode) == (tree[1] is not None) and _identity_of(info) == tree[0]


def _still(parent_fd, name, tree):
    # type: (int, str, list) -> bool
    """lstat of name in the folder parent_fd still shows what this run recorded."""
    try:
        info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except OSError:
        return False
    return _same(info, tree)


def _still_path(path, tree):
    # type: (str, list) -> bool
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return _same(info, tree)


def _remove_path(path, tree):
    # type: (str, list) -> None
    """Fallback for platforms without dir_fd / O_DIRECTORY (Windows)."""
    if not _still_path(path, tree):
        return
    if tree[1] is None:
        try:
            if _still_path(path, tree):
                os.unlink(path)
        except OSError:
            pass
        return
    for child in sorted(tree[1], reverse=True):
        _remove_path(os.path.join(path, child), tree[1][child])
    try:
        if _still_path(path, tree):
            os.rmdir(path)
    except OSError:
        pass


def _remove(parent_fd, name, tree):
    # type: (int, str, list) -> None
    """Remove name in the folder parent_fd only while lstat shows the identity this run recorded,
    checked again right before each unlink and rmdir. Never follows a link; a folder that still
    holds something stays."""
    if not _still(parent_fd, name, tree):
        return  # not what this run placed: leave it
    if tree[1] is None:
        try:
            if _still(parent_fd, name, tree):
                os.unlink(name, dir_fd=parent_fd)
        except OSError:
            pass
        return
    try:
        fd = os.open(name, _NO_FOLLOW_DIR, dir_fd=parent_fd)
    except OSError:
        return
    try:
        if not _same(os.fstat(fd), tree):
            return
        for child in sorted(tree[1], reverse=True):
            _remove(fd, child, tree[1][child])
    finally:
        os.close(fd)
    try:
        if _still(parent_fd, name, tree):  # the folder may have been swapped while it was walked
            os.rmdir(name, dir_fd=parent_fd)
    except OSError:
        pass


def _undo(folder, created, appended, placed):
    # type: (str, list, list, list) -> list
    """Undo this run, by identity and bytes. Returns the files whose appended block is left."""
    left = []
    for path, before, added in reversed(appended):
        try:
            with open(path, "r+b") as handle:
                now = handle.read()
                if now == before + added:
                    handle.truncate(len(before))
                elif now != before:
                    left.append(path)
        except OSError:
            left.append(path)
    for path, tree, data in reversed(created):
        # data None: a folder, or a file this run created exclusively and owns whatever it holds
        try:
            if data is not None:
                with open(path, "rb") as handle:
                    if handle.read() != data:
                        left.append(path)
                        continue
            if not _USE_DIR_FD:
                _remove_path(path, tree)
                continue
            fd = os.open(os.path.dirname(path), _NO_FOLLOW_DIR)
        except OSError:
            continue
        try:
            _remove(fd, os.path.basename(path), tree)
        finally:
            os.close(fd)
    if not _USE_DIR_FD:
        for name, tree in reversed(placed):
            _remove_path(os.path.join(folder, name), tree)
        return left
    try:
        fd = os.open(folder, _NO_FOLLOW_DIR)
    except OSError:
        return left
    try:
        for name, tree in reversed(placed):
            _remove(fd, name, tree)
    finally:
        os.close(fd)
    return left


def _create(path, data):
    # type: (str, bytes) -> list
    """Create path exclusively and write data. Returns its identity node, read from the
    descriptor after the last write (or the failed one), so it is this run's file as it was left:
    a file swapped in at the path is never taken for it, and a half-written file of this run is
    still recognised. On an error the node is in the exception as .node."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)
    node = _node(os.fstat(fd))
    try:
        with os.fdopen(fd, "wb", buffering=0, closefd=False) as handle:
            view = memoryview(data)
            while view:
                view = view[handle.write(view):]
        os.fsync(fd)
    except BaseException as error:
        try:
            node[0] = _identity_of(os.fstat(fd))
        finally:
            os.close(fd)
        error.node = node
        raise
    node[0] = _identity_of(os.fstat(fd))
    os.close(fd)
    return node


def commit(folder, tree, workspace, edits, create_only=()):
    # type: (str, dict, str, list, tuple) -> None
    """Build tree (paths relative to folder) in a staging folder beside the workspace, write NOW.md
    into it, place each top-level entry into folder, then create or append each of edits (a path
    in create_only is only ever created). Placing never replaces an existing entry. On any error,
    remove only what this run placed or created, and cut an appended file back only while it
    still ends with this run's block; the staging folder is removed on every path out."""
    created, appended, placed = [], [], []
    beside = folder if workspace else os.path.dirname(folder)
    staging = tempfile.mkdtemp(prefix=".werk-new-", dir=beside) if tree else None
    try:
        if staging is not None:
            for rel, data in tree.items():
                path = _join(staging, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as handle:
                    handle.write(data)
            brief.write_now(_join(staging, workspace) if workspace else staging)
            _place_all(staging, folder, placed)
        for rel, data in edits:
            path = _join(folder, rel)
            if rel not in create_only and os.path.exists(path):
                planned = planned_append(path, data)
                appended.append((path,) + planned)  # recorded first: an error in the append is undone
                append_block(path, data, planned)
                continue
            if not os.path.isdir(os.path.dirname(path)):
                os.mkdir(os.path.dirname(path))
                created.append((os.path.dirname(path), _node(os.lstat(os.path.dirname(path))), None))
            # A create-only file (workspace.json) is this run's alone: removed on failure while
            # its identity holds, even half written. Other created files also need their bytes.
            expected = None if rel in create_only else data
            try:
                node = _create(path, data)
            except BaseException as error:
                if getattr(error, "node", None) is not None:
                    created.append((path, error.node, expected))
                raise
            created.append((path, node, expected))
    except BaseException as error:
        left = _undo(folder, created, appended, placed)
        if left and isinstance(error, Exception):
            raise ScaffoldError("%s: %s. The Werk block was left in %s, which changed meanwhile: "
                                "remove it by hand" % (type(error).__name__, error, ", ".join(left)))
        raise
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)


def _report(paths_written):
    # type: (list) -> int
    for rel in sorted(paths_written):
        print(rel)
    print("Next: ws doctor")
    return 0


def _failed(error):
    # type: (Exception) -> int
    sys.stderr.write(paths.fail("The workspace was not written", "%s: %s" % (type(error).__name__, error),
                                AGAIN_NEXT) + "\n")
    return 1


def _unreadable(error):
    # type: (OSError) -> str
    return paths.fail("Could not read %s" % (error.filename or "a file"), error.strerror or str(error),
                      "make it readable, then run ws new again")


def _refuse(*messages):
    # type: (*str) -> int
    for message in messages:
        sys.stderr.write(message + "\n")
    return 2


def _print_edits(folder, edits):
    # type: (str, list) -> None
    for rel, data in edits:
        verb = "Append to" if os.path.exists(_join(folder, rel)) else "Create"
        print("%s %s:" % (verb, rel))
        for line in data.decode("utf-8").splitlines():
            print("  " + line)

def new(plan_path, folder, dry_run):
    # type: (str, str, bool) -> int
    nested = paths.is_code_repository(folder)
    plan, problems = read_plan(plan_path, folder)
    if problems:
        return _refuse(*problems)
    with paths.locked(folder):
        return _build(plan, folder, nested, dry_run)


def _build(plan, folder, nested, dry_run):
    # type: (dict, str, bool, bool) -> int
    """Check, then write; the caller holds the folder's lock."""
    try:
        reason = refusal(folder, nested)
        case, blocks = instruction_case(folder) if nested and not reason else ("", [])
    except OSError as error:
        reason = _unreadable(error)
    if reason:
        return _refuse(reason)
    try:
        kit = kitfile.load(plan["kit"])
    except paths.KitError as error:
        return _refuse(str(error))
    prefix = NESTED + "/" if nested else ""
    tree = {prefix + rel: data for rel, data in render(plan, kit, nested).items()}
    edits = []
    if nested:
        edits = [(GITIGNORE, ignore_block(kit, protected_paths(kit, plan), prefix))]
        edits += [(rel, text.encode("utf-8")) for rel, text in blocks]
    written = list(tree) + [prefix + brief.NOW_FILE] + [rel for rel, _ in edits]
    if dry_run:
        print("Would create (%s layout):" % ("nested" if nested else "root"))
        for rel in sorted(set(written) - {rel for rel, _ in edits}):
            print("  " + rel)
        if nested:
            print("Instruction file case: %s" % case)
        _print_edits(folder, edits)
        return 0
    try:
        commit(folder, tree, NESTED if nested else "", edits)
    except InTheWay as error:
        return _refuse(paths.fail("Already in %s: %s" % (folder, ", ".join(error.names)),
                                  "ws new never replaces an existing entry",
                                  "move them away, then run ws new again"))
    except (OSError, ScaffoldError) as error:
        return _failed(error)
    return _report(written)


def adopt(folder, dry_run):
    # type: (str, bool) -> int
    """Turn an icm-architect workspace into a Werk one: workspace.json and the ignore block.
    It runs under the same best-effort lock as a build; workspace.json is only ever created."""
    with paths.locked(folder):
        return _adopt(folder, dry_run)


def _adopt(folder, dry_run):
    # type: (str, bool) -> int
    if os.path.isfile(os.path.join(folder, paths.CONFIG)):
        return _refuse(paths.fail("This folder is already a workspace",
                                  "it holds _meta/workspace.json", "ws doctor"))
    stages = [name for name in runs.stages(folder)
              if os.path.isfile(os.path.join(folder, "stages", name, "CONTEXT.md"))]
    if not stages:
        return _refuse(paths.fail("No icm-architect workspace here",
                                  "there is no stages/NN_name/ folder holding CONTEXT.md", ADOPT_NEXT))
    try:
        marked = has_mark(os.path.join(folder, GITIGNORE), IGNORE_MARK)
    except OSError as error:
        return _refuse(paths.fail("Could not read %s" % (error.filename or ".gitignore"),
                                  error.strerror or str(error), ADOPT_NEXT))
    if marked:
        return _refuse(paths.fail(".gitignore already holds a Werk block", "# werk:start is in it",
                                  ADOPT_NEXT))
    try:
        kit = kitfile.load("blank")
    except paths.KitError as error:
        return _refuse(str(error))
    protected = list(kit.get("protected", []))
    edits = [("_meta/workspace.json", config_json("blank", protected, False)),
             (GITIGNORE, ignore_block(kit, protected, ""))]
    if dry_run:
        _print_edits(folder, edits)
        return 0
    try:
        commit(folder, {}, "", edits, create_only=("_meta/workspace.json",))
    except (OSError, ScaffoldError) as error:
        return _failed(error)
    return _report([rel for rel, _ in edits])


def run(plan_path, folder, dry_run, adopting):
    # type: (object, str, bool, bool) -> int
    folder = os.path.realpath(folder)
    if adopting:
        return adopt(folder, dry_run)
    if plan_path is None:
        return _refuse(paths.fail("No plan file given", "ws new builds a workspace from a plan file",
                                  "/werk:new, which writes the plan and runs ws new <plan file>"))
    return new(plan_path, folder, dry_run)
