---
title: ws new
---

`ws new` builds a workspace from a plan file, or adopts a workspace that icm-architect made.

## Example

Save this plan as `plan.json`:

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

Make an empty folder and build the workspace in it:

```sh
mkdir report
ws new plan.json --dir report
```

`ws new` lists every file it wrote, then names the next step:

```text
.gitignore
AGENTS.md
CLAUDE.md
CONTEXT.md
NOW.md
_meta/workspace.json
_shared/preferences.md
_shared/setup-answers.md
_shared/werk.md
_tools/index.py
_tools/links.py
stages/01_collect/CONTEXT.md
stages/02_write/CONTEXT.md
Next: ws doctor
```

You rarely write the plan yourself. `/werk:new` asks the questions, writes the plan and runs this command.

## Usage

```text
ws new [-h] [--dir FOLDER] [--dry-run] [--adopt] [plan]
```

`-h` or `--help` prints this usage and exits.

`plan` is the plan file. `--dir FOLDER` is the folder to build in, which must exist. The default is the current folder. `--dry-run` lists what would be written and writes nothing. `--adopt` takes no plan.

## What it reads and writes

The plan file is JSON with these keys only:

- `kit`: `blank`, `software`, `design`, `video` or `photo`.
- `name`: the workspace name.
- `purpose`: one or two sentences.
- `stages`: one to nine objects. `title` is required and gives the folder name. `job` is one sentence.
- `protected`: folders that agents may not write to.
- `answers`: objects with `question` and `answer`, kept in `_shared/setup-answers.md`.
- `existing_docs`: paths that exist, relative to the repository.
- `checks`: for the software kit, up to nine objects with `name` and `command`.

It also reads the kit and the templates in the plugin, and it copies icm-architect's two scripts into `_tools/`.

- In a folder that is not a code repository, the workspace sits at the root of the folder. The folder must be empty.
- A folder is a code repository when it holds `.git`, a `.csproj` file or a manifest such as `package.json`. Then the workspace goes in `werk/`.
- In that case it also adds a marked block to `.gitignore` and to the instruction files the repository has.
- It creates `AGENTS.md` or `CLAUDE.md` when they are missing. Earlier bytes never change.
- It builds in a staging folder, then places each top-level entry, `_meta` last. It never replaces an entry. On an error it tries to undo what it placed.
- Undoing is safe only while the files are as it left them. A file that another program changed at the same moment keeps the Werk block. The error then says so. The Messages section shows its full text. Delete the block between its `werk:start` and `werk:end` marks yourself.
- `--adopt` turns an icm-architect workspace into a Werk one. It adds `_meta/workspace.json` and the ignore block to `.gitignore`, and nothing else.

## Exit codes

- `0`: the workspace was built, or the dry run printed. A dry run of a build starts with `Would create`.
- An adoption dry run has no such header. It prints each planned edit, as `Create <file>:` or `Append to <file>:` and the lines of the edit.
- `1`: a file error stopped the build, and the workspace was not written. The message is `The workspace was not written`, or `ws <name> could not finish`.
- `2`: a refusal, such as a plan with a problem or a folder that is not empty. Nothing was written. Or `ws` could not read the command line.

## Messages

Each line below is one refusal. Read its Next part and do that.

```text
No plan file given. Why: ws new builds a workspace from a plan file. Next: /werk:new, which writes the plan and runs ws new <plan file>
```

Name a plan file, or let the skill write one.

Plan problems all have one form. The Why part names the fault, and every problem in the plan gets its own line:

```text
The plan has no name. Why: "name" must be a non-empty string. Next: fix the plan file, then run ws new <plan file> again
```

Edit the plan file and run the command again.

```text
The workspace was not written. Why: <error>. Next: fix the cause, then run ws new again
```

A file error stopped the build. The command tried to undo what it had placed.

If another program changed a file at the same moment, the Werk block can stay in it. The Why part then goes on, and the Next part still follows:

```text
The workspace was not written. Why: <error type>: <error>. The Werk block was left in <files>, which changed meanwhile: remove it by hand. Next: fix the cause, then run ws new again
```

Delete the Werk block from each file it names, then run the command again.

```text
No folder at <folder>. Why: ws new writes into a folder that exists. Next: create the folder, then run ws new again
```

Make the folder first.

```text
A workspace already exists here. Why: <folder> holds _meta/workspace.json. Next: ws doctor
```

Run `ws doctor` to check it. Build elsewhere to make a second one.

```text
A folder named werk already exists. Why: Werk puts its workspace in werk/ and uses no other name. Next: move or rename werk/, then run ws new again
```

Move your own `werk` folder out of the way.

```text
The folder is not empty: <names>. Why: it is not a code repository, so the workspace would sit among its files. Next: <ws new with your plan file and --dir with an empty folder>
```

Build in an empty folder, for example with `ws new <plan file> --dir <an empty folder>`.

```text
Already in <folder>: <names>. Why: ws new never replaces an existing entry. Next: move them away, then run ws new again
```

The entries appeared while it built. Move them.

```text
.gitignore already holds a Werk block. Why: # werk:start is in it. Next: remove that block, then run ws new again
```

The repository already has a block. Remove it.

```text
<instruction file> already holds a Werk block. Why: <!-- werk:start --> is in it. Next: remove that block, then run ws new again
```

The instruction file already has a block. Remove it.

```text
Uncommitted changes in <files>. Why: Werk appends to these files and its change should stand on its own. Next: commit or stash them, then run ws new again
```

Commit or stash the files it names.

```text
Could not read the git status. Why: <git's message>. Next: git status
```

Fix what git reports, then run the command again.

```text
Could not read <file>. Why: <error>. Next: make it readable, then run ws new again
```

Change the file mode, then run the command again.

```text
This folder is already a workspace. Why: it holds _meta/workspace.json. Next: ws doctor
```

`--adopt` found a workspace file. Run `ws doctor`.

```text
No icm-architect workspace here. Why: there is no stages/NN_name/ folder holding CONTEXT.md. Next: /werk:new, or icm-architect's Restructure mode for a folder with content
```

`--adopt` needs the icm-architect layout.

A broken kit file has one form too. It is a fault in the plugin, not in your folder:

```text
kits/<kit>/kit.json is not usable. Why: it is not a JSON object. Next: fix kits/<kit>/kit.json
```

Reinstall the plugin.

```text
ws could not read the command. Why: <what the parser said>. Next: ws help
```

Check what you typed against the usage line above. `ws help` lists every command.

```text
ws <name> could not finish. Why: <error>. Next: ws doctor
```

A file could not be read or written. The Why part names the error. Run `ws doctor` to see what is wrong.

## Limits

- It builds in an empty folder, or in a git work tree. In the work tree, the instruction files and `.gitignore` must have no uncommitted changes.
- It never replaces a file, and it does not move or archive anything you own.
- Adopt covers only a workspace in the icm-architect layout. It does not restructure a folder with other content.
- It never calls a model. The skill does the asking.
