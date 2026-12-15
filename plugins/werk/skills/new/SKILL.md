---
name: new
description: "Use when the person wants to build a new agent workspace for a kind of work that repeats, or to add one to a code repository."
---
# /werk:new

Build an agent workspace with the person. A workspace is a folder that holds the stages of one kind of work, what each stage reads and writes, and a check at the end of each stage. The program `ws` writes every file. You hold the conversation and write one plan file.

## Steps

1. Check that `ws` can run: `command -v python3`. If it prints nothing, do the steps of /werk:tools and go on once python3 is there.
2. Say what you will do in two sentences: ask a few questions, show the plan, build only after a yes.
3. Ask these five questions, two or three at a time. Give a recommended answer with each. Keep the person's own words.
   - What is the unit of work that repeats?
   - Walk through one run from start to end. Where do you stop to check something?
   - What stays the same in every run, and what is new each time?
   - What does "done" look like? What leaves the workspace?
   - Who else works with this, and what must they find without asking you?
   Every other question to the person comes one at a time, with a recommended answer.
4. Choose the kit: the one the person names; else `software` in a code repository (step 7 says how to tell); else `design` when the work is screens and their look; else `video` for a video; else `photo` for photographs; else `blank`. Do the steps of /werk:tools with that kit's name, before any question that depends on its tools. The kit files are at `../../kits/<kit>/kit.json` and, when it exists, `../../kits/<kit>/new.md`, seen from this skill's own folder (the "Base directory" Claude Code names when it loads the skill). Open them with the Read tool, never with a shell command, and follow new.md along with these steps; a kit's new.md may stop or redirect the setup. Ask the kit's own questions, one at a time, from the `questions` list. Their answers shape the stages, so ask them before step 5. The list is empty for the blank kit, so skip the questions there.
5. Turn the answers into stages, unless the kit folder holds `contracts/` (software, design, video and photo do): then skip this step, because the stages are fixed. Show them, with the two lanes for software, and do not offer to drop or rename one. Each stop to check becomes the border of a stage. "I always check X" becomes the check of that stage. For the blank kit, propose one to three stages. Offer a one-stage workspace when the job fits one saved prompt. Show the stages and let the person keep, drop or rename each one.
6. Choose where to build. Build in the current folder when it is a code repository or an empty folder. Otherwise ask for an empty folder. Turn that folder into an absolute path once, and call it `"<absolute path>"` below. Paths can hold spaces, so always write them inside double quotes, as shown. Preview and build run from the folder the session started in, so a relative path never gets applied twice. When you build in the current folder, leave `--dir` out and leave `-C "<absolute path>"` out of the git commands.
7. Decide if it is a git repository: run `git -C "<absolute path>" rev-parse --is-inside-work-tree`. It prints `true` in a git repository, also in a linked worktree. A folder with package.json, composer.json, pyproject.toml, Cargo.toml or go.mod is a code repository too, even without git.
8. In a code repository:
   - If git says true, run `git -C "<absolute path>" status`. If CLAUDE.md, .claude/CLAUDE.md or AGENTS.md has uncommitted changes, stop and ask the person to commit or stash them.
   - Look for existing decision records and specs (folders such as docs, adr, specs, rfcs). Ask which ones to link. Put the chosen paths in `existing_docs`, relative to the repository.
9. Write the plan file to a temp path, such as /tmp/werk-plan.json. Call that path `"<plan>"` below (with the quotes) and use it in every later command. Never name another path. The format is below.
10. Preview. Run `ws new "<plan>" --dry-run`, or with another folder `ws new "<plan>" --dir "<absolute path>" --dry-run`. Show the list of files. In a code repository also show the lines to be appended to the instruction file and to .gitignore. Ask: build it? Recommend yes.
11. On a yes, in a git repository that already has a commit, create a new branch before building: `git -C "<absolute path>" switch -c werk-workspace`. Tell the person its name. Stay on the current branch only when the person says so in their own words. Never build on the default branch (main or master) without those words. Without a commit, or outside git, skip this step (the kit's new.md says what then).
12. Build. Run `ws new "<plan>"`, or `ws new "<plan>" --dir "<absolute path>"`. Do not change folder before this step.
13. Only now change into the folder you built in (`cd "<absolute path>"`, or stay in the current folder). From inside it run `ws doctor`. Show the result. If doctor reports a stop, fix it with the person before you go on.
14. When the kit folder holds `contracts/`, skip this step: the contracts are written. Otherwise fill in the Process steps of each stage contract (stages/NN_name/CONTEXT.md in the workspace you built) with the person, one stage at a time. Keep the first step ("If an input is missing or empty, stop and name it.") as it is and put the person's steps after it. Turn the stops and checks they named into numbered steps. Leave the other headings as they are.
15. Say once: a plugin installs for one person by default. The project scope exists too. It writes into the committed settings file, so everyone on the repository gets the plugin.
16. The plan file stays where you wrote it. In your last message, name the plan file's path, `"<plan>"`, so the person can delete it; do not delete it yourself.

## The plan file

Plain JSON. Only these keys are allowed:

- `kit`: `"blank"`, `"software"`, `"design"`, `"video"` or `"photo"`.
- `name`: the workspace name.
- `purpose`: one or two sentences.
- `stages`: one to nine objects. `title` is required and gives the folder name. `job` is one sentence. Two titles must not give the same folder name.
- `protected`: folders that agents may not write to. Usually empty.
- `answers`: objects with `question` and `answer`, kept in the workspace.
- `existing_docs`: paths that exist, relative to the repository.
- `checks`: software kit only. A list of `{"name", "command"}` built from the first kit question. A name is a slug. A command has no backtick and no line break.

```json
{
  "kit": "blank",
  "name": "Weekly report",
  "purpose": "Turn the week's notes into one report the team can read in five minutes.",
  "stages": [
    {"title": "Collect", "job": "Gather the week's notes and numbers."},
    {"title": "Write", "job": "Draft the report from the notes."}
  ],
  "protected": [],
  "answers": [
    {"question": "What leaves the workspace?", "answer": "One report, sent on Friday."}
  ]
}
```

If `ws new` refuses, read its Next line and do that. A folder that is not a code repository must be empty. Use `--dir` with an empty folder otherwise.

## Reads

- kits/<kit>/kit.json and kits/<kit>/new.md in the plugin.
- The repository's instruction files and any decision records or specs.
- The output of `ws new` and `ws doctor`.

## Produces

- A plan file at a temp path.
- A workspace built by `ws new`, with filled-in stage contracts.

## Done when

- `ws doctor` reports no stop.
- Every stage contract has Process steps the person agreed to.
- The person knows how to start a first run (/werk:make).

## Stop and ask when

- The person's answers do not give one repeating unit of work.
- The instruction files have uncommitted changes.
- The person asks to build on the default branch and has not said so in their own words.
- `ws new` refuses and its Next line does not fix it.
- The plan has more than nine stages. Ask which to merge.
