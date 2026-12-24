import { type ComponentProps, useId } from "react";

type FormFieldProps = ComponentProps<"input"> & {
  label: string;
  error?: string;
};

/** An input with its label and error, linked so that screen readers announce all three together. */
export function FormField({ label, error, ...inputProps }: FormFieldProps) {
  const inputId = useId();
  const errorId = `${inputId}-error`;

  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={inputId}>{label}</label>
      <input
        {...inputProps}
        id={inputId}
        aria-invalid={error !== undefined}
        aria-describedby={errorId}
        className="rounded border px-3 py-2"
      />
      <p id={errorId} role="alert" className="text-sm text-red-600">
        {error}
      </p>
    </div>
  );
}
