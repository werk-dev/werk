# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
{{reference}}- Look: `../../_shared/look.md`
- Screenshots: `../../_shared/screenshots.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the brief is missing or empty, stop and name it.
2. Make two or three drafts. They differ in layout, not only in colour.
3. Each draft is one file, `<draft>.html`, with a slug name and its styles inside. It declares every token of the table in `:root` and uses them through `var()`.
4. Shoot each draft at both widths, as `_shared/screenshots.md` says. A draft gets exactly two screenshots, of its default state: one at 390 and one at 1280 (or the two `-pasted` files). Other states are shot in 05_review.

## Outputs
- `<draft>.html` and its screenshots -> `{{output}}`

## Check
`checks/02_drafts.py` counts the drafts and their screenshots at 390 and 1280; it fails under two drafts or on a missing screenshot, and passes as partial when a pasted file stands in for a shot. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
