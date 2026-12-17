"""Readers for the docs tests: the pages in docs/ and the lists in the code they must agree with."""
import argparse
import ast
import contextlib
import functools
import glob
import io
import json
import os
import re
import shlex
from typing import Optional
from unittest import mock
from urllib.parse import urlsplit

from helpers import PLUGIN, ROOT

from werk import cli

DOCS = os.path.join(ROOT, "docs")
REPO_BLOB = "https://github.com/werk-labs/werk/blob/main/"

ALLOWED_STARTS = ("ws ", "/werk:", "curl -fsSL https://getwerk.dev/install.sh | sh",
                  "claude plugin marketplace add werk-labs/werk", "claude plugin install werk@werk",
                  "claude plugin uninstall werk@werk",
                  "python3 -I _tools/", "ln -s ", "cd ", "git ", "mkdir ", "printf ")
# "printf " is the one way an example can put a work file in a run folder: ws make run leaves only .gitkeep.
# The bare line "claude" starts Claude Code in the first-five-minutes example; sh_faults allows that exact line only.
# "claude plugin uninstall werk@werk" is step 1 of removing-werk.md; the form is proved for real in Task 8.

# Call 19: the ## headings of a page, in order, by its folder.
SHAPES = {
    "commands": ("## Example", "## Usage", "## What it reads and writes", "## Exit codes", "## Messages",
                 "## Limits"),
    "skills": ("## Example", "## What it does", "## What it writes", "## When it stops and asks", "## Limits"),
    "kits": ("## Example", "## Stages", "## Hard rules", "## Tools", "## Files it adds", "## Limits"),
    "rules": ("## Example", "## Why", "## What you see", "## The way out", "## Limits"),
}

# Call 22: what marks a message line, and the separators its parts sit between.
MESSAGE_PREFIXES = ("WERK-GUARD: ", "[stops work] ", "[weakens it] ", "[not enabled] ")
SEPARATORS = (". Why: ", ". Next: ", ". Fix: ")
_SPLIT = re.compile(r"(\. Why: |\. Next: |\. Fix: )")
_PLACEHOLDER = re.compile(r"<[^<>]+>")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Read by _scan only after the ] that closes a link text: the destination (dest), (<dest>), each with an
# optional "title", 'title' or (title).
_DEST = re.compile(r"\(\s*(<[^<>\n]*>|[^\s()<>]+)(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\)))?\s*\)")
_AUTOLINK = re.compile(r"<([A-Za-z][A-Za-z0-9+.-]{1,31}:[^<>\s]*)>")
_BACKTICKS = re.compile(r"`+")
_UNREAD = {"(": "a link form the checks do not read", "[": "a reference link", ":": "a reference definition"}


def _scan(line):
    # type: (str) -> tuple
    """(link targets, form faults) of one prose line, read once from left to right, one character at a time.
    No text is removed to find more, and nothing ahead is read except an autolink at its < and a destination
    right after the ] that closes a link text.
    - A backslash makes the next character plain text.
    - A backtick run opens a code span, closed by a run of the same length on this line; nothing inside is read,
      brackets included. With no closing run the line has the fault "a code span runs across a line break", and
      nothing after it is read.
    - An unescaped [ opens a link text and ] closes the latest open one, so they nest and balance; a [ that no ]
      closes on the line is plain text. Only after that ] does ( start a destination: the target is read, and
      the [ still open before the link become plain text. An image ![text](dest) is read and is a fault.
    - Faults too: a closed text followed by ( that is no destination, by [ (a reference link), or by : at the
      start of the line (a reference definition).
    - <scheme:...> is an autolink."""
    targets, faults, opened, at, escaped_to = [], [], [], 0, -1
    while at < len(line):
        char = line[at]
        if char == "\\":
            at += 2
            escaped_to = at
            continue
        if char == "`":
            run = len(_BACKTICKS.match(line, at).group(0))
            close = next((m.end() for m in _BACKTICKS.finditer(line, at + run) if len(m.group(0)) == run), None)
            if close is None:
                faults.append("a code span runs across a line break")
                break
            at = close
            continue
        if char == "[":
            opened.append((at, at > 0 and line[at - 1] == "!" and escaped_to != at))
        elif char == "]" and opened:
            start, image = opened.pop()
            follow = line[at + 1:at + 2]
            dest = _DEST.match(line, at + 1) if follow == "(" else None
            if dest:
                faults += ["an image"] if image else []
                targets.append(dest.group(1)[1:-1] if dest.group(1).startswith("<") else dest.group(1))
                opened, at = [], dest.end()
                continue
            if follow in ("(", "[") or (follow == ":" and not line[:start].strip()):
                faults.append(_UNREAD[follow])
        elif char == "<":
            auto = _AUTOLINK.match(line, at)
            if auto:
                targets.append(auto.group(1))
                at = auto.end()
                continue
        at += 1
    return targets, faults


