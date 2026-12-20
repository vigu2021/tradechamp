"use client";

import type { QueryStatus } from "@tanstack/react-query";

import { useHealth } from "@/features/health/hooks/use-health";

type ApiState = "checking" | "ok" | "down";

const API_STATE_BY_QUERY_STATUS: Record<QueryStatus, ApiState> = {
  pending: "checking",
  success: "ok",
  error: "down",
};

const LABELS: Record<ApiState, string> = {
  checking: "API: checking...",
  ok: "API: ok",
  down: "API: down",
};

const COLORS: Record<ApiState, string> = {
  checking: "text-gray-500",
  ok: "text-green-600",
  down: "text-red-600",
};

/** Shows whether the backend answers on `/health`. */
export function ApiStatus() {
  const { status } = useHealth();
  const state = API_STATE_BY_QUERY_STATUS[status];

  return <p className={COLORS[state]}>{LABELS[state]}</p>;
}
