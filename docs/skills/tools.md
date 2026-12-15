---
title: /werk:tools
---

`/werk:tools` checks that the tools a workspace needs are on this computer. It installs a missing one only after you say yes.

## Example

Type this in a Claude Code session inside the workspace:

```sh
/werk:tools
```

If every tool is there, Claude says so in one line and stops. [/werk:new](new.md) runs the same steps for the kit it chose.

## What it does

1. Finds the kit. In a workspace it is the `kit` entry of `_meta/workspace.json`. Before a workspace exists it is the kit that `/werk:new` passes, else blank.
2. Reads the kit's `tools` list in its `kit.json`. Each tool has a probe command, a required flag, a reason and an install line for each system.
3. Runs each probe in a shell. A probe that exits 0 means the tool is there.
4. Says in one line why each missing tool is needed, and whether it is required.
5. Shows the install line of a tool that is a Claude Code plugin, for you to type. It never runs that line. The default scope is user. Add `--scope project` for the whole repository.
6. Asks once for each other missing tool: install it? It recommends yes for a required tool.
7. On a yes, shows the install line for your system and runs it. Then it runs the probe again.
8. On a no for a required tool, says what will not work and stops. On a no for an optional one, it goes on.

The tools of each kit:

- blank: `python3` (required).
- software: `git` (required), `python3` (required) and `gh` (optional). Without `gh` a person checks the pull request.
- design: `python3` (required), `browser` (optional) and `design plugin` (optional). Without a browser you save the screenshots yourself.
- video: `python3` (required) and `ffmpeg` (required, with ffprobe).
- photo: `python3` (required), `ffmpeg` (required, with ffprobe) and `exiftool` (required).

## What it writes

- A list of the tools that are present and the tools that are missing.
- Installed tools, only after your yes. It never installs silently.

## When it stops and asks

- There is no install line for this system. Claude says so and asks how you install it.
- An install needs administrator rights. Claude shows the line and asks you to run it.
- A probe fails in a way Claude does not understand.

## Limits

- Claude Code may refuse a probe that reads a file outside the folder. Claude does not retry it, and that tool stays unchecked.
- It never runs an install line you have not seen.
- The Werk program `ws` needs only Python. The other tools are for the kit's scripts and checks.
