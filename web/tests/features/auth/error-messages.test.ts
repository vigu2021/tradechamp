import { describe, expect, it } from "vitest";

import { authErrorMessage } from "@/features/auth/error-messages";
import { ApiUnavailableError } from "@/lib/api/errors";
import { apiError } from "@/tests/features/auth/api-error";

const UNAVAILABLE = "Service unavailable, try again.";

describe("authErrorMessage", () => {
  it.each([
    [apiError(401, "invalid_credentials"), "Wrong email or password."],
    [
      apiError(409, "email_taken"),
      "An account with this email already exists.",
    ],
    [apiError(503, "service_unavailable"), UNAVAILABLE],
    [new ApiUnavailableError("no answer", null), UNAVAILABLE],
    [
      apiError(500, "internal_error"),
      "Something went wrong. Request ID: req-1",
    ],
    [new TypeError("a bug of ours"), "Something went wrong."],
  ])("turns %s into our own wording", (error, message) => {
    expect(authErrorMessage(error)).toBe(message);
  });

  it.each([
    [1, "Too many attempts. Try again in 1 minute."],
    [60, "Too many attempts. Try again in 1 minute."],
    [61, "Too many attempts. Try again in 2 minutes."],
    [720, "Too many attempts. Try again in 12 minutes."],
    [undefined, "Too many attempts. Try again later."],
  ])("rounds a wait of %s seconds up to minutes", (retryAfterSeconds, message) => {
    expect(
      authErrorMessage(
        apiError(429, "too_many_attempts", { retryAfterSeconds }),
      ),
    ).toBe(message);
  });
});
