import { ApiError, ApiUnavailableError } from "@/lib/api/errors";
import { ErrorBody } from "@/lib/api/generated";

export const API_BASE_PATH = "/api";
export const REQUEST_TIMEOUT_MS = 10_000;
export const CORRELATION_ID_HEADER = "X-Correlation-ID";

/** `fetch`'s options, except that `body` is any value to send as JSON. */
export type ApiRequestInit = Omit<RequestInit, "body"> & { body?: unknown };

/**
 * Call the API from the browser, through the `/api` rewrite, and return the JSON body as `T`. Every call gets
 * its own correlation ID and a 10 s timeout, combined with the caller's own `signal` if it passes one.
 *
 * @throws ApiError when the backend answers non-2xx with its error schema.
 * @throws ApiUnavailableError when there is no usable answer: a network error, a timeout, a body that isn't
 * JSON, or one that doesn't match the error schema (such as a code this build doesn't know).
 * @throws the caller's abort reason, unchanged, when the caller's `signal` aborts the call.
 */
export async function apiFetch<T>(
  path: string,
  init: ApiRequestInit = {},
): Promise<T> {
  const response = await send(path, init);
  const body = await readJsonBody(response, init.signal);

  // A 2xx: the body the caller asked for.
  if (response.ok) {
    return body as T;
  }

  // Not a 2xx, and the body matches the backend's error schema: a real error answer from it.
  const errorSchemaCheck = ErrorBody.safeParse(body);
  if (errorSchemaCheck.success) {
    throw new ApiError(response.status, errorSchemaCheck.data.error);
  }

  // Anything else, including a backend out of step with this build: not a usable answer.
  throw new ApiUnavailableError(
    `HTTP ${response.status} without the API's error schema`,
    response.status,
    {
      cause: errorSchemaCheck.error,
    },
  );
}

async function send(path: string, init: ApiRequestInit): Promise<Response> {
  const { body, headers, signal, ...requestInit } = init;
  const requestHeaders = new Headers(headers);
  requestHeaders.set(CORRELATION_ID_HEADER, crypto.randomUUID());
  if (body !== undefined) {
    requestHeaders.set("Content-Type", "application/json");
  }

  const timeoutSignal = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  try {
    return await fetch(`${API_BASE_PATH}${path}`, {
      ...requestInit,
      headers: requestHeaders,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal,
    });
  } catch (fetchError) {
    throwIfCallerCancelled(signal, fetchError);
    throw new ApiUnavailableError("The API could not be reached", null, {
      cause: fetchError,
    });
  }
}

/** @throws ApiUnavailableError when the body can't be read as JSON: empty (including a 204), cut off, or not JSON. */
async function readJsonBody(
  response: Response,
  callerSignal: AbortSignal | null | undefined,
): Promise<unknown> {
  try {
    return await response.json();
  } catch (readError) {
    throwIfCallerCancelled(callerSignal, readError);
    throw new ApiUnavailableError(
      `HTTP ${response.status} without a JSON body`,
      response.status,
      { cause: readError },
    );
  }
}

/** The caller cancelled: not the API's fault, so the caller gets its own reason back. */
function throwIfCallerCancelled(
  callerSignal: AbortSignal | null | undefined,
  error: unknown,
): void {
  if (callerSignal?.aborted) {
    throw error;
  }
}
