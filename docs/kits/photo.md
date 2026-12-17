---
title: The photo kit
---

The photo kit takes a shoot from the original photos to exported pictures, in five fixed stages.

## Example

Make an empty folder in a terminal:

```sh
mkdir wedding-shoot
cd wedding-shoot
```

Start your coding agent (Claude Code, Codex, Antigravity or Grok Build) there and run the `new` skill (`/werk:new` in Claude Code or Grok Build, `$werk:new` in Codex, `/new` in Antigravity):

```sh
/werk:new
```

Or paste this starter prompt into any supported harness:

```text
Set up Werk here using the photo kit for a client shoot. Link my originals folder read-only, generate a cull contact sheet, and guide me to final exports.
```

Name the photo kit when your agent asks. In a code repository, name it yourself so the workspace goes in `werk/`.

Your agent asks two questions of its own:

- Where are the original photos? Name the folder; the workspace links it as originals/ and never writes there.
- Where do finished photos go: which long edge, format and largest file size?

One run is one shoot. After the build, Claude links the folder of your photos as `originals`. The build is `ws new`. It wrote these files:

```text
.gitignore
AGENTS.md
CLAUDE.md
CONTEXT.md
NOW.md
_meta/workspace.json
_shared/export-specs.md
_shared/preferences.md
_shared/setup-answers.md
_shared/versions.md
_shared/werk.md
_tools/contact.py
_tools/export.py
_tools/index.py
_tools/ingest.py
_tools/links.py
_tools/thumbs.py
stages/01_brief/CONTEXT.md
stages/02_ingest/CONTEXT.md
stages/03_cull/CONTEXT.md
stages/04_edit/CONTEXT.md
stages/05_export/CONTEXT.md
Next: ws doctor
```

## Stages

The five stages are fixed. A plan that drops or renames one is refused. A check script exits 0 (pass), 1 (fail), 3 (partial pass) or 4 (a person decides). A check judges the content, not only that a file exists.

- `01_brief`: Name the shoot's folder, the picks wanted and the export row. The check wants `originals/` to hold photos and not to link to the workspace or above it. The picks of the brief must be a number or a range, and its export row must exist. (check: script)
- `02_ingest`: Write a manifest of the originals with hashes; copy nothing. The check wants every original of `manifest.tsv` to be in `originals/` still, with the same sha256. Every photo of the brief's folder must be in the manifest. (check: script)
- `03_cull`: Lay the shoot out on a contact sheet; the person names the picks. The check wants `picks.md` to name photos of the manifest, each once, as many as the brief asks. It wants a `sheet.html` that shows every photo. It never passes alone: you decide on the contact sheet. (check: script)
- `04_edit`: Per pick: as shot, a crop or rotation, or an edited file. The check wants one row per pick in `edits.md`: as shot, a rotation, a crop or an edited file. A RAW or HEIC pick must be an edited file. (check: script)
- `05_export`: Export the picks as the next version; check size, type and tags. The check judges the newest `export-v<N>.tsv`: one export per pick, unchanged, with the right type, size, long edge and tags. It hashes every original again. (check: script)

## Hard rules

Two rules join the three that every workspace has. They are rules 4 and 5 of the workspace's `AGENTS.md`:

```text
The originals are read only: never write, move or delete anything in originals/ or the folder it points to.
Make exports only with `_tools/export.py`; the picks are the person's words, never yours.
```

The three others are [Nothing is deleted](../rules/nothing-is-deleted.md), [Only ws check writes a verdict](../rules/only-ws-check-writes-a-verdict.md) and [The real source beats notes](../rules/the-real-source-beats-notes.md).

## Tools

- `python3` (required): the Werk program runs on it. macOS `brew install python`, Linux `sudo apt install python3`, Windows `winget install Python.Python.3`.
- `ffmpeg` (required): thumbnails and exports. macOS `brew install ffmpeg`, Linux `sudo apt install ffmpeg`, Windows `winget install Gyan.FFmpeg`.
- `exiftool` (required): reads sizes, orientation and tags, and copies or removes tags on exports. macOS `brew install exiftool`, Linux `sudo apt install libimage-exiftool-perl`, Windows `winget install OliverBetz.ExifTool`.

`ws` itself never starts ffmpeg or exiftool. Only the kit's scripts do, by argument list and never through a shell. A missing program is a failure with a line that says what to install, never a pass.

## Files it adds

- `_shared/export-specs.md`: the export rows, each with long edge, format, largest size and GPS. A brief names one row.
- `_shared/versions.md`: how exports are numbered.
- `_tools/contact.py`: lays pictures on one HTML contact sheet. The video kit ships the same file.
- `_tools/export.py`: exports the picks to the row of the brief, as one new version.
- `_tools/ingest.py`: writes a manifest of the originals with id, file, bytes and sha256. It copies nothing.
- `_tools/thumbs.py`: makes a thumbnail of every photo and the list for the contact sheet.
- `originals`: the link to your photos. It is protected, so the guard refuses a write there. Your agent makes it with `ln -s "<folder>" originals` (on Windows: `cmd /c mklink /J originals "<folder>"`).
- `renders/`, `exports/`, `edited/` and `_scratch/`: thumbnails, exports, your edited files and trial files. Git ignores all four.

Every export is a new file with the next number: `<id>-v1.jpg`, `<id>-v2.jpg`. A script never writes over a file. Werk keeps no copy of the files you put in `edited/<run>/`, so keep one somewhere else.

## Limits

- A link is protected where it points: a write to a path through the link is refused.
- Do not link the workspace or a folder above it. The guard would then refuse every write. `01_brief` fails such a link.
- If the drive that holds the originals is not connected, the link is broken. The scripts and `01_brief` say so in one line.
- The guard reads redirects, `tee`, `touch`, `rm`, `cp`, `mv`, Write and Edit. It cannot see the output path of `ffmpeg`, so `ffmpeg -y` typed by hand into the originals is not stopped.
- There is no guard rule for `-y`. A rule judges the words after the first word that is not an option, and ffmpeg takes `-y` first. The hard rule, the scripts (always `-n`) and this page cover it.
- `mv footage/x elsewhere` is not seen: the guard reads only where `mv` writes to.
- A person who prefers to copy the files into `footage/` or `originals/` does it themselves. The guard stops the agent from writing there.
- Werk assumes ffmpeg reads neither. For a RAW or HEIC original, `thumbs.py` takes the preview inside the file with exiftool. A file with no preview shows as "no preview". Such a pick is exported only from an edited file: the person exports it from their own editor first. Werk has no RAW developer.
- Voice, music, captions, transcription, scene detection, a timeline editor, colour grading, a RAW developer, cloud rendering, uploads, a watch folder, face or object recognition, and presets named after a brand. Sound is silent or one file the brief names.
