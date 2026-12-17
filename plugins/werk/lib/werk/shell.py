"""Shell syntax for the guard: the write targets a Bash command names.

The guard is a best-effort reader of plain shell commands; it never raises. It reads:

1. Words, with single quotes, double quotes and backslash escapes removed. Each word
   knows whether any part of it was quoted.
2. The separators ; && || | |& & and newline in the plain state, comments (a # at the
   start of a word, up to the next newline) and backslash-newline joins. A newline right
   after | && or || does not end the list: the command goes on on the next line.
3. The redirects > >> >| &> &>> with or without an unquoted fd number (ASCII digits) in front: the next
   word is a write target. >& followed by an unquoted digit string or - has no target;
   >& followed by any other word targets that word. A quoted digit string is a word.
   < <& <> <<< read their word and it is not a target.
4. Here-documents (<< and <<-): the next word is the delimiter, quotes removed. The body
   starts after the next unquoted newline and ends at the line equal to the delimiter
   (leading tabs stripped for <<-). With an unquoted delimiter a backslash-newline joins
   body lines first, as Bash does. Body text is never read as commands; with no end line
   the rest of the text is body.
5. Scopes: ( and $( open one, ) closes it, a stray ) is ignored. A cd inside a scope
   does not change the folder outside it.
6. cd and pushd change the folder of later commands in the same scope, unless the command
   is part of a pipeline or of an and-or list sent to the background. cd with no word,
   cd -, popd, pushd with no word or +N/-N, and a folder word that starts with ~, holds
   $ or a backtick or cannot be resolved (item 8) make the folder unknown: relative
   targets are skipped until the scope ends or a cd to an absolute folder.
7. The write commands tee, touch, rm (every operand), cp, mv (the last of two or more
   operands), sed with -i or --in-place (the file operands), and truncate (every file
   operand after its options), named by the first word after any NAME=value words and the keywords
   ! { if then else elif do while until time (/bin/rm counts as rm). Words starting
   with - are options; after -- every word is an operand. recursive_removals gives the
   operands of an rm with -r, -R or --recursive (alone or in a cluster such as -rf).
   PowerShell write cmdlets (Set-Content, Add-Content, Clear-Content, Out-File, Tee-Object,
   New-Item, Remove-Item, Copy-Item, Move-Item, Rename-Item, Set-Location, Push-Location,
   Pop-Location) and cmd.exe write commands (del, erase, rd, rmdir, copy, xcopy, move, ren,
   rename, cd /d) and redirects with Windows backslash paths are also read.
8. A target word with a $ or backtick that is not single-quoted or escaped, an unquoted
   * ? [ or {, or an unquoted ~ at its start, cannot be resolved and is skipped. So is
   an empty word.
9. An unbalanced quote: the open word is dropped, everything read before it counts.

Cannot see: paths in variables or built by expansion, options that take a value
(cp -t, touch -r), wrappers (sudo, env, xargs, find -delete), other programs that write
(dd, ln, install, python3 -c, scripts, a tool's output argument),
[[ a > b ]] and (( a > b )), the <> redirect (read as input), case patterns, ANSI-C quotes, process substitution, aliases, functions,
eval, backtick command substitution as a scope, CDPATH, cd -P through symlinks. It
knows nothing about workspaces.
"""
import os
import re

WRITERS_EVERY = ("tee", "touch", "rm")
WRITERS_LAST = ("cp", "mv")
KEYWORDS = ("!", "{", "if", "then", "else", "elif", "do", "while", "until", "time")
SEPARATORS = (";", "\n", "&")
# Words of compound commands that command_words leaves out where a command name would be.
COMPOUND = ("if", "then", "elif", "else", "fi", "while", "until", "do", "done", "esac", "{", "}", "!",
            "time")
_ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def _ascii_digits(text):
    # type: (str) -> bool
    """A file descriptor or a stack index: ASCII digits only (str.isdigit also takes "²")."""
    return bool(text) and all(char in "0123456789" for char in text)


class Word(str):
    """A shell word with quotes and escapes removed.

    quoted: some part of it was quoted or escaped. unresolved: it holds an expansion or a
    glob (item 8 of the module docstring). assign: it is a NAME=value word.
    """

    def __new__(cls, text, quoted=False, unresolved=False, assign=False):
        word = str.__new__(cls, text)
        word.quoted = quoted
        word.unresolved = unresolved
        word.assign = assign
        return word


