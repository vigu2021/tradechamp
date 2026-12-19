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

The browser calls `/api/...` on this app, and `next.config.ts` forwards it to the backend:

```
/api/health  ->  http://localhost:8000/health
```

Set `BACKEND_URL` to point somewhere else. Because the browser only ever talks to one address, there is no CORS setup and cookies work.

## Checks

```bash
bun run lint        # Biome: lint + format check (bun run format to fix formatting)
bun run typecheck   # TypeScript 7
bun run test        # Vitest
bun run build       # production build
```

GitHub Actions runs the same checks on every push to `master` and on every pull request that changes `web/`: `.github/workflows/web.yml`, with Node from `.nvmrc` and Bun from `packageManager`. The check required for merging is `web-required`: it always runs, and passes only if the checks passed, or were skipped because the pull request doesn't touch the web app.

## Layout

```
web/
├── app/              # Next.js App Router: layout, pages, global CSS
├── components/       # React components, tests next to them (*.test.tsx)
├── next.config.ts    # /api rewrite to the backend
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
