"use client";

import { type ComponentProps, useState } from "react";

import { FormField } from "@/components/form-field";

type PasswordFieldProps = Omit<
  ComponentProps<typeof FormField>,
  "type" | "action"
> & {
  /** While its form is being sent, the password is hidden, so the browser never remembers it as ordinary text. */
  isBusy: boolean;
};

/** A password input with a button to show what was typed. */
export function PasswordField({ isBusy, ...fieldProps }: PasswordFieldProps) {
  const [wantsToSee, setWantsToSee] = useState(false);
  const isShown = wantsToSee && !isBusy;

  return (
    <FormField
      {...fieldProps}
      type={isShown ? "text" : "password"}
      action={
        <button
          type="button"
          aria-label={isShown ? "Hide password" : "Show password"}
          disabled={isBusy}
          onClick={() => setWantsToSee(!wantsToSee)}
          className="absolute top-1 right-1 h-11 min-w-16.5 rounded-md text-[0.9375rem] font-medium hover:bg-raised focus-visible:-outline-offset-2"
        >
          {isShown ? "Hide" : "Show"}
        </button>
      }
    />
  );
}
