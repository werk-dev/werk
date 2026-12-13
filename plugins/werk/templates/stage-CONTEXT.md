# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- {{input}}
{{reference}}- Example (optional): `examples/`, a past input and a good output worth matching, once there is one

Leave out: other stages' references, earlier runs, and the rest of `_shared/`.

## Process
1. If an input is missing or empty, stop and name it.
2. Do the job above, keeping to the preferences.
3. Before you call it done, reread the job line and check the output against it.

## Outputs
- the stage's files -> `{{output}}`

## Check
A person reads the output against the job line. The verdict goes in `{{output}}check.md` through `ws check {{folder}}{{run}}`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here.
