# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Pick (this run): `../03_pick/output/<run>/check.md`, the pick in the person's words
- Draft (this run): the picked draft in `../02_drafts/output/<run>/`
{{reference}}- Look: `../../_shared/look.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the pick or the picked draft is missing, stop and name it.
2. Take every colour and corner radius from the token table. Add a token there with the person before you use a new value.
3. Without a code repository, build in the run folder: `screen.html`, `tokens.css` and `screen.css`. Each state shows at `screen.html#<state>`.
4. In a code repository, run `git rev-parse HEAD` before the first edit and write it under `## Base` in `build.md`. Change the project's own files and list each under `## Files` as a list item with the path in backticks, from the repository root. Start the project's own dev command and list `## Pages`: one line `- <state>: <local url>` per state of the brief.
5. Write `build.md`: what was built and where.

## Outputs
- `build.md` and the root layout files -> `{{output}}`
- in a code repository, the project's own changed files

## Check
`checks/04_build.py` counts literal colours and corner radii outside the token table, in the run folder's files and in the files under `## Files`; it fails on any and names the file and line. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