def doc_pages(root=DOCS):
    # type: (str) -> list
    """Every .md under DOCS as a path relative to it, with / between folders, sorted. A link inside docs/
    raises ValueError, so the walk never leaves the folder."""
    if os.path.islink(root):
        raise ValueError("the docs folder is a link: %s" % root)
    pages = []
    for here, folders, names in os.walk(root):
        for name in folders + names:
            if os.path.islink(os.path.join(here, name)):
                raise ValueError("docs/ holds a link: %s" % os.path.relpath(os.path.join(here, name), ROOT))
        pages += [os.path.relpath(os.path.join(here, name), root).replace(os.sep, "/")
                  for name in names if name.endswith(".md")]
    return sorted(pages)


def slug(heading):
    # type: (str) -> str
    """The anchor of a heading: lower case, punctuation other than - and _ dropped, spaces as -."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


class Page:
    """One page: its front matter title, its body, and what the body holds outside fenced blocks."""

    def __init__(self, rel, root=DOCS):
        self.rel = rel
        self.root = root
        with open(os.path.join(root, rel), encoding="utf-8") as handle:
            self.text = handle.read()
        self.front = None  # the front matter lines, or None when the page has none
        self.title = None
        self.body = self.text
        self.body_start = 1  # the file line number of the body's first line
        lines = self.text.split("\n")
        if lines[0] == "---" and "---" in lines[1:]:
            end = lines.index("---", 1)
            self.front = lines[1:end]
            for line in self.front:
                if line.startswith("title: "):
                    self.title = line[len("title: "):].strip()
            self.body = "\n".join(lines[end + 1:])
            self.body_start = end + 2
        self.form_faults = []  # forms the checks cannot read, each naming its line
        self._lines = []  # (file line number, line, "fence", or the block's language, or None outside a block)
        self._blocks = []  # (language, file line number of its first line, its lines)
        fence = None  # (character, length) of the open fence
        for number, line in enumerate(self.body.split("\n"), self.body_start):
            opening = _FENCE.match(line)
            if fence is None and opening and not (opening.group(1)[0] == "`" and "`" in opening.group(2)):
                fence = (opening.group(1)[0], len(opening.group(1)))
                self._blocks.append((opening.group(2).strip(), number + 1, []))
                self._lines.append((number, line, "fence"))
            elif fence is not None and re.match(r" {0,3}%s{%d,}\s*$" % (re.escape(fence[0]), fence[1]), line):
                fence = None
                self._lines.append((number, line, "fence"))
            elif fence is not None:
                self._blocks[-1][2].append(line)
                self._lines.append((number, line, self._blocks[-1][0]))
            else:
                self._lines.append((number, line, None))
        if fence is not None:
            self.form_faults.append("%s:%d: a fenced block is unclosed" % (rel, self._blocks[-1][1] - 1))
        self._links = []  # (file line number, target)
        for number, line in self._prose():
            targets, faults = _scan(line)
            self._links += [(number, target) for target in targets]
            self.form_faults += ["%s:%d: %s: %s" % (rel, number, fault, line) for fault in faults]

    def _prose(self):
        return [(number, line) for number, line, lang in self._lines if lang is None]

    def headings(self, level):
        # type: (int) -> list
        """The full heading lines of that level, such as "## Example", outside fenced blocks."""
        mark = "#" * level + " "
        return [line.rstrip() for _, line in self._prose() if line.startswith(mark)]

    def section(self, heading):
        # type: (str) -> str
        """The text under heading up to the next heading of the same or a higher level."""
        level = len(heading) - len(heading.lstrip("#"))
        out, inside = [], False
        for _, line, lang in self._lines:
            if lang is None and re.match(r"#{1,%d} " % level, line):
                if inside:
                    break
                inside = line.rstrip() == heading
                continue
            if inside:
                out.append(line)
        return "\n".join(out).strip("\n")

    def blocks(self, lang):
        # type: (str) -> list
        """(file line number of its first line, text) of each closed or open fenced block of that language."""
        return [(start, "\n".join(lines)) for kind, start, lines in self._blocks if kind == lang]

    def links(self):
        # type: () -> list
        """(file line number, target) of each inline link and autolink, as _scan reads them."""
        return list(self._links)

    @property
    def first_sentence(self):
        # type: () -> str
        """The first sentence of the first paragraph, when that paragraph comes before any heading."""
        paragraph = []
        for _, line in self._prose():
            if line.strip():
                paragraph.append(line.strip())
            elif paragraph:
                break
        text = " ".join(paragraph)
        if not text or text.startswith(("#", "-", "|", ">")):
            return ""
        return re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]


def _subparsers(parser):
    return next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction))


def subcommands():
    # type: () -> list
    """The ws subcommands, in the order the parser holds them."""
    return list(_subparsers(cli.build_parser()).choices)


def usage(name):
    # type: (str) -> str
    """The usage line of a ws subcommand at 100 columns, without "usage: "."""
    with mock.patch.dict(os.environ, {"COLUMNS": "100"}):
        text = _subparsers(cli.build_parser()).choices[name].format_usage()
    return text[len("usage: "):].rstrip("\n") if text.startswith("usage: ") else text.rstrip("\n")


def _folders(path):
    return sorted(name for name in os.listdir(path) if os.path.isdir(os.path.join(path, name)))


def skills():
    # type: () -> list
    return _folders(os.path.join(PLUGIN, "skills"))


def kits():
    # type: () -> list
    return _folders(os.path.join(PLUGIN, "kits"))


def agents_rules():
    # type: () -> list
    """The numbered lines under ## Hard rules of templates/AGENTS.md, number included."""
    with open(os.path.join(PLUGIN, "templates", "AGENTS.md"), encoding="utf-8") as handle:
        section = handle.read().split("\n## Hard rules\n", 1)[1].split("\n## ", 1)[0]
    return [line for line in section.splitlines() if re.match(r"[0-9]+\. ", line)]


