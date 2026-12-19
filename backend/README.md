# Tradechamp backend

Python API and signal engine for Tradechamp. Built with FastAPI, managed with [uv](https://docs.astral.sh/uv/).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the right Python (3.14) for you.

## Setup

```bash
cd backend
uv sync
cp .env.example .env    # required: holds the database URLs (gitignored)
```

`uv sync` creates `.venv/` and installs everything in `uv.lock`, including dev tools.

## Run the server

```bash
uv run uvicorn app.main:create_app --factory --reload --no-proxy-headers --no-access-log
```

- http://localhost:8000/health returns `{"status": "ok", "postgres": "ok", "valkey": "ok"}`, or 503 with `"status": "degraded"` and the unreachable store marked `"down"` (start them with `docker compose up -d` from the repo root)
- http://localhost:8000/docs shows interactive API docs

Flags:
- `--factory` tells Uvicorn to call `create_app()`, which reads the settings when the server starts.
- `--reload` restarts the server when you save a file.
- `--no-proxy-headers` stops a client from faking its IP with `X-Forwarded-For` (in deployment, only the front door is trusted).
- `--no-access-log` because the app writes its own access line per request, with tracing IDs.

## Settings

Read from environment variables or `backend/.env` (gitignored); see `.env.example`. Settings that differ per environment have no default and must be set: the app refuses to start without them. In deployment they come from the environment, never a file in the repo.

| Setting | Default | What it does |
|---|---|---|
| `WEB_ORIGIN` | required | The web app's address: the only origin allowed by CORS and the Origin check. Must be exactly `scheme://host[:port]`, no trailing `/` |
| `DATABASE_URL` | required | Postgres, as `postgresql+psycopg://user:password@host:port/database` |
| `VALKEY_URL` | required | Valkey, as `redis://host:port/db` |
| `TEST_DATABASE_URL`, `TEST_VALKEY_URL` | required by the tests | The test database and `valkey-test`; tests never use the two above |
| `LOG_FORMAT` | `text` | `text` (coloured console) or `json` (one object per line) |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |

## Errors and logging

- Every error has one shape: `{"error": {"code", "message", "request_id", "correlation_id"}}`, plus `fields` for validation errors. The message always comes from the error code.
- Every response has `X-Request-ID` and `X-Correlation-ID` headers, CORS preflights included. The same IDs appear on every log line of that request, so an error can be found in the logs.
- Every request except `GET`, `HEAD` and `OPTIONS` needs an `Origin` header equal to `WEB_ORIGIN`. With curl: `-H "Origin: http://localhost:3000"`.
- Logs never hold exception messages, request bodies or raw paths: exceptions are logged by type and stack frames, and the access line logs the route template (`/users/{user_id}`).

## Checks

```bash
uv run ruff check          # lint: likely bugs and style issues
uv run ruff format         # format code (add --check to only verify)
uv run ty check            # type check
uv run pytest              # tests
```

## Layout

```
backend/
├── app/                # application code (installed as the `app` package)
│   ├── main.py         # `api` (FastAPI + Origin check) and `app` (api wrapped in CORS, then tracing)
│   ├── core/           # shared plumbing: settings, errors, logging, middleware
│   └── health/         # /health: checks Postgres and Valkey
├── tests/              # pytest tests, mirroring app/
│   ├── conftest.py     # fixtures: `client` (async HTTP client), test-only routes
│   └── helpers.py      # shared test values and assertions
├── pyproject.toml      # dependencies and tool settings
└── uv.lock             # exact dependency versions (managed by uv, don't edit)
```

## Adding dependencies

```bash
uv add <package>          # app dependency
uv add --dev <package>    # dev-only tool
```
