---
title: ws brief
---

`ws brief` writes NOW.md and prints the status of the workspace: what needs you, the open runs and where to start next.

## Example

```sh
ws make run first-draft
ws brief
```

```text
# NOW

## Needs you
Nothing.

## Runs
first-draft: 01_gather | passed 0 of 3

## Next
Nothing recorded.

## Last session
No journal yet.

## Preferences
One preference goes on each line below.

Before you end your work, run: ws journal --next "<what is next>"
```

## Usage

```text
ws brief [-h] [--hook]
```

`-h` or `--help` prints this usage and exits.

Claude Code runs `ws brief --hook` when a session starts. It prints the same text as one line of hook JSON, so the agent starts with the status.

## What it reads and writes

- It reads `_meta/workspace.json`, the stage folders, every verdict file, the journal and `_shared/preferences.md`.
- It writes `NOW.md` at the workspace root, under the workspace lock. The file is replaced in one step and only when its text changes.
- Needs you has one line for each thing that waits on you. Here are the four forms:

```text
fix 01_gather/first-draft: notes-exist: not written yet
review 02_draft/first-draft
order: 02_draft/first-draft has work, 01_gather has no pass
verdict: 01_gather/first-draft has an unreadable first line
```

Each line has one of four meanings, in this order.

- A verdict failed.
- A stage waits for a person.
- A stage has work, and an earlier stage has no pass.
- A verdict file cannot be read.

A `review` line ends with the file to open when the kit names one.

- Runs lists each unfinished run with its stage and how many stages have passed.
- `ws check` and `ws journal` rebuild `NOW.md` too, so the file stays current without this command.

## Exit codes

- `0`: the status was printed. With `--hook` the exit code is always `0`, and the hook prints nothing outside a workspace.
- `1`: the status was not read, `NOW.md` was not written, or a file error stopped the command. The last form reads `ws <name> could not finish`.
- `2`: the command ran outside a workspace. Or `ws` could not read the command line.

## Messages

```text
The status was not read. Why: <error>. Next: ws doctor
```

The workspace could not be read. Run `ws doctor`.

```text
NOW.md was not written. Why: <error>. Next: ws doctor
```

The status printed, but the file did not change. Check that the folder is writable.

```text
Werk could not read the workspace status. Why: <error>. Next: ws doctor
```

The hook prints this text as the status when it cannot read the workspace.

```text
No workspace here. Why: no _meta/workspace.json at or above <folder>. Next: /werk:new
```

You ran the command outside a workspace. Change into a workspace, or run `/werk:new` to build one.

```text
ws could not read the command. Why: <what the parser said>. Next: ws help
```

Check what you typed against the usage line above. `ws help` lists every command.

```text
ws <name> could not finish. Why: <error>. Next: ws doctor
```

A file could not be read or written. The Why part names the error. Run `ws doctor` to see what is wrong.

## Limits

- The status text stops at 9,500 characters, the limit for hook text. A cut is marked with `(cut: run ws brief)`.
- `NOW.md` is at most 20 lines and the printed status at most 24. A long list ends with a line such as `and 3 more`.
- It reports. It writes no verdict and changes no stage.
