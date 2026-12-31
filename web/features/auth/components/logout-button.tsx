"use client";

import { authErrorMessage } from "@/features/auth/error-messages";
import { useLogOut } from "@/features/auth/hooks";

export function LogoutButton() {
  const logOut = useLogOut();

  return (
    <div className="flex flex-col items-start gap-2">
      <button
        type="button"
        // Still disabled after success, until the login page has loaded.
        disabled={logOut.isPending || logOut.isSuccess}
        onClick={() => logOut.mutate()}
        className="min-h-11 rounded-lg border border-edge px-4 font-medium hover:bg-raised disabled:opacity-50"
      >
        Log out
      </button>
      <p role="alert" className="text-error">
        {logOut.error && authErrorMessage(logOut.error)}
      </p>
    </div>
  );
}
