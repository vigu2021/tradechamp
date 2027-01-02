# Tradechamp

A signal generator and portfolio tracker for crypto trading on Binance, for a small group of users. Strategies watch the market and post signals (entry, stop, target); each signal is scored as it plays out, and users see their own portfolios through read-only API keys. **Tradechamp never places orders.**

Status: early. The foundation, accounts (signup, login, sessions, an admin command) and loading price history from Binance are built. A chart page and live candles come next, then signals, backtests and portfolios.

## Layout

```
tradechamp/
├── backend/       # FastAPI API: Python 3.14, Postgres, Valkey (see backend/README.md)
├── web/           # Next.js web app: Bun, TypeScript (see web/README.md)
├── docs/          # decisions.md: what is settled, and why; database.md: tables, Valkey keys and data rules; planning.md: handing out tasks; reviewing.md: what each kind of review looks for
├── scripts/       # worktree.sh: extra working folders, each with its own databases and ports
├── compose.yaml   # local Postgres, Valkey and valkey-test (used by CI too)
└── .github/       # the CI workflow
```

## Quick start

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose, [uv](https://docs.astral.sh/uv/getting-started/installation/), [Bun](https://bun.sh) and Node.js (the version in `web/.nvmrc`).

```bash
docker compose up -d --wait    # Postgres, Valkey and valkey-test, ready to use
```

Then follow `backend/README.md` to run the API on http://localhost:8000, and `web/README.md` to run the web app on http://localhost:3000.

## Working on several branches at once

```bash
scripts/worktree.sh new 42-short-slug docs/specs/my-spec.md    # the spec is optional
scripts/worktree.sh remove w2                                  # after its pull request is merged
```

`new` makes another folder, `.claude/worktrees/w2`, `w3` or `w4`, with the branch cut from `master`, everything installed, and the databases migrated. The compose services must be running. The number decides the rest:

| | Main folder | `w2` | `w3` | `w4` |
|---|---|---|---|---|
| Web app | http://localhost:3000 | http://w2.localhost:3002 | http://w3.localhost:3003 | http://w4.localhost:3004 |
| API port | 8000 | 8002 | 8003 | 8004 |
| Databases | `tradechamp`, `tradechamp_test` | `tradechamp_w2`, `tradechamp_w2_test` | `tradechamp_w3`, `tradechamp_w3_test` | `tradechamp_w4`, `tradechamp_w4_test` |
| Valkey database | 0 | 2 | 3 | 4 |

- The backend tests refuse any store that isn't their own folder's, so test runs in different folders can't touch each other's data.
- End-to-end tests run in the main folder and in CI, not in a worktree.
- To start the app by hand in `w2`, add the port: `--port 8002` for Uvicorn, `bun run dev --port 3002` for the web app.
- `remove` deletes the folder, its databases and its Valkey data, and keeps the branch. It refuses while the app runs, or if there is uncommitted work or a spec or plan that the main folder doesn't have or that differs from its copy.

## Checks and CI

Each part has its own checks: lint, format, types and tests for the backend (with a coverage floor), and lint, types, tests and a production build for the web app. The commands are in each README.

End-to-end tests then try the whole app in a real browser, with stores of their own: `bun run e2e` in `web/` (see `web/README.md`).

GitHub Actions runs a part's checks on every pull request that touches it, the end-to-end tests when either part changed, and everything on every push to `master` (`.github/workflows/ci.yml`). Merging needs `ci-required`, which passes only if each of them passed, or was skipped because nothing relevant changed.

## Operations

- **Restoring or recreating Postgres:** also flush Valkey's login sessions (`session:*` and `user:*:sessions` keys). A session names its user by numeric ID, so a session that outlived its database could otherwise point at whichever account gets that ID next.
