# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- {{input}}
{{reference}}- Look: `../../_shared/look.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the brief is missing or empty, stop and name it.
2. Ask the person what the screen is for and who uses it. Ask about anything the brief leaves open.
3. Write `brief.md` with three sections. `## Screen`: what it is for, in one or two sentences. `## States`: one item per state, `- <state>: <what shows>`, with `default` first; a state is a lower-case slug, each once. `## Content`: the real words the screen shows, not filler text.
4. Fill the token table in `_shared/look.md` with the person: one row per token with its name, value and use, the name and value in backticks, at least one `--color-` token and one `--radius-` token. Write their taste under `## Rules` in their words.
5. Reread the job line and check the brief against it.

## Outputs
- `brief.md` -> `{{output}}`
- the token table in `_shared/look.md`

## Check
`checks/01_brief.py` counts the states under `## States` in `brief.md` and the token rows in `_shared/look.md`; it fails when there is no state, a state repeats, or the table has no `--color-` or no `--radius-` token. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
