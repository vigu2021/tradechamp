import "server-only";

import { redirect } from "next/navigation";
import { cache } from "react";

import { ApiError } from "@/lib/api/errors";
import type { UserResponse } from "@/lib/api/generated";
import { serverFetch } from "@/lib/api/server-fetch";

/**
 * The logged-in user, according to the API. Redirects to `/login` when nobody is logged in. Every protected page
 * calls this first. Asks the API once per page load, however many components call it.
 *
 * @throws every other failure, so `error.tsx` shows it: an API that is down is never treated as logged out.
 */
export const requireUser = cache(async (): Promise<UserResponse> => {
  try {
    return await serverFetch<UserResponse>("/auth/me");
  } catch (error) {
    if (error instanceof ApiError && error.code === "not_authenticated") {
      redirect("/login");
    }
    throw error;
  }
});
