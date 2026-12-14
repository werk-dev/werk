# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Working (this run): `../01_spec/output/<run>/spec.md`
{{reference}}- Code: the files the spec touches

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the spec is missing or empty, stop and name it.
2. If the Superpowers plugin is installed, use its writing-plans skill for this stage; it is not required.
3. Write `plan.md` with a section `## Steps`: numbered items `1. ...` in the order they will be built. Each step names at least one file it touches in backticks, written with a slash or with a dot and an extension, such as `src/app.py`; a file at the root without an extension is written with ./ in front, like `./Makefile`.
4. Check that every acceptance criterion of the spec is covered by a step.

## Outputs
- `plan.md` -> `{{output}}`

## Check
`checks/02_plan.py` counts the numbered items under `## Steps` in `plan.md` and fails on any step that names no file in backticks. The verdict goes in `{{output}}check.md` through `ws check {{folder}}{{run}}`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here.
