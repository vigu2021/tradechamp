import { type NextRequest, NextResponse } from "next/server";

/** The session cookie's name over HTTPS, then over plain HTTP. Set in `backend/app/auth/dependencies.py`. */
const SESSION_COOKIE_NAMES = [
  "__Host-tradechamp_session",
  "tradechamp_session",
];

/**
 * Send a visitor with no session cookie to `/login`, before any page renders. Only a quick first check: it can't
 * tell a real cookie from a made-up one, so protected pages still call `getCurrentUser`.
 */
export function proxy(request: NextRequest): NextResponse {
  const hasSessionCookie = SESSION_COOKIE_NAMES.some((cookieName) =>
    request.cookies.has(cookieName),
  );
  return hasSessionCookie
    ? NextResponse.next()
    : NextResponse.redirect(new URL("/login", request.url));
}

export const config = {
  // Every page except the public ones, so a new page is protected from day one. A new public page goes in the
  // first group, where the empty one is `/`. Next.js needs this written out here as plain text.
  matcher: "/((?!(?:|login|signup|favicon\\.ico)$|api/|_next/).*)",
};
