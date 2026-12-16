# Upgrading Werk

Werk has no upgrade command. Each version gets one section here with exact steps.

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
