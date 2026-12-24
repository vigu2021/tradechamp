import { apiFetch, apiSend } from "@/lib/api/browser-fetch";
import type {
  LoginRequest,
  SignupRequest,
  UserResponse,
} from "@/lib/api/generated";

/** Log in. The API sets the session cookie. Throws what `apiFetch` throws. */
export function logIn(loginRequest: LoginRequest): Promise<UserResponse> {
  return apiFetch<UserResponse>("/auth/login", {
    method: "POST",
    body: loginRequest,
  });
}

/** Create an account and log in to it. The API sets the session cookie. Throws what `apiFetch` throws. */
export function signUp(signupRequest: SignupRequest): Promise<UserResponse> {
  return apiFetch<UserResponse>("/auth/signup", {
    method: "POST",
    body: signupRequest,
  });
}

/** Log out of this browser. Succeeds even if the session was already gone. Throws what `apiSend` throws. */
export function logOut(): Promise<void> {
  return apiSend("/auth/logout", { method: "POST" });
}
