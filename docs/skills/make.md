---
title: /werk:make
---

`/werk:make` adds one thing to a workspace: a stage, a run, a check, a decision record or a project skill.

## Example

Type this in a Claude Code session inside the workspace:

```sh
/werk:make
```

Claude asks what is missing. If you already said, such as "start a run", it does not ask again.

## What it does

1. Picks the command that matches and runs it from inside the workspace:
   - `ws make stage <name>` adds a new last stage.
   - `ws make run <slug>` adds a run folder in the first stage.
   - `ws make check <stage> <name>` adds a check script for a stage.
   - `ws make decision <title>` adds a numbered decision record.
   - `ws make skill <name>` adds a project skill.
2. For a run, proposes the slug from what you said, such as `march-report`. It asks only when the slug is empty or taken. A run is never replaced. An adopted workspace has run folders off, so a run is refused there, as the note below says.
3. For a stage, asks for its job in one sentence. Then it adds one line for the stage to the workspace `CONTEXT.md`, as the command says. It fills the four sections of the stage contract with you, one at a time: Inputs, Process, Outputs and Check. It recommends an answer for each.
4. For a check, asks what "good" means for that stage in one sentence. It writes the one fact into the new script with you.
5. For a decision, asks for the reason in two sentences and writes them into the record.
6. For a skill, asks when it should be used and writes that into the description.
7. Runs `ws doctor` and shows the result.

A workspace made by `/werk:adopt` has `run_folders` set to `false`. There `ws make run <slug>` refuses, even with a new slug, and Claude shows you the message:

```text
Run folders are off. Why: this workspace keeps one output per stage. Next: move the old outputs to _archive and set "run_folders": true in _meta/workspace.json
```

To use runs, do what the Next part says.

The page [ws make](../commands/make.md) lists each kind and its messages.

## What it writes

- One new file or folder from `ws make`, filled in with you.
- One line for a new stage in the workspace `CONTEXT.md`.

## When it stops and asks

- No workspace is found. Claude points to [/werk:new](new.md).
- `ws make` refuses and its Next line does not fix it.
- You are not sure what is missing. Claude asks what you did last and what went wrong.

## Limits

- It adds one thing at a time.
- A kit with fixed stages takes no new stage. `ws make stage` refuses.
- It fills in the new file with you. It does not write one on its own.
- The files come from the plugin's templates. You can [change a template](../changing-a-template-or-check.md) for one workspace.
