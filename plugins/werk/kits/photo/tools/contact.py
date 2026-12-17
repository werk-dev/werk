#!/usr/bin/env python3
"""Lay pictures out on one plain HTML contact sheet, each with its id and caption, so the person reviews by eye.

    python3 -I _tools/contact.py LIST OUT [--title TEXT]

Run it from the workspace folder. LIST holds one picture per line, id, picture and caption split by tabs;
the picture is a path from the workspace folder, empty for none. A line starting # goes into the page as
an HTML comment, in order. OUT ends .html and is never written over; the same LIST gives the same bytes.
Exits 0 with "<out>: <n> pictures", 1 on a failure, told on stderr. Standard library only, so the copy
in _tools/ works on its own. The same file serves the video and the photo kit.
"""
import contextlib
import html
import json
import os

def _same_root(root, path):
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False
import re
import shutil
import signal
import sys
import tempfile
import urllib.parse

USAGE = "python3 -I _tools/contact.py LIST OUT [--title TEXT]"
SESSION = re.compile(r"[a-z]+-([0-9]+)-[A-Za-z0-9_]+")
SIGNALS = {sig for name in ("SIGTERM", "SIGHUP") for sig in (getattr(signal, name, None),) if sig is not None}


def _block_signals(block):
    if hasattr(signal, "pthread_sigmask"):
        signal.pthread_sigmask(signal.SIG_BLOCK if block else signal.SIG_UNBLOCK, SIGNALS)


def _rmtree(path):
    if not os.path.exists(path):
        return
    def _clear(func, target, _exc):
        try:
            os.chmod(target, 0o600)
            func(target)
        except OSError:
            pass
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_clear)
    else:
        shutil.rmtree(path, onerror=_clear)
TITLE = "Contact sheet"
COMMENT = "#"
STYLE = ("body{font-family:system-ui,sans-serif;margin:24px;background:#f4f4f4;color:#111}"
         ".grid{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start}"
         "figure{margin:0;width:320px}figcaption{margin-top:6px;overflow-wrap:anywhere}"
         "img{display:block;width:100%;height:auto;border:1px solid #ccc;background:#fff}"
         "p{box-sizing:border-box;margin:0;padding:48px 0;text-align:center;border:1px dashed #999}")


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>"."""

    def __init__(self, what, why, next_step):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))


def workspace(tool):
    """The folder above this script's own; refuses unless it holds _meta/workspace.json."""
    ws = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isfile(os.path.join(ws, "_meta", "workspace.json")):
        raise Refusal("%s runs only inside a workspace" % tool, "%s holds no _meta/workspace.json" % ws,
                      "run the workspace's copy in _tools/")
    return ws


def refuse_passed(ws, stage, run):
    """Refuse a stage run folder whose check.md line 1 is exactly pass: the guard cannot see script writes.
    A check.md that is there but cannot be read counts as locked."""
    try:
        with open(os.path.join(ws, "stages", stage, "output", run, "check.md"), "rb") as handle:
            first = handle.readline()
    except FileNotFoundError:
        return
    except OSError as error:
        raise Refusal("%s of %s may have passed" % (stage, run),
                      "its check.md cannot be read (%s), so the stage counts as locked" % error.strerror,
                      "ws check %s %s --reopen '<words>'" % (stage, run))
    first = first[:-2] if first.endswith(b"\r\n") else first[:-1] if first.endswith(b"\n") else first
    try:
        first.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal("%s of %s may have passed" % (stage, run),
                      "line 1 of its check.md is not UTF-8 text, so the stage counts as locked",
                      "ws check %s %s --reopen '<words>'" % (stage, run))
    if first == b"pass":
        raise Refusal("%s of %s has passed" % (stage, run), "a passed stage is locked",
                      "ws check %s %s --reopen '<words>'" % (stage, run))


def protected_roots(ws):
    """(name, os.stat of its real path) of each entry of the protected list in _meta/workspace.json that exists."""
    try:
        with open(os.path.join(ws, "_meta", "workspace.json"), encoding="utf-8") as handle:
            names = json.load(handle).get("protected") or []
    except (OSError, ValueError, AttributeError):
        names = []
    roots = []
    for name in names:
        if isinstance(name, str) and name:
            try:
                roots.append((name.rstrip("/"), os.stat(os.path.realpath(os.path.join(ws, name)))))
            except OSError:
                pass
    return roots


def refuse_protected(ws, folder, shown, tool):
    """Refuse folder when it, or one of its parent folders, is by identity (os.path.samestat) a protected
    folder of the workspace, so a link, or a path spelled in other capitals, is still found."""
    roots = protected_roots(ws)
    path = os.path.realpath(folder)
    while roots:
        try:
            here = os.stat(path)
        except OSError:
            here = None
        for name, root in roots:
            if here is not None and os.path.samestat(root, here):
                raise Refusal("%s is inside %s/" % (shown, name),
                              "it resolves to %s, in a protected folder, and %s never writes there"
                              % (os.path.realpath(folder), tool), "remove the link and run this again")
        parent = os.path.dirname(path)
        if parent == path:
            return
        path = parent


