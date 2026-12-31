import { useMutation } from "@tanstack/react-query";

import { logIn, logOut, signUp } from "@/features/auth/api";

export function useLogIn() {
  return useMutation({ mutationFn: logIn });
}

export function useSignUp() {
  return useMutation({ mutationFn: signUp });
}

/** Then loads `/login` from scratch, so no private data is kept. A callback in `mutate` is lost once its button is gone. */
export function useLogOut() {
  return useMutation({
    mutationFn: logOut,
    onSuccess: () => window.location.replace("/login"),
  });
}
