# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Manifest (this run): `../02_ingest/output/<run>/manifest.tsv`
- Picks (this run): `../03_cull/output/<run>/picks.md`
- Edits (this run): `../04_edit/output/<run>/edits.md`
- Export rows: `../../_shared/export-specs.md`
- Versions: `../../_shared/versions.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the edits have not passed 04_edit, stop and name it.
2. Run `python3 -I _tools/export.py <run>` from the workspace folder. Run it with a Bash timeout of 600000 ms, or in the background, since a large shoot takes minutes. It writes `exports/<run>/<id>-v<N>.<ext>` for every pick and the record `export-v<N>.tsv` in the run folder. It exits 3 when a picture does not fit the row's largest size, and names it.
3. Run the check the same way.
4. Name the folder `exports/<run>/` for the person.
5. A correction reopens the stage that owns it with `ws check <stage> <run> --reopen '<words>'`, then gives the next version. Picks: 03_cull, then 04 and 05. An edit: 04_edit and 05. Another size or format is another row: the person edits `_shared/export-specs.md`, or a reopened 01_brief names another row, then 05.

## Outputs
- `export-v<N>.tsv` -> `{{output}}`
- the exports in `exports/<run>/`

## Check
`checks/05_export.py` judges the newest record and hashes every original again. It fails when an original has changed, an export is missing or changed, its long edge is not the row's (or the picture's own, if smaller), its type is not the row's format, it is larger than the row allows, it keeps GPS against a `remove` row, on a row that keeps GPS, an export of an original with GPS tags has lost them, or it lost the Artist or Copyright of its source. Run it with a Bash timeout of 600000 ms, or in the background. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. A failed check is fixed at its cause; then export.py runs again and writes the next version. An export or a record is never edited, renamed or deleted. Run `ws check {{folder}}{{run}}`.
