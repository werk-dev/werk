# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
{{reference}}
Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the brief is missing or empty, stop and name it.
2. Write `script.md` with one section, `## Beats`: one item per beat, `- <seconds>: <text>`, in the order they play.
3. The beats add up to the brief's seconds, within 10 percent.

## Outputs
- `script.md` -> `{{output}}`

## Check
`checks/02_script.py` adds the seconds of the beats; it fails when the sum is more than 10 percent away from the brief's seconds, or a beat has no seconds. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
