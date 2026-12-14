# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Working (this run): `../03_build/output/<run>/build.md`
- Spec (this run): `../01_spec/output/<run>/spec.md`
{{reference}}- Checks: `../../_shared/checks.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the build record or the spec is missing or empty, stop and name it.
2. Run every command in `_shared/checks.md` and note each result as pass, fail or skipped.
3. Write `verify.md`: the checks table with each result, then a section `## Evidence` with one line `- AC1: <evidence>` for every acceptance criterion of the spec. Evidence is what you ran or saw, not what you expect.
4. A criterion you cannot show is a fail; say so and go back to 03_build.

## Outputs
- `verify.md` -> `{{output}}`

## Check
`checks/04_verify.py` counts the acceptance criteria of the spec and the `- AC<n>: <evidence>` lines under `## Evidence` in `verify.md`; it fails on any criterion without a line. The verdict goes in `{{output}}check.md` through `ws check {{folder}}{{run}}`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here.
