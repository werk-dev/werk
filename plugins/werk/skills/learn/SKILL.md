---
name: learn
description: "Use when the person corrects the agent, or a reviewer finds a defect the checks missed, to keep the lesson as a check or one line of preferences."
---
# /werk:learn

When naming a Werk skill to the person, use `$werk:<name>` in Codex, `/<name>` in Antigravity, or `/werk:<name>` in Claude Code and Grok Build.

Turn one correction into something the workspace keeps. Offer it in one line. It is never silent: nothing is written without a yes.

## Steps

1. Start only on one of two triggers: the person corrects you, or a reviewer finds a defect that the stage's checks missed. Offer it in one line, such as "Keep this as a check?". On a no, or no answer, stop.
2. Say the lesson in one sentence, as the person put it. Ask once if it is unclear.
3. Prefer a check. If one script can test the lesson as one fact, propose `ws make check <stage> <name>` with the stage it belongs to, a slug for the name, and the one fact the script checks.
4. Otherwise propose one line for `_shared/preferences.md`: short, one rule, written as an instruction. Read the file first and count its lines. If it holds 40 lines or more, stop: offer a check instead.
5. Show the change as a diff: the lines to add to `_shared/preferences.md`, or the text of the new script. Write only on a yes.
6. On a yes for a check, run `ws make check <stage> <name>` from inside the workspace, then write the one fact into the script it printed. The script reports; it does not write the verdict. For a preference, add the line.
7. Run `ws doctor` and show the result.

## Reads

- The correction or the review comment that started this.
- `_shared/preferences.md`, and the stage contract the lesson belongs to.

## Produces

- A new check script from `ws make check`, or one new line in `_shared/preferences.md`. Nothing without a yes.

## Done when

- The person said no, or the change is written and `ws doctor` reports no stop.

## Stop and ask when

- The person has not said yes to the diff you showed.
- `_shared/preferences.md` holds 40 lines or more. Offer a check instead.
- The lesson fits no stage and no single rule. Ask the person to name the stage or the rule.
- `ws make check` refuses and its Next line does not fix it.
