# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Working (this run): `../02_plan/output/<run>/plan.md`
- Spec (this run): `../01_spec/output/<run>/spec.md`
{{reference}}- Checks: `../../_shared/checks.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the plan is missing or empty, stop and name it.
2. If the Superpowers plugin is installed, use its executing-plans skill for this stage; it is not required.
3. Work on the feature branch. Do the plan's tasks in order, with a commit after each. Commit this run's files in the workspace's `stages/` folder too, on the same branch.
4. After three failures on the same error, stop and ask the person.
5. Write `build.md`: the commits made, one line each with its short hash and subject.

## Outputs
- `build.md` -> `{{output}}`
- the code changes, committed on the feature branch

## Check
`checks/03_build.py` runs every command in `_shared/checks.md` from the repository root and counts the ones that fail; it passes when none fail. The verdict goes in `{{output}}check.md` through `ws check {{folder}}{{run}}`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here.