def parse_ws(line):
    # type: (str) -> Optional[str]
    """None when build_parser() accepts the ws line, else the parser's message. Each <x> is read as x."""
    words = [_PLACEHOLDER.sub(lambda m: m.group(0)[1:-1], word) for word in shlex.split(
        _PLACEHOLDER.sub(lambda m: m.group(0).replace(" ", "-"), line))]
    if not words or words[0] != "ws":
        return "not a ws line: %s" % line
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            cli.build_parser().parse_args(words[1:])
    except SystemExit as exit_:
        return None if exit_.code == 0 else err.getvalue().strip()
    return None


def _tool_files():
    names = {"links.py", "index.py"}
    for kit in kits():
        folder = os.path.join(PLUGIN, "kits", kit, "tools")
        if os.path.isdir(folder):
            names.update(os.listdir(folder))
    return names


def _is_ws_line(line):
    # type: (str) -> bool
    """True when the shell reads the line as a ws command: blanks stripped, the first word exactly ws. A line
    that does not split, such as an unclosed quote, counts when its first blank-separated word is ws."""
    try:
        return shlex.split(line.strip())[:1] == ["ws"]
    except ValueError:
        return line.split()[:1] == ["ws"]


def pipeline_segments(line):
    # type: (str) -> list
    """The commands of one shell line: it is split at each |, ||, && and ; that is not in quotes or after a
    backslash, and each part is stripped. Empty parts are dropped. A line with an unclosed quote is one part."""
    parts, current, quote, index = [], [], None, 0
    while index < len(line):
        char = line[index]
        if char == "\\" and quote != "'" and index + 1 < len(line):
            current.append(line[index:index + 2])
            index += 2
            continue
        if quote:
            quote = None if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in "|;" or line.startswith("&&", index):
            parts.append("".join(current))
            current = []
            index += 2 if line.startswith(("||", "&&"), index) else 1
            continue
        current.append(char)
        index += 1
    if quote:
        return [line.strip()]
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def sh_faults(page):
    # type: (Page) -> list
    """What is wrong with the lines of the page's fenced sh blocks."""
    faults = []
    for start, block in page.blocks("sh"):
        for number, line in enumerate(block.split("\n"), start):
            where = "%s:%d: %s" % (page.rel, number, line)
            if not line.strip():
                continue
            segments = pipeline_segments(line) or [line]
            for segment in segments:  # every command of a pipeline or a list, not only the first
                if _is_ws_line(segment):
                    try:
                        problem = parse_ws(segment)
                    except ValueError:
                        problem = "the shell cannot split this ws command"
                    if problem:
                        faults.append("%s: %s" % (where, problem))
            if _is_ws_line(segments[0]):
                continue
            if line != "claude" and not line.startswith(ALLOWED_STARTS):
                faults.append("%s: starts with none of ALLOWED_STARTS" % where)
            elif line.startswith("/werk:") and line[len("/werk:"):].split(" ")[0] not in skills():
                faults.append("%s: names no skill" % where)
            elif line.startswith("python3 -I _tools/") and \
                    line[len("python3 -I _tools/"):].split(" ")[0] not in _tool_files():
                faults.append("%s: names no kit tool, links.py or index.py" % where)
    return faults


