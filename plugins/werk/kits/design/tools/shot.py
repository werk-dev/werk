#!/usr/bin/env python3
"""Take one screenshot of one page at one width with a headless browser and a fresh profile.

    python3 -I _tools/shot.py PAGE WIDTH OUT [--height H]

Run it from the workspace folder. PAGE is a file path or an http(s) link; a state is #<state> at its
end. OUT is <name>-<WIDTH>.png and is never written over. Under 500 wide the page is shot inside
a frame of the asked size. OUT lies in the workspace folder; a trial shot goes in _scratch/. Exits 0 with
"<out>: <w> by <h>", 3 when no browser is found (WERK_BROWSER set and empty turns it off) or a narrow
page's server forbids frames or answers with a redirect, 1 on any other failure, told on stderr.
Standard library only, so the copy in _tools/ works on its own.
"""
import html
import http.client
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from typing import Optional

PATH_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")
WIN_PATH_NAMES = ("msedge",)
MAC_APPS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium")
WIN_APP_RELS = (
    ("Google", "Chrome", "Application", "chrome.exe"),
    ("Chromium", "Application", "chrome.exe"),
    ("Microsoft", "Edge", "Application", "msedge.exe"),
)
TIMEOUT = 60
HEIGHTS = {390: 844, 1280: 800}
DEFAULT_HEIGHT = 800
MIN_DIRECT = 500  # the browser lays a page out no narrower than this; a narrower shot goes through a frame
ASK_TIMEOUT = 10
FLAGS = ("--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
USAGE = "python3 -I _tools/shot.py PAGE WIDTH OUT [--height H]"
WHOLE = re.compile(r"[0-9]+")
STAGE = re.compile(r"[0-9][0-9][_-][a-z0-9][a-z0-9_-]*")  # as ws reads stage folders


class Refusal(Exception):
    """A failure told as "<what>. Why: <why>. Next: <command>", with its exit code."""

    def __init__(self, what, why, next_step, code=1):
        super().__init__("%s. Why: %s. Next: %s" % (what, why, next_step))
        self.code = code


def windows_apps(environ):
    # type: (dict) -> tuple
    """Standard Chrome, Chromium and Microsoft Edge paths on Windows."""
    roots = []
    for key, fallback in (("PROGRAMFILES", r"C:\Program Files"),
                          ("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                          ("LOCALAPPDATA", "")):
        root = environ.get(key) or fallback
        if root and root not in roots:
            roots.append(root)
    return tuple(os.path.join(root, *rel) for rel in WIN_APP_RELS for root in roots)


def find_browser(environ, apps=None, platform=sys.platform):
    # type: (dict, Optional[tuple], str) -> tuple
    """(path or None, why): WERK_BROWSER first, then PATH_NAMES on PATH, then platform app paths."""
    if "WERK_BROWSER" in environ:
        named = environ["WERK_BROWSER"]
        if not named:
            return None, "WERK_BROWSER is set and empty, which turns the browser off"
        path = shutil.which(named, path=environ.get("PATH"))
        if path is None:
            raise Refusal("WERK_BROWSER names no program", "nothing runs as %s" % named,
                          "set WERK_BROWSER to a browser path, or unset it")
        return path, "WERK_BROWSER names it"
    names = PATH_NAMES + (WIN_PATH_NAMES if platform.startswith("win") else ())
    for name in names:
        path = shutil.which(name, path=environ.get("PATH"))
        if path:
            return path, "%s is on PATH" % name
    if platform == "darwin":
        candidates = MAC_APPS if apps is None else apps
        for app in candidates:
            if os.path.isfile(app):
                return app, "it is installed as an app"
        return None, "none of %s is on PATH and no Chrome or Chromium app is installed" % ", ".join(PATH_NAMES)
    if platform.startswith("win"):
        candidates = windows_apps(environ) if apps is None else apps
        for app in candidates:
            if os.path.isfile(app):
                return app, "it is installed as an app"
        return None, "none of %s is on PATH and no Chrome, Chromium or Edge app is installed" % ", ".join(names)
    return None, "none of %s is on PATH" % ", ".join(PATH_NAMES)


def png_size(path):
    # type: (str) -> Optional[tuple]
    """(width, height) from the IHDR chunk of a PNG file, or None for anything else."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def page_url(page):
    # type: (str) -> str
    """An http(s) page as is; else a file before the first # or ?, as an absolute file:// URL, the rest kept."""
    if page.startswith(("http://", "https://")):
        return page
    cut = min([page.index(mark) for mark in "#?" if mark in page] or [len(page)])
    path, rest = page[:cut], page[cut:]
    if not os.path.isfile(path):
        raise Refusal("The page is missing", "no file at %s" % (path or "an empty path"),
                      "give the page's path from the workspace folder")
    return pathlib.Path(os.path.abspath(path)).as_uri() + rest


def frame_page(url, width, height):
    # type: (str, int, int) -> str
    """A page holding url in an iframe of width by height, so the browser lays it out that wide."""
    return "\n".join([
        "<!doctype html>", '<meta charset="utf-8">', "<title>frame</title>",
        "<style>html,body{margin:0;overflow:hidden;background:#fff}"
        "iframe{display:block;border:0;width:%dpx;height:%dpx}</style>" % (width, height),
        '<iframe src="%s"></iframe>' % html.escape(url, quote=True)]) + "\n"


def frame_refusal(headers):
    """The name of the first header that forbids framing the page, or None."""
    if headers.get("X-Frame-Options") is not None:
        return "X-Frame-Options"
    for value in headers.get_all("Content-Security-Policy") or []:
        if any((part.split() or [""])[0].lower() == "frame-ancestors" for part in value.split(";")):
            return "Content-Security-Policy"
    return None


class KeepRedirect(urllib.request.HTTPRedirectHandler):
    """Follows no redirect: a 3xx answer arrives as an HTTPError with its headers (ask_page names Location)."""

    def keep(self, req, fp, code, msg, headers):
        return None  # urllib then raises HTTPError with this answer; no second request is made

    http_error_301 = http_error_302 = http_error_303 = http_error_307 = http_error_308 = keep


def ask_page(url, width, out):
    """One request for an http(s) page shot through a frame, no redirect followed and no body read;
    refuses one whose server forbids frames, and a redirect (exit 3), since the page it leads to is not asked.
    Any status is an answer and its headers are read."""
    try:
        opener = urllib.request.build_opener(KeepRedirect)  # proxy settings honoured as urllib does
        with opener.open(url, timeout=ASK_TIMEOUT) as answer:
            headers, status = answer.headers, answer.status
    except urllib.error.HTTPError as error:  # any status, a 3xx included, is an answer
        headers, status = error.headers, error.code
        error.close()
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        why = getattr(error, "reason", None) or error
        raise Refusal("The page did not answer", str(why) or type(error).__name__,
                      "start the project's own dev server, then run this again")
    header = frame_refusal(headers)
    if header:
        raise Refusal("This page cannot be shot at %d wide" % width,
                      "its server forbids frames (%s), and the browser lays a page out no narrower than %d"
                      % (header, MIN_DIRECT),
                      "save the screenshot yourself as %s-pasted.png" % out[:-len(".png")], code=3)
    if 300 <= status < 400:
        location = (headers.get("Location") or "").strip()
        raise Refusal("This page redirects",
                      "the server answers %d%s, and one request cannot see the frame policy of the page it leads to"
                      % (status, " and sends the browser to %s" % location if location else " with no Location"),
                      "shoot the final address%s, or save the screenshot yourself as %s-pasted.png"
                      % (" (%s)" % location if location else "", out[:-len(".png")]), code=3)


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
                      "it resolves to %s, and shot.py keeps its short-lived files in the workspace" % where,
                      "remove the link _scratch and run this again")
    return scratch


def inside(ws, page, width, out):
    """Refuse an OUT outside the workspace folder, links resolved."""
    real = os.path.realpath(ws)
    if not _is_within(real, os.path.realpath(os.path.abspath(out))):
        name = os.path.basename(out)[:-len("-%d.png" % width)]
        raise Refusal("OUT is outside the workspace",
                      "a screenshot lives in a run folder, and a trial shot in _scratch/",
                      'python3 -I _tools/shot.py "%s" %d "_scratch/%s-%d.png"' % (page, width, name, width))


def workspace():
    """The folder above this script's own; refuses unless it holds _meta/workspace.json."""
    here = os.path.dirname(os.path.abspath(__file__))
    ws = os.path.dirname(here)
    if not os.path.isfile(os.path.join(ws, "_meta", "workspace.json")):
        raise Refusal("shot.py runs only inside a workspace", "%s holds no _meta/workspace.json" % ws,
                      "run the workspace's copy in _tools/")
    return ws


def out_folder(ws, out):
    """Make sure the folder of out exists. A missing one is made only for stages/<stage>/output/<run>/
    where <stage> is a stage folder of the workspace and <run> exists in the first stage's output."""
    folder = os.path.dirname(os.path.abspath(out))
    if os.path.isdir(folder):
        return
    parts = os.path.relpath(folder, ws).split(os.sep)
    if parts == ["_scratch"]:
        os.makedirs(folder, exist_ok=True)
        return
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


def whole(text, low, high, what):
    """int(text) when it is a whole number from low up to high (no upper limit when high is None)."""
    if not WHOLE.fullmatch(text) or int(text) < low or (high is not None and int(text) > high):
        span = "from %d to %d" % (low, high) if high is not None else "of %d or more" % low
        raise Refusal("The %s is wrong" % what, "%s is not a whole number %s" % (text, span), USAGE)
    return int(text)


def arguments(argv):
    """(page, width, out, height) from the command line."""
    args = list(argv)
    height = None
    if "--height" in args:
        at = args.index("--height")
        if at + 1 >= len(args):
            raise Refusal("--height needs a number", "nothing follows it", USAGE)
        height = args[at + 1]
        del args[at:at + 2]
    if len(args) != 3:
        raise Refusal("shot.py needs PAGE WIDTH OUT", "it got %d arguments" % len(args), USAGE)
    page, width, out = args
    width = whole(width, 200, 3840, "width")
    height = HEIGHTS.get(width, DEFAULT_HEIGHT) if height is None else whole(height, 1, None, "height")
    if not os.path.basename(out).endswith("-%d.png" % width) or os.path.basename(out) == "-%d.png" % width:
        raise Refusal("The out name is wrong", "%s does not end in -%d.png" % (out, width),
                      "name it <name>-%d.png" % width)
    return page, width, out, height


def run_browser(browser, url, width, height, folder):
    """Shoot url into folder/shot.png with a profile in folder; returns the picture's path."""
    picture = os.path.join(folder, "shot.png")
    command = [browser] + list(FLAGS) + ["--user-data-dir=%s" % os.path.join(folder, "profile"),
                                         "--window-size=%d,%d" % (width, height),
                                         "--screenshot=%s" % picture, url]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Refusal("The browser ran too long", "it ran past %d s" % TIMEOUT,
                      "try again, or save the screenshot yourself")
    except OSError as error:
        raise Refusal("The browser failed", "it did not start: %s" % error.strerror,
                      "set WERK_BROWSER to a browser path")
    if result.returncode != 0:
        last = (result.stderr.decode("utf-8", "replace").strip().splitlines() or [""])[-1]
        raise Refusal("The browser failed", "it exited %d%s" % (result.returncode, ": " + last if last else ""),
                      "try again")
    if not os.path.isfile(picture):
        raise Refusal("The browser wrote no screenshot", "it exited 0 and left no file", "try again")
    size = png_size(picture)
    if size is None:
        raise Refusal("The browser wrote no PNG", "the file it wrote is not a PNG", "try again")
    if size != (width, height):
        raise Refusal("The screenshot is the wrong size",
                      "the browser wrote %d by %d, not %d by %d" % (size + (width, height)),
                      "try another browser with WERK_BROWSER")
    return picture


def save(picture, out):
    """Link picture to out; never replaces a file that appeared meanwhile."""
    try:
        os.link(picture, out)
    except FileExistsError:
        raise Refusal("%s is already there" % out, "shot.py never writes over a screenshot",
                      "pick a new name, or remove the old file yourself")
    except OSError as error:
        raise Refusal("The screenshot was not saved", "%s: %s" % (out, error.strerror),
                      "check that the folder of %s can be written" % out)


def capture(browser, url, width, height, scratch, out):
    """Shoot and save out from a fresh folder in scratch, removed whatever happens; under MIN_DIRECT wide
    the browser gets frame.html there, holding url. A removal that fails after a success is a failure;
    after another failure it is told on stderr too."""
    folder = tempfile.mkdtemp(prefix="shot-", dir=scratch)
    try:
        if width < MIN_DIRECT:
            frame = os.path.join(folder, "frame.html")
            with open(frame, "w", encoding="utf-8") as handle:
                handle.write(frame_page(url, width, height))
            url = pathlib.Path(frame).as_uri()
        save(run_browser(browser, url, width, height, folder), out)
    except BaseException:
        try:
            shutil.rmtree(folder)
        except OSError as error:
            print("Also: %s was not removed: %s" % (folder, error.strerror), file=sys.stderr)
        raise
    try:
        shutil.rmtree(folder)
    except OSError as error:
        raise Refusal("The browser's folder was not removed", "%s: %s" % (folder, error.strerror),
                      "remove it yourself")


def shoot(argv, environ):
    ws = workspace()
    page, width, out, height = arguments(argv)
    inside(ws, page, width, out)
    scratch = scratch_folder(ws)
    if os.path.lexists(out):
        raise Refusal("%s is already there" % out, "shot.py never writes over a screenshot",
                      "pick a new name, or remove the old file yourself")
    url = page_url(page)
    out_folder(ws, out)
    browser, why = find_browser(environ)
    if browser is None:
        raise Refusal("No browser found", why, "install one with /werk:tools, or save the screenshot yourself as "
                      "%s-pasted.png" % out[:-len(".png")], code=3)
    if width < MIN_DIRECT and url.startswith(("http://", "https://")):
        ask_page(url, width, out)
    os.makedirs(scratch, exist_ok=True)
    capture(browser, url, width, height, scratch, out)
    print("%s: %d by %d" % (out, width, height))
    return 0


def main():
    try:
        return shoot(sys.argv[1:], dict(os.environ))
    except Refusal as refusal:
        print(refusal, file=sys.stderr)
        return refusal.code
    except OSError as error:
        print("A file could not be written. Why: %s: %s. Next: check that the workspace folder can be written"
              % (error.filename or "a file", error.strerror), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
