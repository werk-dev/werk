---
name: make
description: "Use when the person wants to add something to a workspace: a stage, a run, a check, a decision record or a project skill."
---
# /werk:make

When naming a Werk skill to the person, use `$werk:<name>` in Codex, `/<name>` in Antigravity, or `/werk:<name>` in Claude Code and Grok Build.

Add one thing to the workspace. Pick the `ws make` command that matches, run it, and fill in what it creates.

## Steps

1. Ask what is missing: a stage, a run, a check, a decision or a skill. If they already said, do not ask again.
2. Run the matching command from inside the workspace:
   - `ws make stage <name>` adds a new last stage.
   - `ws make run <slug>` adds a run folder in the first stage.
   - `ws make check <stage> <name>` adds a check script for a stage.
   - `ws make decision <title>` adds a numbered decision record.
   - `ws make skill <name>` adds a project skill.
3. For a run: propose the slug from what the person said. A slug is lower-case letters, digits and dashes, such as `march-report`. Ask only when the slug is empty or taken. `ws make` never replaces a run, so for a taken slug ask for another one.
4. For a stage: ask for its job in one sentence. After `ws make stage <name>`, add one line for it to CONTEXT.md at the workspace root, as the command says. Then fill the four sections of its CONTEXT.md with the person: Inputs, Process, Outputs, Check. Ask one section at a time and recommend an answer for each.
5. For a check: ask what "good" means for that stage in one sentence. Open the new script and write the one fact it checks with the person. The script reports; it does not write the verdict.
6. For a decision: ask for the reason in two sentences and write them into the record. For a skill: ask when it should be used and write that into its description.
7. Run `ws doctor` and show the result.

## Reads

- The workspace's CONTEXT.md and the stage contracts.
- The file that `ws make` printed.

## Produces

- One new file or folder from `ws make`, filled in with the person.

## Done when

- The new item exists, is filled in with the person, and `ws doctor` reports no stop.

## Stop and ask when

- No workspace is found. Point to /werk:new.
- `ws make` refuses and its Next line does not fix it.
- The person is not sure what is missing. Ask what they did last and what went wrong.
