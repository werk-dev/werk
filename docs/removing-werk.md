---
title: Removing Werk
---

Removing Werk takes three steps, and it leaves your workspaces as plain files.

## Example

1. Uninstall the plugin, with the command below. Add `--scope project` if you installed it for the project.
2. Delete the five-line block from each instruction file that holds it: `CLAUDE.md`, `.claude/CLAUDE.md` or `AGENTS.md`. The block is below.
3. Delete the block in `.gitignore` that starts at `# werk:start` and ends at `# werk:end`. Do this in each `.gitignore` that holds it: the repository's `.gitignore`, and the workspace's own if it has one. If the workspace holds media, read the note after the list of what stays first.

Step 1 is a terminal command, not a command inside a session. In Claude Code:

```sh
claude plugin uninstall werk@werk
```

In other harnesses: run `codex plugin remove werk@werk` for Codex, remove `~/.gemini/config/plugins/werk` for Antigravity, remove `~/.grok/plugins/werk` for Grok Build, and delete `~/.local/bin/ws` if you linked it. On Windows, run `pwsh "$HOME\.werk\scripts\install.ps1" -Uninstall` or delete `%USERPROFILE%\.local\bin\ws.cmd`.

The block of step 2 reads as follows. The last line before the closing mark is `@werk/AGENTS.md`. In `.claude/CLAUDE.md` it is `@../werk/AGENTS.md`. Delete the lines from the first mark to the last:

```text
<!-- werk:start -->
## Werk
Specs, plans and decisions for this repository live in werk/. Read werk/AGENTS.md before planning a change.
@<...>
<!-- werk:end -->
```

## What stays

- The workspace folders. They are plain files and a valid icm-architect workspace, with its two scripts in `_tools/`.
- `AGENTS.md` in the workspace, with the hard rules as text. The agent can still read them.
- The stages, the contracts, the outputs and the verdict files. A verdict file is the pair of lines in `check.md`.

Without the plugin there is no `ws` program. Nothing writes a verdict any more. A stage whose check needs the kit's script waits for a person to do the check the stage names.

The ignore block hides more than `NOW.md` and `_meta/journal/`. A kit adds its own lines. The photo kit hides `originals`, `renders/`, `exports/`, `edited/` and `_scratch/`. The video kit hides `footage`, `renders/` and `_scratch/`. The design kit hides `_scratch/`. The software kit hides `_review/`. A path that the plan protected is hidden too.

If the workspace holds media, keep those lines in `.gitignore`. Delete only the two marks and the lines you no longer need. Or run `git status -uall` before the next `git add`, and leave out what you do not want to commit. After step 3, git lists every hidden file as new. Delete them, commit them or ignore them.

Werk may have made an instruction file itself. Delete such a file only if it is empty after step 2. Your own later instructions may be in it.

## Limits

- Werk keeps no list of the workspaces it made. You find each one yourself. A workspace holds the file `_meta/workspace.json`.
- Uninstalling the plugin does not edit your instruction files or `.gitignore`. You do steps 2 and 3 by hand.
