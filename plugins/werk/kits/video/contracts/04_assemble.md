# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Shots (this run): `../03_storyboard/output/<run>/shots.md`
- Platform rows: `../../_shared/platform-specs.md`
- Versions: `../../_shared/versions.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the shots have not passed 03_storyboard, stop and name it.
2. Run `python3 -I _tools/render.py draft <run>` from the workspace folder. Run it with a Bash timeout of 600000 ms, or in the background, since a long video takes minutes. It writes `renders/<run>/<run>-draft-v<N>.mp4`, 640 on its long side, and the record `draft-v<N>.md` in the run folder.
3. Run the check the same way.
4. If a shot repeats frames, fix it in the shots: a clip shot at a higher frame rate, speed 1, or `blend` on the person's word. Reopen the storyboard with `ws check <stage> <run> --reopen '<words>'`, stage 03_storyboard, and pass it again with the person.

## Outputs
- `draft-v<N>.md` -> `{{output}}`
- the draft in `renders/<run>/`

## Check
`checks/04_assemble.py` judges the newest draft record. It reads every clip with ffprobe and fails when a shot repeats frames (the clip's fps times the speed is under 0.99 times the output fps, unless its fill is `blend`), when a shot runs past the end of its clip, or when the draft is missing, changed or made from an older `shots.md`. It also fails when the draft's frame count is not the brief's seconds times the row's fps, rounded, or its fps is not the row's, or its long side is not 640. Run it with a Bash timeout of 600000 ms, or in the background, since a long video takes minutes. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. A failed check is fixed at its cause; then render.py runs again and writes the next version. A render or a record is never edited, renamed or deleted. Run `ws check {{folder}}{{run}}`.
