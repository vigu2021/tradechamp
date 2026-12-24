import { cookies } from "next/headers";

import { hasSessionCookie } from "@/lib/session-cookie";

const MAIN_LINK_STYLE =
  "inline-flex min-h-11 items-center rounded-lg bg-accent px-3 text-accent-ink hover:bg-accent-hover sm:px-4";

/**
 * The landing page's links: into the app for a visitor with a session cookie, to the forms for everyone else. Render
 * it in `<Suspense>`, so the rest of the page can be built ahead of time.
 */
export async function AccountLinks() {
  if (hasSessionCookie(await cookies())) {
    return (
      <a href="/home" className={MAIN_LINK_STYLE}>
        Open app
      </a>
    );
  }

  // Plain links, not `<Link>`: see `LoginForm`.
  return (
    <>
      <a
        href="/login"
        className="inline-flex min-h-11 items-center rounded-lg px-3 hover:bg-raised sm:px-4"
      >
        Log in
      </a>
      <a href="/signup" className={MAIN_LINK_STYLE}>
        Sign up
      </a>
    </>
  );
}
