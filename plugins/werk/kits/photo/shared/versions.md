# Versions

A shoot's picks are exported in 05_export as one batch with one number, never written over an old one.

- An export is `exports/<run>/<id>-v<N>.<ext>`. The newest is the highest number: v10 comes after v9.
- Each batch has a small record in the stage's run folder, `export-v<N>.tsv`. It names the sha256 of the edits.md it was made from, then each file, its sha256 and the sha256 of its source (the original or the edited file). Git keeps the records, not the exports.
- The next version is one more than the highest number found on any export file or record of that run. A gap is never filled.
- `_tools/export.py` claims the files and then the record so that none is ever written over, and makes them read only.
- A check judges the newest record and names it. It fails when a file is missing or has changed, or when edits.md or a source changed since the export.

Rules:
- Never rename, move or delete an export, and never edit a record.
- A correction after a pass is `ws check <stage> <run> --reopen '<words>'` with the person's words, then the next version.
- A sheet the person rejects goes to `_archive/03_cull/<run>-<n>/` before the new one is made.
- Trial files go in `_scratch/`, never in a system temp folder and never in a run folder.
- If you run ffmpeg by hand, use -n so it never writes over a file, never -y.
