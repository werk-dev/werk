"""The developer's instruction file: the Werk block, which file gets it, and the append."""
import os

INSTRUCTION_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md")
BLOCK_MARK = b"<!-- werk:start -->"
BLOCK = ("<!-- werk:start -->\n"
         "## Werk\n"
         "Specs, plans and decisions for this repository live in werk/. "
         "Read werk/AGENTS.md before planning a change.\n"
         "@%s\n"
         "<!-- werk:end -->\n")
CLAUDE_IMPORT = "@AGENTS.md\n"


class ScaffoldError(Exception):
    pass


def _join(base, rel):
    # type: (str, str) -> str
    return os.path.join(base, *rel.split("/"))


def read_bytes(path):
    # type: (str) -> object
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def instruction_case(repo):
    # type: (str) -> tuple
    """(case, [(path relative to repo, text to append, or the whole text of a new file)])."""
    claude, dot_claude, agents = (read_bytes(_join(repo, rel)) for rel in INSTRUCTION_FILES)
    block = BLOCK % "werk/AGENTS.md"
    if claude is None and dot_claude is None:
        case = "neither" if agents is None else "agents"
        return case, [("AGENTS.md", block), ("CLAUDE.md", CLAUDE_IMPORT)]
    if claude is not None:
        target, data, imports = "CLAUDE.md", claude, ("@AGENTS.md", "@./AGENTS.md")
    else:
        target, data, imports = ".claude/CLAUDE.md", dot_claude, ("@../AGENTS.md",)
        block = BLOCK % "../werk/AGENTS.md"
    if agents is None:
        return "claude", [(target, block)]
    if any(line in imports for line in data.decode("utf-8", "replace").splitlines()):
        return "both-import", [("AGENTS.md", BLOCK % "werk/AGENTS.md")]
    return "both", [(target, block)]


def planned_append(path, block):
    # type: (str, bytes) -> tuple
    """(the bytes of path now, the bytes append_block adds): block after one empty line, in the
    file's own line ending."""
    with open(path, "rb") as handle:
        before = handle.read()
    first = before.find(b"\n")
    ending = b"\r\n" if first > 0 and before[first - 1:first] == b"\r" else b"\n"
    lead = b"" if not before else (b"" if before.endswith(b"\n") else ending) + ending
    return before, lead + block.replace(b"\n", ending)


def append_block(path, block, planned=None):
    # type: (str, bytes, object) -> tuple
    """Append block after one empty line, in the file's own line ending. No earlier byte changes.
    planned is what planned_append returned, when the caller recorded it first. Returns it."""
    before, added = planned or planned_append(path, block)
    with open(path, "ab") as handle:
        handle.write(added)
    with open(path, "rb") as handle:
        if handle.read()[:len(before)] != before:
            raise ScaffoldError("the bytes before the block changed in %s" % path)
    return before, added


def has_mark(path, mark):
    # type: (str, bytes) -> bool
    data = read_bytes(path)
    return data is not None and mark in data
