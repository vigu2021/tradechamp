import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { logIn, logOut, logOutEverywhere, signUp } from "@/features/auth/api";
import { ApiError, type ApiErrorCode } from "@/lib/api/errors";
import type { UserResponse } from "@/lib/api/generated";

const CREDENTIALS = { email: "bob@example.com", password: "a long password" };
const USER: UserResponse = { id: 1, email: CREDENTIALS.email, role: "viewer" };

const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

describe("the auth calls", () => {
  it.each([
    ["logIn", logIn, "/api/auth/login"],
    ["signUp", signUp, "/api/auth/signup"],
  ])("%s posts the email and password and returns the user", async (_name, call, url) => {
    fetchMock.mockResolvedValue(Response.json(USER));

    await expect(call(CREDENTIALS)).resolves.toEqual(USER);

    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
      url,
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify(CREDENTIALS),
      }),
    );
  });

  it.each([
    ["logOut", logOut, "/api/auth/logout"],
    ["logOutEverywhere", logOutEverywhere, "/api/auth/logout-all"],
  ])("%s posts to its own route", async (_name, call, url) => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(call()).resolves.toBeUndefined();

    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
      url,
      expect.objectContaining({ method: "POST" }),
    );
  });
});

describe("logOutEverywhere", () => {
  it("counts an already ended session as logged out", async () => {
    fetchMock.mockResolvedValue(errorResponse(401, "not_authenticated"));

    await expect(logOutEverywhere()).resolves.toBeUndefined();
  });

  it("throws any other failure", async () => {
    fetchMock.mockResolvedValue(errorResponse(503, "service_unavailable"));

    await expect(logOutEverywhere()).rejects.toBeInstanceOf(ApiError);
  });
});

function errorResponse(status: number, code: ApiErrorCode): Response {
  const error = {
    code,
    message: "From the backend.",
    request_id: "req-1",
    correlation_id: "corr-1",
  };
  return Response.json({ error }, { status });
}
