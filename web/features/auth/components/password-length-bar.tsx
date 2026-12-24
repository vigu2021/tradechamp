import { type Control, useWatch } from "react-hook-form";

import { CheckIcon } from "@/components/icons/check-icon";
import {
  type SignupRequest,
  signupRequestPasswordMax,
  signupRequestPasswordMin,
} from "@/lib/api/generated";

/** The length rule for a new password, with a bar that fills up while it is typed. */
export function PasswordLengthBar({
  control,
}: {
  control: Control<SignupRequest>;
}) {
  const password = useWatch({ control, name: "password" }) ?? "";
  // Like the form's check and the backend: `password.length` would count most emoji as two.
  const length = Array.from(password).length;
  const isTooLong = length > signupRequestPasswordMax;
  const isLongEnough = length >= signupRequestPasswordMin && !isTooLong;
  const filledPercent = Math.min(length / signupRequestPasswordMin, 1) * 100;

  return (
    <span
      className={`flex flex-1 items-center gap-3 ${isTooLong ? "text-error" : isLongEnough ? "text-success" : ""}`}
    >
      <span className="flex min-w-43 gap-2">
        {isLongEnough && <CheckIcon />}
        {isTooLong
          ? `At most ${signupRequestPasswordMax} characters`
          : `At least ${signupRequestPasswordMin} characters`}
      </span>
      <span
        aria-hidden="true"
        className="h-1.5 flex-1 overflow-hidden rounded-full bg-line"
      >
        <span
          className="block h-full rounded-full bg-current transition-[width] motion-reduce:transition-none"
          style={{ width: `${filledPercent}%` }}
        />
      </span>
    </span>
  );
}
