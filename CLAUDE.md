# Tradechamp

Signal generator + portfolio tracker. Big picture: `docs/specs/2026-12-18-tradechamp-v1.md`.

## Working rules

- Work one task at a time, chosen by the owner.
- For each task, write a spec (`docs/specs/<date>-<task>.md`) and get the owner's OK before coding. Specs and plans stay local: they are gitignored.
- Write a plan (`docs/plans/<date>-<task>.md`) only for big tasks: many files, several sessions, or a tricky order of steps. For small tasks, list the planned commits in chat instead.
- The owner is learning the codebase: explain what each task builds and why, in plain words.
- Size commits by judgment: a small task is usually one commit. Don't show tiny intermediate steps, but keep each review small: if a change would touch more than about 8 files, split it into smaller commits, or check with the owner before writing it.
- Before each commit, tell the owner the change is ready to review; they review it themselves in GitHub Desktop. Never open the diff pane for them. Commit only after they approve.
- Don't start the next task until the owner says so.

## Code conventions (backend and web)

- **Newspaper order:** in every file, public things on top and private helpers (`_name`) at the bottom, so a file reads top-down from the headline to the details. Inside a class, public methods before private ones. A function sits above the helpers it calls.

## Backend conventions

- **By feature:** `app/<feature>/` holds `router.py`, `service.py`, `models.py`, `schemas.py`, `errors.py`. Shared plumbing with no business logic lives in `app/core/`.
- **Errors:** each feature declares its codes in its own `errors.py` as an `ErrorCode` subclass (`NAME = ("code", http_status, "Default message.")`). Services raise `AppError(code)`, never FastAPI's `HTTPException`. Codes must be unique across features (a test checks).
- **Logging:** `log = structlog.get_logger()`; calls are a fixed `snake_case` event name plus keyword fields: `log.info("login_failed", user_id=42)`. Never log passwords, tokens, cookies, request bodies, emails, or exception messages from validation or database errors.
- **Tests:** async (`pytestmark = pytest.mark.anyio`), using the `client` fixture; `tests/` mirrors `app/`.
