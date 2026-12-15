---
title: /werk:doctor
---

`/werk:doctor` checks the workspace and tells you what is wrong or weak. It changes nothing by itself.

## Example

Type this in a Claude Code session inside the workspace:

```sh
/werk:doctor
```

On a healthy workspace Claude says so in one line. It still shows any `not enabled` lines, then stops.

## What it does

1. Runs `ws doctor` from inside the workspace.
2. If it prints `Healthy.`, says so in one line and shows any `not enabled` lines. Then it stops.
3. Otherwise groups the findings by tag, in this order:
   - `stops work`: the workspace cannot work until this is fixed.
   - `weakens it`: it works, but worse than it should.
   - `not enabled`: a feature that is not switched on yet.
4. Keeps the Fix line under each finding as it is. It adds a line in plain words when the fix is unclear.
5. Asks which fixes to carry out and recommends the `stops work` ones first.
6. Carries out a fix only when you say so, and only that fix. Then it runs `ws doctor` again and shows the result.

A report looks like this:

```text
[stops work] Stage <stage> has no CONTEXT.md. Fix: <the fix>
[weakens it] No CONTEXT.md at the workspace root, so the agent has no map of the stages. Fix: write CONTEXT.md in the workspace, listing each stage and its job
[not enabled] No journal yet: ws journal records each session and where the next one starts
```

The page [ws doctor](../commands/doctor.md) explains the output and the exit codes.

## What it writes

- A report grouped by tag.
- Only the fixes you chose. Each one changes the files its finding names.

## When it stops and asks

- A fix would delete, overwrite or move a file. Claude shows it and asks first.
- A finding has no Fix line, or the fix needs a decision from you.
- No workspace is found. Claude points to [/werk:new](new.md).

## Limits

- It reads the output of `ws doctor` and nothing more. It runs no check script of a stage.
- It carries out no fix on its own, not even a safe one.
