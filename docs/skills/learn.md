---
title: /werk:learn
---

`/werk:learn` keeps one lesson from a correction, as a check script or as one line of preferences.

## Example

You rarely type it. Claude offers it in one line, such as "Keep this as a check?", after you correct it. It offers it too when a reviewer finds a defect that the checks missed. To start it yourself, type:

```sh
/werk:learn
```

It is never silent. Claude writes nothing without your yes. On a no, or no answer, it stops.

## What it does

1. Says the lesson in one sentence, as you put it. It asks once if the lesson is unclear.
2. Prefers a check. If one script can test the lesson as one fact, it proposes `ws make check <stage> <name>`. It names the stage, a slug for the name and the one fact the script checks.
3. Otherwise proposes one line for `_shared/preferences.md`. The line is short, holds one rule and reads as an instruction.
4. Reads that file first and counts its lines. At 40 lines or more it offers a check instead.
5. Shows the change as a diff: the lines to add, or the text of the new script.
6. On a yes for a check, runs `ws make check <stage> <name>` and writes the one fact into the script it printed. For a preference, it adds the line.
7. Runs `ws doctor` and shows the result.

## What it writes

- A new check script from `ws make check`, or one new line in `_shared/preferences.md`.
- Nothing without a yes to the diff you saw.

The script reports a fact. It does not write the verdict, because only `ws check` does. The page [ws check](../commands/check.md) lists the exit codes a script uses.

## When it stops and asks

- You have not said yes to the diff.
- `_shared/preferences.md` holds 40 lines or more. Claude offers a check instead.
- The lesson fits no stage and no single rule. Claude asks you to name the stage or the rule.
- `ws make check` refuses and its Next line does not fix it.

## Limits

- It keeps one lesson at a time, in this workspace only.
- A preference is a line the agent reads. A check tests the work, so prefer one when a single fact can be tested.
- The script it makes starts as a stub that fails until the fact is written. See [ws make](../commands/make.md).
