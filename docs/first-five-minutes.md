---
title: First five minutes
---

This page takes you from zero to a working Werk workspace in Claude Code, Codex, Antigravity or Grok Build.

## Example

Make a folder in your terminal and open your coding agent there:

```sh
mkdir first-workspace
cd first-workspace
```

Start Claude Code, Codex, Antigravity or Grok Build in that folder, then start a workspace and a first run in your agent session (use `/werk:new` in Claude Code or Grok Build, `$werk:new` in Codex, or `/new` in Antigravity):

```sh
/werk:new
/werk:make
```

On a test machine, `/werk:new`, `/werk:make` and `ws doctor` took 23 seconds of machine time in total. Reading and typing time is extra.

## Install

Pick whichever way you prefer.

### Option 1: Paste one prompt into your agent

Open Claude Code, Codex, Antigravity or Grok Build and paste this line:

```text
Read https://getwerk.dev/start.md and install Werk for this harness.
```

Your agent checks Python 3.9+, installs Werk for your harness, and tells you what to type next.

### Option 2: Run one line in your terminal

On macOS and Linux:

```sh
curl -fsSL https://getwerk.dev/install.sh | sh
```

On Windows (PowerShell):

```powershell
git clone https://github.com/werk-labs/werk "$HOME\.werk"
pwsh "$HOME\.werk\scripts\install.ps1"
```

This installs `ws` (`ws.cmd` on Windows) into `~/.local/bin/` and configures every supported harness found on your machine.

### Manual harness commands

If you prefer to install one harness by hand, run its command in a terminal and restart your agent session:

```sh
claude plugin marketplace add werk-labs/werk
claude plugin install werk@werk
```

| Harness | Manual install | How to run skills |
| --- | --- | --- |
| Claude Code | `claude plugin marketplace add werk-labs/werk` then `claude plugin install werk@werk` | `/werk:new`, `/werk:make`, `/werk:status` |
| Codex | `codex plugin marketplace add werk-labs/werk` then `codex plugin add werk@werk` | `$werk:new` or pick from `/skills` (slash `/` is built-in commands only) |
| Antigravity | `git clone https://github.com/werk-labs/werk ~/.werk && bash ~/.werk/scripts/install.sh --antigravity` | `/new`, `/make`, `/status` or ask by name |
| Grok Build | `git clone https://github.com/werk-labs/werk ~/.werk && bash ~/.werk/scripts/install.sh --grok` | `/werk:new` or `/new` |

In Codex, click Approve once when prompted to trust the Werk hooks in your next session.

## Starter prompts for every kit

You do not need to memorize flags or setup answers. Open your agent in a folder and paste one of these starter prompts:

- **Software (code repository or new app):** `Set up Werk here using the software kit. Ask for my test and lint commands, then guide me through my first feature from spec to pull request.`
- **Design (screens and landing pages):** `Set up Werk here using the design kit for a landing page. Make three visual drafts with mobile and desktop screenshots so I can pick one.`
- **Video (short videos from clips):** `Set up Werk here using the video kit. Link my footage folder read-only, survey the clips, and build a storyboard contact sheet before rendering.`
- **Photo (photo shoots and exports):** `Set up Werk here using the photo kit. Link my originals folder read-only, generate a cull contact sheet, and guide me to final exports.`
- **Blank (any repeating workflow):** `Set up Werk here using the blank kit for a weekly team update. Propose three simple stages with a check at the end of each one.`

## Build a workspace

Pick the path that matches your folder.

### New project (empty folder)

Make an empty folder, start your coding agent in it, and paste one of the starter prompts above (or run the `new` skill).

Your agent asks a few short questions, shows a preview of the files, and builds only after you say yes. For three stages named Gather, Draft and Finish, `ws new` writes:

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

Each stage folder holds a `CONTEXT.md`, the plain-English contract of that stage.

### Existing code repository

Open your git repository in your coding agent and run the `new` skill (or paste the Software starter prompt). Your agent picks [the software kit](kits/software.md) by default.

Werk creates a new branch (`werk-workspace`) when the repository already has a commit. It places the workspace in a `werk/` folder at the top of the repository. It appends one marked block to `AGENTS.md` or `CLAUDE.md` and one to `.gitignore`. None of your existing code changes.

Your agent asks for your test and lint commands, checks them once, commits the `werk/` setup and opens a setup pull request. After that, every small fix uses the small lane and every feature runs through `01_spec` to `05_ship`.

### Existing workspace

If a folder already follows the icm-architect layout, open your coding agent there and run the `adopt` skill (`/werk:adopt`, `$werk:adopt`, or `/adopt`). Werk adds `_meta/workspace.json` and a `.gitignore` block, and leaves your stages and outputs untouched. See [/werk:adopt](skills/adopt.md).

## Start a run

A run is one pass of the work through the stages. Run the `make` skill (`/werk:make`, `$werk:make`, or `/make`) and say what you want to build.

Your agent proposes a short name, such as `first-draft`, and runs `ws make run first-draft`. It prints the new run folder in the first stage:

```text
stages/01_gather/output/first-draft
```

`ws make` never replaces a run. A name that is taken gets this answer:

```text
A run named <slug> already exists. Why: ws make never replaces a run. Next: ws make run <another slug>
```

## Check the workspace

`ws doctor` reports what stops or weakens the workspace. `/werk:new` runs it right after the build, before you fill in the stage contracts. `/werk:make` runs it as its last step. Both show you the result. You can ask your agent to run it at any time:

```sh
ws doctor
```

A healthy workspace prints:

```text
Healthy.
[not enabled] No journal yet: ws journal records each session and where the next one starts
0 stop work, 0 weaken it, 1 not enabled
```

## Limits

- Needs Python 3.9 or newer on macOS, Linux or Windows.
- claude.ai web does not load plugins that include a `bin/` folder; use the desktop or CLI harnesses instead.
