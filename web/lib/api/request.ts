import { ApiError, ApiUnavailableError } from "@/lib/api/errors";
import { ErrorBody } from "@/lib/api/generated";

export const REQUEST_TIMEOUT_MS = 10_000;
export const CORRELATION_ID_HEADER = "X-Correlation-ID";
const NO_CONTENT_STATUS = 204;
const WHOLE_SECONDS_PATTERN = /^\d+$/;

/** `fetch`'s options, except that `body` is any value to send as JSON. */
export type ApiRequestInit = Omit<RequestInit, "body"> & { body?: unknown };

/**
 * Call the API at `baseUrl` and return the JSON body as `T`. Every call gets its own correlation ID and a 10 s
 * timeout, combined with the caller's own `signal` if it passes one.
 *
 * Shared by `browser-fetch.ts` and `server-fetch.ts`: call their functions, not this one.
 *
 * @throws ApiError when the backend answers non-2xx with its error schema.
 * @throws TypeError when `body` can't be sent as JSON (a `BigInt` or a circular reference): a bug, not the API.
 * @throws ApiUnavailableError when there is no usable answer: a network error, a timeout, a body that isn't
 * JSON, or one that doesn't match the error schema (such as a code this build doesn't know).
 * @throws the caller's abort reason, unchanged, when the caller's `signal` aborts the call.
 */
export async function requestJson<T>(
  baseUrl: string,
  path: string,
  init: ApiRequestInit,
): Promise<T> {
  const response = await send(baseUrl, path, init);
  const body = await readJsonBody(response, init.signal);
  if (!response.ok) {
    throw failureFrom(response, body);
  }
  return body as T;
}

/**
 * Like `requestJson`, for a route that answers 204 with no body. Only a 204 counts as success: any other answer,
 * even a 200, didn't come from that route.
 *
 * @throws the same errors as `requestJson`.
 */
export async function requestNoContent(
  baseUrl: string,
  path: string,
  init: ApiRequestInit,
): Promise<void> {
  const response = await send(baseUrl, path, init);
  if (response.status !== NO_CONTENT_STATUS) {
    throw failureFrom(response, await readJsonBody(response, init.signal));
  }
}

async function send(
  baseUrl: string,
  path: string,
  init: ApiRequestInit,
): Promise<Response> {
  const { body, headers, signal, ...requestInit } = init;
  const requestHeaders = new Headers(headers);
  requestHeaders.set(CORRELATION_ID_HEADER, crypto.randomUUID());
  if (body !== undefined) {
    requestHeaders.set("Content-Type", "application/json");
  }
  const jsonBody = body === undefined ? undefined : JSON.stringify(body);

  const timeoutSignal = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  try {
    return await fetch(`${baseUrl}${path}`, {
      ...requestInit,
      headers: requestHeaders,
      body: jsonBody,
      signal: signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal,
    });
  } catch (fetchError) {
    // The caller cancelled: not the API's fault, so the caller gets its own reason back.
    signal?.throwIfAborted();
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
    callerSignal?.throwIfAborted();
    throw new ApiUnavailableError(
      `HTTP ${response.status} without a JSON body`,
      response.status,
      { cause: readError },
    );
  }
}

function failureFrom(
  response: Response,
  body: unknown,
): ApiError | ApiUnavailableError {
  // The body matches the backend's error schema: a real error answer from it.
  const errorSchemaCheck = ErrorBody.safeParse(body);
  if (errorSchemaCheck.success) {
    return new ApiError(
      response.status,
      errorSchemaCheck.data.error,
      retryAfterSeconds(response),
    );
  }

  // Anything else, including a backend out of step with this build: not a usable answer.
  return new ApiUnavailableError(
    `HTTP ${response.status} without the API's error schema`,
    response.status,
    { cause: errorSchemaCheck.error },
  );
}

/** The `Retry-After` header, or null if it's missing or not a whole number of seconds (HTTP also allows a date). */
function retryAfterSeconds(response: Response): number | null {
  const retryAfter = response.headers.get("Retry-After");
  return retryAfter !== null && WHOLE_SECONDS_PATTERN.test(retryAfter)
    ? Number(retryAfter)
    : null;
}