class _Lexer(object):
    def __init__(self, text):
        self.text = text
        self.i = 0
        self.tokens = []
        self.scopes = []  # None for "(", the saved partial word for "$("
        self.opener = None  # the <<- flag while a delimiter word is awaited
        self.pending = []  # (strip tabs, delimiter, quoted) of opened here-documents
        self.reset()

    # -- the word being read

    def reset(self):
        self.buf = []
        self.in_word = False
        self.quoted = False
        self.unresolved = False
        self.plain_prefix = 0  # length of the leading run of unquoted characters
        self.all_plain = True

    def save(self):
        return (self.buf, self.in_word, self.quoted, self.unresolved, self.plain_prefix, self.all_plain)

    def restore(self, saved):
        self.buf, self.in_word, self.quoted, self.unresolved, self.plain_prefix, self.all_plain = saved

    def add(self, char, quoted=False, live=False):
        if not quoted and not self.buf and char == "~":
            self.unresolved = True
        if not quoted and char in "*?[{":
            self.unresolved = True
        if live:
            self.unresolved = True
        if quoted:
            self.quoted = True
            self.all_plain = False
        elif self.all_plain:
            self.plain_prefix += 1
        self.buf.append(char)
        self.in_word = True

    def end_word(self):
        if not self.in_word:
            return
        text = "".join(self.buf)
        eq = text.find("=")
        assign = bool(_ASSIGN.match(text)) and eq < self.plain_prefix
        word = Word(text, self.quoted, self.unresolved, assign)
        self.reset()
        if self.opener is not None:
            self.pending.append((self.opener, text, word.quoted))
            self.opener = None
        else:
            self.tokens.append(("word", word))

    def fd_number(self):
        """At a redirect: drop the word read so far when it is an unquoted digit string."""
        if self.in_word and not self.quoted and _ascii_digits("".join(self.buf)):
            self.reset()

    def op(self, text):
        self.end_word()
        self.opener = None  # an operator where a delimiter was due: no here-document
        self.tokens.append(("op", text))

    # -- quoted spans

    def single(self):
        end = self.text.find("'", self.i)
        if end < 0:
            return False
        self.in_word = True
        self.quoted = True
        self.all_plain = False
        for char in self.text[self.i:end]:
            self.add(char, quoted=True)
        self.i = end + 1
        return True

    def double(self):
        text = self.text
        self.in_word = True
        self.quoted = True
        self.all_plain = False
        while self.i < len(text):
            char = text[self.i]
            self.i += 1
            if char == '"':
                return True
            if char == "\\" and self.i < len(text):
                nxt = text[self.i]
                if nxt == "\n":
                    self.i += 1
                    continue
                if nxt in '$`"\\':
                    self.add(nxt, quoted=True)
                    self.i += 1
                    continue
            self.add(char, quoted=True, live=char in "$`")
        return False

    # -- here-document bodies

    def bodies(self):
        """After an unquoted newline: skip the body of every pending here-document."""
        text = self.text
        while self.pending:
            strip, delimiter, quoted = self.pending[0]
            if self.i >= len(text):
                break
            line = ""
            while True:
                end = text.find("\n", self.i)
                end = len(text) if end < 0 else end
                part = text[self.i:end]
                self.i = end + 1
                trailing = len(part) - len(part.rstrip("\\"))
                if quoted or trailing % 2 == 0 or end >= len(text):
                    line += part
                    break
                line += part[:-1]
            if (line.lstrip("\t") if strip else line) == delimiter:
                self.pending.pop(0)
        self.pending = []

    # -- the walk

    def run(self):
        text = self.text
        while self.i < len(text):
            char = text[self.i]
            two = text[self.i:self.i + 2]
            if char == "'":
                self.i += 1
                if not self.single():
                    return self.tokens
            elif char == '"':
                self.i += 1
                if not self.double():
                    return self.tokens
            elif char == "\\":
                if two == "\\\n":
                    self.i += 2
                    continue
                if self.i + 1 < len(text):
                    self.add(text[self.i + 1], quoted=True)
                self.i += 2
            elif char == "#" and not self.in_word:
                end = text.find("\n", self.i)
                self.i = len(text) if end < 0 else end
            elif char in " \t\r":
                self.end_word()
                self.i += 1
            elif char == "\n":
                self.end_word()
                if not self.tokens or self.tokens[-1] not in (("op", "|"), ("op", "&&"), ("op", "||")):
                    self.op("\n")  # after | && || the list goes on to the next line
                self.i += 1
                self.bodies()
            elif two == "$(":
                self.scopes.append(self.save())
                self.reset()
                self.op("$(")
                self.i += 2
            elif char in "$`":
                self.add(char, live=True)
                self.i += 1
            elif char == "(":
                self.scopes.append(None)
                self.op("(")
                self.i += 1
            elif char == ")":
                self.i += 1
                if not self.scopes:
                    self.end_word()
                    continue
                saved = self.scopes.pop()
                self.op(")")
                if saved is not None:
                    self.restore(saved)
                    self.in_word = True
                    self.unresolved = True
                    self.all_plain = False
            elif char == ";":
                self.op(";")
                self.i += 1
            elif two in ("&&", "||"):
                self.op(two)
                self.i += 2
            elif two == "&>":
                self.end_word()
                self.i += 2
                kind = ">"
                if text.startswith(">", self.i):
                    kind = ">>"
                    self.i += 1
                self.op(kind)
            elif char == "&":
                self.op("&")
                self.i += 1
            elif char == "|":
                self.op("|")
                self.i += 2 if two == "|&" else 1
            elif char == ">":
                self.fd_number()
                self.i += 1
                kind = ">"
                if text.startswith(">", self.i):
                    kind = ">>"
                    self.i += 1
                elif text.startswith("|", self.i):
                    self.i += 1
                elif text.startswith("&", self.i):
                    kind = ">&"
                    self.i += 1
                self.op(kind)
            elif char == "<":
                self.fd_number()
                if text.startswith("<<<", self.i):
                    self.op("<")
                    self.i += 3
                elif two == "<<":
                    self.end_word()
                    self.i += 2
                    strip = text.startswith("-", self.i)
                    self.i += 1 if strip else 0
                    self.opener = strip
                else:
                    self.op("<")
                    self.i += 2 if text[self.i + 1:self.i + 2] in ("&", ">") else 1
            else:
                self.add(char)
                self.i += 1
        self.end_word()
        return self.tokens


