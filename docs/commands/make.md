---
title: ws make
---

`ws make` makes one stage, run, check script, decision record or project skill from a template.

## Example

```sh
ws make run first-draft
ws make stage Review
```

Each kind prints the path it made. A new stage also names the next step:

```text
stages/04_review/CONTEXT.md
Next: add one line for 04_review to CONTEXT.md
```

## Usage

```text
ws make [-h] {stage,run,check,decision,skill} ...
ws make stage [-h] name
ws make run [-h] slug
ws make check [-h] stage name
ws make decision [-h] title
ws make skill [-h] name
```

`-h` or `--help` prints this usage and exits.

## What it reads and writes

- `stage <name>` adds a last stage as `stages/NN_<slug>/CONTEXT.md`. A number is never reused, also when its stage is in `_archive`. It prints the next step and does not edit the workspace `CONTEXT.md`.
- `run <slug>` makes the folder `stages/<first stage>/output/<slug>/` with an empty `.gitkeep`. A slug is lower-case letters, digits and dashes.
- `check <stage> <name>` writes `_tools/checks/<stage>/<slug>.py`, a script that fails until you write it. The stage is a folder name or its two-digit number.
- `decision <title>` writes `_shared/decisions/NNNN-<slug>.md` with the next number, then runs the plugin's own indexer over the folder.
- `skill <name>` writes `.claude/skills/<slug>/SKILL.md` at the session root, which is the repository root in a `werk/` layout.
- Each kind reads `_meta/workspace.json`. It writes a file only when none is there.
- A file named `stage-CONTEXT.md`, `check.py`, `decision.md` or `SKILL.md` in the workspace's `_templates/` folder replaces the plugin's template. The page [changing a template or a check](../changing-a-template-or-check.md) shows how.

## Exit codes

- `0`: the file was made.
- `1`: the file could not be created, or a decision was written but its index was not built. Or a file error stopped the command: `ws <name> could not finish`.
- `2`: a refusal, such as a name that is taken. Nothing was written. This includes a run outside a workspace, and a command line `ws` cannot read.

## Messages

Each line below is one refusal. Read its Next part and do that.

```text
No slug in <text>. Why: a <kind> name needs a letter or a digit. Next: ws make run <a name with letters or digits>
```

Give the name at least one letter or digit.

```text
<name> is not a slug. Why: a run name is lower-case letters, digits and dashes. Next: ws make run <slug>
```

Use only lower-case letters, digits and dashes.

```text
<file> already exists. Why: ws make never replaces a file. Next: <the same ws make command with another name>
```

Run the same command with another name.

```text
A run named <slug> already exists. Why: ws make never replaces a run. Next: ws make run <another slug>
```

Pick another run name.

```text
Run folders are off. Why: this workspace keeps one output per stage. Next: move the old outputs to _archive and set "run_folders": true in _meta/workspace.json
```

Runs need run folders. Follow the Next part to turn them on.

```text
No stage here. Why: a run starts in the first stage. Next: ws make stage <name>
```

Make a stage first.

```text
No new stage in a <kit> workspace. Why: the <kit> kit's stages are fixed. Next: put the work in one of its stages
```

A kit with fixed stages takes no new one.

```text
No stage number left. Why: stage numbers stop at 99 and are never reused. Next: merge stages by hand
```

Merge two stages yourself.

```text
No stage named <name>. Why: stages here: <stages>. Next: ws make stage <name>
```

Use a stage from the list.

```text
The decision index was not built. Why: <error>. Next: <the command that builds the index>
```

The record is written. Run the Next command to build the index.

```text
Could not create the <kind>. Why: <path>: <error>. Next: ls -la <folder>
```

A file error. A template that is not UTF-8 text gives this message too.

```text
Could not lock the workspace. Why: <error>. Next: <the same command again>
```

The system gave no lock. A second command waits for the lock, so this is not ordinary contention. The Why part says what went wrong. Nothing was written. Run the same command again once the cause is gone.

```text
workspace.json is not usable. Why: <problem>. Next: ws doctor
```

The file holds a wrong value. `ws doctor` names it.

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

- It never replaces a file or a run.
- It does not fill in the new file. It makes the stub and you or the agent write the content.
- A kit with fixed stages takes no new stage.
- It never runs a script from the workspace. It runs only the plugin's own indexer.
