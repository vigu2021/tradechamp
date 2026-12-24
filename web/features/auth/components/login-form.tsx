"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { FormField } from "@/components/form-field";
import { EMAIL_SCHEMA, showSubmitError } from "@/features/auth/form-helpers";
import { useLogIn } from "@/features/auth/hooks";
import { LoginRequest } from "@/lib/api/generated";

const LOGIN_SCHEMA = LoginRequest.extend({ email: EMAIL_SCHEMA });

/** On success it loads the home page from scratch, so nothing from a previous user is kept. */
export function LoginForm() {
  const logIn = useLogIn();
  const { register, handleSubmit, setError, formState } = useForm<LoginRequest>(
    { resolver: zodResolver(LOGIN_SCHEMA) },
  );
  const { errors, isSubmitting, isSubmitSuccessful } = formState;

  async function submit(loginRequest: LoginRequest) {
    try {
      await logIn.mutateAsync(loginRequest);
      window.location.replace("/home");
    } catch (error) {
      showSubmitError(error, setError);
    }
  }

  return (
    // `post`: if JavaScript hasn't loaded, the browser submits the form itself, and `get` would put the password
    // in the URL. `noValidate`: the browser's own email check is stricter than the backend's.
    <form
      method="post"
      noValidate
      onSubmit={handleSubmit(submit)}
      className="flex max-w-sm flex-col gap-4"
    >
      <h1 className="text-2xl font-bold">Log in</h1>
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
        autoComplete="current-password"
        error={errors.password && "Enter your password."}
      />
      <p role="alert" className="text-red-600">
        {errors.root?.message}
      </p>
      <button
        type="submit"
        // Still disabled after success, until the home page has loaded.
        disabled={isSubmitting || isSubmitSuccessful}
        className="rounded bg-black px-3 py-2 text-white disabled:opacity-50"
      >
        Log in
      </button>
      {/* A plain link, not `<Link>`: Next.js would keep this form alive in the background, typed password and
          unfinished login included. */}
      <a href="/signup" className="underline">
        Create an account
      </a>
    </form>
  );
}
