import type { UseFormSetError } from "react-hook-form";
import { z } from "zod";

import { authErrorMessage } from "@/features/auth/error-messages";
import { ApiError } from "@/lib/api/errors";

const CREDENTIAL_FIELDS = ["email", "password"] as const;

type Credentials = Record<(typeof CREDENTIAL_FIELDS)[number], string>;

/**
 * Only checks that it looks like `something@something`. The generated rule refuses emails the backend accepts,
 * such as `user@münchen.de`, so the backend has the final say. The email input itself trims spaces.
 */
export const EMAIL_SCHEMA = z.string().regex(/.@./);

/** Show a failed login or signup: on the fields the backend refused, or else on the whole form (`errors.root`). */
export function showSubmitError(
  error: unknown,
  setError: UseFormSetError<Credentials>,
) {
  const refusedFields = refusedFieldsIn(error);
  refusedFields.forEach((field, index) => {
    setError(field, { type: "server" }, { shouldFocus: index === 0 });
  });
  if (refusedFields.length === 0) {
    setError("root", {
      type: error instanceof ApiError ? error.code : "unknown",
      message: authErrorMessage(error),
    });
  }
}

function refusedFieldsIn(error: unknown): (keyof Credentials)[] {
  if (!(error instanceof ApiError) || error.code !== "validation_error") {
    return [];
  }
  const namedFields = error.fields?.map(({ field }) => field) ?? [];
  return CREDENTIAL_FIELDS.filter((field) => namedFields.includes(field));
}
