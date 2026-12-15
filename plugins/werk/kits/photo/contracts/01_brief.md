# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- {{input}}
{{reference}}- Export rows: `../../_shared/export-specs.md`
- Originals: `../../originals/`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. Read `../../_shared/preferences.md` and apply every line that fits this run without asking the person again; say in one line which ones you applied.
2. A real `originals/` folder with files in it is fine, as is a link to the person's folder. Stop and name it when `originals` is missing, when it is a link that points to nothing (say in one line that the drive holding the photos is not connected), or when its real path is the workspace or a folder above it: the guard would then refuse every write.
3. originals/ links to the original photos. The guard refuses the writes into it that it can read; it cannot read ffmpeg or exiftool output paths, so never point one there.
4. Ask the person which folder of the shoot, how many picks and which export row. A row they need that is not in the table goes into `_shared/export-specs.md` first.
5. Write `brief.md` with one section, `## Shoot`, holding exactly three items, each once: `- folder: <path under originals/, or .>`, `- picks: <n>` or `<n>-<m>`, and `- export: <row>`.
6. The folder is relative to `originals/`: `day1` is `originals/day1`, and `.` is all of it.
7. Reread the job line and check the brief against it.

## Outputs
- `brief.md` -> `{{output}}`

## Check
`checks/01_brief.py` runs no program. It fails when the folder is not inside `originals/` or holds no photo, the picks are not a whole number from 1 or a range, or the row is missing from `_shared/export-specs.md`. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
