# Backend conventions

The commands for running, testing and migrating are in `README.md`. `scripts/check.sh` runs every check: use it instead of piping the commands into `tail` or `grep`, which hides a failure.

`tests/architecture/` and ruff check the rules a tool can check. If one stops you, change the code, never the check; if the rule itself seems wrong, ask the owner.

- **By feature:** `app/<feature>/` holds `router.py`, `service.py`, `jobs.py`, `crud.py`, `models.py`, `schemas.py`, `types.py`, `errors.py`, or the ones it needs. `crud.py` has the database queries and no business rules; `service.py` has the rules and calls `crud.py`; `jobs.py` has long work that runs outside a request and opens its own sessions. `schemas.py` has the Pydantic models of what goes over HTTP, and `types.py` the dataclasses and enums that several of the feature's files need. One that belongs to a single file stays in that file. `service.py` and `jobs.py` may use the type of a SQLAlchemy session and catch SQLAlchemy's exceptions, but only `crud.py` (and `app/core/`, for its own checks) builds or runs queries. Shared plumbing with no business logic lives in `app/core/`.
- **Queries:** a `crud.py` function runs one query and is named after it, with `_unless_...` when it may insert nothing. A test checks the names.
- **Times:** a function, dataclass or column that needs a time uses `UtcDateTime` (`app/core/time.py`), made with `to_utc`, so ty refuses one that was never checked. Only `to_utc` changes a time zone, since ty wouldn't notice. Pydantic doesn't check it: a route takes `AwareDatetime` and passes it through `to_utc`.
- **Imports only go down,** and one feature enters another through its service, so the feature's rules (like email normalization) can't be skipped. A test checks this table:

  | File | May import, from any feature | Only from its own feature |
  |---|---|---|
  | `router.py` | `service`, `dependencies`, `types`, `models`, `errors` | `schemas` |
  | `dependencies.py` | `service`, `dependencies`, `types`, `models`, `errors` | helpers |
  | `jobs.py` | `service`, `types`, `models`, `errors` | `crud`, helpers |
  | `service.py` | `service`, `types`, `models`, `errors` | `crud`, helpers |
  | a helper: any other file, such as `auth/passwords.py` | `types`, `models`, `errors` | helpers |
  | `crud.py` | `types`, `models` | helpers |
  | `schemas.py`, `models.py`, `types.py` | `types`, `models` | |
  | `errors.py` | nothing | |

  Every file may import `app/core/`, which never imports a feature, except `errors/codes.py`, which finds every `errors.py` by itself. Only `main.py` imports routers, `app/models.py` imports every feature's `models`, and only the CLI imports `main.py`. The CLI may also import any feature's `service`, `jobs`, `schemas`, `types`, `models` and `errors`.
- **When an import is refused:** a service gets what it needs from the web request as a plain value (`user_id=current_user.id`). Work for another feature's job is saved in the database, and the CLI or a worker runs the job. Instead of another feature's `schemas`, use its `types` or `models`.
- **No circles between features:** a test refuses two features that import each other, directly or through others. `auth` uses `users`, so routes about the user's own account live in `auth`.
- **Queries across features:** `crud.py` may import another feature's `models.py` for read-only queries about its own feature's rows, including joins and subqueries. Reading only the other feature's rows, and every write to them, goes through that feature's service. Such a query skips the other feature's rules, so pass it values that are already normalized.
- **Login:** every route takes `CurrentUser` or `AdminUser`. A public one goes in `PUBLIC_ROUTES` in `tests/architecture/test_login_required.py`, and only the owner decides that. Rows owned by a user are only loaded through their owner, with a test that another user's ID is not found.
- **Tables:** before adding or changing one, read the conventions in `docs/database.md` (and update its diagram) and the migration rules in `README.md`.
- **Transactions:** only the outermost step of a user action (what a route, job or CLI calls) commits, rolls back or closes the session. Building blocks take the caller's session and never commit, so services can be combined; a test refuses one that commits and is used by another feature. Never hold a transaction across slow non-database work; long work runs as a job.
- **Errors:** each feature declares its codes in its own `errors.py` as an `ErrorCode` subclass (`NAME = ("code", http_status, "Default message.")`). Services raise `AppError(code)`, never FastAPI's `HTTPException`. Codes must be unique across features (a test checks), and the web never learns about one declared anywhere else.
- **Logging:** `log = structlog.get_logger()`; calls are a fixed `snake_case` event name plus keyword fields: `log.info("login_failed", user_id=42)`. Never log passwords, tokens, cookies, request bodies, emails, or an exception's text: pass `exc_info=error`, which logs only its type and where it happened. `core/logging.py` hides fields with a private name, but can't recognise private data under another name, inside a text (a URL with a token), or in a library's own log lines: HTTP clients log full URLs, so set their logger to `WARNING`. Its word for a coin is `symbol` or `asset`, since a field named `token` is hidden.
- **Constants:** annotated `Final` (`MAX_ATTEMPTS_PER_EMAIL: Final = 5`; `Final[dict[str, int]]` when the type needs spelling out), so ty rejects any reassignment. Tests too.
- **Tests:** `tests/` mirrors `app/`. Four folders have no twin there: `architecture/` (rules about the code itself, one file per topic in `rules/`, with its examples in `test_<topic>.py`), `migrations/`, `e2e/` (resets the browser tests' stores) and `support/` (what several features' tests share). Only `conftest.py` and `test_main.py` sit loose at the top. Async tests use `pytestmark = pytest.mark.anyio`, and tests of routes use the `client` fixture. A test that needs neither is a plain function.
- **Adding a check:** use Ruff or ty if they already have the rule. Otherwise add a function to its topic's file in `tests/architecture/rules/`, with an error message that says what to do instead, and add examples it must catch and examples it must allow to `test_<topic>.py`. A new topic's rule is also listed in `broken_rules.py`. Only for a mistake that is easy to make and hard to notice, and the spec names it, so the owner's OK on the spec covers it. If you think of one while building, ask the owner.
