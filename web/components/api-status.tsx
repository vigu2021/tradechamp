"use client";

import { useEffect, useState } from "react";

type ApiState = "checking" | "ok" | "down";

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

async function fetchApiState(): Promise<ApiState> {
  try {
    const response = await fetch("/api/health");
    return response.ok ? "ok" : "down";
  } catch {
    return "down";
  }
}

/** Shows whether the backend answers on /api/health. */
export function ApiStatus() {
  const [state, setState] = useState<ApiState>("checking");

  useEffect(() => {
    fetchApiState().then(setState);
  }, []);

  return <p className={COLORS[state]}>{LABELS[state]}</p>;
}
