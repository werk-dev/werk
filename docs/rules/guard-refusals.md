---
title: Guard refusals
---

The guard refuses a few kinds of writes in a workspace, and each refusal names a way out.

## Example

Your agent harness sends every file-write and shell call to the guard before it runs. Here a shell call redirects into a file that is in `_archive/`:

```sh
printf '%s\n' '{"tool_name": "Bash", "tool_input": {"command": "printf x > _archive/old.md"}}' | ws guard
```

The guard answers with one line of JSON that denies the call. Claude sees its reason:

```text
{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "WERK-GUARD: _archive files are not edited. Why: the archive is a record. Next: copy the file out of _archive and edit the copy"}}
```

## Why

The guard backs some hard rules of the workspace. See [Nothing is deleted](nothing-is-deleted.md) and [Only ws check writes a verdict](only-ws-check-writes-a-verdict.md). It is the command [ws guard](../commands/guard.md).

It always answers, and it never blocks on its own failure. Its exit code is 0 in every case. A call it cannot read passes. A call outside a workspace passes. A call in a workspace whose `_meta/workspace.json` it cannot use passes, and [Doctor findings](doctor-findings.md) reports that file.

The plugin hook configuration does not set `onFailure` to block. When the guard program crashes, the harness lets the call through. A broken guard cannot lock you out of every tool. `ws doctor` checks that the guard runs.

## What you see

A refusal is one line that starts with `WERK-GUARD: `. It has a Why part and a Next part. A name in angle brackets stands for the name in your call.

### Every workspace

```text
WERK-GUARD: <name>/ is protected. Why: it is on the protected list of this workspace. Next: write somewhere else, or ask the owner to change _meta/workspace.json
WERK-GUARD: _archive files are not edited. Why: the archive is a record. Next: copy the file out of _archive and edit the copy
WERK-GUARD: only ws check writes check.md. Why: a verdict comes from a check. Next: ws check <stage> <run>
WERK-GUARD: no run named <run>. Why: a run starts in the first stage. Next: ws make run <run>
WERK-GUARD: this run has passed. Why: a passed stage is locked. Next: <the ws check command for the stage and the run, with --reopen and the owner's words>
```

### The software kit

The kit adds three refusals for the commands it reads. The other kits add none.

```text
WERK-GUARD: git push --force is refused. Why: a pushed branch is shared history. Next: git pull --rebase, then git push
WERK-GUARD: --no-verify is refused. Why: the hooks are the project's own checks. Next: fix what the hook reports, then run the command again without --no-verify
WERK-GUARD: git commit -n is refused. Why: -n skips the hooks, like --no-verify. Next: fix what the hook reports, then run the command again without --no-verify
```

## The way out

- A protected folder: write somewhere else. The owner can change the `protected` list in `_meta/workspace.json`. The video kit protects `footage` and the photo kit protects `originals`.
- A file in `_archive/`: copy it out, edit the copy. `cp _archive/old.md old.md` does it.
- A verdict file: run the check. `ws check <stage> <run>` writes the verdict, and [ws check](../commands/check.md) lists its forms.
- A run that does not exist: make it with `ws make run <run>`.
- A passed run: only the owner reopens it. `ws check <stage> <run> --reopen "<the owner's words>"` unlocks the folder. Fix the work, then pass the check again.
- A forced push: run `git pull --rebase`, then `git push`.
- `--no-verify` or `git commit -n`: fix what the hook reports, then run the command again without the flag.

## Limits

The guard reads Write, Edit and plain shell commands: redirects, and the commands tee, touch, rm, cp, mv, sed -i and truncate, also after cd or pushd. On Windows it also reads PowerShell and cmd.exe write commands such as Set-Content, Out-File, Remove-Item, Copy-Item, Move-Item, del, copy and move. It is a best-effort reader. It cannot see:

- paths held in variables or built by expansion
- options that take a value (`cp -t dir`, `touch -r ref`)
- `sudo`, `env`, `xargs`, `find -delete` and other wrappers
- other programs that write (`dd`, `ln`, `install`, `python3 -c`, script files, a tool's own output argument)
- `[[ a > b ]]` and `(( a > b ))`
- the `<>` redirect
- `case` patterns
- ANSI-C quotes `$'..'`
- process substitution
- aliases, functions, `eval`
- a session whose working folder is outside the workspace
- an ffmpeg output path, and `mv` of a file out of a linked folder (the guard reads only where `mv` writes to)
- moving a file out of a passed run (the guard reads only the destination of mv)

A kit's guard rules (the software kit's refusals of `git push --force` and `--no-verify`) read the same plain shell commands. They cannot see:

- git aliases
- `git -c core.hooksPath=...`
- commands inside `sh -c`, `env` and other wrappers
- scripts
- commands or options held in variables
- a command inside a `case` branch
- a shell function written as `name() { ...; }`

The force-push rule refuses a word after `push` that starts with `+` and is not the value of an option. That covers a forced refspec (`+main`), also after `--`, and a remote whose name starts with `+`.
