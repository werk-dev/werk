---
title: /werk:adopt
---

`/werk:adopt` takes over a workspace that already follows the icm-architect layout, and adds two small things to it.

## Example

Start Claude Code in the workspace folder and type:

```sh
/werk:adopt
```

Claude looks at the folder and says what adopting does. It asks if you want to go on and recommends yes. It shows a dry run first, then builds only after your yes.

## What it does

1. Looks at the folder. A folder with `stages/NN_name/CONTEXT.md` folders is an icm-architect workspace.
2. Says what adopting does and asks if you want to go on. It adds `_meta/workspace.json` and a block in `.gitignore`. No other file changes.
3. Runs `ws new --adopt --dry-run` and shows what it prints. A dry run lists each file it would create and writes nothing.
4. On your yes, runs `ws new --adopt`, then `ws doctor`, and shows the result.
5. Carries out a fix from doctor only when you say so.

A folder that is a code repository with no workspace gets no adoption. Claude says so and points to [/werk:new](new.md), then stops.

Any other folder with content is not a workspace either. Claude explains Restructure mode in two or three sentences. It belongs to [icm-architect](https://github.com/RinDig/icm-architect), a separate project under the MIT license. It takes stock of a folder, sorts each file into a role and proposes a workspace shape. It deletes nothing. Claude then stops and does not restructure the folder itself.

## What it writes

- `_meta/workspace.json` and a Werk block in `.gitignore`, both through `ws new --adopt`.
- Nothing else. Your stages, contracts and outputs stay as they are.

The config sets `run_folders` to `false`, so each stage keeps one output and your old outputs stay in place. A run folder is not available in an adopted workspace. `/werk:make` cannot start a run there. `ws make run` refuses:

```text
Run folders are off. Why: this workspace keeps one output per stage. Next: move the old outputs to _archive and set "run_folders": true in _meta/workspace.json
```

To use runs, do what the Next part says. The page [ws make](../commands/make.md) lists the message.

The command page [ws new](../commands/new.md) lists what `--adopt` reads and writes. A workspace without an entry file gets a finding from doctor, and Claude fixes it only when you say so.

## When it stops and asks

- The folder already holds `_meta/workspace.json`. It is a workspace, so Claude runs `ws doctor` and stops.
- `ws new --adopt` refuses and its Next line does not fix it. Claude shows the message and asks.
- The folder is not an icm-architect workspace. Claude says so and stops.

## Limits

- It covers only the icm-architect layout. It does not sort a folder with other content.
- It adds the two things and nothing more. The finding list of `ws doctor` may still show faults in the old workspace.
- It never builds in a folder that already holds `_meta/workspace.json`.
