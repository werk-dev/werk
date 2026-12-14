# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Drafts (this run): `../02_drafts/output/<run>/`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the drafts folder is missing or holds no draft, stop and name it.
2. Run `python3 -I _tools/sheet.py "stages/02_drafts/output/<run>" "stages/03_pick/output/<run>/sheet.html"` from the workspace folder.
3. Name the sheet's path for the person.
4. Stop and follow /werk:review. The person picks a draft by eye; never pick for them. Their words are the verdict: `ws check 03_pick <run> --pass '<words>'`.
5. If the person wants none of the drafts, record their words with `ws check 03_pick <run> --fail '<words>'`, then reopen the drafts with `ws check 02_drafts <run> --reopen '<words>'`. Move the rejected `sheet.html` and the rejected drafts with their screenshots into `_archive/<run>-drafts-<n>/` (n is 1 for the first rejection). Then make new drafts, check them, and make a new sheet.

## Outputs
- `sheet.html` -> `{{output}}`
- the pick, in the person's words, in `{{output}}check.md`

## Check
No script: the person decides on the sheet. Their words are recorded as the verdict in `{{output}}check.md` with the `--pass` command of step 4, or the `--fail` command of step 5.
