---
title: ws guard
---

`ws guard` is the hook that refuses a few kinds of writes, such as a verdict file written by hand.

## Example

Your agent harness runs the hook before every file-write or shell tool call. It sends the call as one line of JSON on standard input. This call tries to write a verdict file outside any run folder:

```text
{"tool_name": "Write", "tool_input": {"file_path": "stages/check.md", "content": "pass"}}
```

The hook answers with one line of JSON that denies the call. Claude Code shows the reason to the agent. The path names no stage and no run, so the Next part leaves both to fill in:

```text
{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "WERK-GUARD: only ws check writes check.md. Why: a verdict comes from a check. Next: ws check <stage> <run>"}}
```

A call the guard allows gets no answer at all.

## Usage

```text
ws guard [-h]
```

`-h` or `--help` prints this usage and exits.

You do not run it yourself. Werk wires it in with the plugin.

## What it reads and writes

- It reads one JSON object from standard input. The keys it uses are `tool_name`, `tool_input` and `cwd`.
- It finds the workspace from `cwd`, or from the folder it runs in. Outside a workspace it allows the call.
- It reads `_meta/workspace.json` for the protected folders and the run lock, and the guard rules of the workspace's kit.
- It writes nothing. It prints a deny line or nothing.
- The plugin's [hooks.json](https://github.com/werk-labs/werk/blob/main/plugins/werk/hooks/hooks.json) runs it for the tools Write, Edit and Bash. The wrapper [ws-hook](https://github.com/werk-labs/werk/blob/main/plugins/werk/bin/ws-hook) walks up from the current folder to find `_meta/workspace.json`. It stays silent when there is none.

## Exit codes

- `0`: always. A refusal is the JSON line, not the exit code. It is also `0` when the input cannot be read or the guard fails.
- `2`: `ws` could not read the command line, for example a flag it does not know.

## Messages

Every refusal starts with `WERK-GUARD: `. The page [Guard refusals](../rules/guard-refusals.md) lists each one with its Why and Next.

```text
WERK-GUARD: only ws check writes check.md. Why: a verdict comes from a check. Next: ws check <stage> <run>
```

Only `ws check` writes a verdict. Run the command the Next part names.

```text
ws could not read the command. Why: <what the parser said>. Next: ws help
```

Check what you typed against the usage line above. `ws help` lists every command.

## Limits

- The guard reads Write, Edit and plain shell commands (sh, PowerShell and `cmd.exe`). It is a best-effort reader, not a sandbox.
- It cannot see paths held in variables, aliases, functions, `eval`, commands inside `sh -c`, and other programs that write. The [plugin README](https://github.com/werk-labs/werk/blob/main/plugins/werk/README.md) lists every limit.
- A guard that crashes lets the call through. Werk does not set `onFailure` to block, so a broken guard cannot lock you out of every tool. `ws doctor` checks that the guard runs.