def _dups(tokens):
    """>& WORD: no target for an unquoted digit string or -, else a plain > redirect."""
    out = []
    i = 0
    while i < len(tokens):
        kind, text = tokens[i]
        if kind == "op" and text == ">&":
            nxt = tokens[i + 1] if i + 1 < len(tokens) else ("op", "")
            if nxt[0] == "word" and not nxt[1].quoted and (_ascii_digits(nxt[1]) or nxt[1] == "-"):
                i += 2
                continue
            if nxt[0] == "word" or nxt == ("op", "$("):
                out.append(("op", ">"))
            i += 1
            continue
        out.append(tokens[i])
        i += 1
    return out


def lex(text):
    # type: (str) -> list
    """("word", Word) and ("op", str) tokens of shell text. Never raises.

    Operators: ; && || | & newline, ( $( ) for scopes, > >> for write redirects, < for a
    redirect whose word is read but not written.
    """
    return _dups(_Lexer(text).run())


# -- the target finder: tokens -> a tree of scopes, then a walk with the current folder

class _Command(object):
    def __init__(self):
        self.items = []  # ("word", Word), ("op", ">" | ">>" | "<"), ("scope", list)
        self.scope = None  # the list of a ( ) group


class _Frame(object):
    """One scope while it is parsed: its finished and-or lists and the parts still open."""

    def __init__(self):
        self.items, self.andor, self.pipe, self.cmd = [], [], [], None

    def add(self, item):
        self.cmd = self.cmd or _Command()
        self.cmd.items.append(item)

    def attach(self, inner, opener):
        if self.cmd is None and opener == "(":
            self.cmd = _Command()
            self.cmd.scope = inner
        else:
            self.add(("scope", inner))

    def separate(self, text):
        if self.cmd is not None:
            self.pipe.append(self.cmd)
        self.cmd = None
        if text == "|":
            return
        if self.pipe:
            self.andor.append(self.pipe)
        self.pipe = []
        if text in ("&&", "||"):
            return
        if self.andor:
            self.items.append((self.andor, text == "&"))
        self.andor = []

    def finish(self):
        self.separate(";")
        return self.items


def _parse(tokens):
    """The scope tree of the tokens: a scope is a list of (and-or list, in background), an
    and-or list a list of pipelines, a pipeline a list of _Command. No recursion, so any
    depth of nesting is read."""
    stack = []  # (frame, opener) of the scopes around the current one
    frame = _Frame()
    for kind, text in tokens:
        if kind == "word" or text in (">", ">>", "<"):
            frame.add((kind, text))
        elif text in ("(", "$("):
            stack.append((frame, text))
            frame = _Frame()
        elif text == ")" and stack:
            inner = frame.finish()
            frame, opener = stack.pop()
            frame.attach(inner, opener)
        else:
            frame.separate(text)
    inner = frame.finish()
    while stack:  # scopes left open at the end of the text
        frame, opener = stack.pop()
        frame.attach(inner, opener)
        inner = frame.finish()
    return inner


