/** The session cookie's name over HTTPS, then over plain HTTP. Set in `backend/app/auth/dependencies.py`. */
const SESSION_COOKIE_NAMES = [
  "__Host-tradechamp_session",
  "tradechamp_session",
];

/** Whether a visitor is probably logged in. Not proof: the cookie can be expired or made up. */
export function hasSessionCookie(cookies: {
  has: (cookieName: string) => boolean;
}): boolean {
  return SESSION_COOKIE_NAMES.some((cookieName) => cookies.has(cookieName));
}
