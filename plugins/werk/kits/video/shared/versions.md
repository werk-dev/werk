# Versions

A video is built from its shots: a small draft in 04_assemble, the full size in 05_render. Each is a new file with a new number, never written over an old one.

- A draft is `renders/<run>/<run>-draft-v<N>.mp4`, a render `renders/<run>/<run>-v<N>.mp4`. The newest is the highest number: v10 comes after v9.
- Each version has a small record beside it in the stage's run folder, `draft-v<N>.md` or `render-v<N>.md`. It holds the file, its sha256, the sha256 of the `shots.md` it was made from, the frames, the size, the fps and the sound. Git keeps the records, not the videos.
- The next version is one more than the highest number found on any media file or record of that name. A gap is never filled.
- A footage survey is a folder `renders/<run>/clips-v<N>/`, written by `_tools/clips.py`. It follows the same numbering. The files clips.py writes in a survey folder are never changed; contact.py adds clips.html to it once.
- `_tools/render.py` claims the file and then its record so that neither is ever written over, and makes both read only.
- A check judges the newest record and names it. It fails when the file is missing, has changed, or `shots.md` changed since.

Rules:
- Never rename, move or delete a render or a draft, and never edit a record.
- A correction after a pass is `ws check <stage> <run> --reopen '<words>'` with the person's words, then the next version.
- A sheet the person rejects goes, with its frames, to `_archive/03_storyboard/<run>-<n>/` before the new one is made.
- Trial files go in `_scratch/`, never in a system temp folder and never in a run folder.
- If you run ffmpeg by hand, use -n so it never writes over a file, never -y.
