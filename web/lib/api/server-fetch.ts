import "server-only";

import { cookies } from "next/headers";

import { type ApiRequestInit, requestJson } from "@/lib/api/request";
import { requireBackendUrl } from "@/lib/backend-url";

/**
 * Call the API from the web server, while it renders a page, as the visitor: their cookies go along. The answer
 * is never cached, because it belongs to one visitor.
 *
 * The visitor's IP does not go along, so never call a route limited by IP (login, signup) from here: every
 * visitor would share one limit.
 *
 * @throws the errors listed on `requestJson`.
 */
export async function serverFetch<T>(
  path: string,
  init: ApiRequestInit = {},
): Promise<T> {
  // First, as Next.js requires: it tells Next.js to run the rest per visitor, not while building the app.
  const visitorCookies = await cookies();

  const headers = new Headers(init.headers);
  headers.set("Cookie", visitorCookies.toString());
  return requestJson<T>(requireBackendUrl(), path, {
    ...init,
    headers,
    cache: "no-store",
  });
}
