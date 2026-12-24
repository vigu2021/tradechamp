import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { logIn, logOut, signUp } from "@/features/auth/api";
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

  it("logOut posts to its own route", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(logOut()).resolves.toBeUndefined();

    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
      "/api/auth/logout",
      expect.objectContaining({ method: "POST" }),
    );
  });
});
