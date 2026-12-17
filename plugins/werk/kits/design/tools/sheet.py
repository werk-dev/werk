#!/usr/bin/env python3
"""Lay the drafts of a run side by side on one plain HTML sheet, so the person picks one by eye.

    python3 -I _tools/sheet.py DRAFTS OUT

Run it from the workspace folder. DRAFTS holds <draft>.html files and their screenshots
<draft>-<width>.png, else <draft>-<width>-pasted.png, .jpg or .jpeg. OUT ends .html and is never
written over. The same input gives the same bytes. Exits 0 with "<out>: <n> drafts", 1 on a failure,
told on stderr. Standard library only, so the copy in _tools/ works on its own.
"""
import html
import os
import re
import sys
import tempfile
import urllib.parse

WIDTHS = (390, 1280)
PASTED = (".png", ".jpg", ".jpeg")
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
STAGE = re.compile(r"[0-9][0-9][_-][a-z0-9][a-z0-9_-]*")  # as ws reads stage folders
USAGE = "python3 -I _tools/sheet.py DRAFTS OUT"
STYLE = ("body{font-family:system-ui,sans-serif;margin:24px;background:#f4f4f4;color:#111}"
         ".row{display:flex;gap:24px;align-items:flex-start}"
         "figure{margin:0}figcaption{font-weight:600;margin-bottom:8px;overflow-wrap:anywhere}"
         "img{display:block;width:100%;height:auto;box-sizing:border-box;border:1px solid #ccc;background:#fff}"
         ".gap{box-sizing:border-box;width:100%;margin:0;padding:8px 0;border:0;"
         "border-top:1px dashed #999;border-bottom:1px dashed #999;overflow-wrap:anywhere}")


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>"."""

    def __init__(self, what, why, next_step):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))


def drafts(folder):
    # type: (str) -> list
    """Sorted slugs of the <slug>.html files in folder."""
    return sorted(name[:-len(".html")] for name in os.listdir(folder)
                  if name.endswith(".html") and SLUG.fullmatch(name[:-len(".html")])
                  and os.path.isfile(os.path.join(folder, name)))


def screenshot(folder, slug, width):
    """The file name of the draft's screenshot at width: the shot, else a pasted file, else None."""
    for name in ["%s-%d.png" % (slug, width)] + ["%s-%d-pasted%s" % (slug, width, ext) for ext in PASTED]:
        if os.path.isfile(os.path.join(folder, name)):
            return name
    return None


def render(drafts_folder, out):
    # type: (str, str) -> str
    """The sheet's HTML: one section per width, every draft in one row that fits the window, with its
    label and screenshot; a click on a screenshot opens it full size."""
    base = os.path.dirname(os.path.abspath(out))
    lines = ["<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
             "<title>Drafts side by side</title>", "<style>%s</style>" % STYLE, "</head>", "<body>",
             "<h1>Drafts side by side</h1>"]
    for width in WIDTHS:
        lines += ["<section>", "<h2>%d wide</h2>" % width, '<div class="row">']
        for slug in drafts(drafts_folder):
            label = html.escape(slug)
            name = screenshot(drafts_folder, slug, width)
            lines.append('<figure style="flex:0 1 %dpx;min-width:0">' % width)
            lines.append("<figcaption>%s</figcaption>" % label)
            if name is None:
                lines.append('<p class="gap">no screenshot</p>')
            else:
                path = os.path.relpath(os.path.join(os.path.abspath(drafts_folder), name), base)
                source = urllib.parse.quote(path.replace(os.sep, "/"))
                lines.append('<a href="%s"><img src="%s" alt="%s at %d"></a>' % (source, source, label, width))
            lines.append("</figure>")
        lines += ["</div>", "</section>"]
    lines += ["</body>", "</html>"]
    return "\n".join(lines) + "\n"


def workspace():
    """The folder above this script's own; refuses unless it holds _meta/workspace.json."""
    ws = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isfile(os.path.join(ws, "_meta", "workspace.json")):
        raise Refusal("sheet.py runs only inside a workspace", "%s holds no _meta/workspace.json" % ws,
                      "run the workspace's copy in _tools/")
    return ws


