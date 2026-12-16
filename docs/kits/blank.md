---
title: The blank kit
---

The blank kit builds a workspace for any work that repeats, with stages that you choose.

## Example

Make an empty folder in a terminal:

```sh
mkdir weekly-report
cd weekly-report
```

Start your coding agent (Claude Code, Codex, Antigravity or Grok Build) there and run the `new` skill (`/werk:new` in Claude Code or Grok Build, `$werk:new` in Codex, `/new` in Antigravity):

```sh
/werk:new
```

Or paste this starter prompt into any supported harness:

```text
Set up Werk here using the blank kit for a weekly team update. Propose three simple stages with a check at the end of each one.
```

Your agent asks about the work, proposes one to three stages and builds only after your yes. The blank kit has no questions of its own. The build is `ws new`. For three stages named Gather, Draft and Finish it wrote these files:

```text
.gitignore
AGENTS.md
CLAUDE.md
CONTEXT.md
NOW.md
_meta/workspace.json
_shared/preferences.md
_shared/setup-answers.md
_shared/werk.md
_tools/index.py
_tools/links.py
stages/01_gather/CONTEXT.md
stages/02_draft/CONTEXT.md
stages/03_finish/CONTEXT.md
Next: ws doctor
```

## Stages

The stages come from your answers to `/werk:new`. Claude proposes one to three, and you keep, drop or rename each one. The kit fixes none.

`ws new` writes one `CONTEXT.md` for each stage. Claude fills in its steps with you.

The kit ships no check script. A stage with no script is a person check: you record the verdict with `ws check`. To add a script, see [Changing a template or a check](../changing-a-template-or-check.md).

## Hard rules

The blank kit adds no hard rule of its own. Every workspace carries the three rules of its `AGENTS.md`. Each has a page: [Nothing is deleted](../rules/nothing-is-deleted.md), [Only ws check writes a verdict](../rules/only-ws-check-writes-a-verdict.md) and [The real source beats notes](../rules/the-real-source-beats-notes.md).

## Tools

- `python3` (required): the Werk program runs on it. macOS `brew install python`, Linux `sudo apt install python3`, Windows `winget install Python.Python.3`.

## Files it adds

The blank kit adds no file of its own. It has no shared file, no script, no protected folder and no folder that git ignores. Every workspace ignores `NOW.md` and `_meta/journal/`. The files in the example above come with every kit.

## Limits

- It has no check script. Every stage waits for a person until you add one.
- It has no guard rule of its own. The guard still refuses the writes on [Guard refusals](../rules/guard-refusals.md).
- It does not fix the stages or their order. `ws check` does not enforce the order.
