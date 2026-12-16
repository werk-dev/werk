---
title: First five minutes
---

This page takes you from an install to a first run in a new workspace.

## Example

With Werk installed, you get a workspace with one run in it. First make a folder and start Claude Code in it. Type these lines in a terminal:

```sh
mkdir first-workspace
cd first-workspace
claude
```

Type these two lines in the Claude Code session:

```sh
/werk:new
/werk:make
```

On a test machine, `/werk:new`, `/werk:make` and `ws doctor` took 23 seconds of machine time in total. Reading and typing time is extra.

## Install

Type these two lines in a terminal. They are `claude plugin` commands, not commands inside a session.

```sh
claude plugin marketplace add werk-dev/werk
claude plugin install werk@werk
```

The plugin works from the next session you start. Inside a session it puts the `ws` program on the path.

### Using Werk in other harnesses

Werk ships native plugin manifests and hooks for Claude Code, Codex, Antigravity and Grok Build. Each harness starts skills with its own syntax:

| Harness | How to install | How to run skills |
| --- | --- | --- |
| Claude Code | `claude plugin marketplace add werk-dev/werk` then `claude plugin install werk@werk` | `/werk:new`, `/werk:make`, `/werk:status` |
| Codex | `codex plugin marketplace add werk-dev/werk` then `codex plugin add werk@werk` | `$werk:new` or pick from `/skills` (slash `/` is built-in commands only) |
| Antigravity | Clone repo and run `bash scripts/install.sh --antigravity` | `/new`, `/make`, `/status` or ask by name |
| Grok Build | Clone repo and run `bash scripts/install.sh --grok` | `/werk:new` or `/new` |

For Codex, Antigravity and Grok Build, also link `plugins/werk/bin/ws` into `~/.local/bin/ws` (which `scripts/install.sh` does for you) so the agent can run `ws` from any folder. Restart your agent session after installing.

The examples below show `/werk:new` and `/werk:make`. Replace those with `$werk:new` in Codex or `/new` in Antigravity.

## Build a workspace

Pick the path that matches your folder.

### New project (empty folder)

Make an empty folder, start Claude Code in it and type `/werk:new`. Say you want the blank kit, or name design, video or photo.

Claude asks a few questions about the work that repeats. It proposes one to three stages, and you keep, drop or rename each one. It shows a preview of the files and builds only after you say yes.

The build is `ws new`. For three stages named Gather, Draft and Finish it prints the files it wrote:

```text
.gitignore
AGENTS.md
CLAUDE.md
CONTEXT.md
NOW.md
_meta/workspace.json
_shared/preferences.md
_shared/setup-answers.md
_shared/werk.md
_tools/index.py
_tools/links.py
stages/01_gather/CONTEXT.md
stages/02_draft/CONTEXT.md
stages/03_finish/CONTEXT.md
Next: ws doctor
```

Each stage folder holds a `CONTEXT.md`, the contract of that stage. Claude fills in its steps with you, one stage at a time.

### Existing code repository

Open your git repository in Claude Code and type `/werk:new`. Claude picks [the software kit](kits/software.md) by default.

```sh
cd my-project
claude
```

Werk creates a new branch (`werk-workspace`) when the repository already has a commit. It places the workspace in a `werk/` folder at the top of the repository. It appends one marked block to `AGENTS.md` or `CLAUDE.md` and one to `.gitignore`. None of your existing code or earlier lines change.

Claude asks for your test and lint commands, checks them once, commits the `werk/` setup and opens a setup pull request. After that, every small fix uses the small lane and every feature runs through `01_spec` to `05_ship`.

### Existing workspace

If a folder already follows the icm-architect layout, start Claude Code there and type `/werk:adopt`. Werk adds `_meta/workspace.json` and a `.gitignore` block, and leaves your stages and outputs untouched. See [/werk:adopt](skills/adopt.md).

## Start a run

A run is one pass of the work through the stages. Type `/werk:make` and say you want a run.

Claude proposes a short name, such as `first-draft`, and runs `ws make run first-draft`. It prints the new run folder in the first stage:

```text
stages/01_gather/output/first-draft
```

`ws make` never replaces a run. A name that is taken gets this answer:

```text
A run named <slug> already exists. Why: ws make never replaces a run. Next: ws make run <another slug>
```

## Check the workspace

`ws doctor` reports what stops or weakens the workspace. `/werk:new` runs it right after the build, before you fill in the stage contracts. `/werk:make` runs it as its last step. Both show you the result. You can ask Claude to run it at any time:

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

## Limits

- Werk runs on macOS and Linux. Windows is not supported.
- `ws` needs Python 3.9 or newer.
- Werk needs Claude Code. claude.ai refuses plugins that have a `bin/` folder.
- `ws` is on the path only inside a Claude Code session.
