import type { ErrorDetailOutput } from "@/lib/api/generated";

/** One of the codes in the backend's schema. A code outside it fails the schema check (see `request.ts`). */
export type ApiErrorCode = ErrorDetailOutput["code"];

/** The backend answered with its error shape: a real answer from it, such as `email_taken` or `service_unavailable`. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode;
  readonly requestId: string | null;
  readonly correlationId: string | null;
  /** The names of the fields the backend refused. */
  readonly fields: string[] | null;
  readonly retryAfterSeconds: number | null;

  /** `detail` is the error from a body that passed the generated `ErrorBody` check. */
  constructor(
    status: number,
    detail: ErrorDetailOutput,
    retryAfterSeconds: number | null = null,
  ) {
    // Only the code and field names are kept: the backend's wording must never reach the user.
    super(detail.code);
    this.name = "ApiError";
    this.status = status;
    this.code = detail.code;
    this.requestId = detail.request_id;
    this.correlationId = detail.correlation_id;
    this.fields = detail.fields?.map(({ field }) => field) ?? null;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

/**
 * No usable answer from the API: a network error, a timeout, or an answer that doesn't match the backend's
 * error schema (such as the rewrite's plain-text 500 when the backend is down, or a backend newer than this
 * build). `status` is set when there was an answer; `cause` holds the underlying error.
 */
export class ApiUnavailableError extends Error {
  readonly status: number | null;

  constructor(reason: string, status: number | null, options?: ErrorOptions) {
    super(reason, options);
    this.name = "ApiUnavailableError";
    this.status = status;
  }
}
