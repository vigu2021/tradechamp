import { ApiError, type ApiErrorCode } from "@/lib/api/errors";
import type { FieldError } from "@/lib/api/generated";

/** Never shown to the user: the web writes its own wording. */
export const BACKEND_MESSAGE = "From the backend.";

type ErrorExtras = { fields?: FieldError[]; retryAfterSeconds?: number };

export function apiError(
  status: number,
  code: ApiErrorCode,
  { fields, retryAfterSeconds }: ErrorExtras = {},
): ApiError {
  return new ApiError(
    status,
    {
      code,
      message: BACKEND_MESSAGE,
      request_id: "req-1",
      correlation_id: "corr-1",
      fields,
    },
    retryAfterSeconds,
  );
}
