# Tradechamp

Signal generator + portfolio tracker. Big picture: `docs/specs/2026-12-18-tradechamp-v1.md`.

## Working rules

- The owner chooses the tasks. At most two run at once, each with its own session, issue, branch, worktree and pull request. Tasks run together only if neither needs the other and they don't change the same files; shared interfaces merge first. Until the worktree setup (issue 33) is merged, run only one: two would wipe each other's test data.
- For a large milestone, a lead session writes a parent issue and its child issues, and the owner approves them before they are created. A child says what blocks it, how to check it's done, and which files it changes.
- Stay in your task's files. If something the other running task uses has to change (an existing route, model, error code or shared code), stop and ask the owner. Additions your own task needs, with their regenerated files, are fine.
- For each task, write a spec (`docs/specs/<date>-<task>.md`) and get the owner's OK before coding. Specs and plans stay local: they are gitignored.
- Write a plan (`docs/plans/<date>-<task>.md`) only for big tasks: many files, several sessions, or a tricky order of steps. For small tasks, list the planned commits in chat instead.
- The owner is learning the codebase: explain what each task builds and why, in plain words.
- Do things properly, the way an experienced engineer would for a project that will grow: use the established pattern for the job, not a shortcut that only works for today (for example, skip CI jobs per folder with a changes job, rather than running everything or filtering whole workflows). If a proper version is worth deferring, say so in one line and let the owner decide.
- Size commits by judgment: aim for one commit per issue, so the owner does one main review. Don't show tiny intermediate steps, but keep each review small: as a guideline, about 8 files of app code per commit (tests don't count; the owner skims new ones). Split a clearly bigger change into several commits, or check with the owner first.
- Each task gets a GitHub issue and its own branch, `<issue number>-<short-slug>`, cut from an up-to-date `master`. Never commit to `master` directly.
- Every issue has a type (Feature: new behaviour; Bug: something broken; Task: chores, upgrades, docs), area labels (`backend`, `web`, `infra`; `documentation` for doc-only work) and a milestone. Milestones follow the v1 spec's big steps (Foundation, then Signals, Portfolio, Deployment), each created when its work starts. The pull request gets the same labels and milestone.
- Run the Claude and Codex reviews on the finished code before asking for the commit, and apply the proven findings, so the owner reviews what will be merged.
- Never weaken a test or check to make it pass. List every test you changed, deleted or skipped, for the owner to read in full.
- Before each commit, tell the owner the change is ready to review; they review it themselves in GitHub Desktop. Never open the diff pane for them. Commit only after they approve.
- When the branch is done, push it and open a pull request that says `Closes #<issue>`. The owner merges it on GitHub: agents never merge a pull request or turn on auto-merge.
- Only one open pull request at a time may add a database migration: check before adding one, and if another already does, stop and ask the owner. If two exist anyway, the one merging second moves its migration onto the new head and is checked by hand; never just regenerate it, which loses hand-written steps.
- Never resolve a conflict in a generated file or lockfile by hand: fix its source, then regenerate it.
- Don't start the next task until the owner says so.

## Code conventions (backend and web)

- **Newspaper order:** in every file, public things on top and private helpers (`_name`) at the bottom, so a file reads top-down from the headline to the details. Inside a class, public methods before private ones. A function sits above the helpers it calls.
- **Constants:** `UPPER_CASE`, never with a leading `_`, even when only their own file uses them. The `_` prefix is for private functions, classes and objects (`_password_hasher`).
- **Names:** a name says what the thing is or does, clearly enough to understand where it's used without opening its file: `api-unavailable`, not `unavailable`; `browser-fetch.ts`, not `browser.ts`. Use one word per idea across the code, logs and docs.
- **Steps in a function:** a function that does several steps splits them into blocks separated by a blank line, using early returns (or raises) instead of nested or chained conditions. Comment a block or field only to give a reason the code can't show, such as an outside limit or a deliberate order.
- **Helpers:** extract one when two places need it, or when the function is too long to follow without it. Otherwise keep the code inline, so it reads top to bottom.

## Backend conventions

- **By feature:** `app/<feature>/` holds `router.py`, `service.py`, `crud.py`, `models.py`, `schemas.py`, `errors.py`. `crud.py` has the database queries and no business rules; `service.py` has the rules and calls `crud.py`, never SQLAlchemy directly. Other features use a feature through its `service.py`, never its `crud.py` directly, even for a plain read, so the feature's rules (like email normalization) can't be skipped. Shared plumbing with no business logic lives in `app/core/`.
- **Transactions:** only the outermost step of a user action (what a route, job or CLI calls) commits or closes the session. Building blocks take the caller's session and never commit, so services can be combined. Never hold a transaction across slow non-database work; long work runs as a job.
- **Errors:** each feature declares its codes in its own `errors.py` as an `ErrorCode` subclass (`NAME = ("code", http_status, "Default message.")`). Services raise `AppError(code)`, never FastAPI's `HTTPException`. Codes must be unique across features (a test checks).
- **Logging:** `log = structlog.get_logger()`; calls are a fixed `snake_case` event name plus keyword fields: `log.info("login_failed", user_id=42)`. Never log passwords, tokens, cookies, request bodies, emails, or exception messages from validation or database errors.
- **Constants:** annotated `Final` (`MAX_ATTEMPTS_PER_EMAIL: Final = 5`; `Final[dict[str, int]]` when the type needs spelling out), so ty rejects any reassignment. Tests too.
- **Tests:** async (`pytestmark = pytest.mark.anyio`), using the `client` fixture; `tests/` mirrors `app/`.

## Web conventions

- **By feature:** `features/<name>/` holds `api.ts` (its calls, through `apiFetch`), `query-keys.ts`, `hooks.ts` (all its hooks; a long one can move to its own file) and `components/`. Pages in `app/` only compose. A shared component or hook starts in its feature and moves to the root `components/` or `hooks/` once a second feature needs it. One that has nothing to do with its feature, like a form field, goes there from the start. Shared components sit in a folder named after their purpose (`forms/`, `layout/`), never loose in `components/`. Features never import each other. Plumbing with no business rules lives in `lib/`.
- **API calls:** browser code calls the API through `apiFetch`, or `apiSend` when the answer is empty (204), wrapped in TanStack Query. Server components read through `serverFetch`. Never call `fetch` directly or hand-write API types: use the generated schemas from `@/lib/api/generated`.
- **The contract:** after changing a route, model or error code, run `uv run tradechamp export-openapi` in `backend/`, then `bun run api:generate` in `web/`, and commit both. CI fails if either is stale.
- **Error text:** the web writes every user-facing message, mapping `ApiError.code` to its own wording. Never show the backend's `message`.
- **Tests:** in `web/tests/`, mirroring the source, like the backend's `tests/`.
