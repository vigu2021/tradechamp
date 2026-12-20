import type { NextConfig } from "next";

const BACKEND_URL = requireBackendUrl();

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/:path*` }];
  },
};

export default nextConfig;

/**
 * The backend address the `/api` rewrite forwards to, without a trailing slash. Rewrites are fixed when the app
 * is built, so there is no fallback: a build that silently pointed at a local address would ship broken.
 * `next dev` reads it from `.env.development`; every other command (`build`, `start`, `typegen`) needs it set.
 *
 * @throws Error when `BACKEND_URL` is missing or empty.
 */
function requireBackendUrl(): string {
  const backendUrl = process.env.BACKEND_URL?.replace(/\/+$/, "");
  if (!backendUrl) {
    throw new Error(
      "BACKEND_URL is required: the backend address the /api rewrite forwards to.",
    );
  }
  return backendUrl;
}
