# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Build (this run): `../04_build/output/<run>/build.md`
{{reference}}- Screenshots: `../../_shared/screenshots.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the brief or the build record is missing or empty, stop and name it.
2. Shoot every state at both widths, as `_shared/screenshots.md` says: each `## Pages` line of `build.md`, or `screen.html#<state>` in the 04_build run folder. Name each `<state>-<width>.png`.
3. Read each screenshot with the Read tool.
4. If Anthropic's design plugin is installed, you may use it for critique, accessibility and copy notes; it is not required.
5. Write `review.md`: per state, what works and what to fix.

## Outputs
- `review.md` and the screenshots -> `{{output}}`

## Check
`checks/05_review.py` counts a screenshot at 390 and at 1280 for every state of the brief; it fails on a missing one or on one that names no state, and passes as partial when a pasted file stands in for a shot. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
