# Tradechamp backend

Python API and signal engine for Tradechamp. Built with FastAPI, managed with [uv](https://docs.astral.sh/uv/).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the right Python (3.14) for you.

## Setup

```bash
cd backend
uv sync
cp .env.example .env    # optional: every setting has a local default
```

`uv sync` creates `.venv/` and installs everything in `uv.lock`, including dev tools.

## Run the server

```bash
uv run uvicorn app.main:app --reload --no-proxy-headers --no-access-log
```

- http://localhost:8000/health returns `{"status": "ok"}`
- http://localhost:8000/docs shows interactive API docs

Flags:
- `--reload` restarts the server when you save a file.
- `--no-proxy-headers` stops a client from faking its IP with `X-Forwarded-For` (in deployment, only the front door is trusted).
- `--no-access-log` because the app writes its own access line per request, with tracing IDs.

## Settings

Read from environment variables or `backend/.env` (gitignored); see `.env.example`.

| Setting | Default | What it does |
|---|---|---|
| `WEB_ORIGIN` | `http://localhost:3000` | The web app's address: the only origin allowed by CORS and the Origin check. Must be exactly `scheme://host[:port]`, no trailing `/` |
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
│   └── health/         # /health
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
