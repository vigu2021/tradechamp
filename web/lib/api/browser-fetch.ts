import {
  type ApiRequestInit,
  requestJson,
  requestNoContent,
} from "@/lib/api/request";

export const API_BASE_PATH = "/api";

/**
 * Call the API from the browser, through the `/api` rewrite, and return the JSON body as `T`.
 *
 * @throws the errors listed on `requestJson`.
 */
export function apiFetch<T>(
  path: string,
  init: ApiRequestInit = {},
): Promise<T> {
  return requestJson<T>(API_BASE_PATH, path, init);
}

/**
 * Like `apiFetch`, for a route that answers 204 with no body, such as logout.
 *
 * @throws the same errors as `apiFetch`, and `ApiUnavailableError` for any other 2xx.
 */
export function apiSend(
  path: string,
  init: ApiRequestInit = {},
): Promise<void> {
  return requestNoContent(API_BASE_PATH, path, init);
}