def scratch_folder(ws, tool):
    """<ws>/_scratch, refused when it resolves into a protected folder or outside the workspace (a link
    elsewhere)."""
    scratch = os.path.join(ws, "_scratch")
    refuse_protected(ws, scratch, "_scratch/", tool)
    real, where = os.path.realpath(ws), os.path.realpath(scratch)
    if not _same_root(real, where):
        raise Refusal("_scratch/ is outside the workspace",
                      "it resolves to %s, and %s keeps its short-lived files in the workspace" % (where, tool),
                      "remove the link _scratch and run this again")
    return scratch


def alive(pid):
    """True unless no process has this pid."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == 259
            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def sweep(scratch):
    """Remove the folders <tool>-<pid>-<random> in scratch whose process is gone."""
    for name in os.listdir(scratch):
        match = SESSION.fullmatch(name)
        path = os.path.join(scratch, name)
        if match and os.path.isdir(path) and not os.path.islink(path) and not alive(int(match.group(1))):
            _rmtree(path)


@contextlib.contextmanager
def session(ws, tool):
    """A fresh folder _scratch/<tool>-<pid>-<random>/ for this run's trial files, removed on the way out,
    also on SIGTERM and SIGHUP (main turns them into Stopped). Folders of dead runs go first."""
    scratch = scratch_folder(ws, tool + ".py")
    os.makedirs(scratch, exist_ok=True)
    sweep(scratch)
    folder = tempfile.mkdtemp(prefix="%s-%d-" % (tool, os.getpid()), dir=scratch)
    try:
        yield folder
    finally:
        _block_signals(True)
        try:
            _rmtree(folder)
            if os.path.exists(folder):
                print("Also: %s was not removed. Why: a file in it could not be deleted. Next: remove it yourself"
                      % folder, file=sys.stderr)
        finally:
            _block_signals(False)


class Stopped(BaseException):
    """SIGTERM or SIGHUP arrived; raised so that every finally block runs."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


def stop(signum, frame):
    raise Stopped(signum)



def read_list(path):
    # type: (str) -> list
    """(id, picture, caption) per line of LIST, blank lines left out; a line starting # is ("#", "", <its text>)."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        raise Refusal("The list is missing", "no file at %s" % path, "run frames.py or thumbs.py first")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or "\x00" in text:
        raise Refusal("The list is not text", "the first bytes of %s are not UTF-8 text" % path,
                      "make the list again with frames.py or thumbs.py")
    items = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if line.startswith(COMMENT):
            items.append((COMMENT, "", line[len(COMMENT):].strip()))
            continue
        fields = line.split("\t")
        if len(fields) != 3 or not fields[0].strip() or fields[0] != fields[0].strip():
            raise Refusal("Line %d of %s is not id, picture and caption split by tabs" % (number, path),
                          "contact.py reads three fields a line", "make the list again with frames.py or thumbs.py")
        items.append(tuple(fields))
    return items


def refuse_outside(ws, listing, items):
    """Refuse a picture path that is absolute or leaves the workspace folder, as written or once resolved."""
    real = os.path.realpath(ws)
    for number, (ident, picture, _) in enumerate(items, 1):
        if ident == COMMENT or not picture:
            continue
        where = os.path.realpath(os.path.join(real, picture))
        if (os.path.isabs(picture) or os.path.normpath(picture).split(os.sep)[0] == os.pardir
                or not _same_root(real, where)):
            raise Refusal("Line %d of %s names the picture %s, outside the workspace folder"
                          % (number, listing, picture),
                          "a picture is a path from the workspace folder, inside it",
                          "make the list again with frames.py or thumbs.py")


def comment(text):
    """text as the inside of an HTML comment: no -- in it and no - at its end."""
    while "--" in text:
        text = text.replace("--", "- -")
    return "<!-- %s -->" % (text + " " if text.endswith("-") else text)


def render(items, out, ws, title):
    # type: (list, str, str, str) -> str
    """The page: the comments and one <figure id> per picture, in order; a picture's src is relative to
    the folder of out (already resolved). No date and no absolute path, so the same items give the same bytes."""
    base = os.path.dirname(out)
    lines = ["<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
             "<title>%s</title>" % html.escape(title), "<style>%s</style>" % STYLE, "</head>", "<body>",
             "<h1>%s</h1>" % html.escape(title), '<div class="grid">']
    for ident, picture, text in items:
        if ident == COMMENT:
            lines.append(comment(text))
            continue
        lines.append('<figure id="%s">' % html.escape(ident, quote=True))
        if picture:
            path = os.path.relpath(os.path.join(os.path.realpath(ws), picture), base)
            source = html.escape(urllib.parse.quote(path.replace(os.sep, "/")), quote=True)
            lines.append('<img loading="lazy" src="%s" alt="%s">' % (source, html.escape(ident, quote=True)))
        else:
            lines.append("<p>no preview</p>")
        lines.append("<figcaption>%s</figcaption>" % html.escape("%s: %s" % (ident, text) if text else ident))
        lines.append("</figure>")
    lines += ["</div>", "</body>", "</html>"]
    return "\n".join(lines) + "\n"


def arguments(argv):
    """(list, out, title) from the command line."""
    args = list(argv)
    title = TITLE
    if "--title" in args:
        at = args.index("--title")
        if at + 1 >= len(args) or not args[at + 1].strip():
            raise Refusal("--title needs a text", "nothing follows it", USAGE)
        title = args[at + 1]
        del args[at:at + 2]
    if len(args) != 2:
        raise Refusal("contact.py needs LIST OUT", "it got %d arguments" % len(args), USAGE)
    return args[0], args[1], title


def real_out(out):
    """OUT with its folder resolved step-by-step (no text clean-up before checking each folder or
    resolving links), so missing/.. is refused and linked/.. resolves the link first on every OS."""
    given = os.path.dirname(out) or "."
    if os.name == "nt":
        drive, rest = os.path.splitdrive(given)
        if drive or rest.startswith(("/", "\\")):
            cur = os.path.realpath(drive + os.sep) if drive else os.path.realpath(os.sep)
            parts = [p for p in rest.replace("\\", "/").split("/") if p]
        else:
            cur = os.path.realpath(".")
            parts = [p for p in given.replace("\\", "/").split("/") if p]
        for part in parts:
            if part == ".":
                continue
            if part == "..":
                cur = os.path.dirname(cur)
                continue
            nxt = os.path.join(cur, part)
            if not os.path.isdir(nxt):
                raise Refusal("%s is missing" % given.replace("\\", "/"),
                              "contact.py writes into a folder that exists, as OUT names it",
                              "run frames.py or thumbs.py first, or name an existing folder")
            cur = os.path.realpath(nxt)
        return os.path.join(cur, os.path.basename(out))
    return os.path.join(os.path.realpath(given), os.path.basename(out))


def out_place(ws, out, where):
    """Refuse an OUT (resolved: where) in a protected folder, outside the workspace, in a missing folder, or in
    a passed stage's run folder."""
    refuse_protected(ws, os.path.dirname(where), "OUT", "contact.py")
    real = os.path.realpath(ws)
    if not _same_root(real, where):
        raise Refusal("OUT is outside the workspace", "%s is not in %s" % (out, ws),
                      "write the sheet into the run folder")
    if not os.path.isdir(os.path.dirname(where)):
        raise Refusal("The folder of %s is missing" % out, "contact.py writes into a run folder that exists",
                      "run frames.py or thumbs.py first")
    parts = os.path.relpath(where, real).split(os.sep)
    if len(parts) >= 5 and parts[0] == "stages" and parts[2] == "output":
        refuse_passed(ws, parts[1], parts[3])


