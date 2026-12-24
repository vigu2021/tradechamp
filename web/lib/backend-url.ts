/**
 * The backend's address, without a trailing slash: where the `/api` rewrite and `serverFetch` send their calls.
 * Rewrites are fixed when the app is built, so there is no fallback: a build that silently pointed at a local
 * address would ship broken. `next dev` reads it from `.env.development`; every other command (`build`, `start`,
 * `typegen`) needs it set.
 *
 * @throws Error when `BACKEND_URL` is missing or empty.
 */
export function requireBackendUrl(): string {
  const backendUrl = process.env.BACKEND_URL?.replace(/\/+$/, "");
  if (!backendUrl) {
    throw new Error(
      "BACKEND_URL is required: the backend address the /api rewrite forwards to.",
    );
  }
  return backendUrl;
}
