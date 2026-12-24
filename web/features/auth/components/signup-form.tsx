"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { FormField } from "@/components/form-field";
import { PasswordField } from "@/components/password-field";
import { FormError } from "@/features/auth/components/form-error";
import { SubmitButton } from "@/features/auth/components/submit-button";
import { EMAIL_SCHEMA, showSubmitError } from "@/features/auth/form-helpers";
import { useSignUp } from "@/features/auth/hooks";
import {
  SignupRequest,
  signupRequestPasswordMax,
  signupRequestPasswordMin,
} from "@/lib/api/generated";

const SIGNUP_SCHEMA = SignupRequest.extend({ email: EMAIL_SCHEMA });
const PASSWORD_RULE = `Use ${signupRequestPasswordMin} to ${signupRequestPasswordMax} characters.`;

/** On success it loads the home page from scratch, so nothing from a previous user is kept. */
export function SignupForm() {
  const signUp = useSignUp();
  const { register, handleSubmit, setError, formState } =
    useForm<SignupRequest>({ resolver: zodResolver(SIGNUP_SCHEMA) });
  const { errors, isSubmitting, isSubmitSuccessful } = formState;
  // Still busy after success, until the home page has loaded.
  const isBusy = isSubmitting || isSubmitSuccessful;

  async function submit(signupRequest: SignupRequest) {
    try {
      await signUp.mutateAsync(signupRequest);
      window.location.replace("/home");
    } catch (error) {
      showSubmitError(error, setError);
    }
  }

  return (
    // `post` and `noValidate`: see `LoginForm`.
    <form method="post" noValidate onSubmit={handleSubmit(submit)}>
      <h1 className="mb-3.5 text-3xl font-[520] tracking-[-0.03em] md:mb-5 md:text-[2rem]">
        Sign up
      </h1>
      <FormField
        {...register("email")}
        label="Email"
        type="email"
        autoComplete="email"
        error={errors.email && "Enter a valid email address."}
      />
      <PasswordField
        {...register("password")}
        label="Password"
        isBusy={isBusy}
        autoComplete="new-password"
        hint={PASSWORD_RULE}
        error={errors.password && PASSWORD_RULE}
      />
      <FormError>
        {errors.root?.type === "email_taken" ? (
          <>
            {errors.root.message}{" "}
            <a
              href="/login"
              className="-my-2.5 inline-block py-2.5 font-semibold underline underline-offset-4"
            >
              Log in instead
            </a>
          </>
        ) : (
          errors.root?.message
        )}
      </FormError>
      <SubmitButton label="Sign up" busyLabel="Signing up..." isBusy={isBusy} />
      <p className="mt-3 text-[0.9375rem] text-soft">
        Already have an account? {/* A plain link: see `LoginForm`. */}
        <a
          href="/login"
          className="inline-block py-2.5 font-semibold text-ink underline decoration-edge underline-offset-4 hover:decoration-current"
        >
          Log in
        </a>
      </p>
    </form>
  );
}
