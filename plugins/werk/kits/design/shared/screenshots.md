# Screenshots

Every screen is shot at two widths: 390 and 1280.

A draft gets exactly two screenshots, of its default state: one at 390 and one at 1280 (or the two `-pasted` files). Other states are shot in 05_review.

Run this from the workspace folder, once per page and width:

`python3 -I _tools/shot.py "<page>" <width> "<out>"`

- `<page>` is a file path or a local link; a state is `#<state>` at its end.
- `<out>` is `<name>-<width>.png` in the run folder of the stage. The script never writes over a file.
- Under 500 wide the script shoots the page inside a frame of the asked size, because the browser lays a page out no narrower than 500.
- A trial shot that is not a deliverable goes in `_scratch/`, never in a system temp folder and never in a run folder.
- A screenshot the person saves is `<name>-<width>-pasted.png` (or `.jpg`, `.jpeg`). A shot wins over a pasted file.

The script exits 3 when no browser was found, or when a page under 500 wide has a server that forbids frames or answers with a redirect. For a redirect, first shoot the final address it names. Otherwise:
1. In one line, repeat the reason shot.py printed.
2. Give each exact `-pasted.png` path it needs.
3. Ask the person to save a screenshot of the page at that window width there, and wait.

The check then passes with "partial" on line 2.

Never write over, rename or copy a screenshot from another run.
