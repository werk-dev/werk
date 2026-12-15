# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Manifest (this run): `../02_ingest/output/<run>/manifest.tsv`
- Picks (this run): `../03_cull/output/<run>/picks.md`
{{reference}}
Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the picks have not passed 03_cull, stop and name it.
2. Ask the person, pick by pick, what each one needs.
3. Write `edits.md` with one section, `## Edits`, and one table with the header `| id | action | file |`, one row per pick. The action is `as shot`, `rotate 90|180|270`, `crop <w>x<h>+<x>+<y>` in pixels as the photo is shown (after its orientation), or `edited`. The file is `edited/<run>/<id>.<jpg|png|tif>` for `edited`, else `-`.
4. For each `edited` row, name the exact path where the person saves their edited file, such as `edited/<run>/p0003.jpg`, and wait until they say it is there. You never write a picture there yourself.
5. Every RAW or HEIC pick is exported only from an edited JPEG, PNG or TIFF in `edited/<run>/`, preview or not: the preview is only for the thumbnail.
6. Reread the job line and check the table against it.

## Outputs
- `edits.md` -> `{{output}}`

## Check
`checks/04_edit.py` reads the size and orientation of each pick with exiftool. It fails when a pick has no row or a row is not a pick, an action is not one of the four, a crop falls outside the photo, an edited file is missing or its first bytes are not a JPEG, PNG or TIFF, or a RAW or HEIC pick is not `edited`. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
