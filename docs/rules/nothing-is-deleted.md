---
title: Nothing is deleted
---

Rule 1 of every workspace: an agent moves a file to `_archive/` and never deletes it.

## Example

In a workspace that holds `_archive/old.md`, an agent tries to write that file. Your agent harness sends the call to the guard:

```sh
printf '%s\n' '{"tool_name": "Write", "tool_input": {"file_path": "_archive/old.md", "content": "x"}}' | ws guard
```

The guard answers with one line of JSON that denies the call:

```text
{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "WERK-GUARD: _archive files are not edited. Why: the archive is a record. Next: copy the file out of _archive and edit the copy"}}
```

## Why

Every `AGENTS.md` carries the rule as its first hard rule:

> 1. Nothing is deleted: move it to `_archive/` instead.

The workspace table in `AGENTS.md` says the same of the folder: `_archive/` holds old files, moved there instead of deleted. It is made when it is first used.

A move keeps the file. A delete cannot be undone. A file in the archive is a record, so the guard refuses to change it.

## What you see

The guard refuses a write to a file that is already in `_archive/`. Claude sees one line:

```text
WERK-GUARD: _archive files are not edited. Why: the archive is a record. Next: copy the file out of _archive and edit the copy
```

A new file in `_archive/` is allowed. Nothing refuses a delete. See Limits.

## The way out

- To put a file away, move it: `mv notes.md _archive/notes.md`.
- To change an archived file, copy it out and edit the copy: `cp _archive/old.md old.md`.

## Limits

- The guard does not stop a delete. `rm` of a plain file passes. It does refuse a recursive `rm` of a protected folder, as [Guard refusals](guard-refusals.md) says.
- The guard reads Write, Edit and plain shell commands, and it cannot see everything. [Guard refusals](guard-refusals.md) lists its limits.
- Apart from that refusal, the rule rests on the agent.
