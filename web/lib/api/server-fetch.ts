import "server-only";

import { io } from "next/cache";
import { cookies } from "next/headers";

import { requestJson } from "@/lib/api/request";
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
export async function serverFetch<T>(path: string): Promise<T> {
  // Next.js also runs pages ahead of time: while building the app, and to prefetch a link. Go no further then.
  await io();

  const visitorCookies = await cookies();
  return requestJson<T>(requireBackendUrl(), path, {
    headers: { Cookie: visitorCookies.toString() },
    cache: "no-store",
  });
}
