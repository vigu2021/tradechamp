"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useForm } from "react-hook-form";

import { FormField } from "@/features/auth/components/form-field";
import { EMAIL_SCHEMA, showSubmitError } from "@/features/auth/form-helpers";
import { useSignUp } from "@/features/auth/hooks";
import {
  SignupRequest,
  signupRequestPasswordMax,
  signupRequestPasswordMin,
} from "@/lib/api/generated";

const SIGNUP_SCHEMA = SignupRequest.extend({ email: EMAIL_SCHEMA });
const PASSWORD_ERROR = `Use ${signupRequestPasswordMin} to ${signupRequestPasswordMax} characters.`;

/** On success it loads the home page from scratch, so nothing from a previous user is kept. */
export function SignupForm() {
  const signUp = useSignUp();
  const { register, handleSubmit, setError, formState } =
    useForm<SignupRequest>({ resolver: zodResolver(SIGNUP_SCHEMA) });
  const { errors, isSubmitting, isSubmitSuccessful } = formState;

  async function submit(signupRequest: SignupRequest) {
    try {
      await signUp.mutateAsync(signupRequest);
      window.location.replace("/");
    } catch (error) {
      showSubmitError(error, setError);
    }
  }

  return (
    // `post` and `noValidate`: see `LoginForm`.
    <form
      method="post"
      noValidate
      onSubmit={handleSubmit(submit)}
      className="flex max-w-sm flex-col gap-4"
    >
      <h1 className="text-2xl font-bold">Sign up</h1>
      <FormField
        {...register("email")}
        label="Email"
        type="email"
        autoComplete="email"
        error={errors.email && "Enter a valid email address."}
      />
      <FormField
        {...register("password")}
        label="Password"
        type="password"
        autoComplete="new-password"
        error={errors.password && PASSWORD_ERROR}
      />
      <p role="alert" className="text-red-600">
        {errors.root?.message}{" "}
        {errors.root?.type === "email_taken" && (
          <Link href="/login" className="underline">
            Log in instead
          </Link>
        )}
      </p>
      <button
        type="submit"
        // Still disabled after success, until the home page has loaded.
        disabled={isSubmitting || isSubmitSuccessful}
        className="rounded bg-black px-3 py-2 text-white disabled:opacity-50"
      >
        Sign up
      </button>
      <Link href="/login" className="underline">
        I already have an account
      </Link>
    </form>
  );
}
