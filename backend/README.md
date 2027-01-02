# Tradechamp backend

Python API and signal engine for Tradechamp. Built with FastAPI, managed with [uv](https://docs.astral.sh/uv/).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the right Python (3.14) for you.
- [Docker](https://docs.docker.com/get-started/get-docker/) with Compose, for Postgres and Valkey.

## Setup

```bash
cd backend
uv sync
cp .env.example .env    # required: holds the database URLs (gitignored)
docker compose up -d --wait    # from the repo root: Postgres, Valkey and valkey-test, ready to use
uv run alembic upgrade head
```

`uv sync` creates `.venv/` and installs everything in `uv.lock`, including dev tools.

## Run the server

```bash
uv run uvicorn app.main:create_app --factory --reload --no-access-log
```

- http://localhost:8000/health returns `{"status": "ok", "postgres": "ok", "valkey": "ok"}`, or 503 with `"status": "degraded"` and the unreachable store marked `"down"` (start them with `docker compose up -d` from the repo root)
- http://localhost:8000/docs shows interactive API docs

Flags:
- `--factory` tells Uvicorn to call `create_app()`, which reads the settings when the server starts.
- `--reload` restarts the server when you save a file.
- `--no-access-log` because the app writes its own access line per request, with tracing IDs.

The browser never calls the API directly: Next.js passes its calls on, so the visitor's IP (for the login and signup limits) comes from the `X-Forwarded-For` header.

- Uvicorn believes that header only from this machine, or from the proxies listed in the `FORWARDED_ALLOW_IPS` environment variable (Uvicorn's own, not one of the settings below).
- Locally there is nothing to set: Next.js adds no such header, so every visitor is `127.0.0.1`.
- In deployment, the front door must add the visitor's real IP to the header, and `FORWARDED_ALLOW_IPS` must list exactly the proxies in front of Uvicorn. Neither Next.js nor Uvicorn may be reachable from the internet except through the front door. Otherwise visitors share one limit, or can fake their IP. Don't use `--forwarded-allow-ips`: it overrides the variable.

## Database migrations

Alembic keeps the database's tables in step with the code: each change is one file in `migrations/versions/`, applied in order.

```bash
uv run alembic upgrade head                                  # apply every migration not applied yet
uv run alembic revision --autogenerate -m "add portfolios"   # write a migration from model changes
uv run alembic downgrade -1                                  # undo the last one
```

- Settings are under `[tool.alembic]` in `pyproject.toml`. The database URL comes from `DATABASE_URL`, like the app.
- Tables are SQLAlchemy models in `app/<feature>/models.py`, each also imported in `app/models.py` (Alembic only sees models imported there); `--autogenerate` compares them with the database.
- Constraints and indexes get names from the naming convention in `app/core/db.py` (`users_pkey`, `users_email_key`, `users_role_check`), so don't write full names by hand, and never change the convention. Only a `CheckConstraint` needs a short `name=`: `email_normalized` gives `users_email_normalized_check`.
- New migration files are tidied by ruff automatically.
- The tests run every migration up, down and up again on the test database, check the models match the migrations, and refuse any database but their own folder's on the local compose Postgres (`127.0.0.1:5432`): `tradechamp_test`, or `tradechamp_w2_test` in the worktree `w2`.

Rules for migrations:

- **Read every generated file before applying it.** Autogenerate is a first draft, not a finished migration.
- **Write renames by hand** (`op.alter_column(..., new_column_name=...)`, `op.rename_table(...)`). Autogenerate sees a rename as "drop the old one, add a new one", which deletes the data.
- **Write CHECK constraint changes and data changes by hand.** Autogenerate never detects a changed CHECK, and it can't move data between shapes.

## Database sessions

- **One session per request.** A route takes `DatabaseSession`; its transaction starts at the first query. Anything not committed is rolled back when the request ends.
- **Who commits** is under "Transactions" in `CLAUDE.md`. `sign_up`, `log_in` and `create_admin` are outermost steps, so they commit, once every step has worked. `create_user` and `find_user_by_email` are building blocks, so they never do.
- **Short transactions.** Slow work that isn't Postgres is a password check, an HTTP call or a long computation. The service ends its transaction first, as `log_in` does before checking the password. Postgres ends any transaction left idle for 10 s, so a mistake fails loudly instead of starving the connection pool.
- **Long work runs as a job**, not inside a request: backtests, Binance snapshots, notifications. The request saves what is wanted and answers at once; the CLI or a worker runs the job, which opens its own short sessions.
- **Auth hands routes a value, not a row.** `CurrentUser` is an `AuthenticatedUser`, looked up in its own short session, so the route's session is untouched. Most routes only need `current_user.id`; code that changes the user loads the row through `users/service.py`.

## Settings

Read from environment variables or `backend/.env` (gitignored); see `.env.example`. Settings that differ per environment have no default and must be set: the app refuses to start without them. In deployment they come from the environment, never a file in the repo.

| Setting | Default | What it does |
|---|---|---|
| `WEB_ORIGIN` | required | The web app's address: the only origin the Origin check allows to change anything. Must be exactly `scheme://host[:port]`, no trailing `/` |
| `DATABASE_URL` | required | Postgres, as `postgresql+psycopg://user:password@host:port/database` |
| `VALKEY_URL` | required | Valkey, as `redis://host:port/db` |
| `TEST_DATABASE_URL`, `TEST_VALKEY_URL` | required by the tests | The test database and `valkey-test`; tests never use the two above |
| `LOG_FORMAT` | `text` | `text` (coloured console) or `json` (one object per line) |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `SESSION_COOKIE_SECURE` | `true` | Send the session cookie only over HTTPS. Set `false` locally, where the API runs on plain HTTP |

## Auth

| Endpoint | Does |
|---|---|
| `POST /auth/signup` | Create a viewer account and log in. 409 `email_taken` if the email has an account; 429 `too_many_attempts` after 10 signups per IP in an hour |
| `POST /auth/login` | Log in. 401 `invalid_credentials`; 429 `too_many_attempts` after, in 15 minutes, 20 tries from one IP, 5 for one email from one IP, or 50 for one email from all IPs. A try that succeeds, or fails with 503, doesn't count |
| `POST /auth/logout` | End this browser's session. Works even if it already ended |
| `GET /auth/me` | The logged-in user, or 401 `not_authenticated` |

- The session travels in the `__Host-tradechamp_session` cookie (`Secure`, `HttpOnly`, `SameSite=Lax`, 7 days from login); the `__Host-` prefix stops other subdomains from planting one. With `SESSION_COOKIE_SECURE=false` (local plain HTTP, where browsers refuse that prefix) it is `tradechamp_session`. A user keeps at most 20 sessions: a new login logs out the oldest. Logging in or signing up again ends the browser's previous session. Valkey stores only the token's SHA-256, so a leaked Valkey copy can't be used to log in. Keys: `docs/database.md`.
- A router whose routes all need a login has `dependencies=[Depends(get_current_user)]`, and a route that uses the user takes `CurrentUser`. In a router that also has public routes, each route that needs a login takes `CurrentUser`. Admin routes get a router of their own with `dependencies=[Depends(require_admin)]`, which also checks the login (403 `forbidden` for viewers). All three are in `app/auth/dependencies.py`. `CurrentUser` gives the route an `AuthenticatedUser` (`id`, `email`, `role`): a plain value, not the database row, looked up in a short session of its own. All three mark the response `Cache-Control: no-store`, so it is never cached; a route that returns its own `Response` sets that itself.
- A 429 has a `Retry-After` header: the seconds until trying again can work. If several counters are full, it's the longest wait. The answer never says which one; the `login_blocked` log line does, in `full_counter`.
- If Valkey is down, auth answers 503 `service_unavailable`, never "logged out": the cookie is kept, so the session works again when Valkey is back.
- Passwords are hashed with argon2 in worker threads, at most 5 at once (each takes 64 MiB), so hashing never slows other requests. A request waits at most 5 s for a free slot, then gets 503 `service_unavailable`.

## Admin accounts

Signup only makes viewers. An admin is created on the server, by someone with shell access there:

```bash
uv run tradechamp create-admin you@example.com
```

- It asks for the password twice without showing it (same 12 to 128 character rule as signup), then prints the new admin's id. It needs a terminal: it never reads a password from a pipe.
- It refuses an email that already has an account, whatever its role: it never promotes an existing account, since anyone could have signed up with that email first.
- It uses the server's settings and `DATABASE_URL`; run the migrations first. Exit codes: `0` created, `1` email taken or a database problem, `2` bad email or password, `130` Ctrl+C.
- `uv run tradechamp --help` lists the commands. They live in `app/cli/`, one module per command, listed in `app/cli/main.py`.

## Price history

Candles come from Binance. The worker loads up to 5 years of 1-minute candles for each new coin, and saves every coin's new candles once a minute. It is a process of its own, next to the server:

```bash
uv run tradechamp run-candle-worker
```

- It runs until you stop it (Ctrl+C), which is safe at any moment: the next start continues after the newest saved candle.
- It updates every active coin at the start and 2 seconds after each minute. A coin that was just added starts then too, so within about a minute.
- New coins load at the same time, and share how fast Binance may be asked. One full load takes about 11 minutes and 330 MB. Ten together are all done after about ten times that. Coins that already caught up are still updated every minute.
- The chart shows a coin once it is ready: it has every candle up to the newest one. That doesn't mean its newest candle is recent.
- A candle is saved once it ended 60 seconds ago by Binance's clock, since Binance can still change it just after its end.
- Only coins with the status `TRADING` on Binance load. If one stops trading, its saved candles stay.
- If something goes wrong with a coin, it is logged and noted in `load_problem`, and tried again the next minute. The other coins go on. If Binance itself doesn't answer, that is only logged: nothing new is known about the coins, and once their newest candles are too old, the watchlist says "Behind".
- The same process runs the price feed: it follows every trading coin on Binance's websocket, and sends each one's last 15 minutes through Valkey to the API, which passes them on to open charts. Live prices are never saved. Without the worker, charts say "Not live."
- Run one worker, and in only one folder at a time: two save nothing wrong, but share Binance's request limit without knowing it. So only that folder's charts are live.
- In production it needs a host that keeps it running and starts it again after a crash. In a container, it needs an init process (Docker's `init: true`) to notice the signal to stop.
- Two routes read the candles, both only for logged-in users: `GET /chart/instruments` lists the ready coins with their latest price, and `GET /chart/instruments/{instrument_id}/candles` gives up to 1000 candles in any timeframe. The websocket `/chart/live` tells an open chart what changes: the coin list, and the price of the coin it follows.
- An admin decides which coins it follows, with the four routes under `/watchlist`. Removing a coin only stops its updates: its candles stay, and adding it again continues from them.

The saved candles of an instrument are always one unbroken stretch, except for minutes Binance itself is missing. The worker relies on that: it only looks at the newest one to know what is left. So any other code that saves candles must keep it.

## The API schema (`openapi.json`)

`backend/openapi.json` is the API's OpenAPI schema, committed so the web can generate its types from it. After changing a route, a request or response model, or an error code, export it again and commit it with the change:

```bash
uv run tradechamp export-openapi    # writes openapi.json here; --output PATH writes elsewhere
```

- It needs no `.env` and no running database: it builds the app without starting it.
- CI exports it again and fails if the committed file differs, so the web's types never drift from the API.
- Operations are named `<tag>-<function>` (`auth-signup`), which the web's generated names follow. A new router needs `tags=[...]`.

## Errors and logging

- Every error has one shape: `{"error": {"code", "message", "request_id", "correlation_id"}}`, plus `fields` for validation errors. The message always comes from the error code. `/docs` lists each route's error statuses with this shape (`documented_errors` in `app/core/errors/response.py`), plus the 400, 413 and 500 any route can give, and `code` lists every error code.
- Request bodies over 64 KiB are refused with 413 before they are parsed. That one answer is Starlette's plain text, not the error shape, and the schema documents it so.
- Every response has `X-Request-ID` and `X-Correlation-ID` headers. The same IDs appear on every log line of that request, so an error can be found in the logs.
- Every request except `GET`, `HEAD` and `OPTIONS` needs an `Origin` header equal to `WEB_ORIGIN`. With curl: `-H "Origin: http://localhost:3000"`, or in a worktree its own web address, such as `http://w2.localhost:3002`.
- A 503 from Postgres logs `store_unavailable` with its `exception_type`: `OperationalError` means Postgres couldn't be reached; `TimeoutError` means every pooled connection stayed busy for 5 s, so look for slow requests or connections held too long, not at Postgres. Any other Postgres error is a bug: 500, logged as `unhandled_exception` with its `sqlstate`.
- Logs never hold exception messages, request bodies or raw paths: exceptions are logged by type, the types of their causes and stack frames (plus the `sqlstate` code for a Postgres error, such as `40P01` for a deadlock), and the access line logs the route template (`/users/{user_id}`).

## Checks

```bash
scripts/check.sh           # all four below at once; shows what failed, and exits 1 if anything did
uv run ruff check          # lint: likely bugs and style issues
uv run ruff format         # format code (add --check to only verify)
uv run ty check            # type check
uv run pytest              # tests, with branch coverage of app/ (fails below 95%)
```

`pytest` lists the lines no test runs, and any warning fails its test, so a deprecation shows up when a library is upgraded.

GitHub Actions runs the same four checks on every push to `master` and on every pull request that changes `backend/`, `compose.yaml` or the workflow itself: the `backend` job in `.github/workflows/ci.yml`. It starts Postgres and valkey-test with `docker compose`, the same as local development. The checks are separate steps there, so GitHub shows which one failed; a new one goes there and in `scripts/check.sh`.

The end-to-end tests run this backend too, with their own database (`tradechamp_e2e`) and Valkey database 1 on `valkey-test`; pytest uses `tradechamp_test` and Valkey database 0 (in a worktree, its own), so neither wipes the other. `tests/e2e/reset.py` empties theirs before each run. How to run them: `web/README.md`.

## Layout

```
backend/
├── app/                # application code (installed as the `app` package)
│   ├── main.py         # `create_app()`: the FastAPI app wrapped in tracing
│   ├── models.py       # imports every table model, so Alembic sees them
│   ├── cli/            # the `tradechamp` command, one module per command: `create-admin`, `export-openapi`, `run-candle-worker`
│   ├── core/           # shared plumbing: settings, Postgres and Valkey, times, errors, logging, middleware
│   ├── auth/           # signup, login, sessions, rate limit; Lua scripts in auth/lua/
│   ├── candles/        # the saved 1-minute candles: saving them, reading them in any timeframe
│   ├── chart/          # the routes of the chart page: the ready coins and their candles
│   ├── health/         # /health: checks Postgres and Valkey
│   ├── instruments/    # the coins we follow: the watchlist's routes, and the worker that loads their candles from Binance
│   └── users/          # the users table, its queries (crud.py), and creating and finding users
├── migrations/         # Alembic: `env.py`, and `versions/` with one file per database change
├── openapi.json        # the API's schema, written by `export-openapi`; the web generates its types from it
├── scripts/            # check.sh: every check in one command
├── tests/              # pytest tests, mirroring app/
│   ├── conftest.py     # fixtures: `client` (async HTTP client), the test database and Valkey
│   ├── architecture/   # rules about the code itself, such as imports, database use and logins
│   ├── e2e/            # reset.py: empties the browser tests' stores and adds their account and a coin with candles
│   ├── migrations/     # migrations run up and down, and match the models
│   └── support/        # shared test values and assertions, and routes only the tests have
├── pyproject.toml      # dependencies and tool settings
└── uv.lock             # exact dependency versions (managed by uv, don't edit)
```

## Adding dependencies

```bash
uv add <package>          # app dependency
uv add --dev <package>    # dev-only tool
```
