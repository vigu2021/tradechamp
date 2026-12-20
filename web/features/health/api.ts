import { apiFetch } from "@/lib/api/fetcher";
import type { HealthReport } from "@/lib/api/generated";

/**
 * The backend's health report, from `/health`.
 *
 * @throws ApiUnavailableError when the API can't be reached, and also for a degraded 503: its body is a
 * `HealthReport`, not the error schema, so the fetcher reports it as no usable answer.
 */
export function fetchHealth(signal?: AbortSignal): Promise<HealthReport> {
  return apiFetch<HealthReport>("/health", { signal });
}
