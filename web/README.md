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

Open http://localhost:3000. That is the public landing page; sign up at `/signup` the first time, and you land on `/home`. Use `localhost`, not `127.0.0.1`: the backend only accepts logins from the exact address in its `WEB_ORIGIN`.

## Talking to the backend

The browser calls `/api/...` on this app, and `next.config.ts` forwards it to the backend at `BACKEND_URL`:

```
/api/auth/login  ->  http://127.0.0.1:8000/auth/login
```

Because the browser only ever talks to one address, there is no CORS setup and cookies work.

- `bun run dev` reads `BACKEND_URL` from `.env.development` (committed: it holds no secrets). It's `127.0.0.1`, not `localhost`, because Uvicorn listens on IPv4 only. In a worktree, `.env.development.local` replaces it, and the web app has its own address: see "Working on several branches at once" in `../README.md`.
- Every other Next.js command (`build`, `start`, and `typecheck`, which runs `next typegen`) needs `BACKEND_URL` set, and stops with "BACKEND_URL is required" without it. The rewrite is fixed when the app is built, so a build must never fall back to a local address by accident. Locally: `BACKEND_URL=http://127.0.0.1:8000 bun run typecheck`.

Which function to call depends on where the code runs:

| Function | Runs in | Use it for |
|---|---|---|
| `apiFetch` (`lib/api/browser-fetch.ts`) | the browser | calls that answer with JSON |
| `apiSend` (`lib/api/browser-fetch.ts`) | the browser | calls that answer 204 with no body, such as logout. Any other answer is a failure |
| `serverFetch` (`lib/api/server-fetch.ts`) | the web server, while it renders a page | reading data as the visitor: it calls `BACKEND_URL` directly, sends their cookies along and never caches the answer |

`serverFetch` doesn't send the visitor's IP, so login and signup, which are limited by IP, are only ever called from the browser. Importing `server-fetch.ts` into browser code fails the build.

All three share `lib/api/request.ts`: a correlation ID, a 10 s timeout, and every failure, except a call the page cancelled itself, becomes one of two errors from `lib/api/errors.ts`:

- `ApiError`: the backend answered with its error schema. It holds the `code`, the tracing IDs, the names of the refused `fields`, and `retryAfterSeconds` when the backend says how long to wait. A real answer, such as `email_taken`. The page shows its own text for each `code`: the backend's texts are left out.
- `ApiUnavailableError`: no usable answer. A network error, a timeout, or a body without the error shape, such as the rewrite's plain-text 500 when the backend is down.

## Login and protected pages

Every page is protected unless it's listed as public. Three checks, each stricter than the last:

1. `proxy.ts` sends a visitor with no session cookie to `/login`. It's quick, but a made-up cookie passes it.
2. The page calls `requireUser()` (`features/auth/current-user.ts`), which asks the backend whose cookie it is.
3. The backend checks the cookie again on every call.

**A new protected page** goes in `app/(protected)/` and starts with `await requireUser()`, which also returns the user (see the home page). A test refuses a page in this folder that doesn't. Beside it goes a `loading.tsx` (copy the home page's), which a test checks too: with one shared file, the dev server warns on every page that it may load slowly. The folder doesn't protect anything, and its `layout.tsx` can't either: Next.js doesn't run a layout again when moving between its pages. What the folder does give every page: a message with "Try again" when something fails (`error.tsx`), and private content that doesn't come back with the Back button after a logout (`layout.tsx`). The message can't say what failed on the server, because Next.js hides that in production: look in the web server's log.

**A new public page** goes in `app/(public)/`, and its path is added to the `matcher` in `proxy.ts`.

`/login` and `/signup` also render `RedirectIfLoggedIn`, which sends visitors who are already logged in to `/home`. `proxy.ts` can't do that: it only sees that a cookie exists, and an expired one would bounce between `/login` and `/home` forever.

The landing page shows "Open app" instead of "Log in" and "Sign up" to a visitor with a session cookie. It only picks the links, so it doesn't ask the API whether the cookie still works.

**Links between public pages are plain `<a>`, not `<Link>`.** With `<Link>`, Next.js keeps the page you leave alive in the background, typed password and unfinished login included.

After a login, signup or logout the browser loads the next page from scratch (`window.location.replace`), so nothing from the previous user stays in memory.

## The look

Every page is dark. The colours have names in `app/globals.css`, which Tailwind turns into classes (`bg-panel`, `text-soft`, `ring-error`): use those, not colour values. From the `wide:` breakpoint (1100 px) the login and signup pages show the example graph next to the form; below it there is only the form.

Shared pieces in `components/`, each in a folder named after its purpose:

