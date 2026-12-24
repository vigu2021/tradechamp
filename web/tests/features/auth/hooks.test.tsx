import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  useLogIn,
  useLogOut,
  useLogOutEverywhere,
  useSignUp,
} from "@/features/auth/hooks";
import { ApiUnavailableError } from "@/lib/api/errors";
import { makeQueryClient } from "@/lib/query-client";

const CREDENTIALS = { email: "bob@example.com", password: "a long password" };

const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
  onlineManager.setOnline(true);
});

describe("an auth change made while offline", () => {
  it.each([
    ["useLogIn", () => withInput(useLogIn()), "/api/auth/login"],
    ["useSignUp", () => withInput(useSignUp()), "/api/auth/signup"],
    ["useLogOut", () => withoutInput(useLogOut()), "/api/auth/logout"],
    [
      "useLogOutEverywhere",
      () => withoutInput(useLogOutEverywhere()),
      "/api/auth/logout-all",
    ],
  ])("%s fails at once, and is never sent later", async (_name, useAuthChange, url) => {
    onlineManager.setOnline(false);
    const { result } = renderHook(useAuthChange, { wrapper: QueryWrapper });

    act(() => result.current.send());
    await waitFor(() =>
      expect(result.current.error).toBeInstanceOf(ApiUnavailableError),
    );
    act(() => onlineManager.setOnline(true));

    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(url, expect.anything());
  });
});

type AuthChange = { send: () => void; error: Error | null };

function withInput(
  mutation: ReturnType<typeof useLogIn> | ReturnType<typeof useSignUp>,
): AuthChange {
  return {
    send: () => mutation.mutate(CREDENTIALS),
    error: mutation.error,
  };
}

function withoutInput(mutation: ReturnType<typeof useLogOut>): AuthChange {
  return { send: () => mutation.mutate(), error: mutation.error };
}

function QueryWrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={makeQueryClient()}>
      {children}
    </QueryClientProvider>
  );
}
