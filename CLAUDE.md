# Tradechamp

Signal generator + portfolio tracker. Big picture: `docs/specs/2026-12-18-tradechamp-v1.md`.

## Working rules

- Work one task at a time, chosen by the owner.
- For each task, write a spec (`docs/specs/<date>-<task>.md`), then a plan (`docs/plans/<date>-<task>.md`). Get the owner's OK on each before coding. Both stay local: they are gitignored.
- The owner is learning the codebase: explain what each task builds and why, in plain words.
- Split every task into small, readable commits, one idea each, so the owner can review them one by one.
- Show the owner each commit's diff first; commit only after they approve it.
- Don't start the next task until the owner says so.
