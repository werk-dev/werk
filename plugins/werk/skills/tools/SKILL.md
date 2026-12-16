---
name: tools
description: "Use before building or running a workspace, to check that the tools the kit needs are installed and to install the missing ones."
---
# /werk:tools

When naming a Werk skill to the person, use `$werk:<name>` in Codex, `/<name>` in Antigravity, or `/werk:<name>` in Claude Code and Grok Build.

Check that the tools the workspace needs are on this computer. Install a missing one only after the person says yes.

## Steps

1. Find the kit. In a workspace, it is the `kit` entry of `_meta/workspace.json` (in `werk/` or in the current folder). Before a workspace exists, it is the kit name the caller gives (/werk:new passes the kit it chose), else `blank`. Read the kit's tool list: the `tools` entry of `kits/<kit>/kit.json` in the plugin. The kit file is at `../../kits/<kit>/kit.json`, seen from this skill's own folder (the "Base directory" Claude Code names when it loads the skill). Open both files with the Read tool, never with a shell command. Each tool has a `name`, a `probe` command, a `required` flag, a `reason` and an `install` line for each system.
2. Run each probe in a shell. A probe that exits 0 means the tool is there; it may print its path. If Claude Code refuses to run a probe because it reads a file outside this folder, do not retry it: that tool stays unchecked. Treat an optional one as missing and go on.
3. If all tools are there, say so in one line and stop.
4. For each missing tool, say in one line why it is needed (use its `reason`) and whether it is required. Then sort it by its install line.
5. A tool whose install line starts with `claude plugin` is a Claude Code plugin: show its install line for the person to type, and go on. Do not ask whether to install it, and never run it. Such a line looks like `claude plugin install <plugin>@<marketplace>`. The default scope is user. Add `--scope project` only if the person wants it for the whole repository. Steps 6 to 8 are for the other tools.
6. For each other missing tool, ask once: install it? Recommend yes for a required tool.
7. On a yes, find this system (macos, linux or windows) and run the install line for it. Show the line first. Run the probe again to confirm.
8. On a no for a required tool, say what will not work and stop. On a no for an optional tool, go on. Never install silently. Never run an install line the person has not seen.

## Reads

- _meta/workspace.json, when a workspace exists.
- kits/<kit>/kit.json in the plugin.
- The output of each probe.

## Produces

- A list of tools that are present and missing.
- Installed tools, only after a yes.

## Done when

- Every required tool is present, or the person said no and knows the cost.

## Stop and ask when

- There is no install line for this system. Say so and ask how the person installs it.
- An install needs administrator rights. Show the line and ask the person to run it.
- A probe fails in a way you do not understand.
