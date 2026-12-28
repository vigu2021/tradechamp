import { generalErrorMessage } from "@/lib/api/error-messages";
import { ApiError } from "@/lib/api/errors";

const SECONDS_PER_MINUTE = 60;

/** What to tell the user about a failed login, signup or logout. */
export function authErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return generalErrorMessage(error);
  }

  switch (error.code) {
    case "invalid_credentials":
      return "Wrong email or password.";
    case "email_taken":
      return "An account with this email already exists.";
    case "too_many_attempts":
      return tooManyAttemptsMessage(error.retryAfterSeconds);
    default:
      return generalErrorMessage(error);
  }
}

function tooManyAttemptsMessage(retryAfterSeconds: number | null): string {
  if (retryAfterSeconds === null) {
    return "Too many attempts. Try again later.";
  }
  const minutes = Math.ceil(retryAfterSeconds / SECONDS_PER_MINUTE);
  return `Too many attempts. Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`;
}
