import { useQuery } from "@tanstack/react-query";

import { fetchHealth } from "@/features/health/api";
import { healthKeys } from "@/features/health/query-keys";

/**
 * The backend's current health. Never retried: the backend already checks its stores with short timeouts, so a
 * retry would only delay showing that it's down.
 */
export function useHealth() {
  return useQuery({
    queryKey: healthKeys.all,
    queryFn: ({ signal }) => fetchHealth(signal),
    retry: false,
  });
}
