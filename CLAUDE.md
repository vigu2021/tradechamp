# Tradechamp

Signal generator + portfolio tracker. Big picture: `docs/specs/2026-12-18-tradechamp-v1.md`.

## Working rules

- Work one task at a time, chosen by the owner.
- For each task, write a spec (`docs/specs/<date>-<task>.md`) and get the owner's OK before coding. Specs and plans stay local: they are gitignored.
- Write a plan (`docs/plans/<date>-<task>.md`) only for big tasks: many files, several sessions, or a tricky order of steps. For small tasks, list the planned commits in chat instead.
- The owner is learning the codebase: explain what each task builds and why, in plain words.
- Size commits by judgment: a small task is usually one commit. Split only when a task has parts worth reviewing separately. Don't show tiny intermediate steps.
- Show the owner each commit's diff first; commit only after they approve it.
- Don't start the next task until the owner says so.
