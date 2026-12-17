#!/usr/bin/env python3
"""Check 04_build of the design kit: no literal colour or corner radius outside the token table of _shared/look.md,
in the run folder's front-end files and in the lines build.md's listed files add since ## Base.
Exits 0 on a pass, 1 on a fail.

    python3 -I checks/04_build.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Standard library only and self-contained, so a copy works as a workspace kit.py.
"""
import glob
import os
import re
import shutil
import subprocess
import sys


# The marks of a code repository, as in werk's paths.py (a test keeps the two lists equal).
MANIFESTS = (
    "package.json",
    "composer.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    "Gemfile",
    "pom.xml",
    "build.gradle",
    "Package.swift",
    "mix.exs",
)
FRONT_END = (".html", ".htm", ".css", ".scss", ".sass", ".less", ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte")
UNUSABLE = "look.md has no usable token table: run ws check 01_brief first"
LISTED = re.compile(r"^\s*[-*] `([^`]+)`")
COMMIT_ID = re.compile(r"^[0-9a-f]{7,40}$")
HUNK = re.compile(r"^@@ -\S+ \+([0-9]+)(?:,([0-9]+))? @@")
HEX = re.compile(r"(?<![\w./#&])#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])")
AFTER_HREF = re.compile(r"href=[\"']$")
FUNCTION = re.compile(r"(?<![\w-])(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(", re.IGNORECASE)
RADIUS = re.compile(r"(?<![\w-])[A-Za-z][\w-]*radius[\"']?\s*:", re.IGNORECASE)
LENGTH = re.compile(r"(?<![\w.-])([0-9]*\.?[0-9]+)(?:vmin|vmax|rem|px|em|ch|ex|vw|vh|pt|pc|cm|mm|in|q|%)(?!\w)",
                    re.IGNORECASE)
CUSTOM = re.compile(r"(?<![\w-])(--[A-Za-z0-9_-]+)\s*:")
COMMENTS = (("/*", "*/"), ("<!--", "-->"), ("//", None))
URL = re.compile(r"(?<![\w-])url\(", re.IGNORECASE)


FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
FENCE_CLOSE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")


def section(text, heading):
    """The lines under heading up to the next heading, or None without the heading. Fenced code
    blocks, fences included, are left out (the rule of the software kit's 04_verify.py)."""
    found = None
    fence = ""
    for line in text.splitlines():
        if fence:
            match = FENCE_CLOSE.match(line)
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                fence = ""
            continue
        match = FENCE_OPEN.match(line)
        if match:
            fence = match.group(1)
            continue
        if found is None:
            if line.rstrip() == heading:
                found = []
            continue
        if line.startswith("#"):
            break
        found.append(line)
    return found


TOKEN_HEADER = re.compile(r"^\|\s*Token\s*\|\s*Value\s*\|\s*Use\s*\|$")
TOKEN_SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")
TOKEN_ROW = re.compile(r"^\|\s*`(--[a-z0-9]+(?:-[a-z0-9]+)*)`\s*\|\s*`([^`|]+)`\s*\|[^|]*\|$")
COLOUR_VALUE = re.compile(r"^(#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})"
                          r"|(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(.*\))$", re.IGNORECASE)
LENGTH_VALUE = re.compile(r"^(0|[0-9]*\.?[0-9]+(?:px|rem|em|ch|ex|vw|vh|vmin|vmax|pt|pc|cm|mm|in|q|%))$", re.IGNORECASE)
LOOK = "look.md"


def read_tokens(text):
    # type: (str) -> tuple
    """(tokens, problem): every token row of ## Tokens in look.md as {name: value}, and the first
    problem as a fail line, or None. Without the section, or with a row that does not parse, the
    tokens are {}; any other problem keeps the tokens read (04_build scans with them)."""
    lines = section(text, "## Tokens")
    if lines is None:
        return {}, "look.md has no ## Tokens section"
    tokens = {}
    twice = None
    number = 0
    for line in lines:
        line = line.strip()
        if not line.startswith("|") or TOKEN_HEADER.match(line) or TOKEN_SEPARATOR.match(line):
            continue
        number += 1
        match = TOKEN_ROW.match(line)
        if not match:
            return {}, "look.md: row %d is not written as | `--name` | `value` | use |" % number
        name, value = match.group(1), match.group(2).strip()
        if name in tokens:
            twice = twice or name
        else:
            tokens[name] = value
    if not tokens:
        return tokens, "look.md: the token table has no rows"
    if twice:
        return tokens, "look.md: %s appears twice" % twice
    for kind in ("color", "radius"):
        if not any(name.startswith("--%s-" % kind) for name in tokens):
            return tokens, "look.md: the token table has no --%s- token" % kind
    for name, value in tokens.items():
        if name.startswith("--color-") and (not COLOUR_VALUE.match(value) or "var(" in value.lower()):
            return tokens, "look.md: %s is not a colour value" % name
        if name.startswith("--radius-") and not LENGTH_VALUE.match(value):
            return tokens, "look.md: %s is not a length" % name
    return tokens, None


def is_code_repository(folder):
    if os.path.exists(os.path.join(folder, ".git")):
        return True
    if any(os.path.exists(os.path.join(folder, name)) for name in MANIFESTS):
        return True
    return any(os.path.isfile(p) for p in glob.glob(os.path.join(glob.escape(folder), "*.csproj")))


def session_root(ws):
    # type: (str) -> str
    """The parent of the workspace when the workspace is named werk inside a code repository,
    else the workspace."""
    ws = os.path.abspath(ws)
    parent = os.path.dirname(ws)
    return parent if os.path.basename(ws) == "werk" and is_code_repository(parent) else ws


def normal(value):
    """A value as look.md and a file are compared: lower case, runs of white space as one space,
    trimmed, #abc as #aabbcc."""
    value = " ".join(value.lower().split())
    if re.match(r"^#[0-9a-f]{3,4}$", value):
        value = "#" + "".join(digit * 2 for digit in value[1:])
    return value


def url_end(text, at):
    """The index of the ) that ends the url( payload starting at at, or len(text). A quoted payload
    ends at its closing quote; nothing in a payload opens a comment."""
    index = at
    while index < len(text) and text[index] in " \t\n":
        index += 1
    if index < len(text) and text[index] in "'\"":
        quote = text.find(text[index], index + 1)
        index = len(text) if quote < 0 else quote + 1
    close = text.find(")", index)
    return len(text) if close < 0 else close


def comment_spans(text):
    """The (start, end) offsets of the comments in text: /* */ and <!-- --> (to the end of text when
    unclosed), and // to the end of its line. A url( payload opens none."""
    found = []
    at = 0
    while True:
        hits = [(text.find(opener, at), opener, closer) for opener, closer in COMMENTS if text.find(opener, at) >= 0]
        url = URL.search(text, at)
        if url and (not hits or url.start() < min(hits)[0]):
            at = url_end(text, url.end())
            continue
        if not hits:
            return found
        start, opener, closer = min(hits)
        end = text.find(closer or "\n", start + len(opener))
        end = len(text) if end < 0 else end + (len(closer) if closer else 0)
        found.append((start, end))
        at = end


def structure(text, start):
    """(index, char, opaque) of each character of text from start, in one walk. opaque is True for a
    character that does not count for structure (no ;, }, (, ), quote or line end in it counts):
    (a) a backslash and the character it escapes, whatever it is, in a string or outside one;
    (b) a /* ... */ comment, its marks included; (c) a quoted string, its quotes included, which
    opens at ' or " and ends at its closing quote or at an unescaped line break; (d) the payload of
    url( up to its closing ), where nothing opens a comment. Opaque text is
    never hidden from finding literals. Every structure decision of the scanner (where a value
    ends, where a parenthesis closes) reads this walk."""
    quote = None
    index = start
    while index < len(text):
        char = text[index]
        if quote == "*/":
            if text.startswith("*/", index):
                quote = None
                yield index, char, True
                index += 1
                char = text[index]
            yield index, char, True
            index += 1
            continue
        if char == "\\" and index + 1 < len(text):
            yield index, char, True
            yield index + 1, text[index + 1], True
            index += 2
            continue
        if quote and char == "\n":
            quote = None
        elif quote:
            if char == quote:
                quote = None
            yield index, char, True
            index += 1
            continue
        elif URL.match(text, index) and (index == 0 or not (text[index - 1].isalnum() or text[index - 1] in "_-")):
            for at in range(index, index + 4):
                yield at, text[at], False
            end = url_end(text, index + 4)
            for at in range(index + 4, end):
                yield at, text[at], True
            index = end
            continue
        elif char in "'\"" or text.startswith("/*", index):
            quote = "*/" if char == "/" else char
            yield index, char, True
            if quote == "*/":
                index += 1
                yield index, "*", True
            index += 1
            continue
        yield index, char, False
        index += 1


def closing_paren(text, at):
    """The index of the ) that closes the ( just before at, or len(text)."""
    depth = 1
    for index, char, opaque in structure(text, at):
        if not opaque:
            depth += {"(": 1, ")": -1}.get(char, 0)
            if depth == 0:
                return index
    return len(text)


def colours(text, comments):
    """(offset, literal) of every literal colour in text (Call 13); a function's arguments may span
    lines."""
    found = []
    for match in HEX.finditer(text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        line_end = text.find("\n", match.start())
        brace = text.find("{", line_start, len(text) if line_end < 0 else line_end)
        in_selector = match.start() < brace
        digits = match.group(1).isdigit() and len(match.group(1)) < 5
        in_comment = any(start <= match.start() < end for start, end in comments)
        if not (in_selector or AFTER_HREF.search(text[line_start:match.start()]) or (digits and in_comment)):
            found.append((match.start(), match.group(0)))
    for match in FUNCTION.finditer(text):
        close = closing_paren(text, match.end())
        if "var(" not in text[match.end():close].lower():
            found.append((match.start(), text[match.start():close + 1]))
    return sorted(found)


def value_end(text, start):
    """The end of the declaration value starting at start (just after the colon): the first ; or }
    outside parentheses and outside opaque text (structure()), or the end of a line that holds a
    value after the colon when every parenthesis opened is closed."""
    depth = 0
    has_value = False
    for index, char, opaque in structure(text, start):
        if opaque:
            has_value = True
        elif depth == 0 and char in ";}":
            return index
        elif char == "\n":
            if has_value and depth == 0:
                return index
        elif not char.isspace():
            has_value = True
            depth = max(0, depth + {"(": 1, ")": -1}.get(char, 0))
    return len(text)


def lengths(value, offset=0):
    """(offset, length) of the non-zero lengths and percentages in value, which starts at offset."""
    return [(offset + match.start(), match.group(0)) for match in LENGTH.finditer(value)
            if float(match.group(1)) != 0]


def literals(text, tokens):
    # type: (str, dict) -> list
    """(line number, kind, value, hint) of every literal in text, by line (spans() without the last
    line)."""
    return [(first, kind, value, hint) for first, _, kind, value, hint in spans(text, tokens)]


def spans(text, tokens):
    # type: (str, dict) -> list
    """(first line, last line, kind, value, hint) of every literal in text, by first line; a
    declaration or a function may span lines, and each literal keeps the lines it is on. kind is colour (hint
    "use var(--name)" when a token holds the same value, else ""), radius, custom (a custom property
    holding a literal that is not a token) or token (a token holding another value than look.md;
    hint "<here> here, <look.md's> in look.md")."""
    same = {}
    for name, value in tokens.items():
        same.setdefault(normal(value), name)

    def line_of(offset):
        return text.count("\n", 0, offset) + 1

    found = []
    masked = text
    at = 0
    while True:
        match = CUSTOM.search(text, at)
        if not match:
            break
        name, end = match.group(1), value_end(text, match.end())
        at = max(end, match.end())
        raw = text[match.end():end]
        held = colours(raw, []) + (lengths(raw) if "radius" in name.lower() else [])
        if not held:
            continue
        lines = sorted((line_of(match.end() + offset), line_of(match.end() + offset + len(literal) - 1))
                       for offset, literal in held)
        value = " ".join(raw.split())
        if name not in tokens:
            found += [(first, last, "custom", name, "") for first, last in lines]
        elif normal(value) != normal(tokens[name]):
            found += [(first, last, "token", name, "%s here, %s in look.md" % (value, tokens[name]))
                      for first, last in lines]
        blank = "".join(char if char == "\n" else " " for char in text[match.start():end])
        masked = masked[:match.start()] + blank + masked[end:]
    for offset, value in colours(masked, comment_spans(masked)):
        name = same.get(normal(value))
        found.append((line_of(offset), line_of(offset + len(value) - 1), "colour", " ".join(value.split()),
                      "use var(%s)" % name if name else ""))
    for match in RADIUS.finditer(masked):
        for offset, value in lengths(masked[match.end():value_end(masked, match.end())], match.end()):
            found.append((line_of(offset), line_of(offset), "radius", value, ""))
    return sorted(found, key=lambda item: item[0])


def describe(path, item):
    number, kind, value, hint = item
    if kind == "colour":
        what = "the colour %s is not a token%s" % (value, "; " + hint if hint else "")
    elif kind == "radius":
        what = "the radius %s is not a token" % value
    elif kind == "custom":
        what = "%s holds a literal but is not in look.md" % value
    else:
        what = "%s is %s" % (value, hint)
    return "%s:%d: %s" % (path, number, what)


def git(root, *args):
    """(exit code, stdout) of a read-only git command in root."""
    try:
        git_exe = shutil.which("git") or "git"
        result = subprocess.run([git_exe, "-c", "core.quotepath=off"] + list(args), cwd=root,
                                capture_output=True, text=True, errors="replace",
                                env=dict(os.environ, GIT_LITERAL_PATHSPECS="1"))
    except OSError:
        return 127, ""
    return result.returncode, result.stdout


def added_lines(root, base, path):
    """The line numbers git diff -U0 base adds to path, or None when git fails."""
    code, out = git(root, "diff", "-U0", "--no-color", "--no-ext-diff", base, "--", path)
    if code != 0:
        return None
    lines = set()
    for line in out.splitlines():
        match = HUNK.match(line)
        if match:
            start = int(match.group(1))
            lines.update(range(start, start + int(match.group(2) or 1)))
    return lines


def changed_files(root, base, ws):
    """Front-end files changed since base or untracked, relative to root, outside the workspace
    (none when the workspace is the session root), or None when git fails."""
    diff = git(root, "diff", "--name-only", "-z", "--relative", base, "--")
    others = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    if diff[0] != 0 or others[0] != 0:
        return None
    names = diff[1].split("\0") + others[1].split("\0")
    inside = os.path.relpath(ws, root).replace("\\", "/")
    return sorted(set(name for name in names if name.lower().endswith(FRONT_END)
                      and os.path.isfile(os.path.join(root, name))
                      and inside != "." and not name.startswith(inside + "/")))


def tracked(root, path):
    """True when git tracks path, False when not, None when git fails."""
    code, out = git(root, "ls-files", "-z", "--", path)
    return None if code != 0 else bool(out.strip("\0"))


def is_commit(root, base):
    """True when base, lower-cased, is 7 to 40 hex digits that begin the id of a commit (a branch
    or tag that looks like hex is not one)."""
    base = base.lower()
    if not COMMIT_ID.match(base):
        return False
    code, out = git(root, "rev-parse", "--verify", "--quiet", base + "^{commit}")
    return code == 0 and out.strip().startswith(base)


def read_base(text):
    for line in section(text, "## Base") or []:
        line = line.strip().lstrip("-* ").strip("`").strip()
        if line:
            return line
    return None


def listed_files(text, root):
    """(relative paths listed under ## Files, problem or None)."""
    real_root = os.path.realpath(root)
    listed = []
    for line in section(text, "## Files") or []:
        match = LISTED.match(line)
        if not match:
            continue
        path = match.group(1).strip()
        real = os.path.realpath(os.path.join(root, path))
        try:
            inside_root = os.path.commonpath([real, real_root]) == real_root
        except ValueError:
            inside_root = False
        if os.path.isabs(path) or not inside_root:
            return listed, "build.md: %s is outside the project" % path
        if not os.path.isfile(real):
            return listed, "build.md: %s does not exist" % path
        listed.append(os.path.normpath(path).replace("\\", "/"))
    return listed, None


def to_scan(ws, folder, root, text):
    """(files, problem): files as (name, absolute path, line numbers or None for whole), by name. A
    listed file is named from the session root, a run folder file from the run folder. In a git work
    tree, ## Base is needed when a file is listed, and always in the nested layout, where every
    changed front-end file must be listed."""
    listed, problem = listed_files(text, root)
    if problem:
        return [], problem
    lines = dict((path, None) for path in listed)
    nested = root != os.path.abspath(ws)
    if (listed or nested) and git(root, "rev-parse", "--is-inside-work-tree")[1].strip() == "true":
        base = read_base(text)
        if base is None:
            return [], "build.md has no ## Base: write the commit git rev-parse HEAD gave before the first edit"
        if not is_commit(root, base):
            return [], "build.md: ## Base %s is not a commit" % base
        base = base.lower()
        changed = changed_files(root, base, ws)
        if changed is None:
            return [], "git could not list the files changed since %s" % base
        for path in changed:
            if path not in lines:
                return [], "%s changed but is not listed in build.md" % path
        for path in listed:
            known = tracked(root, path)
            lines[path] = added_lines(root, base, path) if known else None
            if known is None or (known and lines[path] is None):
                return [], "%s: git diff failed, so its changed lines are unknown" % path
    files = [(path, os.path.join(root, path), lines[path]) for path in listed if path.lower().endswith(FRONT_END)]
    for here, dirs, names in os.walk(folder):
        dirs.sort()
        for name in names:
            if name.lower().endswith(FRONT_END):
                path = os.path.join(here, name)
                files.append((os.path.relpath(path, folder).replace("\\", "/"), path, None))
    return sorted(files), None


def verdict(fact, line, code):
    print(fact)
    print(line)
    return code


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def main():
    ws, folder = sys.argv[1], sys.argv[2]
    root = session_root(ws)
    look = os.path.join(ws, "_shared", LOOK)
    if not os.path.isfile(look):
        return verdict("look.md: not found", UNUSABLE, 1)
    tokens, problem = read_tokens(read(look))
    if problem and problem.startswith(("look.md has no ## Tokens", "look.md: row ")):
        return verdict("look.md: %s" % problem, UNUSABLE, 1)
    build = os.path.join(folder, "build.md")
    if not os.path.isfile(build):
        return verdict("look.md: %d tokens; build.md: not found" % len(tokens), "build.md is missing", 1)
    files, problem = to_scan(ws, folder, root, read(build))
    if problem:
        return verdict("look.md: %d tokens; build.md read" % len(tokens), problem, 1)
    if not files:
        return verdict("build: 0 files scanned",
                       "nothing to scan: no front-end file in the run folder or in build.md", 1)
    found = []
    for path, full, lines in files:
        found += [describe(path, (first, kind, value, hint)) for first, last, kind, value, hint in spans(read(full), tokens)
                  if lines is None or any(number in lines for number in range(first, last + 1))]
    fact = "build: %d files scanned, %d %s" % (len(files), len(found), "literal" if len(found) == 1 else "literals")
    if found:
        return verdict(fact, found[0], 1)
    return verdict(fact, "build: %d files scanned, no literal colour or radius outside the tokens" % len(files), 0)


if __name__ == "__main__":
    sys.exit(main())
