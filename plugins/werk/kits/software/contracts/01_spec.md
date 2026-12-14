# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- {{input}}
{{reference}}- Code: the parts of the repository the change touches, read as needed

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the brief is missing or empty, stop and name it.
2. Read the code the change touches. Ask the person about anything the brief leaves open.
3. Write `spec.md`: what changes and why, then a section `## Acceptance criteria` with one item per criterion in the form `- AC1: <text>`, numbered from 1, each number once. Each criterion is a fact someone can check.
4. Reread the job line and check the spec against it.

## Outputs
- `spec.md` -> `{{output}}`

## Check
`checks/01_spec.py` counts the `- AC<n>: <text>` items under `## Acceptance criteria` in `spec.md`; it fails when there are none or a number repeats. The verdict goes in `{{output}}check.md` through `ws check {{folder}}{{run}}`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here.
