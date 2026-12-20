import { afterEach, describe, expect, it, type Mock, vi } from "vitest";
import { ZodError } from "zod";
import { ApiError, ApiUnavailableError } from "@/lib/api/errors";
import {
  apiFetch,
  CORRELATION_ID_HEADER,
  REQUEST_TIMEOUT_MS,
} from "@/lib/api/fetcher";

const TRACING_IDS = { request_id: "req-1", correlation_id: "corr-1" };
const UUID_PATTERN = /^[0-9a-f-]{36}$/;

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("apiFetch", () => {
  it("returns the JSON body of a 2xx", async () => {
    stubFetch().mockResolvedValue(jsonResponse(200, { status: "ok" }));

    await expect(apiFetch("/health")).resolves.toEqual({ status: "ok" });
  });

  it("sends the call through /api with a correlation ID and a JSON body", async () => {
    const fetchMock = stubFetch().mockResolvedValue(
      jsonResponse(200, { id: 1 }),
    );

    await apiFetch("/auth/login", {
      method: "POST",
      body: { email: "bob@example.com" },
    });

    const [url, init] = fetchMock.mock.calls[0];
    const headers = new Headers(init.headers);
    expect(url).toBe("/api/auth/login");
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"email":"bob@example.com"}');
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(headers.get(CORRELATION_ID_HEADER)).toMatch(UUID_PATTERN);
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("sends no body or Content-Type when given no body", async () => {
    const fetchMock = stubFetch().mockResolvedValue(jsonResponse(200, {}));

    await apiFetch("/health");

    const [, init] = fetchMock.mock.calls[0];
    expect(init.body).toBeUndefined();
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
  });

  it("throws a body that can't be sent as JSON as the bug it is, without calling the API", async () => {
    const fetchMock = stubFetch();

    await expect(
      apiFetch("/auth/login", { method: "POST", body: { id: BigInt(1) } }),
    ).rejects.toBeInstanceOf(TypeError);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("turns the 10 s timeout into ApiUnavailableError, even with a caller's signal", async () => {
    const timeout = stubTimeout();
    stubFetch().mockImplementation(rejectWhenAborted);
    const caller = new AbortController();

    const pending = apiFetch("/health", { signal: caller.signal }).catch(
      (error: unknown) => error,
    );
    timeout.abort(new DOMException("The operation timed out.", "TimeoutError"));
    const failure = await pending;

    expect(AbortSignal.timeout).toHaveBeenCalledWith(REQUEST_TIMEOUT_MS);
    expect(failure).toBeInstanceOf(ApiUnavailableError);
    expect(failure).toMatchObject({ status: null });
    expect(caller.signal.aborted).toBe(false);
  });

  it("aborts the call when the caller's signal aborts", () => {
    const fetchMock = stubFetch().mockReturnValue(
      new Promise<Response>(() => {}),
    );
    const caller = new AbortController();

    void apiFetch("/health", { signal: caller.signal });
    caller.abort();

    const [, init] = fetchMock.mock.calls[0];
    expect(init.signal.aborted).toBe(true);
  });

  it("gives back the caller's own reason when the caller aborts the request", async () => {
    const caller = new AbortController();
    const callerReason = new Error("left the page");
    stubFetch().mockImplementation(async () => {
      caller.abort(callerReason);
      throw new DOMException("The operation was aborted.", "AbortError");
    });

    await expect(apiFetch("/health", { signal: caller.signal })).rejects.toBe(
      callerReason,
    );
  });

  it("turns the error shape with a known code into ApiError", async () => {
    stubFetch().mockResolvedValue(
      jsonResponse(422, {
        error: {
          code: "validation_error",
          message: "Some fields are invalid.",
          ...TRACING_IDS,
          fields: [{ field: "email", message: "Invalid value." }],
        },
      }),
    );

    const failure = await apiFetch("/auth/signup").catch(
      (error: unknown) => error,
    );

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({
      status: 422,
      code: "validation_error",
      message: "Some fields are invalid.",
      requestId: "req-1",
      correlationId: "corr-1",
      fields: [{ field: "email", message: "Invalid value." }],
    });
  });

  it("treats a code this build doesn't know as a backend out of step: ApiUnavailableError", async () => {
    stubFetch().mockResolvedValue(
      jsonResponse(409, {
        error: {
          code: "portfolio_full",
          message: "Too many portfolios.",
          ...TRACING_IDS,
        },
      }),
    );

    const failure = await apiFetch("/portfolios").catch(
      (error: unknown) => error,
    );

    expect(failure).toBeInstanceOf(ApiUnavailableError);
    expect(failure).toMatchObject({
      status: 409,
      cause: expect.any(ZodError),
    });
  });

  it("gives back the caller's own reason when the caller aborts while the body is read", async () => {
    const caller = new AbortController();
    const callerReason = new Error("left the page");
    const bodyCutOff = new ReadableStream({
      pull(controller) {
        caller.abort(callerReason);
        controller.error(
          new DOMException("The operation was aborted.", "AbortError"),
        );
      },
    });
    stubFetch().mockResolvedValue(new Response(bodyCutOff, { status: 200 }));

    await expect(apiFetch("/health", { signal: caller.signal })).rejects.toBe(
      callerReason,
    );
  });

  it("turns a body cut off mid-read into ApiUnavailableError", async () => {
    const bodyCutOff = new ReadableStream({
      start(controller) {
        controller.error(new TypeError("network error"));
      },
    });
    stubFetch().mockResolvedValue(new Response(bodyCutOff, { status: 200 }));

    const failure = await apiFetch("/health").catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiUnavailableError);
    expect(failure).toMatchObject({ status: 200 });
  });

  it.each([
    [
      "a plain-text 500 (the rewrite with the backend down)",
      textResponse(500, "Internal Server Error"),
      500,
    ],
    ["malformed JSON", textResponse(502, "{not json"), 502],
    ["JSON of another shape", jsonResponse(404, { detail: "Not Found" }), 404],
    [
      "an error shape with bad fields",
      jsonResponse(422, {
        error: {
          code: "validation_error",
          message: "m",
          ...TRACING_IDS,
          fields: [1],
        },
      }),
      422,
    ],
    ["an empty 200", textResponse(200, ""), 200],
    ["a 204", new Response(null, { status: 204 }), 204],
  ])("turns %s into ApiUnavailableError with its status", async (_case, response, status) => {
    stubFetch().mockResolvedValue(response);

    const failure = await apiFetch("/health").catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiUnavailableError);
    expect(failure).toMatchObject({ status });
  });

  it("turns a network error into ApiUnavailableError with no status", async () => {
    stubFetch().mockRejectedValue(new TypeError("Failed to fetch"));

    const failure = await apiFetch("/health").catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ApiUnavailableError);
    expect(failure).toMatchObject({ status: null });
  });
});

type FetchMock = Mock<
  (
    url: string,
    init: RequestInit & { signal: AbortSignal },
  ) => Promise<Response>
>;

/** Replace `fetch` with a mock; each test sets its answer with `mockResolvedValue` or `mockRejectedValue`. */
function stubFetch(): FetchMock {
  const fetchMock: FetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/** Make `AbortSignal.timeout` return a signal the test aborts itself, instead of waiting 10 s. */
function stubTimeout(): AbortController {
  const timeout = new AbortController();
  vi.spyOn(AbortSignal, "timeout").mockReturnValue(timeout.signal);
  return timeout;
}

/** A `fetch` that never answers, and rejects like the real one once its signal aborts. */
function rejectWhenAborted(
  _url: string,
  init: RequestInit & { signal: AbortSignal },
): Promise<Response> {
  return new Promise((_resolve, reject) => {
    init.signal.addEventListener("abort", () => reject(init.signal.reason));
  });
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function textResponse(status: number, body: string): Response {
  return new Response(body, {
    status,
    headers: { "Content-Type": "text/plain" },
  });
}
