import { apiFetch, apiSend } from "@/lib/api/browser-fetch";
import { ApiError } from "@/lib/api/errors";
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

/** Log out of every browser. Throws what `apiSend` throws, except when the session was already gone. */
export async function logOutEverywhere(): Promise<void> {
  try {
    await apiSend("/auth/logout-all", { method: "POST" });
  } catch (logoutError) {
    if (isNotAuthenticated(logoutError)) {
      return;
    }
    throw logoutError;
  }
}

function isNotAuthenticated(error: unknown): boolean {
  return error instanceof ApiError && error.code === "not_authenticated";
}