- `forms/`: `FormField` is a label, an input and one line under it for a hint, which an error replaces; `PasswordField` adds a Show button. `FormError` is the box for an error about the whole form, and `SubmitButton` shows that the form is being sent.
- `buttons/`: `TryAgainButton`, next to an error message.
- `layout/`: `SiteHeader` is the logo, plus the page's own links if it has any. `BackButtonGuard` hides private content after a logout.
- `dialogs/`: `Sheet` is a dialog that slides up from the bottom on a phone and hangs under the top bar on a laptop.
- `icons/`: small drawings that go next to text.
- `example-signal/`: the example trade on the landing, login and signup pages. Its prices are made up; it isn't the start of the real charts. `useExampleClock` counts the seconds, `momentAt` (`timeline.ts`) says what to show at that moment, and `ExampleChart` and `ExampleCaption` show it. The animation plays once, and not at all for visitors who asked their device for less motion.

## The chart

`features/chart/` is the page `/chart`. What it shares with the watchlist about a coin is in `lib/coins.ts`, because features never import each other: importing the chart would make the watchlist download the chart library too. The address says which coin and timeframe it shows, so reload, Back and a sent link keep those. Only the chart knows the date it was moved to, so a reload starts at the newest candles again.

`engine/` is the chart itself. It lives outside React, because moving the chart changes it 60 times a second. `hooks.ts` connects the two: a component reads one value of the chart with `useChartValue`.

In `components/`, `chart-screen.tsx` is the page and `main-chart.tsx` puts its parts together: `top-bar/`, `plot/` (everything on and over the candles) and `dialogs/`.

`shortcuts.ts` is the one list of the chart's keys: what each is called and what it does. The page, the "?" window and the right-click menu all read it, so a new key is one more line there. A key that moves or zooms the chart is passed on as a turn of the mouse wheel, so whatever handles the wheel handles the keys too.

In `engine/`:

- `canvas/chart-canvas.ts` is the only file that knows `lightweight-charts`, whose traps are explained there.
- `candle-chart.ts` decides what is shown: the coin, the timeframe and the candle to read.
- `canvas/chart-place.ts` knows where the chart belongs, and tells a move by hand from a shift the library made, which it corrects.
- `saved/loaded-candles.ts` gets the candles: what to load next, what to drop, and what to do when it fails.
- `live/live-socket.ts` is the page's one websocket to our server: it connects, notices silence and tries again. `live-socket-context.tsx`, next to `engine/`, opens it, and puts the coin lists it brings in the query cache. So nothing on the page asks on a timer.
- `live/live-prices.ts` decides when the chart follows a coin's price, and passes on the newest price and the live minutes. `live/live-feed.ts` is one followed coin, and says whether its price is still live.
- `live/live-candles.ts` adds the minutes our server hasn't saved yet to the saved candles, in any timeframe. A saved minute always wins.
- `saved/candle-blocks.ts` cuts the history into the blocks that are asked for.
- `tests/features/chart/fake-canvas.ts` stands in for `ChartCanvas` in most tests. `chart-canvas.test.ts` checks the real library, so a rule about how the chart moves or zooms belongs there too. `fake-backend.ts` stands in for our server's websocket.

The chart remembers one thing: the time at its left edge, or nothing while it follows the newest candles. That is why switching timeframe or coin keeps your place. If hardly any candles come after it, a switch fills the screen with older ones instead, but the place is still remembered. "Go to" always puts its date at the left edge, even if that leaves most of the screen empty.

## API types

