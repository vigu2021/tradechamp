# Tradechamp

Signal generator + portfolio tracker. What is settled, and why: `docs/decisions.md`. Plans for what isn't built yet: `docs/specs/2026-12-18-tradechamp-v1.md` (local only).

Before changing anything in `backend/` or `web/`, read that folder's own `CLAUDE.md` as well.
Before creating an issue, handing out tasks or making a worktree, read `docs/planning.md`.

## Working rules

- Stay in your task's files. If something another running task uses has to change (an existing route, model, error code or shared code), stop and ask the owner. Additions your own task needs, with their regenerated files, are fine.
- **A small change** touches no app code (only docs, tests or settings), or at most three app files (tests and generated files don't count). It is never small if it touches login or permissions, money, a migration, deleting data, a check (CI, lint or architecture tests), or a rule in a `CLAUDE.md` or `CODING_STANDARDS.md`. If unsure, it isn't small.
- **From the task to an approved spec**, before any code:
  1. Test the facts the design depends on against the real thing: the code, the library, the outside service.
  2. Ask the owner about the decisions that are theirs, one at a time, each with your recommendation. A small change needs only a few.
  3. Write the spec (`docs/specs/<date>-<task>.md`). Specs and plans stay local: they are gitignored. The spec shows the shape of the code: the folder tree, each new file with its public functions and types, and the data flow (who creates what, who calls whom). For each big choice, name the simplest version, and why if it isn't the one picked. Show the tree and the data flow in chat too, and get the owner's OK on both before step 4, so a change to them doesn't cost a second review.
  4. Skip this step for a small change. Otherwise, one Claude reviewer in a fresh session and one Codex review go over it, at the same time and without seeing each other's findings. Ask for wrong assumptions, cases it misses, and what later tasks need from it.
  5. Apply the proven findings, ask the owner about any new decision they raise, and show the spec with what the reviews changed, with the tree and the data flow again if they changed. Coding starts after the owner's OK.
- Write a plan (`docs/plans/<date>-<task>.md`) only for big tasks: many files, several sessions, or a tricky order of steps. For any other task, list the planned commits in chat instead.
- The owner is learning the codebase: explain what each task builds and why, in plain words.
- Use the established pattern for the job, not a shortcut that only works for today (for example, skip CI jobs per folder with a changes job, rather than running everything or filtering whole workflows). If a proper version is worth deferring, say so in one line and let the owner decide.
- Size commits by judgment: aim for one commit per issue, so the owner does one main review. Don't show tiny intermediate steps, but keep each review small: as a guideline, about 8 files of app code per commit (tests and generated files don't count; the owner skims new tests). Split a clearly bigger change into several commits, or check with the owner first.
- Each task gets a GitHub issue and its own branch, `<issue number>-<short-slug>`, cut from an up-to-date `master`. Never commit to `master` directly. To catch up with it, merge `origin/master` into the branch; never rebase, since force pushes are blocked.
- Never weaken or skip a test or check to make it pass (CI refuses skipped tests). List every test you changed, deleted or skipped, for the owner to read in full.
- **From the plan to a pull request**, the agent works on its own. The owner's OK on the spec covers the task's commits, pushes to its branch and pull request, so don't ask for each one:
  1. Build it, run every local check (the end-to-end tests run in CI), and commit on the task's branch. Before committing, if the change can be seen in the app, use it in the browser as a user would: start the backend and web app for your folder from `.claude/launch.json` (`backend-w2` and `web-w2` in `w2`). Try the normal path, what can go wrong (no data, slow, an error), and a narrow screen, and check the browser console for errors. If how a page looks changed, take screenshots at laptop and phone size, compare them with the spec, fix what looks wrong, and send the final ones to the owner in the session. For a route without a page, call it. The pull request says what you tried. Break the behaviour each new or changed test names, and see that test fail: one that stays green guards nothing. The pull request lists what you broke. If the task settled or changed something later tasks rely on, update `docs/decisions.md`.
  2. For a small change, one Codex review goes over the whole branch. Otherwise, one Claude reviewer in a fresh session and one Codex review do, at the same time and without seeing each other's findings. Give each `docs/reviewing.md`, which says what to read and what to look for. If the change can be seen in the app, start Codex through `/duel`, which gives it a browser, and tell both the app's address and how to log in.
  3. Apply the proven findings and commit them. If those fixes change app code or a check (not only tests or docs), Codex reviews just the new commits once. Apply what it proves, then stop reviewing.
  4. Push and open a pull request that says `Closes #<issue>`, with the issue's labels and milestone. It starts with "How it fits together": the data flow as it was built, in at most ten lines, or one line if no app code changed. It lists the changed tests, the findings you left out and why, and any commit no one reviewed. Fix CI if it fails.
  5. The owner reads it on GitHub, and asks for changes or merges. Their questions and small changes can stay in the task's session. A bigger change gets its own issue, branch and pull request, so a reviewed one doesn't need another round, unless the owner says to add it here. A fresh session that takes over first reads the pull request, the spec and the branch's diff, and keeps the same issue, branch and pull request. Agents never merge a pull request or turn on auto-merge.
- **Stop and ask the owner** only for: something the spec doesn't cover or that goes against it, a database migration the spec doesn't name, a new or changed rule in a `CLAUDE.md` or `CODING_STANDARDS.md`, a change to what an existing test checks, tests broken by a change that keeps the behaviour the same, or a choice only they can make. Ask in the task's own session, and carry on with whatever doesn't depend on the answer.
- Open a pane only when the owner asks, or to try the app yourself.
- Only one task at a time may add a database migration: if yours turns out to need one the spec doesn't name, stop and ask. If two exist anyway, the one merging second moves its migration onto the new head and is checked by hand; never just regenerate it, which loses hand-written steps.
- Never resolve a conflict in a generated file or lockfile by hand: fix its source, then regenerate it. When two tasks add to a shared list, change dependencies or regenerate files, the one merging second merges `origin/master` and regenerates, even without a conflict.
- Don't start the next task until the owner says so.

## Code conventions (backend and web)

- **Readable code:** read `CODING_STANDARDS.md` before you call code finished, and when you review: how files are ordered, names, one step per line, comments, with real examples.
- **Test setup:** a feature's fixtures and helpers stay in its own test folder (`backend/tests/signals/conftest.py`). They move to the shared files only once a second feature needs them.
- **Broken tests:** if a change keeps the behaviour the same but breaks tests, stop and tell the owner why before editing them. Either the behaviour did change, or the tests check how the code works inside.
- **The contract:** after changing a route, model or error code, run `uv run tradechamp export-openapi` in `backend/`, then `bun run api:generate` in `web/`, and commit both. CI fails if either is stale.
