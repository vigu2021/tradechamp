import "server-only";

import { redirect } from "next/navigation";
import { cache } from "react";

import { ApiError, ApiUnavailableError } from "@/lib/api/errors";
import type { UserResponse } from "@/lib/api/generated";
import { serverFetch } from "@/lib/api/server-fetch";

/** What a protected page has to handle. A visitor who isn't logged in never gets this far. */
export type CurrentUser =
  | { status: "signed-in"; user: UserResponse }
  | { status: "api-unavailable" }
  | { status: "failed"; requestId: string | null };

/**
 * Who is logged in, according to the API. Every protected page calls this itself: a layout can't check for it,
 * because Next.js doesn't run layouts again when moving between pages. Asks the API once per page load, however
 * many components call it.
 *
 * Redirects to `/login` when nobody is logged in. An API that is down is never treated as logged out.
 *
 * @throws anything that isn't an API failure, including Next.js's own signals.
 */
export const getCurrentUser = cache(async (): Promise<CurrentUser> => {
  try {
    const user = await serverFetch<UserResponse>("/auth/me");
    return { status: "signed-in", user };
  } catch (error) {
    if (error instanceof ApiUnavailableError) {
      return { status: "api-unavailable" };
    }

    if (!(error instanceof ApiError)) {
      throw error;
    }

    switch (error.code) {
      case "not_authenticated":
        return redirect("/login");
      case "service_unavailable":
        return { status: "api-unavailable" };
      default:
        return { status: "failed", requestId: error.requestId };
    }
  }
});
