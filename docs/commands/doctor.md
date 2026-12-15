---
title: ws doctor
---

`ws doctor` reports what stops or weakens a workspace, and names one fix for each problem.

## Example

```sh
ws doctor
```

A healthy new workspace prints this:

```text
Healthy.
[not enabled] No journal yet: ws journal records each session and where the next one starts
0 stop work, 0 weaken it, 1 not enabled
```

The `not enabled` line is not a fault. It goes away once a session ends in the workspace and the journal has an entry.

## Usage

```text
ws doctor [-h]
```

`-h` or `--help` prints this usage and exits.

## What it reads and writes

- It reads the workspace and the plugin. It writes nothing.
- It checks the stages and their contracts, the entry files, the preferences file and the copied scripts.
- It checks the links, the verdict files, the stage order and the kit's tools and scripts.
- It checks that the guard answers and that Python is 3.9 or newer.
- It checks that the instruction file loads the Werk block, and that the workspace matches the plugin's version.
- The page [Doctor findings](../rules/doctor-findings.md) lists every finding with its meaning and its fix.

## Exit codes

- `0`: nothing stops work. Findings that weaken it or are not enabled do not change the exit code.
- `1`: at least one finding stops work. Or a file error stopped the command: `ws <name> could not finish`.
- `2`: the command ran outside a workspace. Or `ws` could not read the command line.

## Messages

Each finding is one line. It starts with a tag: `[stops work]`, `[weakens it]` or `[not enabled]`. Most end with `Fix:` and one fix.

```text
[stops work] Stage <stage> has no CONTEXT.md. Fix: <the fix>
```

The stage has no contract. The Fix part says to write one with the headings `## Inputs`, `## Process`, `## Outputs` and `## Check`.

```text
[weakens it] No CONTEXT.md at the workspace root, so the agent has no map of the stages. Fix: write CONTEXT.md in the workspace, listing each stage and its job
```

Work goes on, but with less help. Fix it when you can.

A `[not enabled]` finding means a part of Werk is not in use yet. The journal line in the example above is one. It needs no action.

The last line counts the findings:

```text
0 stop work, 0 weaken it, 1 not enabled
```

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

- It reports. It carries out no fix, and the agent does so only when you say so.
- It runs the plugin's own copy of the link check, and not the copy in the workspace.
- It does not run any check script of a stage.
