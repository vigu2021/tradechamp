import {
  environmentManager,
  QueryCache,
  QueryClient,
} from "@tanstack/react-query";

import { ApiError, ApiUnavailableError } from "@/lib/api/errors";

export const MAX_RETRIES = 2;
const SERVER_ERROR_STATUS = 500;

let browserQueryClient: QueryClient | undefined;

/**
 * The app's QueryClient: a new one for each server render, so users never share a cache, and one per browser
 * tab, kept in a module variable rather than `useState`, which React can throw away when a component suspends.
 */
export function getQueryClient(): QueryClient {
  if (environmentManager.isServer()) {
    return makeQueryClient();
  }
  browserQueryClient ??= makeQueryClient();
  return browserQueryClient;
}

/** A new QueryClient with the app's defaults. Use `getQueryClient()` in app code; tests make their own. */
export function makeQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({ onError: leaveIfNoLongerAllowed }),
    defaultOptions: {
      // When offline, try anyway, and fail within seconds. By default TanStack Query would wait without a word, and
      // send a login later.
      queries: { retry: shouldRetry, networkMode: "always" },
      mutations: { networkMode: "always" },
    },
  });
}

/**
 * Whether a failed query is worth another try: only a failure that may be gone on the next attempt. Retries
 * `failureCount` below `MAX_RETRIES`.
 */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  return failureCount < MAX_RETRIES && isTemporaryFailure(error);
}

/**
 * While a page was open, the login ran out, or another tab logged in as someone who may not see it. Loading the next
 * page from scratch keeps none of the user's data in memory.
 */
function leaveIfNoLongerAllowed(error: unknown) {
  if (!(error instanceof ApiError)) {
    return;
  }

  if (error.code === "not_authenticated") {
    window.location.replace("/login");
  } else if (error.code === "forbidden") {
    window.location.replace("/home");
  }
}

function isTemporaryFailure(error: unknown): boolean {
  // The backend said it is briefly down (Postgres or Valkey): a real answer, but one that can change.
  if (error instanceof ApiError) {
    return error.code === "service_unavailable";
  }

  // No answer at all (network, timeout), or a server-side failure such as the rewrite's 500 when FastAPI is down.
  if (error instanceof ApiUnavailableError) {
    return error.status === null || error.status >= SERVER_ERROR_STATUS;
  }

  // Anything else is a bug in our own code: retrying won't fix it.
  return false;
}
