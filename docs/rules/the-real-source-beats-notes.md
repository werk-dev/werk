---
title: The real source beats notes
---

Rule 3 of every workspace: the agent trusts the real source over a note and flags the note as stale.

## Example

Every `AGENTS.md` names the real source under Where to look. It repeats the rule just below the list:

```text
3. The real source: the code, files or material the work is about.
4. Preferences in [_shared/preferences.md](_shared/preferences.md), then decisions in `_shared/decisions/`.

When a note disagrees with the real source, trust the source and flag the note as stale.
```

## Why

Every `AGENTS.md` carries the rule as its third hard rule:

> 3. The real source beats notes.

A note is a summary that someone wrote once. The code, files or material are what the work is about. When the two differ, the note is the one that is wrong.

## What you see

No guard refusal and no check backs this rule, so no message names it. The agent follows it and says in its reply which note is stale.

Code checks one thing near it: a link that names a file which is not there. `ws doctor` reports it:

```text
[stops work] Broken link in <file>: <target>. Fix: point <target> in <file> at a file that exists, or remove it
```

## The way out

Ask the agent which note is stale. Correct the note to match the source, or remove it. For a broken link, do what the Fix part says, then check again:

```sh
ws doctor
```

## Limits

- Nothing compares a note with its source. Only a broken link is found.
- The rule rests on the agent, so a stale note it does not notice stays.
- Some kit checks read the source themselves. The software `05_ship` check reads the pull request through `gh` and does not take the note in `ship.md` on trust.