class _Finder(object):
    def __init__(self, cwd):
        self.cwd = cwd
        self.out = []
        self.recursive = []  # the operands of rm with a recursive flag, also in out

    def target(self, word, here, recursive=False):
        if word.unresolved or not word:
            return
        if os.path.isabs(word) or word.startswith("/"):
            found = (str(word), here or self.cwd)
        elif here is not None:
            # a leading ~ here is literal (quoted), so it must not be expanded later
            found = (os.path.join(".", word) if word.startswith("~") else str(word), here)
        else:
            return
        self.out.append(found)
        if recursive:
            self.recursive.append(found)

    def scope(self, items, here):
        """Walk a scope and every scope inside it with an explicit stack: depth cannot raise."""
        stack = [self._walk(items, here)]
        while stack:
            try:
                inner = next(stack[-1])
            except StopIteration:
                stack.pop()
                continue
            stack.append(self._walk(*inner))

    def _walk(self, items, here):
        """Generator over one scope; it yields (items, folder) for each scope inside it."""
        for andor, background in items:
            now = here
            for pipe in andor:
                if len(pipe) > 1:
                    for cmd in pipe:
                        yield from self._command(cmd, now)
                else:
                    now = yield from self._command(pipe[0], now)
            if not background:
                here = now

    def _command(self, cmd, here):
        """Generator over one command: yields its scopes, returns the folder for the commands after it."""
        if cmd.scope is not None:
            yield (cmd.scope, here)
        words = []
        redirect = None
        for kind, value in cmd.items:
            if kind == "scope":
                yield (value, here)
            elif kind == "op":
                redirect = value
            elif redirect is not None:
                if redirect != "<":
                    self.target(value, here)
                redirect = None
            else:
                words.append(value)
        if cmd.scope is not None:
            return here
        while words and (words[0].assign or (words[0] in KEYWORDS and not words[0].quoted)):
            words.pop(0)
        if not words:
            return here
        name, args = words[0], words[1:]
        if name in ("cd", "pushd", "popd"):
            return _change_folder(name, args, here)
        base = os.path.basename(name)
        if name.unresolved:
            return here
        if base == "sed":
            for word in _sed_targets(args):
                self.target(word, here)
            return here
        if base == "truncate":
            for word in _truncate_targets(args):
                self.target(word, here)
            return here
        if base not in WRITERS_EVERY + WRITERS_LAST:
            return here
        operands = _operands(args)
        if base in WRITERS_EVERY:
            recursive = base == "rm" and _recursive(args)
            for word in operands:
                self.target(word, here, recursive)
        elif len(operands) >= 2:
            self.target(operands[-1], here)
        return here


def _sed_targets(args):
    """File operands of sed when -i or --in-place is given; empty when sed only prints."""
    in_place = False
    has_script = False
    operands = []
    options = True
    i = 0
    while i < len(args):
        word = args[i]
        if not options:
            operands.append(word)
            i += 1
            continue
        if word == "--":
            options = False
            i += 1
            continue
        if word == "--in-place" or word.startswith("--in-place="):
            in_place = True
            i += 1
            continue
        if word in ("--expression", "--file"):
            has_script = True
            i += 2
            continue
        if word.startswith(("--expression=", "--file=")):
            has_script = True
            i += 1
            continue
        if word.startswith("--"):
            i += 1
            continue
        if word.startswith("-") and len(word) > 1:
            cluster = word[1:]
            for idx, char in enumerate(cluster):
                if char == "i":
                    in_place = True
                    # BSD sed -i '' takes an empty suffix word before the script or flags.
                    if idx == len(cluster) - 1 and i + 1 < len(args) and args[i + 1] == "":
                        i += 1
                    break
                if char in ("e", "f"):
                    has_script = True
                    if idx == len(cluster) - 1:
                        i += 1
                    break
                if char == "l":
                    if idx == len(cluster) - 1:
                        i += 1
                    break
            i += 1
            continue
        operands.append(word)
        i += 1
    if not in_place:
        return []
    return operands if has_script else operands[1:]


def _truncate_targets(args):
    """File operands of truncate, skipping the values of -s/--size and -r/--reference."""
    operands = []
    options = True
    i = 0
    while i < len(args):
        word = args[i]
        if not options:
            operands.append(word)
            i += 1
            continue
        if word == "--":
            options = False
            i += 1
            continue
        if word in ("--size", "--reference"):
            i += 2
            continue
        if word.startswith("--"):
            i += 1
            continue
        if word.startswith("-") and len(word) > 1:
            cluster = word[1:]
            for idx, char in enumerate(cluster):
                if char in ("s", "r"):
                    if idx == len(cluster) - 1:
                        i += 1
                    break
            i += 1
            continue
        operands.append(word)
        i += 1
    return operands


