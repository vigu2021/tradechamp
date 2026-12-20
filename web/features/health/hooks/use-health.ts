import { useQuery } from "@tanstack/react-query";

import { fetchHealth } from "@/features/health/api";
import { HEALTH_KEYS } from "@/features/health/query-keys";

/**
 * The backend's current health. Never retried: the backend already checks its stores with short timeouts, so a
 * retry would only delay showing that it's down. Asked even when the browser thinks it's offline, so the status
 * line shows "down" instead of waiting.
 */
export function useHealth() {
  return useQuery({
    queryKey: HEALTH_KEYS.all,
    queryFn: ({ signal }) => fetchHealth(signal),
    networkMode: "always",
    retry: false,
  });
}
