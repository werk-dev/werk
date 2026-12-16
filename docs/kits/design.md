---
title: The design kit
---

The design kit builds a screen and its look in five fixed stages, from a brief to a review.

## Example

Make an empty folder in a terminal:

```sh
mkdir pricing-screen
cd pricing-screen
```

Start your coding agent (Claude Code, Codex, Antigravity or Grok Build) there and run the `new` skill (`/werk:new` in Claude Code or Grok Build, `$werk:new` in Codex, `/new` in Antigravity):

```sh
/werk:new
```

Or paste this starter prompt into any supported harness:

```text
Set up Werk here using the design kit for a pricing screen. Make three visual drafts with mobile and desktop screenshots so I can pick one.
```

Name the design kit when your agent asks. In a code repository, name it yourself so the workspace goes in `werk/`.

Your agent asks two questions of its own:

- Which screen should we design first? Say what it is for in one sentence.
- Is there a look to keep, such as colours, type and corner radius from a site or a brand? Point to it, or say start fresh.

One run is one screen with its states. The build is `ws new`. It wrote these files:

```text
.gitignore
AGENTS.md
CLAUDE.md
CONTEXT.md
NOW.md
_meta/workspace.json
_shared/look.md
_shared/preferences.md
_shared/screenshots.md
_shared/setup-answers.md
_shared/werk.md
_tools/index.py
_tools/links.py
_tools/sheet.py
_tools/shot.py
stages/01_brief/CONTEXT.md
stages/02_drafts/CONTEXT.md
stages/03_pick/CONTEXT.md
stages/04_build/CONTEXT.md
stages/05_review/CONTEXT.md
Next: ws doctor
```

## Stages

The five stages are fixed. A plan that drops or renames one is refused. A check script exits 0 (pass), 1 (fail), 3 (partial pass) or 4 (a person decides). The design checks use 3 when a pasted screenshot stands in for a shot.

- `01_brief`: Write what the screen is for, its states and its real content, and fill the token table with the person. The check wants a usable token table in `_shared/look.md` and a list of states in `brief.md`. (check: script)
- `02_drafts`: Make two or three drafts that differ in layout, each shot at two widths. The check wants at least two drafts, each `<name>.html` with a screenshot at 390 and one at 1280. (check: script)
- `03_pick`: Lay the drafts side by side on one sheet so the person picks one by eye. You pick a draft by eye on `sheet.html` and record the pick with `ws check`. No script judges a pick. (check: a person)
- `04_build`: Build the picked draft from the tokens only, with every state reachable. The check finds no literal colour or corner radius outside the token table of `_shared/look.md`. (check: script)
- `05_review`: Shoot every state at both widths and write what to fix. Each state of the brief needs a screenshot at 390 and one at 1280. No other state may have one. (check: script)

## Hard rules

Two rules join the three that every workspace has. They are rules 4 and 5 of the workspace's `AGENTS.md`:

```text
Every colour and corner radius comes from the token table in [_shared/look.md](_shared/look.md); add a token there before you use a new value.
The person picks a draft by eye on the side-by-side sheet; never pick for them.
```

The three others are [Nothing is deleted](../rules/nothing-is-deleted.md), [Only ws check writes a verdict](../rules/only-ws-check-writes-a-verdict.md) and [The real source beats notes](../rules/the-real-source-beats-notes.md).

## Tools

- `python3` (required): the Werk program runs on it. macOS `brew install python`, Linux `sudo apt install python3`, Windows `winget install Python.Python.3`.
- `browser` (optional): screenshots; without one the person saves them and the verdict says partial. macOS `brew install --cask google-chrome`, Linux `sudo apt install chromium`, Windows `winget install Google.Chrome`.
- `design plugin` (optional): optional Claude Code plugin for critique, accessibility and copy notes in 05_review. macOS `claude plugin marketplace add anthropics/knowledge-work-plugins && claude plugin install design@knowledge-work-plugins`, Linux `claude plugin marketplace add anthropics/knowledge-work-plugins && claude plugin install design@knowledge-work-plugins`, Windows `claude plugin marketplace add anthropics/knowledge-work-plugins && claude plugin install design@knowledge-work-plugins`.

## Files it adds

- `_shared/look.md`: the token table of colours and corner radii. You fill it in with Claude in the first stage.
- `_shared/screenshots.md`: how a screenshot is taken. Every screen is shot at 390 and at 1280 wide.
- `_tools/sheet.py`: lays the drafts side by side on one HTML sheet, so you pick by eye.
- `_tools/shot.py`: takes one screenshot of one page at one width, with a headless browser and a fresh profile.
- `_scratch/`: trial shots go here. Git ignores this folder.

The kit protects no folder.

## Limits

- A Chrome-family browser is optional. Only `_tools/shot.py` starts it, with a fresh profile, and `ws` never does. Set `WERK_BROWSER` to a program to use that one. Set it and leave it empty to turn the browser off.
- Without a browser, the person saves each screenshot as a file at a path the agent names, and the stage ends with a partial verdict.
- `shot.py` shoots at 390 and 1280 wide. Under 500 pixels wide it shoots the page inside a frame of the asked size, because the browser lays a page out no narrower than 500.
- A page whose server forbids frames ends like a missing browser: a screenshot the person saves, and a partial verdict.
- A trial shot goes in `_scratch/`, which git ignores.
- The design plugin is optional. The person types its install line; `/werk:tools` shows it. Werk never runs it.
