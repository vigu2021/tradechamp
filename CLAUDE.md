# Tradechamp

Signal generator + portfolio tracker. Big picture: `docs/specs/2026-12-18-tradechamp-v1.md`.

## Working rules

- Work one task at a time, chosen by the owner.
- For each task, write a spec (`docs/specs/<date>-<task>.md`) and get the owner's OK before coding. Specs and plans stay local: they are gitignored.
- Write a plan (`docs/plans/<date>-<task>.md`) only for big tasks: many files, several sessions, or a tricky order of steps. For small tasks, list the planned commits in chat instead.
- The owner is learning the codebase: explain what each task builds and why, in plain words.
- Do things properly, the way an experienced engineer would for a project that will grow: use the established pattern for the job, not a shortcut that only works for today (for example, skip CI jobs per folder with a changes job, rather than running everything or filtering whole workflows). If a proper version is worth deferring, say so in one line and let the owner decide.
- Size commits by judgment: a small task is usually one commit. Don't show tiny intermediate steps, but keep each review small: as a guideline, about 8 files of app code per commit (tests don't count; the owner skims them). Split a clearly bigger change, or check with the owner first.
- Each task gets a GitHub issue and its own branch, `<issue number>-<short-slug>`, cut from an up-to-date `master`. Never commit to `master` directly.
- Every issue has a type (Feature: new behaviour; Bug: something broken; Task: chores, upgrades, docs), area labels (`backend`, `web`, `infra`; `documentation` for doc-only work) and a milestone. Milestones follow the v1 spec's big steps (Foundation, then Signals, Portfolio, Deployment), each created when its work starts. The pull request gets the same labels and milestone.
- Before each commit, tell the owner the change is ready to review; they review it themselves in GitHub Desktop. Never open the diff pane for them. Commit only after they approve.
- When the branch is done, push it and open a pull request that says `Closes #<issue>`. The owner merges it on GitHub.
- Don't start the next task until the owner says so.

## Code conventions (backend and web)

- **Newspaper order:** in every file, public things on top and private helpers (`_name`) at the bottom, so a file reads top-down from the headline to the details. Inside a class, public methods before private ones. A function sits above the helpers it calls.
- **Constants:** `UPPER_CASE`, never with a leading `_`, even when only their own file uses them. The `_` prefix is for private functions, classes and objects (`_password_hasher`).
- **Steps in a function:** a function that does several steps splits them into blocks separated by a blank line, using early returns (or raises) instead of nested or chained conditions. A block gets a one-line comment on top saying what case or step it handles, unless its code already says that plainly.

## Backend conventions

- **By feature:** `app/<feature>/` holds `router.py`, `service.py`, `crud.py`, `models.py`, `schemas.py`, `errors.py`. `crud.py` has the database queries and no business rules; `service.py` has the rules and calls `crud.py`, never SQLAlchemy directly. Other features use a feature through its `service.py`, never its `crud.py` directly, even for a plain read, so the feature's rules (like email normalization) can't be skipped. Shared plumbing with no business logic lives in `app/core/`.
- **Transactions:** only the outermost step of a user action (what a route, job or CLI calls) commits or closes the session. Building blocks take the caller's session and never commit, so services can be combined. Never hold a transaction across slow non-database work; long work runs as a job.
- **Errors:** each feature declares its codes in its own `errors.py` as an `ErrorCode` subclass (`NAME = ("code", http_status, "Default message.")`). Services raise `AppError(code)`, never FastAPI's `HTTPException`. Codes must be unique across features (a test checks).
- **Logging:** `log = structlog.get_logger()`; calls are a fixed `snake_case` event name plus keyword fields: `log.info("login_failed", user_id=42)`. Never log passwords, tokens, cookies, request bodies, emails, or exception messages from validation or database errors.
- **Constants:** annotated `Final` (`MAX_ATTEMPTS_PER_EMAIL: Final = 5`; `Final[dict[str, int]]` when the type needs spelling out), so ty rejects any reassignment. Tests too.
- **Tests:** async (`pytestmark = pytest.mark.anyio`), using the `client` fixture; `tests/` mirrors `app/`.
