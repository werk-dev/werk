# Photo kit: extra steps for /werk:new

1. Where. Build in an empty folder by default. In a code repository, use this kit only when the person named the photo kit; then the workspace goes in `werk/`.
2. Stages. Show the five stages, 01_brief, 02_ingest, 03_cull, 04_edit and 05_export, with their jobs. They are fixed: do not offer to drop one.
3. ffmpeg and exiftool. Both are required: the scripts make thumbnails and exports with ffmpeg and read sizes, orientation and tags with exiftool. When one is missing, /werk:tools shows its install line.
4. Originals. After doctor, inside the workspace, run `ln -s "<folder>" originals` (on Windows: `cmd /c mklink /J originals "<folder>"`, an NTFS directory junction that needs no Administrator rights) with the folder of the first answer as an absolute path. Never link the workspace or a folder above it: the guard would then refuse every write. The first shoot's `python3 -I _tools/ingest.py <run>` lists the photos for the person in its summary and manifest; never list them another way.
5. A person who would rather copy the photos gets `mkdir originals` and copies them in themselves: the guard stops you from writing there.
6. First shoot. Start it with `ws make run <slug>`, the slug from the shoot the person names first.