@functools.lru_cache(maxsize=None)
def code_constants():
    # type: () -> frozenset
    """Every string constant of the program, its checks and tools, and each kit.json guard rule's what, why
    and next; each also split on the three separators, stripped."""
    files = (glob.glob(os.path.join(PLUGIN, "lib", "werk", "*.py"))
             + glob.glob(os.path.join(PLUGIN, "kits", "*", "checks", "*.py"))
             + glob.glob(os.path.join(PLUGIN, "kits", "*", "tools", "*.py")))
    found = set()
    for path in sorted(files):
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), path)
        found.update(node.value for node in ast.walk(tree)
                     if isinstance(node, ast.Constant) and isinstance(node.value, str))
    for path in sorted(glob.glob(os.path.join(PLUGIN, "kits", "*", "kit.json"))):
        with open(path, encoding="utf-8") as handle:
            for rule in json.load(handle).get("guard", []):
                found.update(rule[key] for key in ("what", "why", "next") if key in rule)
    pieces = set(found)
    for constant in found:
        pieces.update(piece.strip() for piece in _SPLIT.split(constant) if piece not in SEPARATORS)
    return frozenset(pieces)


def _as_pattern(text):
    """text with each <...>, %d and %r read as %s."""
    return re.sub(r"%[dr]", "%s", _PLACEHOLDER.sub("%s", text))


@functools.lru_cache(maxsize=None)
def _patterns():
    return frozenset(_as_pattern(constant) for constant in code_constants())


def _part_fault(part, first):
    """None when one part of a message line is in the code (Call 22), else why not."""
    if first and not re.search(r"[^\W_]", re.sub(r"%[sdr]", "", _PLACEHOLDER.sub("", part))):
        return "the first part holds no letter or digit outside its placeholders"
    if _as_pattern(part) in _patterns():
        return None
    if _PLACEHOLDER.search(part):
        stretches = [text for text in _PLACEHOLDER.split(part) if text]
        if not stretches:
            return "the first part is only a placeholder" if first else None
        missing = [text for text in stretches if not any(text in constant for constant in code_constants())]
        if missing:
            return "no constant holds %r" % missing[0]
        if max(len(text) for text in stretches) < 8:
            return "no stretch between its placeholders has 8 characters"
        return None
    return "no constant equals it"


