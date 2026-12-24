// @vitest-environment node
import { redirect } from "next/navigation";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RedirectIfLoggedIn } from "@/features/auth/components/redirect-if-logged-in";
import { ApiUnavailableError } from "@/lib/api/errors";
import { apiError } from "@/tests/features/auth/api-error";

const { serverFetchMock } = vi.hoisted(() => ({ serverFetchMock: vi.fn() }));
vi.mock("@/lib/api/server-fetch", () => ({ serverFetch: serverFetchMock }));

afterEach(() => {
  serverFetchMock.mockReset();
});

describe("RedirectIfLoggedIn", () => {
  it("sends a logged-in visitor to /home", async () => {
    serverFetchMock.mockResolvedValue({ id: 1 });

    await expect(RedirectIfLoggedIn()).rejects.toMatchObject({
      digest: expect.stringMatching(/^NEXT_REDIRECT;.*;\/home;/),
    });
    expect(serverFetchMock).toHaveBeenCalledWith("/auth/me");
  });

  it.each([
    ["nobody is logged in", apiError(401, "not_authenticated")],
    ["the API is down", new ApiUnavailableError("down", null)],
    ["the API fails", apiError(500, "internal_error")],
    ["something unexpected breaks", new Error("a bug")],
  ])("stays on the page when %s", async (_case, failure) => {
    serverFetchMock.mockRejectedValue(failure);

    await expect(RedirectIfLoggedIn()).resolves.toBeNull();
  });

  it("lets Next.js's own signals through", async () => {
    const signal = nextSignal();
    serverFetchMock.mockRejectedValue(signal);

    await expect(RedirectIfLoggedIn()).rejects.toBe(signal);
  });
});

/** Any error Next.js throws on purpose will do; `redirect` is the easiest to get. */
function nextSignal(): unknown {
  try {
    return redirect("/elsewhere");
  } catch (error) {
    return error;
  }
}
