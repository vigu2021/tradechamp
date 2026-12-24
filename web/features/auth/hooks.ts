import { useMutation } from "@tanstack/react-query";

import { logIn, logOut, logOutEverywhere, signUp } from "@/features/auth/api";

/** When offline, fail at once. By default TanStack Query would wait, and send the login or logout later. */
const FAIL_WHEN_OFFLINE = { networkMode: "always" } as const;

export function useLogIn() {
  return useMutation({ mutationFn: logIn, ...FAIL_WHEN_OFFLINE });
}

export function useSignUp() {
  return useMutation({ mutationFn: signUp, ...FAIL_WHEN_OFFLINE });
}

export function useLogOut() {
  return useMutation({ mutationFn: logOut, ...FAIL_WHEN_OFFLINE });
}

export function useLogOutEverywhere() {
  return useMutation({ mutationFn: logOutEverywhere, ...FAIL_WHEN_OFFLINE });
}