def _json_strings(value):
    """Every string a parsed JSON value holds, keys excluded."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _json_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _json_strings(item)


def message_faults(text):
    # type: (str) -> list
    """What is wrong with the message lines of a fenced text block (Call 22). A line that is a JSON object is
    read through its strings: a refusal inside the reason string is checked like a line of its own."""
    faults = []
    for line in text.split("\n"):
        if line.lstrip().startswith("{"):
            try:
                strings = list(_json_strings(json.loads(line)))
            except ValueError:
                strings = None
            if strings is not None:
                faults += [fault for string in strings for fault in message_faults(string)]
                continue
        prefix = next((p for p in MESSAGE_PREFIXES if line.startswith(p)), None)
        if prefix is None and ". Why: " not in line and ". Fix: " not in line:
            continue
        pieces = _SPLIT.split(line[len(prefix or ""):])
        parts = [("first", pieces[0])] + list(zip(pieces[1::2], pieces[2::2]))
        for index, (kind, part) in enumerate(parts):
            part = part.strip()
            problem = _part_fault(part, index == 0)
            if problem is None and kind == ". Next: " and part.startswith("ws "):
                problem = parse_ws(part.split(",", 1)[0])
            if problem:
                faults.append("%s: part %r: %s" % (line, part, problem))
    return faults


def link_faults(rel, page):
    # type: (str, Page) -> list
    """What is wrong with the links of the page at rel (Call 23)."""
    faults = []
    for number, target in page.links():
        where = "%s:%d: %s" % (rel, number, target)
        if target.startswith(REPO_BLOB):
            path = os.path.normpath(target[len(REPO_BLOB):].split("#", 1)[0])
            inside = os.path.realpath(os.path.join(ROOT, path)).startswith(os.path.realpath(ROOT) + os.sep)
            if os.path.isabs(path) or path == ".." or path.startswith("../") or not inside:
                faults.append("%s: leaves the repository" % where)
            elif path.startswith("docs/") or not os.path.isfile(os.path.join(ROOT, path)):
                faults.append("%s: names no file outside docs/" % where)
            continue
        if target.startswith("https://"):
            continue
        if target.startswith(("/", "http:")):
            faults.append("%s: a link must be relative or https" % where)
            continue
        path, _, anchor = target.partition("#")
        dest = rel
        if path:
            dest = os.path.normpath(os.path.join(os.path.dirname(rel), path)).replace(os.sep, "/")
            if not path.endswith(".md") or dest.startswith("../") or \
                    not os.path.isfile(os.path.join(page.root, dest)):
                faults.append("%s: names no page" % where)
                continue
        if anchor:
            target_page = page if dest == rel else Page(dest, page.root)
            anchors = [slug(h.lstrip("#").strip()) for level in range(1, 7) for h in target_page.headings(level)]
            if anchor not in anchors:
                faults.append("%s: no heading of %s gives #%s" % (where, dest, anchor))
    return faults


def shape_faults(rel, page):
    # type: (str, Page) -> list
    """What is wrong with the opening sentence and the ## headings of the page at rel (Call 19)."""
    faults = [] if page.first_sentence else ["%s: no opening sentence before the first heading" % rel]
    have = page.headings(2)
    folder = rel.split("/", 1)[0] if "/" in rel else None
    if folder is None:
        if rel == "index.md":
            return faults
        for heading, at in (("## Example", 0), ("## Limits", -1)):
            if not have or have[at] != heading:
                faults.append("%s: %s must be the %s heading" % (rel, heading, "first" if at == 0 else "last"))
        return faults
    want = SHAPES.get(folder)
    if want is None:
        return faults + ["%s: no page belongs in docs/%s/" % (rel, folder)]
    faults += ["%s: missing %s" % (rel, heading) for heading in want if heading not in have]
    faults += ["%s: extra %s" % (rel, heading) for heading in have if heading not in want]
    if not faults and tuple(have) != want:
        faults.append("%s: headings out of order: %s" % (rel, ", ".join(have)))
    return faults


def _repositories(text):
    """Each owner/repository a github.com address names: the first two segments of its path, as urlsplit reads
    it, so a query or fragment never supplies one. An address with fewer than two path segments names none.
    Punctuation that ends a sentence is dropped only from the end of the whole address."""
    names = []
    for address in re.findall(r"github\.com/[^\s<>()\[\]\"'`]*", text):
        segments = urlsplit("https://" + address.rstrip(".,;:!?")).path.split("/")[1:3]
        if len(segments) == 2 and all(segments):
            names.append("/".join(segments))
    return names


def address_faults(text):
    # type: (str) -> list
    """Each owner/repository text names on GitHub other than werk-labs/werk and the projects CREDITS.md names."""
    with open(os.path.join(ROOT, "CREDITS.md"), encoding="utf-8") as handle:
        allowed = {"werk-labs/werk"} | set(_repositories(handle.read()))
    return [name for name in _repositories(text) if name not in allowed]
