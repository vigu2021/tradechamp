import { useMutation } from "@tanstack/react-query";

import { logIn, logOut, signUp } from "@/features/auth/api";

export function useLogIn() {
  return useMutation({ mutationFn: logIn });
}

export function useSignUp() {
  return useMutation({ mutationFn: signUp });
}

export function useLogOut() {
  return useMutation({ mutationFn: logOut });
}
