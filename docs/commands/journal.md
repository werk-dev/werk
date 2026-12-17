---
title: ws journal
---

`ws journal` adds one line to today's journal, or notes where the next session should start.

## Example

Claude Code runs the hook when a session ends. It sends one line of JSON on standard input:

```text
{"hook_event_name": "SessionEnd"}
```

The hook prints nothing. It appends one entry to today's journal. The command `ws journal --next` prints nothing too, and adds a note under that entry:

```text
# Journal 2026-12-15

- 08:14 SessionEnd | runs: first-draft@01_gather | verdicts: none
  next: Draft the intro
```

To try both by hand, send the same line to the hook. Then ask for the brief, which shows the result:

```sh
ws make run first-draft
printf '{"hook_event_name": "SessionEnd"}\n' | ws journal
ws journal --next "Draft the intro"
ws brief
```

```text
# NOW

## Needs you
Nothing.

## Runs
first-draft: 01_gather | passed 0 of 3

## Next
Draft the intro

## Last session
- 08:14 SessionEnd | runs: first-draft@01_gather | verdicts: none
  next: Draft the intro

## Preferences
One preference goes on each line below.

Before you end your work, run: ws journal --next "<what is next>"
```

## Usage

```text
ws journal [-h] [--next TEXT]
```

`-h` or `--help` prints this usage and exits.

With `--next` you write a note by hand. Without it, the command is the hook that Claude Code runs when a session ends or is compacted.

## What it reads and writes

- With `--next TEXT` it appends the line `  next: TEXT` to `_meta/journal/<date>.md`. A line break in the text becomes a space.
- As a hook it reads one JSON object on standard input. It takes `hook_event_name` from it, or `manual` when there is none.
- It then appends one entry: the time, the event, the open runs and the new verdicts.
- In a git work tree the entry also holds the number of changed files.
- It reads the stage folders and the verdict files to make that line. It writes no summary of its own.
- A new day starts a new file with the heading `# Journal <date>`. The hidden file `.last-summary` marks the cut-off for the verdicts. Only the hook moves it.
- After the write it rebuilds `NOW.md` under the workspace lock.

The plugin's [hooks.json](https://github.com/werk-labs/werk/blob/main/plugins/werk/hooks/hooks.json) runs the hook for `SessionEnd` and `PreCompact`.

## Exit codes

- `0`: the line was written. As a hook the exit code is always `0`, also outside a workspace and when the write fails.
- `1`: with `--next`, the journal was not written. A file error can also stop the command: `ws <name> could not finish`.
- `2`: with `--next`, the command ran outside a workspace. Or `ws` could not read the command line.

## Messages

```text
The journal was not written. Why: <error>. Next: ws doctor
```

The note was lost. Run `ws doctor`, then run the command again.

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

- It records facts and the note you give it. It does not write a summary and calls no model.
- The Last session part of the brief shows the last hook entry. A note made with `--next` alone adds no entry, so `ws brief` shows it only under Next.
- The hook does nothing outside a workspace.