def _operands(args):
    out = []
    options = True
    for word in args:
        if options and word == "--":
            options = False
        elif not (options and word.startswith("-")):
            out.append(word)
    return out


def _recursive(args):
    """rm args hold -r, -R or --recursive before --, alone or in a cluster such as -fr."""
    for word in args:
        if word == "--":
            return False
        if word == "--recursive" or (word.startswith("-") and not word.startswith("--")
                                     and ("r" in word[1:] or "R" in word[1:])):
            return True
    return False


def _change_folder(name, args, here):
    """The folder after cd, pushd or popd; None when it cannot be known."""
    if name == "popd":
        return None
    operands = []
    for j, word in enumerate(args):
        if word == "--":
            operands = args[j + 1:]
            break
        if word == "-" or not word.startswith("-"):
            operands = args[j:]
            break
    if not operands:
        return None
    word = operands[0]
    if word == "-" or word.unresolved or word.startswith("~") or "$" in word or "`" in word:
        return None
    if name == "pushd" and word[:1] in "+-" and _ascii_digits(word[1:]):
        return None
    if os.path.isabs(word) or word.startswith("/"):
        return os.path.normpath(word)
    if here is None:
        return None
    return os.path.normpath(os.path.join(here, word))


def command_words(cmd):
    # type: (str) -> list
    """The words of every simple command in cmd, in every scope, pipeline part and and-or part.

    Leading NAME=value words and keywords are dropped; redirect words are left out. A ( ) group
    gives its inner commands, not a command of its own. Never raises.
    """
    out = []
    header = False  # a for, select or case header still waits for its "in" line
    tokens = _dups(_WinLexer(cmd).run()) if _looks_windows(cmd) else lex(cmd)
    stack = [_parse(tokens)]
    while stack:
        for andor, _ in stack.pop():
            for pipe in andor:
                for command in pipe:
                    if command.scope is not None:
                        stack.append(command.scope)
                    words = []
                    redirect = False
                    for kind, value in command.items:
                        if kind == "scope":
                            stack.append(value)
                        elif kind == "op":
                            redirect = True
                        elif redirect:
                            redirect = False
                        else:
                            words.append(value)
                    if header and words and words[0] == "in" and not words[0].quoted:
                        header = False
                        continue  # for NAME, newlines, then in WORDS: the rest of the header
                    words, header = _simple(words)
                    if words:
                        out.append(words)
    return out


def _simple(words):
    # type: (list) -> tuple
    """(words, open header) of a simple command: leading NAME=value words, compound keywords
    and the headers for NAME in WORDS, select NAME in WORDS, case WORD in, function NAME
    dropped. open header: a for, select or case header without its "in", which may follow
    on a later line."""
    while words:
        first = words[0]
        if first.assign or (first in COMPOUND and not first.quoted):
            words = words[1:]
        elif first.quoted:
            break
        elif first in ("for", "select", "case"):
            return [], "in" not in words[2:3]  # the whole command is the header
        elif first == "function":
            words = words[2:]
        else:
            break
    return words, False


