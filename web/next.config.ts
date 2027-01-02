import type { NextConfig } from "next";

import { requireBackendUrl } from "./lib/backend-url";

const BACKEND_URL = requireBackendUrl();

const SECURITY_HEADERS = [
  // No other site can show our pages inside its own, such as to trick someone into using our login form.
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
  // The browser trusts the file type we declare, instead of guessing it from the content.
  { key: "X-Content-Type-Options", value: "nosniff" },
];

const nextConfig: NextConfig = {
  // Off, or `next dev` writes an AGENTS.md, and Codex would then skip our CLAUDE.md.
  agentRules: false,
  experimental: { agentUpgrade: false },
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
  headers() {
    return [
      { source: "/:path*", headers: SECURITY_HEADERS },
      // Next.js redirects its own background requests (`rsc`) that lack `_rsc` in the address. Without this, the
      // browser keeps that redirect as the answer for the page itself, and Back then ends up at `/login?_rsc=...`.
      // Once vercel/next.js#99361 is fixed, remove this if "Back never reuses the redirect" in `e2e/auth.spec.ts`
      // passes without it.
      {
        source: "/:path*",
        has: [{ type: "header", key: "rsc" }],
        missing: [{ type: "query", key: "_rsc" }],
        headers: [{ key: "Cache-Control", value: "no-store" }],
      },
    ];
  },
  rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/:path*` }];
  },
};

export default nextConfig;
