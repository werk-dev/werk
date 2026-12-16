---
name: doctor
description: "Use when the person wants to know what is wrong or weak in the workspace, or after a change to check that nothing broke."
---
# /werk:doctor

When naming a Werk skill to the person, use `$werk:<name>` in Codex, `/<name>` in Antigravity, or `/werk:<name>` in Claude Code and Grok Build.

Check the workspace and report. Doctor only reads. It changes nothing by itself.

## Steps

1. Run `ws doctor` from inside the workspace.
2. If it prints "Healthy.", say so in one line. Still show any `not enabled` lines, then stop.
3. Group the findings by tag and show them in this order:
   - `stops work`: the workspace cannot work until this is fixed.
   - `weakens it`: it works, but worse than it should.
   - `not enabled`: a feature that is not switched on yet.
4. Under each finding keep its Fix line as it is. Add a plain-words line if the fix is unclear.
5. Ask which fixes to carry out. Recommend the `stops work` ones first. Carry out a fix only when the person says so, and only that fix.
6. After a fix run `ws doctor` again and show the result.

## Reads

- The output of `ws doctor`.
- The files a finding names, only when you carry out its fix.

## Produces

- A report grouped by tag.
- Only the fixes the person chose.

## Done when

- The person has seen every finding.
- Each fix they chose has been made, and doctor has run again.

## Stop and ask when

- A fix would delete, overwrite or move a file. Show it and ask first.
- A finding has no Fix line, or the fix needs a decision from the person.
- No workspace is found. Point to /werk:new.