def write_new(folder, where, out, data):
    """Write data in folder and link it to where (OUT resolved), so out only ever appears complete and is never written over."""
    temporary = os.path.join(folder, "sheet.html")
    with open(temporary, "wb") as handle:
        handle.write(data)
    try:
        os.link(temporary, where)
    except FileExistsError:
        raise Refusal("%s is already there" % out, "contact.py never writes over a sheet",
                      "move the old sheet to _archive/ first")


def contact(argv):
    ws = workspace("contact.py")
    listing, out, title = arguments(argv)
    if not out.endswith(".html") or os.path.basename(out) == ".html":
        raise Refusal("The out name is wrong", "%s does not end in .html" % out, "name it sheet.html")
    shown_out = out.replace("\\", "/")
    given = os.path.dirname(out) or "."
    if not os.path.isdir(given):
        raise Refusal("%s is missing" % given.replace("\\", "/"),
                      "contact.py writes into a folder that exists, as OUT names it",
                      "run frames.py or thumbs.py first, or name an existing folder")
    where = real_out(out)
    if os.path.lexists(where):
        raise Refusal("%s is already there" % shown_out, "contact.py never writes over a sheet",
                      "move the old sheet to _archive/ first")
    out_place(ws, shown_out, where)
    items = read_list(listing)
    refuse_outside(ws, listing, items)
    pictures = [item[0] for item in items if item[0] != COMMENT]
    if not pictures:
        raise Refusal("The list is empty", "%s names no picture" % listing, "run frames.py or thumbs.py first")
    for ident in pictures:
        if pictures.count(ident) > 1:
            raise Refusal("%s appears twice in %s" % (ident, listing), "an id names one picture",
                          "make the list again with frames.py or thumbs.py")
    with session(ws, "contact") as folder:
        write_new(folder, where, shown_out, render(items, where, ws, title).encode("utf-8"))
    print("%s: %d pictures" % (shown_out, len(pictures)))
    return 0


def main():
    for each in SIGNALS:
        signal.signal(each, stop)
    try:
        return contact(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except Stopped as stopped:
        print("contact.py was stopped. Why: it got signal %d. Next: run it again" % stopped.signum, file=sys.stderr)
        return 128 + stopped.signum
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
