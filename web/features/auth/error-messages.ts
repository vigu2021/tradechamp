import { ApiError, ApiUnavailableError } from "@/lib/api/errors";

export const API_UNAVAILABLE_MESSAGE = "Service unavailable, try again.";
const SECONDS_PER_MINUTE = 60;

/** What to tell the user about a failed login, signup or logout. */
export function authErrorMessage(error: unknown): string {
  if (error instanceof ApiUnavailableError) {
    return API_UNAVAILABLE_MESSAGE;
  }

  if (!(error instanceof ApiError)) {
    return unexpectedErrorMessage(null);
  }

  switch (error.code) {
    case "invalid_credentials":
      return "Wrong email or password.";
    case "email_taken":
      return "An account with this email already exists.";
    case "too_many_attempts":
      return tooManyAttemptsMessage(error.retryAfterSeconds);
    case "service_unavailable":
      return API_UNAVAILABLE_MESSAGE;
    default:
      return unexpectedErrorMessage(error.requestId);
  }
}

/** For an error we have no wording for. The request ID finds it in the backend's logs. */
export function unexpectedErrorMessage(requestId: string | null): string {
  return requestId === null
    ? "Something went wrong."
    : `Something went wrong. Request ID: ${requestId}`;
}

function tooManyAttemptsMessage(retryAfterSeconds: number | null): string {
  if (retryAfterSeconds === null) {
    return "Too many attempts. Try again later.";
  }
  const minutes = Math.ceil(retryAfterSeconds / SECONDS_PER_MINUTE);
  return `Too many attempts. Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`;
}
