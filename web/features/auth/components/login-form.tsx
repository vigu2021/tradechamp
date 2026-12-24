"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { FormField } from "@/components/form-field";
import { PasswordField } from "@/components/password-field";
import { FormError } from "@/features/auth/components/form-error";
import { SubmitButton } from "@/features/auth/components/submit-button";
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
  // Still busy after success, until the home page has loaded.
  const isBusy = isSubmitting || isSubmitSuccessful;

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
    <form method="post" noValidate onSubmit={handleSubmit(submit)}>
      <h1 className="mb-3.5 text-3xl font-[520] tracking-[-0.03em] md:mb-5 md:text-[2rem]">
        Log in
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
        autoComplete="current-password"
        error={errors.password && "Enter your password."}
      />
      <FormError>{errors.root?.message}</FormError>
      <SubmitButton label="Log in" busyLabel="Logging in..." isBusy={isBusy} />
      <p className="mt-3 text-[0.9375rem] text-soft">
        New to Tradechamp?{" "}
        {/* A plain link, not `<Link>`: Next.js would keep this form alive in the background, typed password and
            unfinished login included. */}
        <a
          href="/signup"
          className="inline-block py-2.5 font-semibold text-ink underline decoration-edge underline-offset-4 hover:decoration-current"
        >
          Create an account
        </a>
      </p>
    </form>
  );
}
