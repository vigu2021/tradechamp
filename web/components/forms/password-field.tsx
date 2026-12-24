"use client";

import { type ComponentProps, useEffect, useState } from "react";

import { FormField } from "@/components/forms/form-field";

type PasswordFieldProps = Omit<
  ComponentProps<typeof FormField>,
  "type" | "action"
> & {
  /** Whether its form is being sent. That hides the password, so the browser never remembers it as ordinary text. */
  isBusy: boolean;
};

/** A password input with a button to show what was typed. */
export function PasswordField({ isBusy, ...fieldProps }: PasswordFieldProps) {
  const [isShown, setIsShown] = useState(false);
  if (isShown && isBusy) {
    setIsShown(false);
  }

  // The Back button can bring the page back exactly as it was left.
  useEffect(() => {
    const hide = () => setIsShown(false);
    window.addEventListener("pagehide", hide);
    return () => window.removeEventListener("pagehide", hide);
  }, []);

  return (
    <FormField
      {...fieldProps}
      type={isShown ? "text" : "password"}
      action={
        <button
          type="button"
          aria-label={isShown ? "Hide password" : "Show password"}
          disabled={isBusy}
          onClick={() => setIsShown(!isShown)}
          className="absolute top-0.5 right-0.5 h-11 min-w-16.5 rounded-md text-[0.9375rem] font-medium hover:bg-raised focus-visible:-outline-offset-2"
        >
          {isShown ? "Hide" : "Show"}
        </button>
      }
    />
  );
}
