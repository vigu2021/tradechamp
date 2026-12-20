# Tradechamp web

Next.js frontend for Tradechamp. All business logic lives in the FastAPI backend; this app only renders the UI.

## Prerequisites

- [Bun](https://bun.sh) for installing packages and running scripts.
- Node.js 24.24.0, pinned in `.nvmrc`. With nvm: `nvm install` then `nvm use` inside `web/` (both read `.nvmrc`).

## Setup

```bash
cd web
nvm use
bun install
```

## Run

Start the backend first (see `../backend/README.md`), then:

```bash
bun run dev
```

http://localhost:3000 shows "API: ok" when the backend is reachable, "API: down" when not.

## Talking to the backend

The browser calls `/api/...` on this app, and `next.config.ts` forwards it to the backend at `BACKEND_URL`:

```
/api/health  ->  http://127.0.0.1:8000/health
```

Because the browser only ever talks to one address, there is no CORS setup and cookies work.

- `bun run dev` reads `BACKEND_URL` from `.env.development` (committed: it holds no secrets). It's `127.0.0.1`, not `localhost`, because Uvicorn listens on IPv4 only.
- Every other Next.js command (`build`, `start`, and `typecheck`, which runs `next typegen`) needs `BACKEND_URL` set, and stops with "BACKEND_URL is required" without it. The rewrite is fixed when the app is built, so a build must never fall back to a local address by accident. Locally: `BACKEND_URL=http://127.0.0.1:8000 bun run typecheck`.

All browser calls go through `apiFetch` in `lib/api/fetcher.ts`. It adds a correlation ID and a 10 s timeout, and every failure becomes one of two errors from `lib/api/errors.ts`:

- `ApiError`: the backend answered with its error schema (`code`, `message`, tracing IDs, `fields`). A real answer, such as `email_taken`. The page shows its own text for each `code`, never the backend's `message`.
- `ApiUnavailableError`: no usable answer. A network error, a timeout, or a body without the error shape, such as the rewrite's plain-text 500 when the backend is down.

## API types

The API's types and Zod schemas (requests, responses and error codes) are generated from the backend's schema, `../backend/openapi.json`, into `lib/api/generated/` by [Orval](https://orval.dev) (`orval.config.ts`): one folder per backend router tag (`auth/`, `health/`), and the models every feature shares, such as `ErrorBody`, at the root. Each file holds a Zod schema and its type under the same name (`ErrorBody`). Import them from `@/lib/api/generated`, and never edit them by hand.

The web trusts no answer it can't check: `apiFetch` checks every error answer against the generated `ErrorBody`. A backend out of step with this build, such as one sending a code this build doesn't know, fails that check and comes back as `ApiUnavailableError`, with Zod's explanation as its `cause`. The fix is to regenerate and redeploy the web. After the backend's schema changes (`uv run tradechamp export-openapi` in `backend/`):

```bash
bun run api:generate
```

Commit the result with the change. CI regenerates them and fails if the committed files differ.

## Checks

```bash
bun run lint        # Biome: lint + format check (bun run format to fix formatting)
bun run typecheck   # TypeScript 7 (needs BACKEND_URL)
bun run test        # Vitest
bun run build       # production build (needs BACKEND_URL)
```

GitHub Actions runs the same checks, plus "are the generated API types current?" and "does a build without `BACKEND_URL` fail?", on every push to `master` and on every pull request that changes `web/` or `backend/openapi.json`: `.github/workflows/web.yml`, with Node from `.nvmrc` and Bun from `packageManager`. The check required for merging is `web-required`: it always runs, and passes only if the checks passed, or were skipped because the pull request doesn't touch the web app.

## Layout

```
web/
├── app/              # Next.js App Router: layout, pages, global CSS
├── components/       # React components
├── tests/            # every test, mirroring the folders above (tests/lib/api/fetcher.test.ts)
├── lib/api/          # apiFetch, its errors, and the generated API types and schemas (generated/)
├── next.config.ts    # /api rewrite to BACKEND_URL
├── .env.development  # BACKEND_URL for `bun run dev`
├── orval.config.ts   # how the API types are generated
├── biome.json        # lint + format rules
├── vitest.config.mts # test setup (jsdom)
├── package.json      # dependencies and scripts
└── bun.lock          # exact dependency versions (managed by Bun, don't edit)
```

## Adding dependencies

```bash
bun add <package>       # app dependency
bun add -d <package>    # dev-only tool
```
