# Design kit: extra steps for /werk:new

1. Where. Build in an empty folder by default. In a code repository, use this kit only when the person named the design kit; then the workspace goes in `werk/`.
2. Stages. Show the five stages, 01_brief, 02_drafts, 03_pick, 04_build and 05_review, with their jobs. They are fixed: do not offer to drop one.
3. Browser. Screenshots need a browser. A missing browser is fine: the person saves the screenshots, and those verdicts say partial.
4. Design plugin. Anthropic's design plugin is optional. /werk:tools shows its install line for the person to type when it is missing: do not offer it a second time, and never run that line.
5. First screen. After doctor, start the first screen with `ws make run <slug>`, the slug from the answer to the first question.
