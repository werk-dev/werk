#!/usr/bin/env python3
"""Check {{slug}} for stage {{stage}}.

    python3 -I _tools/checks/{{stage}}/{{slug}}.py WORKSPACE RUN_FOLDER

Prints one fact about the run folder. Exits 0 when the fact holds, 1 when it does not, 3 for a partial pass, 4 when a person must decide.
"""
import sys


def main():
    workspace, run_folder = sys.argv[1], sys.argv[2]
    print("{{slug}}: not written yet")
    return 1


if __name__ == "__main__":
    sys.exit(main())
