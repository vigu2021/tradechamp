# Web conventions

The commands for running and testing are in `README.md`. `bun run check` runs lint, types and tests; `build`, or `typecheck` on its own, needs `BACKEND_URL`.

`tests/architecture/structure.test.ts` and Biome check the rules a tool can check. If one stops you, change the code, never the check; if the rule itself seems wrong, ask the owner.

- **Next.js:** this version differs from what you were trained on. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code, and heed deprecation notices.
- **By feature:** `features/<name>/` holds `api.ts` (its calls, through `apiFetch`), `query-keys.ts`, `hooks.ts` (all its hooks; a long one can move to its own file) and `components/`. A feature stays flat until its pages each have many files of their own. Then each page gets a folder (`chart/`) with its own `components/` and `hooks.ts`, and what the pages share stays at the top of the feature. Once one page has a folder, the others get one too. Pages in `app/` only compose. A shared component or hook starts in its feature and moves to the root `components/` or `hooks/` once a second feature needs it. One that has nothing to do with its feature, like a form field, goes there from the start. Shared components sit in a folder named after their purpose (`forms/`, `layout/`), never loose in `components/`. Features never import each other. Plumbing with no business rules lives in `lib/`.
- **Protected pages:** every page needs a login unless it is public, and calls `await requireUser()` first, which checks it. Follow "Login and protected pages" in `README.md`.
- **API calls:** browser code calls the API through `apiFetch`, or `apiSend` when the answer is empty (204), wrapped in TanStack Query. Server components read through `serverFetch`. Never call `fetch` directly or hand-write API types: use the generated schemas from `@/lib/api/generated`.
- **Error text:** the web writes every user-facing message, mapping `ApiError.code` to its own wording. `ApiError` leaves out the backend's own texts, so they can't be shown.
- **Tests:** in `web/tests/`, mirroring the source, like the backend's `tests/`. Browser tests are in `web/e2e/`. Two folders have no twin in the source: `architecture/` (rules about the code itself) and `support/` (what several features' tests share).
