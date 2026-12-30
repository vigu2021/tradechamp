// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";

import { requireUser } from "@/features/auth/current-user";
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

describe("requireUser", () => {
  it("returns the logged-in user", async () => {
    serverFetchMock.mockResolvedValue(USER);

    await expect(requireUser()).resolves.toEqual(USER);
    expect(serverFetchMock).toHaveBeenCalledWith("/auth/me");
  });

  it("redirects to /login when nobody is logged in", async () => {
    serverFetchMock.mockRejectedValue(apiError(401, "not_authenticated"));

    await expect(requireUser()).rejects.toMatchObject({
      digest: expect.stringMatching(/^NEXT_REDIRECT;.*;\/login;/),
    });
  });

  it.each([
    ["the API can't be reached", new ApiUnavailableError("down", null)],
    ["the API's answer isn't usable", new ApiUnavailableError("odd", 502)],
    ["Postgres or Valkey is down", apiError(503, "service_unavailable")],
    ["the API has a bug", apiError(500, "internal_error")],
    ["it isn't an API failure", new Error("from Next.js itself")],
  ])("throws the failure, never logged out, when %s", async (_case, failure) => {
    serverFetchMock.mockRejectedValue(failure);

    await expect(requireUser()).rejects.toBe(failure);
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
