import type { ReactNode } from "react";

import { AlertIcon } from "@/components/icons/alert-icon";

/** An error about the whole form, not one field. Always render it: screen readers only announce an alert that was
 * on the page before its text. */
export function FormError({ children }: { children?: ReactNode }) {
  return (
    <div role="alert">
      {children && (
        <div className="mt-1 mb-4 flex gap-2.5 rounded-lg bg-error/12 px-3.5 py-3 font-medium ring-1 ring-error ring-inset">
          <AlertIcon />
          <p className="min-w-0 wrap-anywhere">{children}</p>
        </div>
      )}
    </div>
  );
}