def out_folder(ws, out):
    """Make sure the folder of out exists. A missing one is made only for stages/<stage>/output/<run>/
    where <stage> is a stage folder of the workspace and <run> exists in the first stage's output."""
    folder = os.path.dirname(os.path.abspath(out))
    if os.path.isdir(folder):
        return
    parts = os.path.relpath(folder, ws).split(os.sep)
    run = parts[3] if len(parts) == 4 else "<run>"
    stages = os.path.join(ws, "stages")
    try:
        found = sorted(name for name in os.listdir(stages)
                       if STAGE.fullmatch(name) and os.path.isdir(os.path.join(stages, name)))
    except OSError:
        found = []
    if (len(parts) == 4 and parts[0] == "stages" and parts[1] in found and parts[2] == "output"
            and os.path.isdir(os.path.join(stages, found[0], "output", run))):
        os.makedirs(folder, exist_ok=True)
        return
    raise Refusal("The folder of %s is missing" % out,
                  "only a run folder stages/<stage>/output/<run>/ of a stage and a run that exist is made",
                  "ws make run %s" % run)


def _is_within(root, path):
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:
        return False


def scratch_folder(ws):
    """<ws>/_scratch, refused when it resolves outside the workspace (a link elsewhere)."""
    scratch = os.path.join(ws, "_scratch")
    real, where = os.path.realpath(ws), os.path.realpath(scratch)
    if not _is_within(real, where):
        raise Refusal("_scratch/ is outside the workspace",
                      "it resolves to %s, and sheet.py keeps its short-lived files in the workspace" % where,
                      "remove the link _scratch and run this again")
    return scratch


def write_new(ws, out, data):
    """Write data to a private file in <ws>/_scratch, removed in every case, and link it to out, so out
    only ever appears complete; a file already at out is never touched."""
    scratch = scratch_folder(ws)
    try:
        os.makedirs(scratch, exist_ok=True)
        handle, temporary = tempfile.mkstemp(prefix="sheet-", suffix=".html", dir=scratch)
    except OSError as error:
        raise Refusal("The sheet was not saved", "%s: %s" % (error.filename or scratch, error.strerror),
                      "check that %s can be written" % scratch)
    try:
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(handle, 0o666 & ~current_umask())
            while data:
                data = data[os.write(handle, data):]
        finally:
            os.close(handle)
        os.link(temporary, out)
    except BaseException as error:
        try:
            os.remove(temporary)
        except OSError as failure:
            print("Also: %s was not removed: %s" % (temporary, failure.strerror), file=sys.stderr)
        if isinstance(error, FileExistsError):
            raise Refusal("%s is already there" % out, "sheet.py never writes over a sheet",
                          "pick a new name, or remove the old file yourself")
        if isinstance(error, OSError):
            raise Refusal("The sheet was not saved", "%s: %s" % (out, error.strerror),
                          "check that the folder of %s can be written" % out)
        raise
    try:
        os.remove(temporary)
    except OSError as error:
        raise Refusal("The temporary sheet was not removed", "%s: %s" % (temporary, error.strerror),
                      "remove it yourself")


def current_umask():
    """The process umask, read by setting it and putting it back."""
    mask = os.umask(0o022)
    os.umask(mask)
    return mask


def build(argv):
    ws = workspace()
    if len(argv) != 2:
        raise Refusal("sheet.py needs DRAFTS OUT", "it got %d arguments" % len(argv), USAGE)
    folder, out = argv
    if not out.endswith(".html") or os.path.basename(out) == ".html":
        raise Refusal("The out name is wrong", "%s does not end in .html" % out, "name it sheet.html")
    if os.path.lexists(out):
        raise Refusal("%s is already there" % out, "sheet.py never writes over a sheet",
                      "pick a new name, or remove the old file yourself")
    if not os.path.isdir(folder):
        raise Refusal("The drafts folder is missing", "no folder at %s" % folder,
                      "give the 02_drafts run folder from the workspace folder")
    found = drafts(folder)
    if len(found) < 2:
        raise Refusal("Too few drafts in %s" % folder, "found %d, the sheet needs two or more" % len(found),
                      "make another draft as <draft>.html")
    out_folder(ws, out)
    write_new(ws, out, render(folder, out).encode("utf-8"))
    print("%s: %d drafts" % (out, len(found)))
    return 0


def main():
    try:
        return build(sys.argv[1:])
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return 1
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
