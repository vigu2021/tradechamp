// @vitest-environment node
import { unstable_doesMiddlewareMatch as doesProxyMatch } from "next/experimental/testing/server";
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { config, proxy } from "@/proxy";

const PORTFOLIO_URL = "https://tradechamp.test/portfolio?sort=price";

describe("proxy", () => {
  it.each([
    ["no cookies", ""],
    ["only other cookies", "theme=dark; tradechamp_session_old=x"],
  ])("sends a visitor with %s to /login", (_case, cookie) => {
    const response = proxy(requestWithCookie(cookie));

    expect(response.status).toBe(307);
    expect(response.headers.get("Location")).toBe(
      "https://tradechamp.test/login",
    );
  });

  it.each([
    "__Host-tradechamp_session=abc",
    "tradechamp_session=abc",
  ])("lets a visitor with %s through", (cookie) => {
    const response = proxy(requestWithCookie(cookie));

    expect(response.headers.get("x-middleware-next")).toBe("1");
    expect(response.headers.has("Location")).toBe(false);
  });
});

describe("the pages proxy runs on", () => {
  it.each([
    "/home",
    "/homepage",
    "/portfolio",
    "/login-history",
    "/login/reset",
    "/signup/reset",
    "/apikeys",
    "/favicon.ico/x",
  ])("protects %s", (url) => {
    expect(doesProxyMatch({ config, nextConfig: {}, url })).toBe(true);
  });

  it.each([
    "/",
    "/?from=email",
    "/login",
    "/signup",
    "/login?from=email",
    "/api/auth/login",
    "/_next/static/app.js",
    "/favicon.ico",
  ])("leaves %s public", (url) => {
    expect(doesProxyMatch({ config, nextConfig: {}, url })).toBe(false);
  });
});

function requestWithCookie(cookie: string): NextRequest {
  return new NextRequest(PORTFOLIO_URL, { headers: { Cookie: cookie } });
}
