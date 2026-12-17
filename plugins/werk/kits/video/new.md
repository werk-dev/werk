# Video kit: extra steps for /werk:new

1. Where. Build in an empty folder by default. In a code repository, use this kit only when the person named the video kit; then the workspace goes in `werk/`.
2. Stages. Show the five stages, 01_brief, 02_script, 03_storyboard, 04_assemble and 05_render, with their jobs. They are fixed: do not offer to drop one.
3. ffmpeg. It is required: the scripts and checks read every clip with it. When it is missing, /werk:tools shows its install line.
4. Footage. After doctor, inside the workspace, run `ln -s "<folder>" footage` (on Windows: `cmd /c mklink /J footage "<folder>"`, an NTFS directory junction that needs no Administrator rights) with the folder of the first answer as an absolute path. Never link the workspace or a folder above it: the guard would then refuse every write. The first video's `python3 -I _tools/clips.py <run>` lists the footage for the person; never list it another way.
5. A person who would rather copy the clips gets `mkdir footage` and copies them in themselves: the guard stops you from writing there.
6. First video. Start it with `ws make run <slug>`, the slug from what the person wants to make first.
