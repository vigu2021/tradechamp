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
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
  rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/:path*` }];
  },
};

export default nextConfig;
