# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- {{input}}
{{reference}}- Platform rows: `../../_shared/platform-specs.md`
- Footage: `../../footage/`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. Read `../../_shared/preferences.md` and apply every line that fits this run without asking the person again; say in one line which ones you applied.
2. A real `footage/` folder with clips in it is fine, as is a link to the person's folder. Stop and name it when `footage` is missing, when it is a link that points to nothing (say in one line that the drive holding the clips is not connected), or when its real path is the workspace or a folder above it: the guard would then refuse every write.
3. footage/ links to the original clips. The guard refuses the writes into it that it can read; it cannot read ffmpeg output paths, so never point one there.
4. To see what the footage holds, sounds included, run `python3 -I _tools/clips.py <run>` from the workspace folder, or `python3 -I _tools/clips.py <run> <folder>` for one folder under footage/, with a Bash timeout of 600000 ms or in the background. Read `clips.tsv` in the folder it names. Never list or read `footage/` another way.
5. Ask the person which platform row, how many seconds, which sound and what the video shows. A row they need that is not in the table goes into `_shared/platform-specs.md` first.
6. Write `brief.md` with two sections. `## Video` holds exactly three items, each once: `- platform: <row>`, `- seconds: <number>` (two decimals at most) and `- sound: silent` or `- sound: <path>`. `## Shows`: what the video shows, in prose.
7. A path in the brief is relative to `footage/`: `day/a.mp4` is `footage/day/a.mp4`.
8. Reread the job line and check the brief against it.

## Outputs
- `brief.md` -> `{{output}}`

## Check
`checks/01_brief.py` runs no program. It reads the row from `_shared/platform-specs.md` and fails when the row is missing, the seconds are not above 0 and at most the row's longest, the sound file is not inside `footage/`, or `footage/` holds no clip. The verdict goes in `{{output}}check.md`: first line `pass` or `fail: <why>`. Until a verdict exists, edit the output in place; the next stage reads what is here. Run `ws check {{folder}}{{run}}`.
