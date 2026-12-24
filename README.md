# Tradechamp

A signal generator and portfolio tracker for crypto trading on Binance, for a small group of users. Strategies watch the market and post signals (entry, stop, target); each signal is scored as it plays out, and users see their own portfolios through read-only API keys. **Tradechamp never places orders.**

Status: early. The foundation and accounts (signup, login, sessions, an admin command) are built; signals, backtests and portfolios come next.

## Layout

```
tradechamp/
├── backend/       # FastAPI API: Python 3.14, Postgres, Valkey (see backend/README.md)
├── web/           # Next.js web app: Bun, TypeScript (see web/README.md)
├── docs/          # database.md: tables, Valkey keys and data rules
├── compose.yaml   # local Postgres, Valkey and valkey-test (used by CI too)
└── .github/       # the CI workflow
```

## Quick start

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose, [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Bun](https://bun.sh).

```bash
docker compose up -d --wait    # Postgres, Valkey and valkey-test, ready to use
```

Then follow `backend/README.md` to run the API on http://localhost:8000, and `web/README.md` to run the web app on http://localhost:3000.

## Checks and CI

Each part has its own checks: lint, format, types and tests for the backend (with a coverage floor), and lint, types, tests and a production build for the web app. The commands are in each README.

End-to-end tests then try the whole app in a real browser, with stores of their own: `bun run e2e` in `web/` (see `web/README.md`).

GitHub Actions runs a part's checks on every pull request that touches it, the end-to-end tests when either part changed, and everything on every push to `master` (`.github/workflows/ci.yml`). Merging needs `ci-required`, which passes only if each of them passed, or was skipped because nothing relevant changed.

## Operations

- **Restoring or recreating Postgres:** also flush Valkey's login sessions (`session:*` and `user:*:sessions` keys). A session names its user by numeric ID, so a session that outlived its database could otherwise point at whichever account gets that ID next.
