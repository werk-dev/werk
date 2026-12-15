# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Originals: `../../originals/`
{{reference}}
Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the brief is missing or empty, stop and name it.
2. Run `python3 -I _tools/ingest.py <run>` from the workspace folder. Run it with a Bash timeout of 600000 ms, or in the background, since hashing a large shoot takes minutes. It reads the brief's folder, copies nothing and writes `manifest.tsv` in the run folder: id, file, bytes and sha256 per photo, ids `p0001` up.
3. A name with a tab or a line break stops the ingest: name the file for the person to rename.
4. Run the check the same way.
5. Never edit the manifest. A new ingest moves the old one to `_archive/02_ingest/<run>-<n>/` itself and keeps every id, so picks and edits keep their photo.

## Outputs
- `manifest.tsv` -> `{{output}}`

## Check
`checks/02_ingest.py` hashes every original in the manifest again and fails when one is missing or has changed, an id is used twice, or the count differs from the photos in the folder. Run it with a Bash timeout of 600000 ms, or in the background. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Run `ws check {{folder}}{{run}}`.
