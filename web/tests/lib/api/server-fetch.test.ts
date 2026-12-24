// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import { serverFetch } from "@/lib/api/server-fetch";

const SESSION_COOKIE = "session=abc123";

const { fetchMock, ioMock, cookiesMock } = vi.hoisted(() => ({
  fetchMock: vi.fn(),
  ioMock: vi.fn(),
  cookiesMock: vi.fn(),
}));
vi.mock("next/cache", () => ({ io: ioMock }));
vi.mock("next/headers", () => ({ cookies: cookiesMock }));

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("BACKEND_URL", "http://backend.test:8000/");
  cookiesMock.mockResolvedValue({ toString: () => SESSION_COOKIE });
  fetchMock.mockResolvedValue(Response.json({ id: 1 }));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetAllMocks();
});

describe("serverFetch", () => {
  it("calls the backend directly with the visitor's cookies, and never caches the answer", async () => {
    await expect(
      serverFetch("/auth/me", {
        headers: { "X-Test": "kept" },
        cache: "force-cache",
      }),
    ).resolves.toEqual({ id: 1 });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://backend.test:8000/auth/me");
    expect(init.headers.get("Cookie")).toBe(SESSION_COOKIE);
    expect(init.headers.get("X-Test")).toBe("kept");
    expect(init.cache).toBe("no-store");
  });

  it("does nothing while Next.js runs the page ahead of time", async () => {
    const randomUUID = vi.spyOn(crypto, "randomUUID");
    ioMock.mockReturnValue(new Promise(() => {}));

    void serverFetch("/auth/me");
    await new Promise((resolve) => setImmediate(resolve));

    expect(ioMock).toHaveBeenCalled();
    expect(randomUUID).not.toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("throws the backend's error answer as ApiError", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        {
          error: {
            code: "not_authenticated",
            message: "From the backend.",
            request_id: "req-1",
            correlation_id: "corr-1",
          },
        },
        { status: 401 },
      ),
    );

    const failure = await serverFetch("/auth/me").catch(
      (error: unknown) => error,
    );

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 401, code: "not_authenticated" });
  });

  it("fails loudly without BACKEND_URL", async () => {
    vi.stubEnv("BACKEND_URL", "");

    await expect(serverFetch("/auth/me")).rejects.toThrow(
      "BACKEND_URL is required",
    );
  });
});
