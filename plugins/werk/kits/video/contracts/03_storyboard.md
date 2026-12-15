# {{folder}} - {{title}}

One job: {{job}}

## Inputs
- Brief (this run): `../01_brief/output/<run>/brief.md`
- Script (this run): `../02_script/output/<run>/script.md`
- Platform rows: `../../_shared/platform-specs.md`
- Versions: `../../_shared/versions.md`

Leave out: other stages' outputs not named here, earlier runs, and the rest of `_shared/`.

## Process
1. If the brief or the script is missing or empty, stop and name it.
2. Survey the footage before you write any shot. Run `python3 -I _tools/clips.py <run>` from the workspace folder, or `python3 -I _tools/clips.py <run> <folder>` for one folder under footage/. Run it with a Bash timeout of 600000 ms, or in the background, since much footage takes minutes. It writes a new folder `renders/<run>/clips-v<N>/` with `clips.tsv`, one picture per clip (three frames side by side) and `sheet.tsv`.
3. Read `clips.tsv`. Look at the strips of the clips you consider: Read their `.jpg` files. Choose every in point, length and speed from the seconds and fps it lists.
4. Make the page for the person: run `python3 -I _tools/contact.py "renders/<run>/clips-v<N>/sheet.tsv" "renders/<run>/clips-v<N>/clips.html"` from the workspace folder.
5. Never list or read `footage/` another way: clips.py is how you see it. When the footage changed, run clips.py again; it writes the next folder.
6. Write `shots.md` with one section, `## Shots`, and one table with the header `| id | clip | in | frames | speed | fill | why |`. One row per shot: id `s01` to `s99`, each once; clip a path relative to `footage/`; in the start in seconds, three decimals at most; frames a whole number from 1; speed from 0.1 to 4 (0.5 is half speed); fill `-`, or `blend` only on the person's word; why in a few words. The frames add up to the target exactly: the brief's seconds times the row's fps, rounded.
7. Run `python3 -I _tools/frames.py <run>` from the workspace folder. It writes `frames/<id>.jpg` and `sheet.tsv` in the run folder.
8. Run `python3 -I _tools/contact.py "stages/03_storyboard/output/<run>/sheet.tsv" "stages/03_storyboard/output/<run>/sheet.html"` from the workspace folder.
9. Run the check. When it asks for the person, go on; when it fails, fix what it names, archive the old sheet as below, and go back to step 7.
10. Name the sheet's path for the person.
11. Stop and follow /werk:review. The person approves the shots by eye; never approve for them. Record the pass only with the person's words: `ws check 03_storyboard <run> --pass '<words>'`.
12. If the person rejects the sheet, change `shots.md` with their words, archive the old sheet as below, and go back to step 7.
13. Every time you make the sheet again, after a failed check or a rejection, first move `sheet.tsv`, `sheet.html` and `frames/` into `_archive/03_storyboard/<run>-<n>/` (n is 1 the first time, then the next number): the scripts never write over them.

## Outputs
- `shots.md`, `frames/`, `sheet.tsv` and `sheet.html` -> `{{output}}`
- the approval, in the person's words, in `{{output}}check.md`

## Check
`checks/03_storyboard.py` reads the shots table, counts its frames against the target and reads the sheet; it fails on a broken table, a wrong count, a sheet missing an id or a sheet made from an older `shots.md`, and otherwise exits 4 so the person decides. A fail is written to `{{output}}check.md` as `fail: <why>`. On exit 4 ws check writes nothing and asks for the person's words; the pass is the `--pass` command of step 11. Run `ws check {{folder}}{{run}}`.