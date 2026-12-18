# Tradechamp backend

Python API and signal engine for Tradechamp. Built with FastAPI, managed with [uv](https://docs.astral.sh/uv/).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the right Python (3.14) for you.

## Setup

```bash
cd backend
uv sync
```

`uv sync` creates `.venv/` and installs everything in `uv.lock`, including dev tools.

## Run the server

```bash
uv run uvicorn app.main:app --reload
```

- http://localhost:8000/health returns `{"status": "ok"}`
- http://localhost:8000/docs shows interactive API docs

`--reload` restarts the server when you save a file.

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
├── app/            # application code (installed as the `app` package)
│   └── main.py     # FastAPI app and routes
├── tests/          # pytest tests
│   └── conftest.py # shared fixtures, e.g. `client` (FastAPI test client)
├── pyproject.toml  # dependencies and tool settings
└── uv.lock         # exact dependency versions (managed by uv, don't edit)
```

## Adding dependencies

```bash
uv add <package>          # app dependency
uv add --dev <package>    # dev-only tool
```
