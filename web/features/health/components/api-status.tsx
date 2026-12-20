"use client";

import type { QueryStatus } from "@tanstack/react-query";

import { useHealth } from "@/features/health/hooks/use-health";

const DISPLAY_BY_STATUS = {
  pending: { label: "API: checking...", color: "text-gray-500" },
  success: { label: "API: ok", color: "text-green-600" },
  error: { label: "API: down", color: "text-red-600" },
} satisfies Record<QueryStatus, { label: string; color: string }>;

/** Shows whether the backend answers on `/health`. */
export function ApiStatus() {
  const { status } = useHealth();
  const display = DISPLAY_BY_STATUS[status];

  return <p className={display.color}>{display.label}</p>;
}
