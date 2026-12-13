# Werk: how this workspace differs from icm-architect

The layout follows icm-architect. These are the places it does something else, and why.

- **Up to five hard rules in AGENTS.md.** A few rules must hold in every session, so they sit in the file the agent reads first.
- **NOW.md at the root, written by the program.** People and agents see the open work at a glance; the session brief also shows the preferences.
- **The journal and `workspace.json` live in `_meta/`.** Bookkeeping stays out of the folders people work in.
- **Each run has its own folder inside `output/`.** Two pieces of work in parallel never write into the same place, so a stage's input path names the run and its verdict sits one level deeper. An adopted workspace keeps one output folder per stage.
- **A run that passed its check is locked.** A finished result cannot change by accident; reopening it takes the owner's words.
- **Stage order is a warning, not a block.** Real work jumps ahead sometimes. A skip by the owner, or a check that could only partly run, counts as a pass with the reason on the second line.
- **The software kit's small lane leaves no stage output.** A small change is recorded by its branch and pull request.
- **A kit offers ready-made stages after the questions.** The person keeps or drops each one, and a one-stage workspace is offered when the job is that small.
- **No `setup/` folder.** The setup questions, the templates and the kit checks ship with the plugin.
- **In a code repository the entry file is `werk/AGENTS.md`.** The developer's own instruction file is left as it was, apart from one short block at its end.
