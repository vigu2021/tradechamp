import { onlineManager } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, ApiUnavailableError } from "@/lib/api/errors";
import type { ErrorDetailOutput } from "@/lib/api/generated";
import {
  getQueryClient,
  MAX_RETRIES,
  makeQueryClient,
  shouldRetry,
} from "@/lib/query-client";

describe("shouldRetry", () => {
  it.each([
    [
      "no answer (network or timeout)",
      new ApiUnavailableError("unreachable", null),
    ],
    ["the rewrite's plain-text 500", new ApiUnavailableError("not JSON", 500)],
    ["a 502 from a proxy", new ApiUnavailableError("not JSON", 502)],
    ["the backend's service_unavailable", apiError(503, "service_unavailable")],
  ])("retries %s", (_case, error) => {
    expect(shouldRetry(0, error)).toBe(true);
  });

  it.each([
    ["a plain-text 413", new ApiUnavailableError("not JSON", 413)],
    ["a real error answer", apiError(409, "email_taken")],
    ["the backend's internal_error", apiError(500, "internal_error")],
    ["a bug in our own code", new TypeError("undefined is not a function")],
  ])("never retries %s", (_case, error) => {
    expect(shouldRetry(0, error)).toBe(false);
  });

  it("stops after MAX_RETRIES", () => {
    const unreachable = new ApiUnavailableError("unreachable", null);

    expect(shouldRetry(MAX_RETRIES - 1, unreachable)).toBe(true);
    expect(shouldRetry(MAX_RETRIES, unreachable)).toBe(false);
  });
});

describe("makeQueryClient", () => {
  afterEach(() => onlineManager.setOnline(true));

  it("uses the retry rule for every query", () => {
    expect(makeQueryClient().getDefaultOptions().queries?.retry).toBe(
      shouldRetry,
    );
  });

  // `tests/features/auth/hooks.test.tsx` covers changes, such as a login.
  it("runs a query at once while offline, instead of waiting", async () => {
    onlineManager.setOnline(false);
    const query = makeQueryClient().fetchQuery({
      queryKey: ["anything"],
      queryFn: () => Promise.reject(new TypeError("Failed to fetch")),
    });

    await expect(query).rejects.toThrow("Failed to fetch");
  });
});

describe("when the user may no longer see the page", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    ["not_authenticated", 401, ["/login"]],
    ["forbidden", 403, ["/home"]],
    ["internal_error", 500, []],
  ] as const)("a query failing with %s (%i) goes to %j", async (code, status, pages) => {
    const replace = vi.fn();
    vi.stubGlobal("location", { replace });
    const query = makeQueryClient().fetchQuery({
      queryKey: ["anything"],
      queryFn: () => Promise.reject(apiError(status, code)),
    });

    await expect(query).rejects.toThrow();

    expect(replace.mock.calls).toEqual(pages.map((page) => [page]));
  });
});

describe("getQueryClient", () => {
  it("gives the browser one client for the whole tab", () => {
    expect(getQueryClient()).toBe(getQueryClient());
  });
});

function apiError(status: number, code: ErrorDetailOutput["code"]): ApiError {
  return new ApiError(status, {
    code,
    message: "From the backend.",
    request_id: "req-1",
    correlation_id: "cor-1",
  });
}
