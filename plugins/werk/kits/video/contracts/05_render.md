# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Shots (this run): `../03_storyboard/output/<run>/shots.md`
- Draft (this run): `../04_assemble/output/<run>/`
- Platform rows: `../../_shared/platform-specs.md`
- Versions: `../../_shared/versions.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the draft has not passed 04_assemble, stop and name it.
2. Run `python3 -I _tools/render.py full <run>` from the workspace folder. Run it with a Bash timeout of 600000 ms, or in the background, since a long video takes minutes. It writes `renders/<run>/<run>-v<N>.mp4` and the record `render-v<N>.md` in the run folder.
3. Run the check the same way.
4. Name the render's path for the person.
5. A correction reopens the stage that owns it with `ws check <stage> <run> --reopen '<words>'`, then gives the next version. Shots: 03_storyboard, then 04 and 05. The sound file: 01_brief and 05. Another loudness is another row: the person edits `_shared/platform-specs.md`, or a reopened 01_brief names another row, then 05.

## Outputs
- `render-v<N>.md` -> `{{output}}`
- the render in `renders/<run>/`

## Check
`checks/05_render.py` judges the newest render record. It fails when the render is missing, changed or made from an older `shots.md`, when its frame count is not the brief's seconds times the row's fps, rounded, when its size or fps differ from the row, when it does not decode cleanly, when the loudness is more than 1 LU from the row or the true peak is above the limit, or when it has sound against a silent brief. Run it with a Bash timeout of 600000 ms, or in the background, since a long video takes minutes. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. A failed check is fixed at its cause; then render.py runs again and writes the next version. A render or a record is never edited, renamed or deleted. Run `ws check {{folder}}{{run}}`.
