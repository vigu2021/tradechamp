import { type NextRequest, NextResponse } from "next/server";

import { hasSessionCookie } from "@/lib/session-cookie";

/**
 * Send a visitor with no session cookie to `/login`, before any page renders. Only a quick first check: it can't
 * tell a real cookie from a made-up one, so every protected page still calls `requireUser`.
 */
export function proxy(request: NextRequest): NextResponse {
  return hasSessionCookie(request.cookies)
    ? NextResponse.next()
    : NextResponse.redirect(new URL("/login", request.url));
}

export const config = {
  // Every page except the public ones, so a new page is protected from day one. A new public page goes in the
  // first group, where the empty one is `/`. Next.js needs this written out here as plain text.
  matcher: "/((?!(?:|login|signup|favicon\\.ico)$|api/|_next/).*)",
};
