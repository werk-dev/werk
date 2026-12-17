---
title: The video kit
---

The video kit makes one video at a time from your own clips, in five fixed stages.

## Example

Make an empty folder in a terminal:

```sh
mkdir launch-video
cd launch-video
```

Start your coding agent (Claude Code, Codex, Antigravity or Grok Build) there and run the `new` skill (`/werk:new` in Claude Code or Grok Build, `$werk:new` in Codex, `/new` in Antigravity):

```sh
/werk:new
```

Or paste this starter prompt into any supported harness:

```text
Set up Werk here using the video kit for a 60-second launch video. Link my footage folder read-only, survey the clips, and build a storyboard contact sheet before rendering.
```

Name the video kit when your agent asks. In a code repository, name it yourself so the workspace goes in `werk/`.

Your agent asks two questions of its own:

- Where are the original clips? Name the folder; the workspace links it as footage/ and never writes there.
- What do you make most: which shape and length, and with a sound file or silent?

One run is one video. After the build, Claude links the folder of your clips as `footage`. The build is `ws new`. It wrote these files:

```text
.gitignore
AGENTS.md
CLAUDE.md
CONTEXT.md
NOW.md
_meta/workspace.json
_shared/platform-specs.md
_shared/preferences.md
_shared/setup-answers.md
_shared/versions.md
_shared/werk.md
_tools/clips.py
_tools/contact.py
_tools/frames.py
_tools/index.py
_tools/links.py
_tools/render.py
stages/01_brief/CONTEXT.md
stages/02_script/CONTEXT.md
stages/03_storyboard/CONTEXT.md
stages/04_assemble/CONTEXT.md
stages/05_render/CONTEXT.md
Next: ws doctor
```

## Stages

The five stages are fixed. A plan that drops or renames one is refused. A check script exits 0 (pass), 1 (fail), 3 (partial pass) or 4 (a person decides). A check judges the content, not only that a file exists.

- `01_brief`: Name the platform row, the length and the sound, and what the video shows. The check wants clips in `footage/` and no link to the workspace or above it. The brief must name a platform row and a length the row allows. It names a sound file inside `footage/` or `silent`. (check: script)
- `02_script`: Write the beats, each with its seconds, adding up to the length. The check adds up the beats under `## Beats` in `script.md`. They must match the seconds of the brief within 10 percent. (check: script)
- `03_storyboard`: Choose one shot per row and lay the shots out on a contact sheet. The check wants a good `## Shots` table in `shots.md`, with clips from `footage/` and the right frames. It wants a `sheet.html` that shows every shot. It never passes alone: you decide on the contact sheet. (check: script)
- `04_assemble`: Build a small draft and check that no shot repeats frames. The check reads every clip with ffprobe. It fails a shot that repeats frames or runs past its clip. The newest draft must be unchanged, made from this `shots.md` and decode cleanly. (check: script)
- `05_render`: Render the full size as the next version and check it against the row. The check holds the newest render to its platform row. That covers size, fps, frames, sound, loudness within 1 LU, true peak and decode. The render must be unchanged and made from this `shots.md`. (check: script)

## Hard rules

Two rules join the three that every workspace has. They are rules 4 and 5 of the workspace's `AGENTS.md`:

```text
The footage is read only: never write, move or delete anything in footage/ or the folder it points to.
Make drafts and renders only with `_tools/render.py`; it writes the next version and never over a file. If you run ffmpeg yourself, use -n, never -y.
```

The three others are [Nothing is deleted](../rules/nothing-is-deleted.md), [Only ws check writes a verdict](../rules/only-ws-check-writes-a-verdict.md) and [The real source beats notes](../rules/the-real-source-beats-notes.md).

## Tools

- `python3` (required): the Werk program runs on it. macOS `brew install python`, Linux `sudo apt install python3`, Windows `winget install Python.Python.3`.
- `ffmpeg` (required): cuts, drafts, renders and the checks read every clip with it. macOS `brew install ffmpeg`, Linux `sudo apt install ffmpeg`, Windows `winget install Gyan.FFmpeg`.

`ws` itself never starts ffmpeg or ffprobe. Only the kit's scripts do, by argument list and never through a shell. A missing program is a failure with a line that says what to install, never a pass.

## Files it adds

- `_shared/platform-specs.md`: the platform rows, each with width, height, fps, longest length, loudness and peak. A brief names one row.
- `_shared/versions.md`: how drafts, renders and surveys are numbered.
- `_tools/clips.py`: surveys the footage and makes a strip of three frames per clip.
- `_tools/contact.py`: lays pictures on one HTML contact sheet. The photo kit ships the same file.
- `_tools/frames.py`: takes one frame from the middle of every shot, for the contact sheet.
- `_tools/render.py`: builds a small draft or the full render from the shots.
- `footage`: the link to your clips. It is protected, so the guard refuses a write there. Your agent makes it with `ln -s "<folder>" footage` (on Windows: `cmd /c mklink /J footage "<folder>"`).
- `renders/` and `_scratch/`: drafts, renders, surveys and trial files. Git ignores both.

Every draft and render is a new file with the next number: `<name>-v1.mp4`, `<name>-v2.mp4`. A script never writes over a file.

## Limits

- A link is protected where it points: a write to a path through the link is refused.
- Do not link the workspace or a folder above it. The guard would then refuse every write. `01_brief` fails such a link.
- If the drive that holds the originals is not connected, the link is broken. The scripts and `01_brief` say so in one line.
- The guard reads redirects, `tee`, `touch`, `rm`, `cp`, `mv`, Write and Edit. It cannot see the output path of `ffmpeg`, so `ffmpeg -y` typed by hand into the originals is not stopped.
- There is no guard rule for `-y`. A rule judges the words after the first word that is not an option, and ffmpeg takes `-y` first. The hard rule, the scripts (always `-n`) and this page cover it.
- `mv footage/x elsewhere` is not seen: the guard reads only where `mv` writes to.
- A person who prefers to copy the files into `footage/` or `originals/` does it themselves. The guard stops the agent from writing there.
- Voice, music, captions, transcription, scene detection, a timeline editor, colour grading, a RAW developer, cloud rendering, uploads, a watch folder, face or object recognition, and presets named after a brand. Sound is silent or one file the brief names.
