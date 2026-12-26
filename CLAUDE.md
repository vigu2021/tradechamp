# Tradechamp

Signal generator + portfolio tracker. Big picture: `docs/specs/2026-12-18-tradechamp-v1.md`.

Before changing anything in `backend/` or `web/`, read that folder's own `CLAUDE.md` as well.

## Working rules

- The owner chooses the tasks. At most three run at once, each with its own session, issue, branch, worktree and pull request. Tasks run together only if neither needs the other and they don't change the same files; shared interfaces merge first. Adding a line to a shared list (`app/main.py`, `app/models.py`), a dependency or regenerated files don't count as the same file: the one merging second brings in `master` and regenerates. Make a worktree with `scripts/worktree.sh new <issue>-<slug> [spec file]`, never by hand: it gets its own databases and ports, and the tests refuse any other. Its end-to-end tests run in CI.
- Don't start a new task while two pull requests are waiting for the owner's review.
- For a large milestone, a lead session writes a parent issue and its child issues, and the owner approves them before they are created. A child says what blocks it, how to check it's done, and which files it changes.
- Stay in your task's files. If something another running task uses has to change (an existing route, model, error code or shared code), stop and ask the owner. Additions your own task needs, with their regenerated files, are fine.
- For each task, write a spec (`docs/specs/<date>-<task>.md`) and get the owner's OK before coding. Specs and plans stay local: they are gitignored.
- Write a plan (`docs/plans/<date>-<task>.md`) only for big tasks: many files, several sessions, or a tricky order of steps. For small tasks, list the planned commits in chat instead.
- The owner is learning the codebase: explain what each task builds and why, in plain words.
- Do things properly, the way an experienced engineer would for a project that will grow: use the established pattern for the job, not a shortcut that only works for today (for example, skip CI jobs per folder with a changes job, rather than running everything or filtering whole workflows). If a proper version is worth deferring, say so in one line and let the owner decide.
- Size commits by judgment: aim for one commit per issue, so the owner does one main review. Don't show tiny intermediate steps, but keep each review small: as a guideline, about 8 files of app code per commit (tests and generated files don't count; the owner skims new tests). Split a clearly bigger change into several commits, or check with the owner first.
- Each task gets a GitHub issue and its own branch, `<issue number>-<short-slug>`, cut from an up-to-date `master`. Never commit to `master` directly. To catch up with it, merge `origin/master` into the branch; never rebase, since force pushes are blocked.
- Every issue has a type (Feature: new behaviour; Bug: something broken; Task: chores, upgrades, docs), area labels (`backend`, `web`, `infra`; `documentation` for doc-only work) and a milestone. Milestones follow the v1 spec's big steps (Foundation, then Signals, Portfolio, Deployment), each created when its work starts. The pull request gets the same labels and milestone.
- Never weaken or skip a test or check to make it pass (CI refuses skipped tests). List every test you changed, deleted or skipped, for the owner to read in full.
- **From the plan to a pull request**, the agent works on its own. The owner's OK on the spec covers the task's commits, pushes to its branch and pull request, so don't ask for each one:
  1. Build it, run every check, and commit on the task's branch.
  2. One Claude reviewer in a fresh session and one Codex review go over the whole branch, at the same time and without seeing each other's findings. Point both to `CODING_STANDARDS.md`.
  3. Apply the proven findings and commit them. Those fixes get one review of their own, over just the new commits. Apply what it proves, then stop reviewing.
  4. Push and open a pull request that says `Closes #<issue>`. It lists the changed tests, the findings you left out and why, and any commit no one reviewed. Fix CI if it fails.
  5. The owner reads it on GitHub, and asks for changes or merges. Agents never merge a pull request or turn on auto-merge.
- **Stop and ask the owner** only for: something the spec doesn't cover or that goes against it, a database migration the spec doesn't name, a new or changed rule in a `CLAUDE.md` or `CODING_STANDARDS.md`, a change to what an existing test checks, or a choice only they can make. Ask in the task's own session, and carry on with whatever doesn't depend on the answer.
- Start each task's session inside its worktree folder, so the app shows that task's files and changes. Open a pane only when the owner asks.
- Only one task at a time may add a database migration, counting work in progress as well as open pull requests. The owner decides which one when handing out tasks; if yours turns out to need one, stop and ask. If two exist anyway, the one merging second moves its migration onto the new head and is checked by hand; never just regenerate it, which loses hand-written steps.
- Never resolve a conflict in a generated file or lockfile by hand: fix its source, then regenerate it.
- Don't start the next task until the owner says so.

## Code conventions (backend and web)

- **Readable code:** read `CODING_STANDARDS.md` before you call code finished, and when you review: how files are ordered, names, one step per line, comments, with real examples.
- **Test setup:** a feature's fixtures and helpers stay in its own test folder (`backend/tests/signals/conftest.py`). They move to the shared files only once a second feature needs them.
- **Broken tests:** if a change keeps the behaviour the same but breaks tests, stop and tell the owner why before editing them. Either the behaviour did change, or the tests check how the code works inside.
- **The contract:** after changing a route, model or error code, run `uv run tradechamp export-openapi` in `backend/`, then `bun run api:generate` in `web/`, and commit both. CI fails if either is stale.
