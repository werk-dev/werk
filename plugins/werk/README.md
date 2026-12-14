# Werk plugin

Werk builds and runs agent workspaces: stages with contracts, checks with verdicts, and a guard, for any kind of work. Version 0.3.0 ships the blank, software and design kits.

Werk needs Claude Code. claude.ai refuses plugins that have a `bin/` folder.

## Install

```
claude plugin marketplace add werk-dev/werk
claude plugin install werk@werk
```

## Using ws

Inside a Claude Code session the plugin puts `ws` on the path; the launcher re-starts itself with `python3 -I`, so the program's own imports are isolated (Python's start-up files can still run before that re-start). It needs Python 3.9 or newer on macOS or Linux; Windows is not supported in 0.3.0.

NOW.md is rebuilt by `ws brief`, `ws check` and `ws journal`.

## The software kit

The software kit gives a code repository five fixed stages: `01_spec`, `02_plan`, `03_build`, `04_verify` and `05_ship`. The stages are fixed: a plan that drops or renames one is refused.

- It needs git. `gh` is optional.
- `ws` itself never opens a network connection.
- The kit's `05_ship` check script runs `gh`, so that one check uses the network. Without `gh`, or when `gh` cannot read the pull request, the stage is a check for a person.
- A check script exits 0 (pass), 1 (fail), 3 (partial pass) or 4 (a person decides).
- A small change uses the small lane and leaves no run folder.
- `_review/` in the workspace holds the review's short-lived files (the diff and the comment) and is ignored by git.

## The design kit

The design kit gives screens and their look five fixed stages: `01_brief`, `02_drafts`, `03_pick`, `04_build` and `05_review`. One run is one screen with its states.

- It needs python3. The kit ships two scripts, `shot.py` and `sheet.py`, and `ws new` copies them into `_tools/`.
- A Chrome-family browser is optional. Only `_tools/shot.py` starts it, with a fresh profile, and `ws` never does. Set `WERK_BROWSER` to a program to use that one. Set it and leave it empty to turn the browser off.
- Without a browser, the person saves each screenshot as a file at a path the agent names, and the stage ends with a partial verdict.
- `shot.py` shoots at 390 and 1280 wide. Under 500 pixels wide it shoots the page inside a frame of the asked size, because the browser lays a page out no narrower than 500.
- A page whose server forbids frames ends like a missing browser: a screenshot the person saves, and a partial verdict.
- A trial shot goes in `_scratch/`, which git ignores.
- The design plugin is optional. The person types its install line; `/werk:tools` shows it. Werk never runs it.
- A kit's `tools/` folder holds scripts for the workspace. It is not the `tools` key in `kit.json`.

## Removing Werk

Uninstall the plugin in Claude Code, then delete the block between `<!-- werk:start -->` and `<!-- werk:end -->` in your instruction file and the `# werk:start` block in .gitignore. The workspace folders are plain files and stay.

## Known limits of the guard

`ws check` runs the check scripts a workspace holds, so run it only in a workspace you trust.

In the software kit, `_shared/checks.md` is code too: the build check runs every command in it with `sh` and the person's rights, in both lanes the agent runs them too, and they may use the network. Read a change to that table like code.


The guard reads Write, Edit and plain shell commands: redirects, and the commands tee, touch, rm, cp and mv, also after cd or pushd. It is a best-effort reader. It cannot see:

- paths held in variables or built by expansion
- options that take a value (`cp -t dir`, `touch -r ref`)
- `sudo`, `env`, `xargs`, `find -delete` and other wrappers
- other programs that write (`sed -i`, `dd`, `ln`, `install`, `truncate`, `python3 -c`, script files, a tool's own output argument)
- `[[ a > b ]]` and `(( a > b ))`
- the `<>` redirect
- `case` patterns
- ANSI-C quotes `$'..'`
- process substitution
- aliases, functions, `eval`
- a session whose working folder is outside the workspace
- moving a file out of a passed run (the guard reads only the destination of mv)

A kit's guard rules (the software kit's refusals of `git push --force` and `--no-verify`) read the same plain shell commands. They cannot see:

- git aliases
- `git -c core.hooksPath=...`
- commands inside `sh -c`, `env` and other wrappers
- scripts
- commands or options held in variables
- a command inside a `case` branch
- a shell function written as `name() { ...; }`

The force-push rule refuses a word after `push` that starts with `+` and is not the value of an option. That covers a forced refspec (`+main`), also after `--`, and a remote whose name starts with `+`.
