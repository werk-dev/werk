---
name: adopt
description: "Use when the folder already is an icm-architect or original ICM workspace and the person wants Werk to take it over."
---
# /werk:adopt

When naming a Werk skill to the person, use `$werk:<name>` in Codex, `/<name>` in Antigravity, or `/werk:<name>` in Claude Code and Grok Build.

Take over a workspace that already follows the icm-architect layout (a stages folder, each stage with a CONTEXT.md). Werk adds two small things and changes nothing else. A person must say yes first.

## Steps

1. Look at the folder. If it holds stages/NN_name/CONTEXT.md folders, go to step 3.
2. If it is a code repository with no workspace, say so and point to /werk:new. Stop. If it is any other folder with content, go to the last step.
3. Say what adopting does: it adds _meta/workspace.json and a block in .gitignore. No other file changes. Ask: go on? Recommend yes.
4. Run `ws new --adopt --dry-run` and show what it prints.
5. On a yes run `ws new --adopt`, then `ws doctor`. Show the result.
6. Carry out a fix from doctor only when the person says so.
7. For a folder with content that is not a workspace: explain Restructure mode in two or three sentences. It belongs to icm-architect, a separate MIT-licensed project. It takes stock of a folder with content, sorts each file into a role, and proposes a workspace shape without deleting anything. Say icm-architect is at `RinDig/icm-architect` on GitHub. Then stop. Do not restructure the folder yourself.

## Reads

- The folder's layout and its stage contracts.
- The output of `ws new --adopt` and `ws doctor`.

## Produces

- _meta/workspace.json and a Werk block in .gitignore, through `ws new --adopt`.

## Done when

- `ws doctor` has run and the person has seen its findings.
- Or the person has been told where to get icm-architect and the skill has stopped.

## Stop and ask when

- The folder holds _meta/workspace.json already. It is a workspace; run `ws doctor`.
- `ws new --adopt` refuses and its Next line does not fix it.
- The folder is not an icm-architect workspace. Say so and stop.
