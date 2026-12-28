import { ApiError, ApiUnavailableError } from "@/lib/api/errors";

export const API_UNAVAILABLE_MESSAGE = "Service unavailable, try again.";

/** What to tell the user about an error that a feature has no wording of its own for. */
export function generalErrorMessage(error: unknown): string {
  if (error instanceof ApiUnavailableError) {
    return API_UNAVAILABLE_MESSAGE;
  }

  if (!(error instanceof ApiError)) {
    return unexpectedErrorMessage(null);
  }

  return error.code === "service_unavailable"
    ? API_UNAVAILABLE_MESSAGE
    : unexpectedErrorMessage(error.requestId);
}

/** For an error we have no wording for. The request ID finds it in the backend's logs. */
export function unexpectedErrorMessage(requestId: string | null): string {
  return requestId === null
    ? "Something went wrong."
    : `Something went wrong. Request ID: ${requestId}`;
}