_WIN_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|[A-Za-z0-9._-]\\(?:[A-Za-z0-9._-]|[ \t'\"&|;>]|$))")
_WIN_CMD_RE = re.compile(
    r"(?i)(?:^|[\s;|&(])(?:"
    r"set-content|add-content|clear-content|out-file|tee-object|new-item|remove-item|"
    r"copy-item|move-item|rename-item|set-location|push-location|pop-location|"
    r"sc|ac|clc|ni|ri|cpi|mi|rni|sl|"
    r"del|erase|rd|rmdir|copy|xcopy|move|ren|rename|"
    r"cd\s+/d|chdir"
    r")(?:\.exe)?(?=$|[\s;|&)])"
)
_PS_FIRST_WRITERS = frozenset(("set-content", "sc", "add-content", "ac", "clear-content", "clc",
                               "out-file", "tee-object"))
_PS_REMOVE_WRITERS = frozenset(("remove-item", "ri"))
_PS_DEST_WRITERS = frozenset(("copy-item", "cpi", "move-item", "mi"))
_PS_VALUE_FLAGS = frozenset((
    "-value", "-encoding", "-filter", "-include", "-exclude", "-inputobject", "-width",
    "-delimiter", "-stream", "-credential", "-itemtype", "-type", "-property", "-newname",
    "-name", "-depth", "-erroraction", "-warningaction", "-outvariable", "-errorvariable",
))
_CMD_EVERY_WRITERS = frozenset(("del", "erase", "rd", "rmdir"))
_CMD_DEST_WRITERS = frozenset(("copy", "xcopy", "move"))


def _looks_windows(cmd):
    # type: (str) -> bool
    if "<<" in cmd:
        return False
    return bool(_WIN_CMD_RE.search(cmd) or _WIN_PATH_RE.search(cmd) or "*>" in cmd)


def _win_cmd_name(word):
    # type: (str) -> str
    name = re.split(r"[/\\]", str(word))[-1].lower()
    for ext in (".exe", ".cmd", ".bat"):
        if name.endswith(ext):
            name = name[:-len(ext)]
            break
    return name


def _is_win_abs(path):
    # type: (str) -> bool
    if os.path.isabs(path):
        return True
    return len(path) >= 3 and path[0].isalpha() and path[1] == ":" and path[2] in ("\\", "/")


def _win_norm_path(path):
    # type: (str) -> str
    if os.sep == "/":
        path = path.replace("\\", "/")
    else:
        path = path.replace("/", "\\")
    return path


class _WinLexer(object):
    """Best-effort tokenizer for PowerShell and cmd.exe where backslash is a path separator."""

    def __init__(self, text):
        self.text = text
        self.i = 0
        self.tokens = []
        self.scopes = []
        self.reset()

    def reset(self):
        self.buf = []
        self.in_word = False
        self.quoted = False
        self.unresolved = False

    def save(self):
        return (self.buf, self.in_word, self.quoted, self.unresolved)

    def restore(self, saved):
        self.buf, self.in_word, self.quoted, self.unresolved = saved

    def add(self, char, quoted=False, live=False):
        if not quoted and not self.buf and char == "~":
            self.unresolved = True
        if not quoted and char in "*?[{":
            self.unresolved = True
        if live:
            self.unresolved = True
        if quoted:
            self.quoted = True
        self.buf.append(char)
        self.in_word = True

    def end_word(self):
        if not self.in_word:
            return
        text = "".join(self.buf)
        self.tokens.append(("word", Word(text, self.quoted, self.unresolved, False)))
        self.reset()

    def fd_or_star(self):
        if self.in_word and not self.quoted:
            raw = "".join(self.buf)
            if _ascii_digits(raw) or raw == "*":
                self.reset()

    def op(self, text):
        self.end_word()
        self.tokens.append(("op", text))

    def single(self):
        text = self.text
        self.in_word = True
        self.quoted = True
        while self.i < len(text):
            char = text[self.i]
            self.i += 1
            if char == "'":
                if self.i < len(text) and text[self.i] == "'":
                    self.add("'", quoted=True)
                    self.i += 1
                    continue
                return True
            self.add(char, quoted=True)
        return False

    def double(self):
        text = self.text
        self.in_word = True
        self.quoted = True
        while self.i < len(text):
            char = text[self.i]
            self.i += 1
            if char == '"':
                if self.i < len(text) and text[self.i] == '"':
                    self.add('"', quoted=True)
                    self.i += 1
                    continue
                return True
            if char == "`" and self.i < len(text):
                self.add(text[self.i], quoted=True)
                self.i += 1
                continue
            self.add(char, quoted=True, live=(char == "$"))
        return False

    def run(self):
        text = self.text
        while self.i < len(text):
            char = text[self.i]
            two = text[self.i:self.i + 2]
            if char == "'":
                self.i += 1
                if not self.single():
                    return self.tokens
            elif char == '"':
                self.i += 1
                if not self.double():
                    return self.tokens
            elif char == "#" and not self.in_word:
                end = text.find("\n", self.i)
                self.i = len(text) if end < 0 else end
            elif char in " \t\r":
                self.end_word()
                self.i += 1
            elif char == "\n":
                self.end_word()
                if not self.tokens or self.tokens[-1] not in (("op", "|"), ("op", "&&"), ("op", "||")):
                    self.op("\n")
                self.i += 1
            elif two == "$(":
                self.scopes.append(self.save())
                self.reset()
                self.op("$(")
                self.i += 2
            elif char == "$":
                self.add(char, live=True)
                self.i += 1
            elif char == "(":
                self.scopes.append(None)
                self.op("(")
                self.i += 1
            elif char == ")":
                self.i += 1
                if not self.scopes:
                    self.end_word()
                    continue
                saved = self.scopes.pop()
                self.op(")")
                if saved is not None:
                    self.restore(saved)
                    self.in_word = True
                    self.unresolved = True
            elif char == ";":
                self.op(";")
                self.i += 1
            elif two in ("&&", "||"):
                self.op(two)
                self.i += 2
            elif char == "&":
                rest = text[self.i + 1:].lstrip(" \t\r")
                self.op("&" if (not rest or rest.startswith("\n")) else ";")
                self.i += 1
            elif char == "|":
                self.op("|")
                self.i += 1
            elif char == ">":
                self.fd_or_star()
                self.i += 1
                kind = ">"
                if text.startswith(">", self.i):
                    kind = ">>"
                    self.i += 1
                elif text.startswith("&", self.i):
                    kind = ">&"
                    self.i += 1
                self.op(kind)
            elif char == "<":
                self.fd_or_star()
                self.op("<")
                self.i += 1
            else:
                self.add(char)
                self.i += 1
        self.end_word()
        return self.tokens


def _split_ps_paths(word):
    """Split unquoted comma-separated PowerShell path lists (e.g. a.txt,b.txt)."""
    if word.quoted or "," not in word:
        return [word]
    return [Word(part, False, word.unresolved, False) for part in word.split(",") if part]


def _ps_parse(args):
    """Parse PowerShell cmdlet arguments into (named dict, flags set, positional list)."""
    named = {}
    flags = set()
    positional = []
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            positional.extend(args[i + 1:])
            break
        if word.startswith("-") and len(word) > 1:
            low = word.lower()
            if ":" in low:
                key, val = low.split(":", 1)
                orig_val = word.split(":", 1)[1]
                flags.add(key)
                if val not in ("$true", "$false"):
                    named[key] = Word(orig_val, word.quoted, word.unresolved, False)
                i += 1
                continue
            flags.add(low)
            if low in ("-path", "-literalpath", "-filepath", "-destination", "-dest",
                       "-name", "-newname") or low in _PS_VALUE_FLAGS:
                if i + 1 < len(args):
                    named[low] = args[i + 1]
                    i += 2
                    continue
            i += 1
            continue
        positional.append(word)
        i += 1
    return named, flags, positional


def _cmd_operands(args, allow_dash=False):
    """Operands of a cmd.exe command, skipping /X flags (and -X when allow_dash)."""
    out = []
    flags = set()
    for word in args:
        if not word.quoted and word.startswith("/") and 2 <= len(word) <= 4 and word[1:].replace("-", "").replace(":", "").isalnum():
            flags.add(word.lower())
            continue
        if allow_dash and word.startswith("-") and len(word) > 1:
            flags.add(word.lower())
            continue
        out.append(word)
    return out, flags


class _WinFinder(object):
    def __init__(self, cwd):
        self.cwd = cwd
        self.out = []
        self.recursive = []

    def target(self, word, here, recursive=False):
        if word is None or word.unresolved or not word:
            return
        text = _win_norm_path(str(word))
        if _is_win_abs(text):
            found = (text, here or self.cwd)
        elif here is not None:
            found = (os.path.join(".", text) if text.startswith("~") else text, here)
        else:
            return
        self.out.append(found)
        if recursive:
            self.recursive.append(found)

    def scope(self, items, here):
        stack = [self._walk(items, here)]
        while stack:
            try:
                inner = next(stack[-1])
            except StopIteration:
                stack.pop()
                continue
            stack.append(self._walk(*inner))

    def _walk(self, items, here):
        for andor, background in items:
            now = here
            for pipe in andor:
                if len(pipe) > 1:
                    for cmd in pipe:
                        yield from self._command(cmd, now)
                else:
                    now = yield from self._command(pipe[0], now)
            if not background:
                here = now

    def _change(self, target_word, here):
        if target_word is None or target_word.unresolved or not target_word or target_word == "-":
            return None
        text = _win_norm_path(str(target_word))
        if text.startswith("~") or "$" in text:
            return None
        if _is_win_abs(text):
            return os.path.normpath(text)
        if here is None:
            return None
        return os.path.normpath(os.path.join(here, text))

    def _command(self, cmd, here):
        if cmd.scope is not None:
            yield (cmd.scope, here)
        words = []
        redirect = None
        for kind, value in cmd.items:
            if kind == "scope":
                yield (value, here)
            elif kind == "op":
                redirect = value
            elif redirect is not None:
                if redirect != "<":
                    self.target(value, here)
                redirect = None
            else:
                words.append(value)
        if cmd.scope is not None or not words:
            return here
        name, args = words[0], words[1:]
        if name.unresolved:
            return here
        base = _win_cmd_name(name)
        if base in ("cd", "chdir"):
            ops, _ = _cmd_operands(args)
            return self._change(ops[0] if ops else None, here)
        if base in ("set-location", "sl", "push-location", "pushd"):
            named, _, pos = _ps_parse(args)
            folder = named.get("-literalpath") or named.get("-path") or (pos[0] if pos else None)
            return self._change(folder, here)
        if base in ("pop-location", "popd"):
            return None
        if base in _PS_FIRST_WRITERS:
            named, _, pos = _ps_parse(args)
            explicit = named.get("-literalpath") or named.get("-filepath") or named.get("-path")
            raw_targets = [explicit] if explicit is not None else (pos[:1])
            for item in raw_targets:
                for piece in _split_ps_paths(item):
                    self.target(piece, here)
            return here
        if base in ("new-item", "ni"):
            named, _, pos = _ps_parse(args)
            base_path = named.get("-path") or (pos[0] if pos else None)
            item_name = named.get("-name")
            if base_path is not None and item_name is not None and not base_path.unresolved and not item_name.unresolved:
                combined = Word(os.path.join(str(base_path), str(item_name)), base_path.quoted or item_name.quoted)
                self.target(combined, here)
            elif base_path is not None:
                self.target(base_path, here)
            elif item_name is not None:
                self.target(item_name, here)
            return here
        if base in _PS_REMOVE_WRITERS:
            named, flags, pos = _ps_parse(args)
            recursive = any(f in ("-recurse", "-rec", "-r") or f.startswith("-rec") for f in flags)
            explicit = named.get("-literalpath") or named.get("-path")
            raw_targets = [explicit] if explicit is not None else pos
            for item in raw_targets:
                for piece in _split_ps_paths(item):
                    self.target(piece, here, recursive=recursive)
            return here
        if base in _PS_DEST_WRITERS:
            named, _, pos = _ps_parse(args)
            dest = named.get("-destination") or named.get("-dest")
            if dest is not None:
                self.target(dest, here)
            elif len(pos) >= 2:
                self.target(pos[-1], here)
            return here
        if base in ("rename-item", "rni", "ren", "rename"):
            if base in ("rename-item", "rni"):
                named, _, pos = _ps_parse(args)
                src = named.get("-literalpath") or named.get("-path") or (pos[0] if pos else None)
                new_name = named.get("-newname") or (pos[1] if len(pos) >= 2 else None)
            else:
                ops, _ = _cmd_operands(args)
                src = ops[0] if ops else None
                new_name = ops[1] if len(ops) >= 2 else None
            if src is not None:
                self.target(src, here)
                if new_name is not None and not src.unresolved and not new_name.unresolved:
                    parent = os.path.dirname(_win_norm_path(str(src)))
                    joined = os.path.join(parent, str(new_name)) if parent else str(new_name)
                    self.target(Word(joined, src.quoted or new_name.quoted), here)
            return here
        if base in _CMD_EVERY_WRITERS:
            ops, flags = _cmd_operands(args, allow_dash=(base in ("rd", "rmdir")))
            recursive = "/s" in flags or any(f in ("-r", "-rf", "-fr", "--recursive") for f in flags)
            for word in ops:
                self.target(word, here, recursive=recursive)
            return here
        if base in _CMD_DEST_WRITERS:
            ops, _ = _cmd_operands(args)
            if len(ops) >= 2:
                self.target(ops[-1], here)
            return here
        if base == "sed":
            for word in _sed_targets(args):
                self.target(word, here)
            return here
        if base == "truncate":
            for word in _truncate_targets(args):
                self.target(word, here)
            return here
        if base in WRITERS_EVERY:
            ops = _operands(args)
            recursive = base == "rm" and _recursive(args)
            for word in ops:
                self.target(word, here, recursive=recursive)
            return here
        if base in WRITERS_LAST:
            ops = _operands(args)
            if len(ops) >= 2:
                self.target(ops[-1], here)
            return here
        return here


def bash_targets(cmd, cwd):
    # type: (str, str) -> list
    """(path, folder it is relative to) for every write target the reader can see in cmd.

    An absolute path comes back as it is. Never raises.
    """
    if _looks_windows(cmd):
        win = _WinFinder(cwd)
        win.scope(_parse(_dups(_WinLexer(cmd).run())), cwd)
        return win.out
    finder = _Finder(cwd)
    finder.scope(_parse(lex(cmd)), cwd)
    return finder.out


def recursive_removals(cmd, cwd):
    # type: (str, str) -> list
    """(path, folder it is relative to) for every operand of an rm with a recursive flag (-r, -R,
    --recursive, alone or in a cluster such as -rf) or Windows recursive removal (Remove-Item -Recurse,
    rd /s, rmdir /s, del /s), in the form bash_targets gives. Never raises."""
    if _looks_windows(cmd):
        win = _WinFinder(cwd)
        win.scope(_parse(_dups(_WinLexer(cmd).run())), cwd)
        return win.recursive
    finder = _Finder(cwd)
    finder.scope(_parse(lex(cmd)), cwd)
    return finder.recursive
