// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";

import { getCurrentUser } from "@/features/auth/current-user";
import {
  ApiError,
  type ApiErrorCode,
  ApiUnavailableError,
} from "@/lib/api/errors";
import type { UserResponse } from "@/lib/api/generated";

const USER: UserResponse = { id: 1, email: "bob@example.com", role: "viewer" };

const { serverFetchMock } = vi.hoisted(() => ({ serverFetchMock: vi.fn() }));
vi.mock("@/lib/api/server-fetch", () => ({ serverFetch: serverFetchMock }));

afterEach(() => {
  serverFetchMock.mockReset();
});

describe("getCurrentUser", () => {
  it("returns the logged-in user", async () => {
    serverFetchMock.mockResolvedValue(USER);

    await expect(getCurrentUser()).resolves.toEqual({
      status: "signed-in",
      user: USER,
    });
    expect(serverFetchMock).toHaveBeenCalledWith("/auth/me");
  });

  it("redirects to /login when nobody is logged in", async () => {
    serverFetchMock.mockRejectedValue(apiError(401, "not_authenticated"));

    await expect(getCurrentUser()).rejects.toMatchObject({
      digest: expect.stringMatching(/^NEXT_REDIRECT;.*;\/login;/),
    });
  });

  it.each([
    ["the API can't be reached", new ApiUnavailableError("down", null)],
    ["the API's answer isn't usable", new ApiUnavailableError("odd", 502)],
    ["Postgres or Valkey is down", apiError(503, "service_unavailable")],
  ])("says the API is unavailable, never logged out, when %s", async (_case, failure) => {
    serverFetchMock.mockRejectedValue(failure);

    await expect(getCurrentUser()).resolves.toEqual({
      status: "api-unavailable",
    });
  });

  it("gives the request ID of any other error answer", async () => {
    serverFetchMock.mockRejectedValue(apiError(500, "internal_error"));

    await expect(getCurrentUser()).resolves.toEqual({
      status: "failed",
      requestId: "req-1",
    });
  });

  it("lets anything that isn't an API failure through", async () => {
    const nextSignal = new Error("from Next.js itself");
    serverFetchMock.mockRejectedValue(nextSignal);

    await expect(getCurrentUser()).rejects.toBe(nextSignal);
  });
});

function apiError(status: number, code: ApiErrorCode): ApiError {
  return new ApiError(status, {
    code,
    message: "From the backend.",
    request_id: "req-1",
    correlation_id: "corr-1",
  });
}
