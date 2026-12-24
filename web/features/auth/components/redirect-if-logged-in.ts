import "server-only";

import { redirect, unstable_rethrow } from "next/navigation";

import type { UserResponse } from "@/lib/api/generated";
import { serverFetch } from "@/lib/api/server-fetch";

/**
 * Sends a visitor who is already logged in to `/home`, and shows nothing. Render it in `<Suspense>` next to the
 * form, so the form doesn't wait for the answer. If the API can't say who it is, the visitor just stays.
 */
export async function RedirectIfLoggedIn(): Promise<null> {
  try {
    await serverFetch<UserResponse>("/auth/me");
  } catch (error) {
    // Next.js uses errors as signals of its own, which must get through.
    unstable_rethrow(error);
    return null;
  }

  redirect("/home");
}
