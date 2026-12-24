import { type ComponentProps, type ReactNode, useId } from "react";

import { AlertIcon } from "@/components/icons/alert-icon";

type FormFieldProps = ComponentProps<"input"> & {
  label: string;
  /** What to know before typing. An error takes its place. */
  hint?: ReactNode;
  error?: ReactNode;
  /** A button inside the input's right end. */
  action?: ReactNode;
};

/** An input with its label and its hint or error, linked so that screen readers announce them together. */
export function FormField({
  label,
  hint,
  error,
  action,
  ...inputProps
}: FormFieldProps) {
  const inputId = useId();
  const hintId = `${inputId}-hint`;
  const errorId = `${inputId}-error`;

  return (
    <div>
      <label htmlFor={inputId} className="mb-2 block font-medium">
        {label}
      </label>
      <div className="relative">
        <input
          {...inputProps}
          id={inputId}
          aria-invalid={error !== undefined}
          aria-describedby={hint && !error ? hintId : errorId}
          className={`h-12 w-full rounded-lg bg-panel pl-4 ring-1 ring-edge ring-inset autofill:caret-ink autofill:shadow-[inset_0_0_0_100px_var(--color-raised)] autofill:[-webkit-text-fill-color:var(--color-ink)] not-aria-invalid:hover:ring-soft focus:outline-2 focus:outline-offset-1 focus:outline-accent aria-invalid:ring-2 aria-invalid:ring-error ${action ? "pr-21" : "pr-4"}`}
        />
        {action}
      </div>
      {/* Tall enough for one line, so the form doesn't jump when an error appears. */}
      <div className="min-h-9.5 pt-1.25 pb-2.25 text-[0.9375rem]">
        {hint && !error && (
          <p id={hintId} className="text-soft">
            {hint}
          </p>
        )}
        {/* Always on the page: screen readers only announce an alert that was there before its text. */}
        <p
          id={errorId}
          role="alert"
          className="flex gap-2 font-medium text-error"
        >
          {error && (
            <>
              <AlertIcon />
              {error}
            </>
          )}
        </p>
      </div>
    </div>
  );
}
