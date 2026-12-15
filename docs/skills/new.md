---
title: /werk:new
---

`/werk:new` builds an agent workspace with you, for a kind of work that repeats or for a code repository.

## Example

Make an empty folder, start Claude Code in it and type:

```sh
/werk:new
```

Claude says what it will do, asks a few questions and shows a plan. It builds only after your yes.

## What it does

1. Checks that Python is there. If it is not, it does the steps of [/werk:tools](tools.md) first.
2. Says in two sentences what it will do: ask a few questions, show the plan, build only after a yes.
3. Asks five questions, two or three at a time, each with a recommended answer. It keeps your own words.
   - What is the unit of work that repeats?
   - Walk through one run from start to end. Where do you stop to check something?
   - What stays the same in every run, and what is new each time?
   - What does "done" look like? What leaves the workspace?
   - Who else works with this, and what must they find without asking you?
4. Chooses the kit. It uses the one you name. Otherwise it picks by the work:
   - software for a code repository
   - design for screens and their look
   - video for a video
   - photo for photographs
   - blank for everything else

   Before any question that depends on the kit's tools, it does the steps of [/werk:tools](tools.md) for that kit. It reads the kit's `kit.json` and, when there is one, its `new.md`. A kit's `new.md` can stop or redirect the setup, and Claude follows it along with these steps. It then asks the kit's own questions, one at a time. The blank kit has none.
5. Turns your answers into stages, unless the kit has fixed stages. For the blank kit it proposes one to three stages. You keep, drop or rename each one.
6. Chooses where to build. It builds in the current folder when that is a code repository or an empty folder. Otherwise it asks for an empty folder.
7. In a code repository, looks for decision records and specs, such as folders named docs, adr, specs or rfcs. It asks which ones to link.
8. Writes the plan file to a temp path and shows a preview with `ws new "<plan>" --dry-run`. With another folder the command reads `ws new "<plan>" --dir "<absolute path>" --dry-run`. It shows the list of files. In a code repository it also shows the lines it would append to the instruction file and to `.gitignore`.
9. Asks: build it? It recommends yes.
10. In a git repository that already has a commit, creates the branch `werk-workspace` before the build and names it. It stays on the current branch only when you say so in your own words.
11. Builds with `ws new "<plan>"`, or `ws new "<plan>" --dir "<absolute path>"` for another folder.
12. Changes into the new folder and runs `ws doctor`. If doctor reports a stop, it fixes that with you first.
13. Fills in the Process steps of each stage contract with you, one stage at a time. A kit with fixed stages comes with its contracts written, so it skips this.
14. Says once that a plugin installs for one person by default. The project scope writes into the committed settings file, so everyone on the repository gets the plugin.

The page [ws new](../commands/new.md) lists the plan keys and what the build writes.

## What it writes

- A plan file at a temp path. Claude names the path in its last message so you can delete it. It does not delete it.
- The workspace, built by `ws new`, with the stage contracts filled in.
- In a code repository, a marked block in the instruction files and in `.gitignore`. Nothing before it changes.

## When it stops and asks

- Your answers do not give one repeating unit of work.
- In a git repository, `CLAUDE.md`, `.claude/CLAUDE.md` or `AGENTS.md` has uncommitted changes. Claude asks you to commit or stash them.
- The kit's `new.md` says to stop or to go another way.
- You ask to build on the default branch and have not said so in your own words.
- `ws new` refuses and its Next line does not fix it.
- The plan has more than nine stages. Claude asks which to merge.

## Limits

- It builds one workspace per run. A folder that already is a workspace is refused.
- A folder that is not a code repository must be empty. Use another folder otherwise.
- It does not restructure a folder with content. For that, see [/werk:adopt](adopt.md).
- A kit with fixed stages offers no drop and no rename.
