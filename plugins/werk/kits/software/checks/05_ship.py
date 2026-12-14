#!/usr/bin/env python3
"""Check 05_ship of the software kit: the pull request in ship.md, read through gh, is this branch's, is open or merged and holds the review comment.

    python3 -I checks/05_ship.py WORKSPACE RUN_FOLDER

Prints one fact line (what it read), then the verdict line (the reason ws check stores).
Exits 0 on a pass, 1 on a fail, 4 when a person decides (gh cannot read it, or it is for another branch).
Standard library only, so a copy works as a workspace kit.py.
"""
import json
import os
import re
import shutil
import subprocess
import sys

FAIL = 1
PERSON = 4
# The whole link: after the number, the end, white space, one of ) ] > , ; ` " ' or a full stop that
# ends a sentence.
LINK = re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[0-9]+"
                  r"(?=$|\s|[)\]>,;`\"']|\.(?:\s|$))")
RISKY = re.compile(r"^Risky: (none|[0-9]+ items?)$")
TIMEOUT = 60
UNEXPECTED = "unexpected answer"


def is_review(body):
    """The last non-blank line, spaces at its end dropped and none at its start, is the Risky line."""
    lines = [line.rstrip() for line in body.splitlines() if line.strip()]
    return bool(lines) and bool(RISKY.match(lines[-1]))


def first_line(*texts):
    for text in texts:
        for line in (text or "").splitlines():
            if line.strip():
                return line.strip()
    return ""


def read_pull_request(gh, url):
    """(state, comment bodies, head branch or "" when gh names none), or raises ValueError with
    the reason gh could not read it."""
    try:
        result = subprocess.run([gh, "pr", "view", url, "--json", "state,comments,headRefName"],
                                capture_output=True, text=True, errors="replace", timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ValueError("no answer in %d seconds" % TIMEOUT)
    except OSError as error:
        raise ValueError(str(error))
    if result.returncode != 0:
        raise ValueError(first_line(result.stderr, result.stdout) or "exit %d" % result.returncode)
    try:
        data = json.loads(result.stdout)
    except ValueError:
        raise ValueError(UNEXPECTED)
    comments = data.get("comments") if isinstance(data, dict) else None
    if (not isinstance(data, dict) or data.get("state") not in ("OPEN", "MERGED", "CLOSED")
            or not isinstance(comments, list)
            or not all(isinstance(c, dict) and isinstance(c.get("body"), str) for c in comments)):
        raise ValueError(UNEXPECTED)
    head = data.get("headRefName")
    return data["state"], [comment["body"] for comment in comments], head if isinstance(head, str) else ""


def current_branch(folder):
    """The branch git names in folder; HEAD when it is detached, "" when git cannot say."""
    try:
        result = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=folder,
                                capture_output=True, text=True, errors="replace", timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def verdict(fact, line, code):
    print(fact)
    print(line)
    return code


def main():
    path = os.path.join(sys.argv[2], "ship.md")
    if not os.path.isfile(path):
        return verdict("ship.md: not found", "ship.md names no pull request link", FAIL)
    with open(path, encoding="utf-8", errors="replace") as handle:
        match = LINK.search(handle.read())
    if not match:
        return verdict("ship.md: no pull request link", "ship.md names no pull request link", FAIL)
    url = match.group(0)
    gh = shutil.which("gh")
    if gh is None:
        return verdict("ship.md: %s; gh: not on PATH" % url, "gh is missing: open %s and decide" % url, PERSON)
    try:
        state, bodies, head = read_pull_request(gh, url)
    except ValueError as error:
        return verdict("ship.md: %s; gh: no answer" % url, "gh could not read %s: %s" % (url, error), PERSON)
    reviews = sum(1 for body in bodies if is_review(body))
    fact = "%s: %s, %d comments, %d review comments" % (url, state, len(bodies), reviews)
    branch = current_branch(sys.argv[1])  # the workspace, inside the session root's repository
    if not head or branch in ("", "HEAD") or head != branch:
        return verdict(fact, "the pull request is for branch %s, this is branch %s"
                       % (head or "unknown", branch or "unknown"), PERSON)
    if state == "CLOSED":
        return verdict(fact, "the pull request was closed without a merge", FAIL)
    if not reviews:
        return verdict(fact, "the pull request has no review comment", FAIL)
    return verdict(fact, "pull request %s, review comment found" % state.lower(), 0)


if __name__ == "__main__":
    sys.exit(main())
