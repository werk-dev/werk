#!/usr/bin/env python3
"""Check 03_build of the software kit: every command of _shared/checks.md, run in the session root, exits 0.

    python3 -I checks/03_build.py WORKSPACE RUN_FOLDER

Prints "<name>: pass" or "<name>: fail (exit <n>)" after each command, then one fact line (what it read), then the verdict line (the reason ws check stores).
Exits 0 on a pass, 1 on a fail.
Standard library only, so a copy works as a workspace kit.py.
"""
import glob
import os
import re
import subprocess
import sys

CHECKS = "_shared/checks.md"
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
HEADER = re.compile(r"^\|\s*Name\s*\|\s*Command\s*\|$")
SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")
CELL_BREAK = re.compile(r"(?<!\\)\|")
COMMAND = re.compile(r"^`([^`]+)`$")


class TableError(ValueError):
    pass


def read_row(line):
    """(name, command) of one row, or None when the line is not a row of two cells whose second
    is one backticked, non-empty command."""
    if len(line) < 2 or not (line.startswith("|") and line.endswith("|")):
        return None
    cells = CELL_BREAK.split(line[1:-1])
    if len(cells) != 2:
        return None
    name = cells[0].strip()
    match = COMMAND.match(cells[1].strip())
    if not name or not match:
        return None
    command = match.group(1).replace("\\|", "|")
    return (name, command) if command.strip() else None


def read_checks(text):
    # type: (str) -> list
    """The (name, command) pairs of the checks table, a \\| in a command read back as |.
    The table starts at the first line beginning with |; its header and separator rows are skipped.
    Raises TableError naming the first line after that which is not a row."""
    pairs = []
    started = False
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not started:
            started = line.startswith("|")
        if not started or not line or HEADER.match(line) or SEPARATOR.match(line):
            continue
        row = read_row(line)
        if row is None:
            raise TableError("%s line %d is not a table row" % (CHECKS, number))
        pairs.append(row)
    return pairs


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


def say(line):
    print(line)
    sys.stdout.flush()


def verdict(fact, line, code):
    say(fact)
    say(line)
    return code


def main():
    ws = sys.argv[1]
    path = os.path.join(ws, CHECKS)
    if not os.path.isfile(path):
        return verdict("%s: not found" % CHECKS, "%s is missing" % CHECKS, 1)
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    try:
        checks = read_checks(text)
    except TableError as error:
        return verdict("%s: %d lines, none run" % (CHECKS, len(text.splitlines())), str(error), 1)
    if not checks:
        return verdict("%s: no rows" % CHECKS, "%s lists no commands" % CHECKS, 1)
    root = session_root(ws)
    first = None
    for name, command in checks:
        if os.name == "nt":
            code = subprocess.run(command, shell=True, cwd=root).returncode
        else:
            code = subprocess.run(["sh", "-c", command], cwd=root).returncode
        if code == 0:
            say("%s: pass" % name)
        else:
            say("%s: fail (exit %d)" % (name, code))
            first = first or "%s failed (exit %d)" % (name, code)
    fact = "ran %d commands in %s" % (len(checks), root)
    if first:
        return verdict(fact, first, 1)
    return verdict(fact, "%s: %d commands, none failed" % (CHECKS, len(checks)), 0)


if __name__ == "__main__":
    sys.exit(main())
