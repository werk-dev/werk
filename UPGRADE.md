# Upgrading Werk

Werk has no upgrade command. Each version gets one section here with exact steps.

## 1.0 to 1.1

Nothing to do for existing workspaces. Existing `check.md` files written before 1.1 stay valid without a digest file.

Each new `ws check` run writes `check.md` read-only and saves its SHA-256 digest in `_meta/verdicts.json`. `ws doctor` and `ws check` now report a `[stops work]` finding when a verdict file changes outside `ws check`.

Werk 1.1.0 also hardens the guard against `sed -i`, `truncate`, PowerShell writes and `cmd.exe` writes. It adds native Windows support with `ws.cmd`, a Python `ws-hook`, `scripts/install.ps1`, and NTFS junctions for linked media folders.

## 0.5 to 1.0

Nothing to do for existing workspaces. Werk 1.0.0 adds native support for Claude Code, Codex, Antigravity and Grok Build, runs `ws` and hooks with Python `-I -B` so cached plugin folders stay untouched, and ships starter prompts and documentation at `https://getwerk.dev`.

## 0.4 to 0.5

Nothing to do. The guard now refuses `rm -r` of any folder that holds the target of a protected link. The documentation is in `docs/`.

## 0.3 to 0.4

Nothing to do. A protected folder that is a link is now protected where it points. A reopen now prints one line on stdout.

## 0.2 to 0.3

Nothing to do.

## 0.1 to 0.2

Nothing to do.

## 0.1.0

This is the first version. There is nothing to upgrade from.