The API's types and Zod schemas (requests, responses and error codes) are generated from the backend's schema, `../backend/openapi.json`, into `lib/api/generated/` by [Orval](https://orval.dev) (`orval.config.ts`): one folder per backend router tag (`auth/`, `chart/`, `health/`, `watchlist/`), and the models several of them share, such as `ErrorBody` and `Market`, at the root. Each file holds a Zod schema and its type under the same name (`ErrorBody`). Import them from `@/lib/api/generated`, and never edit them by hand.

`request.ts` checks every error answer against the generated `ErrorBody`. A successful answer isn't checked: its type comes from the backend's schema. A backend out of step with this build, such as one sending a code this build doesn't know, fails that check and comes back as `ApiUnavailableError`, with Zod's explanation as its `cause`. The fix is to regenerate and redeploy the web. After the backend's schema changes (`uv run tradechamp export-openapi` in `backend/`):

```bash
bun run api:generate
```

Commit the result with the change. CI regenerates them and fails if the committed files differ.

## Checks

```bash
bun run check       # the next three at once; exits with an error if any fails (sets BACKEND_URL itself)
bun run lint        # Biome: lint + format check (bun run format to fix formatting)
bun run typecheck   # TypeScript 7 (needs BACKEND_URL)
bun run test        # Vitest
bun run build       # production build (needs BACKEND_URL)
```

GitHub Actions runs the same checks, plus "are the generated API types current?" and "does a build without `BACKEND_URL` fail?", on every push to `master` and on every pull request that changes `web/`, `backend/openapi.json` or the workflow itself: the `web` job in `.github/workflows/ci.yml`, with Node from `.nvmrc` and Bun from `packageManager`.

## End-to-end tests

Playwright opens a real browser and uses the app like a person would: sign up, log in, log out, press Back, read a chart (`e2e/`). Keep them few, for the journeys that matter most; details belong in Vitest.

```bash
docker compose up -d --wait                           # from the repo root
bunx playwright install --only-shell chromium         # once, and after upgrading Playwright
bun run e2e                                           # add --headed to watch (needs the full browser: leave out --only-shell above)
```

- Run them in the main folder: they refuse to run in a worktree. CI runs them too.
- It builds the app and starts its own web server (port 3100) and backend (port 8100), so your dev servers can keep running. The addresses are in `playwright.config.ts`.
- It has its own stores, emptied before each run, so your data is never touched. A Postgres volume from before `tradechamp_e2e` was added to `compose.yaml` needs it created once: `docker compose exec postgres createdb --username tradechamp tradechamp_e2e`.
- It leaves `.next` holding a build that calls port 8100: run `bun run build` again before `bun run start`.
- When a test fails, `bunx playwright show-trace` with the printed path steps through what the browser saw. In CI, download `playwright-report` from the run's page.

## Layout

```
web/
├── app/                # routes only: layout.tsx, providers.tsx, pages; pages stay thin
│   ├── (public)/       #   pages anyone can open: landing (`/`), login, signup
│   └── (protected)/    #   pages that need a login: home (`/home`), chart (`/chart`), watchlist (`/watchlist`, only for an admin)
├── e2e/                # end-to-end tests (Playwright)
├── proxy.ts            # sends visitors without a session cookie to /login
├── features/<name>/    # one folder per feature, like the backend's app/<feature>/
│   ├── api.ts          #   its calls, through apiFetch, typed with the generated types
│   ├── query-keys.ts   #   its TanStack Query keys
│   ├── hooks.ts        #   its hooks; a long one can move to its own file
│   ├── components/     #   its components (login-form.tsx)
│   └── <page>/         #   only in a big feature: what belongs to one page
├── components/         # shared UI, not tied to one feature, in folders by purpose (forms/, layout/, icons/, example-signal/)
├── hooks/              # shared hooks that more than one feature uses (none yet)
├── lib/                # plumbing with no business rules, like the backend's app/core/, and what two features share
│   ├── api/            #   apiFetch, apiSend, serverFetch, their errors, and the generated API types and schemas (generated/)
│   ├── backend-url.ts  #   reads BACKEND_URL, and stops without it
│   ├── coins.ts        #   what the chart and the watchlist both need about a coin, such as its name
│   ├── query-client.ts #   the TanStack Query client, its retry rule and what it does when offline
│   └── session-cookie.ts # whether a visitor has a session cookie
├── tests/              # every Vitest test, mirroring the folders above
│   ├── architecture/   #   rules about the code itself
│   └── support/        #   test setup and shared helpers
├── next.config.ts      # /api rewrite to BACKEND_URL
├── .env.development    # BACKEND_URL for `bun run dev`
├── orval.config.ts     # how the API types are generated
├── biome.json          # lint + format rules
├── vitest.config.mts   # test setup (jsdom)
├── playwright.config.ts # end-to-end test setup: ports, stores and servers
├── package.json        # dependencies and scripts
└── bun.lock            # exact dependency versions (managed by Bun, don't edit)
```

Where things go:

- **What goes in which folder**, and when code becomes shared: "By feature" in `CLAUDE.md`.
- **Imports go one way.** `app/` may import everything; features import `lib/`, `components/` and `hooks/`, which never import `features/` or `app/`.
- **Server data goes through TanStack Query.** A feature's hook calls its `api.ts` with the query's `signal`, so leaving a page cancels the call. Failed queries retry only when the failure may be temporary: no answer, a 500 or above without the error schema, or `service_unavailable`. When offline, everything fails at once instead of waiting for a connection. Both are set in `lib/query-client.ts`.
- **Files:** kebab-case names, tests in `tests/` at the same path as the code (`tests/features/auth/components/logout-button.test.tsx`), newspaper order inside each file.

## Adding dependencies

```bash
bun add <package>       # app dependency
bun add -d <package>    # dev-only tool
```
