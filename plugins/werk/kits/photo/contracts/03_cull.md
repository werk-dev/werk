# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Manifest (this run): `../02_ingest/output/<run>/manifest.tsv`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the manifest has not passed 02_ingest, stop and name it.
2. Run `python3 -I _tools/thumbs.py <run>` from the workspace folder. It writes `renders/<run>/thumbs/<id>-<sha>.jpg` (the first 12 characters of the photo's sha256 in the manifest) and `sheet.tsv` in the run folder. A photo with no preview shows as "no preview". Every RAW or HEIC pick is exported only from an edited JPEG, PNG or TIFF in `edited/<run>/`, preview or not: the preview is only for the thumbnail.
3. Run `python3 -I _tools/contact.py "stages/03_cull/output/<run>/sheet.tsv" "stages/03_cull/output/<run>/sheet.html"` from the workspace folder.
4. Name the sheet's path for the person and ask for the picks by id. The brief says how many. You never pick, rank or suggest a photo.
5. Write `picks.md` with one section, `## Picks`: one item per pick, `- p0003` or `- p0003: <note>`, the ids the person named.
6. Run the check; when it fails, fix what it names, archive the old sheet as below, and go back to step 2. When it asks for the person, ws check writes nothing: name the sheet and the picks again, stop and follow /werk:review.
7. The person approves the picks. Record the pass only with the person's words: `ws check 03_cull <run> --pass '<words>'`.
8. If the person rejects the sheet or the picks, change `picks.md` with their words; when the sheet must change, archive it as below and go back to step 2.
9. Every time you make the sheet again, after a failed check or a rejection, first move `sheet.tsv` and `sheet.html` into `_archive/03_cull/<run>-<n>/` (n is 1 the first time, then the next number): the scripts never write over them.

## Outputs
- `sheet.tsv`, `sheet.html` and `picks.md` -> `{{output}}`
- the approval, in the person's words, in `{{output}}check.md`

## Check
`checks/03_cull.py` reads the picks and the sheet; it fails on an id not in the manifest, a pick named twice, a count outside the brief's picks, a sheet missing an id or a sheet made from an older `manifest.tsv`, and otherwise exits 4 so the person decides. A fail is written to `{{output}}check.md` as `fail: <why>`. On exit 4 ws check writes nothing and asks for the person's words; the pass is the `--pass` command of step 7. Run `ws check {{folder}}{{run}}`.
