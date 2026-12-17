---
title: Changing a template or a check
---

You can change what `ws make` writes and what `ws check` runs, for one workspace, with no command.

## Example

Put a file in the workspace's `_templates/` folder with the name of the template. From then on `ws make decision` writes your version. This one adds a Who decided section.

The examples assume the workspace built on the page [ws new](commands/new.md). It is the folder `report`, with the stages `01_collect` and `02_write`. Run each block from the folder that holds `report`.

```sh
cd report
mkdir _templates
printf -- '---\ntitle: {{title_json}}\nstatus: proposed\n---\n# {{number}}. {{title}}\n\n## Context\nnot written yet.\n\n## Decision\nnot written yet.\n\n## Who decided\nnot written yet.\n' > _templates/decision.md
ws make decision "Pick a colour"
```

The command prints the path of the new record, and the record follows your file:

```text
_shared/decisions/0001-pick-a-colour.md
```

```text
---
title: "Pick a colour"
status: proposed
---
# 0001. Pick a colour

## Context
not written yet.

## Decision
not written yet.

## Who decided
not written yet.
```

## Change a template

`ws make` reads four templates. A file of the same name in `_templates/` replaces the plugin's own:

- `stage-CONTEXT.md` for `ws make stage`. Its values are `{{folder}}`, `{{title}}`, `{{job}}`, `{{input}}`, `{{reference}}`, `{{output}}` and `{{run}}`.
- `check.py` for `ws make check`. Its values are `{{stage}}`, `{{name}}` and `{{slug}}`.
- `decision.md` for `ws make decision`. Its values are `{{number}}`, `{{title}}` and `{{title_json}}`.
- `SKILL.md` for `ws make skill`. Its value is `{{name}}`.

Each `{{value}}` in the file is replaced by text. A name that is not in the list stays as you wrote it. The file must be UTF-8 text.

The plugin's own files are the best start. Read them on GitHub: [stage-CONTEXT.md](https://github.com/werk-labs/werk/blob/main/plugins/werk/templates/stage-CONTEXT.md), [check.py](https://github.com/werk-labs/werk/blob/main/plugins/werk/templates/check.py), [decision.md](https://github.com/werk-labs/werk/blob/main/plugins/werk/templates/decision.md) and [SKILL.md](https://github.com/werk-labs/werk/blob/main/plugins/werk/templates/SKILL.md).

A new template changes only what `ws make` writes next. Files it made before stay as they are.

## Change a check

A kit's check script stays in the plugin. To use your own for one stage, save it as `_tools/checks/<stage>/kit.py`. The `<stage>` is the stage's folder name, such as `01_collect`.

`ws check` then runs your `kit.py` in place of the kit's script. After it, it runs every other `.py` file in that folder, in name order. The script gets the workspace and the run folder as its two arguments. It exits with a code that `ws check` reads.

The example uses the same `report` workspace, whose first stage is `01_collect`. The script passes when the run holds a file named `notes.md`. It prints one line and exits 0 or 1. Here `printf` writes the script and the notes file:

```sh
cd report
ws make run first-draft
mkdir -p _tools/checks/01_collect
printf 'import os\nimport sys\n\nrun = sys.argv[2]\nif os.path.isfile(os.path.join(run, "notes.md")):\n    print("notes.md is there")\n    sys.exit(0)\nprint("notes.md is missing")\nsys.exit(1)\n' > _tools/checks/01_collect/kit.py
printf 'Notes\n' > stages/01_collect/output/first-draft/notes.md
ws check 01_collect first-draft
```

The commands print the run folder and the script's line. Then `ws check` writes the verdict:

```text
stages/01_collect/output/first-draft
notes.md is there
```

```text
pass
script: kit | 2026-12-15
```

The exit codes and the verdict forms are on the page [ws check](commands/check.md). A kit with no script for a stage leaves that stage to a person. A `kit.py` of yours gives it a script.

## What stays in the plugin, and what is copied

Templates, kit check scripts and the setup questions stay in the plugin. They are not copied into a workspace, so updating the plugin improves every workspace. A file in `_templates/` or `_tools/checks/` is yours. It wins over the plugin's file and it does not change when the plugin does.

`ws new` copies a few files into a workspace. They never improve on their own:

- `AGENTS.md` and the `CONTEXT.md` files.
- The ignore block in `.gitignore`.
- `_shared/werk.md`, and the reference files a kit puts in `_shared/`.
- icm-architect's two scripts in `_tools/`: `links.py` and `index.py`.

Werk has no upgrade command. When a version changes the layout, [UPGRADE.md](https://github.com/werk-labs/werk/blob/main/UPGRADE.md) has a section for it. Claude applies the section, shows you the diff and writes only after your yes.

## Limits

- The setup questions and the templates of `/werk:new` cannot be changed for one workspace. Only the four templates of `ws make` and the check scripts can.

You give up five things when a workspace keeps its own files:

1. You cannot hold one workspace on an old version of the plugin. Updating the plugin updates every workspace.
2. The copied files above do not improve on their own. You change them by hand.
3. A change of layout needs the upgrade guide and your yes. Nothing applies it for you.
4. Not every rule can be read in your own folder. The guard and the kit's check scripts live in the plugin.
5. There is no profile that follows you between workspaces. A preference meant for every workspace is learnt once in each. Put it in your coding agent's own user-level instruction file to avoid that.
