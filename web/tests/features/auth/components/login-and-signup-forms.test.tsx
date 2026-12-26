import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { logIn, signUp } from "@/features/auth/api";
import { LoginForm } from "@/features/auth/components/login-form";
import { SignupForm } from "@/features/auth/components/signup-form";
import type { UserResponse } from "@/lib/api/generated";
import { apiError, BACKEND_MESSAGE } from "@/tests/features/auth/api-error";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

vi.mock("@/features/auth/api");

const EMAIL = "bob@example.com";
const PASSWORD = "a long password";
const USER: UserResponse = { id: 1, email: EMAIL, role: "viewer" };
const EMAIL_ERROR = "Enter a valid email address.";

const replace = vi.fn();

beforeEach(() => {
  vi.stubGlobal("location", { replace });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

describe.each([
  {
    Form: LoginForm,
    call: logIn,
    passwordAutoComplete: "current-password",
    passwordError: "Enter your password.",
    busyLabel: "Logging in...",
  },
  {
    Form: SignupForm,
    call: signUp,
    passwordAutoComplete: "new-password",
    passwordError: "At least 12 characters",
    busyLabel: "Signing up...",
  },
])("$Form.name", ({
  Form,
  call,
  passwordAutoComplete,
  passwordError,
  busyLabel,
}) => {
  beforeEach(() => {
    renderWithQueryClient(<Form />);
  });

  it("starts without any error", () => {
    for (const alert of screen.getAllByRole("alert")) {
      expect(alert.childElementCount).toBe(0);
    }
  });

  it("sends the trimmed email and the password, then loads the home page", async () => {
    vi.mocked(call).mockResolvedValue(USER);

    fillInAndSubmit(`  ${EMAIL} `, PASSWORD);

    await waitFor(() =>
      expect(replace).toHaveBeenCalledExactlyOnceWith("/home"),
    );
    expect(vi.mocked(call).mock.calls[0][0]).toEqual({
      email: EMAIL,
      password: PASSWORD,
    });
  });

  it("sends one request for a double click, and stays disabled until the home page loads", async () => {
    const answer = Promise.withResolvers<UserResponse>();
    vi.mocked(call).mockReturnValue(answer.promise);

    fillInAndSubmit(EMAIL, PASSWORD);
    fireEvent.click(submitButton());
    await waitFor(() => expect(call).toHaveBeenCalled());
    expect(submitButton().disabled).toBe(true);
    expect(submitButton().textContent).toBe(busyLabel);

    await act(async () => answer.resolve(USER));
    await waitFor(() => expect(replace).toHaveBeenCalled());
    expect(submitButton().disabled).toBe(true);
    expect(call).toHaveBeenCalledOnce();
  });

  it("explains both fields without calling the API when they're empty", async () => {
    fireEvent.click(submitButton());

    expect(await screen.findByText(EMAIL_ERROR)).toBeDefined();
    expect(descriptionOf(emailInput())).toBe(EMAIL_ERROR);
    expect(descriptionOf(passwordInput())).toBe(passwordError);
    expect(emailInput().getAttribute("aria-invalid")).toBe("true");
    expect(call).not.toHaveBeenCalled();
  });

  it.each([
    EMAIL,
    "user@münchen.de",
    "üser@example.com",
    "o'brien+test@example.com",
  ])("accepts the email %s, as the backend does", async (email) => {
    vi.mocked(call).mockResolvedValue(USER);

    fillInAndSubmit(email, PASSWORD);

    await waitFor(() => expect(call).toHaveBeenCalled());
    expect(vi.mocked(call).mock.calls[0][0].email).toBe(email);
  });

  it.each([
    "   ",
    "bob",
    "@example.com",
    "bob@",
    " @ ",
  ])("refuses the email '%s'", async (email) => {
    fillInAndSubmit(email, PASSWORD);

    expect(await screen.findByText(EMAIL_ERROR)).toBeDefined();
    expect(call).not.toHaveBeenCalled();
  });

  it("shows our wording for a failure, and lets the user try again", async () => {
    vi.mocked(call).mockRejectedValueOnce(apiError(503, "service_unavailable"));
    fillInAndSubmit(EMAIL, PASSWORD);

    const message = "Service unavailable, try again.";
    expect(await screen.findByText(message)).toBeDefined();
    expect(replace).not.toHaveBeenCalled();
    expect(submitButton().disabled).toBe(false);

    vi.mocked(call).mockResolvedValueOnce(USER);
    fireEvent.click(submitButton());

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/home"));
    expect(screen.queryByText(message)).toBeNull();
  });

  it("shows a validation error from the backend next to its field", async () => {
    vi.mocked(call).mockRejectedValue(validationErrorOn("email"));

    fillInAndSubmit(EMAIL, PASSWORD);

    expect(await screen.findByText(EMAIL_ERROR)).toBeDefined();
    expect(document.activeElement).toBe(emailInput());
    expect(passwordInput().getAttribute("aria-invalid")).toBe("false");
    expect(screen.queryByText(/Something went wrong/)).toBeNull();
    expect(screen.queryByText(BACKEND_MESSAGE)).toBeNull();
    expect(submitButton().disabled).toBe(false);
  });

  it("says something went wrong when the backend names a field the form doesn't have", async () => {
    vi.mocked(call).mockRejectedValue(validationErrorOn("nickname"));

    fillInAndSubmit(EMAIL, PASSWORD);

    expect(
      await screen.findByText("Something went wrong. Request ID: req-1"),
    ).toBeDefined();
  });

  it("would never put the password in the URL if JavaScript hadn't loaded", () => {
    expect(emailInput().form?.method).toBe("post");
  });

  it("hides a shown password when it's sent, and keeps it hidden after a failure", async () => {
    const answer = Promise.withResolvers<UserResponse>();
    vi.mocked(call).mockReturnValue(answer.promise);
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(passwordInput().type).toBe("text");

    fillInAndSubmit(EMAIL, PASSWORD);

    await waitFor(() => expect(call).toHaveBeenCalled());
    expect(passwordInput().type).toBe("password");

    answer.reject(apiError(401, "invalid_credentials"));
    await waitFor(() => expect(submitButton().disabled).toBe(false));
    expect(passwordInput().type).toBe("password");
  });

  it("leaves checking emails to us, and tells password managers what to fill in", () => {
    expect(emailInput().form?.noValidate).toBe(true);
    expect(emailInput().autocomplete).toBe("email");
    expect(passwordInput().autocomplete).toBe(passwordAutoComplete);
  });
});

describe("the password", () => {
  const SHORT_PASSWORD = " short ";

  it.each([
    { password: "", rule: "At least 12 characters", filled: "0%" },
    { password: "x".repeat(6), rule: "At least 12 characters", filled: "50%" },
    { password: "😀".repeat(6), rule: "At least 12 characters", filled: "50%" },
    {
      password: "x".repeat(12),
      rule: "At least 12 characters",
      filled: "100%",
      color: "text-success",
    },
    {
      password: "😀".repeat(128),
      rule: "At least 12 characters",
      filled: "100%",
      color: "text-success",
    },
    {
      password: "x".repeat(129),
      rule: "At most 128 characters",
      filled: "100%",
      color: "text-error",
    },
  ])("'$password' fills SignupForm's bar to $filled, in $color", ({
    password,
    rule,
    filled,
    color,
  }) => {
    renderWithQueryClient(<SignupForm />);

    typePassword(password);

    const lengthBar = descriptionElementOf(passwordInput());
    const isGreen = color === "text-success";
    expect(lengthBar?.textContent).toBe(rule);
    expect(lengthBar?.querySelector<HTMLElement>("[style]")?.style.width).toBe(
      filled,
    );
    expect(lengthBar?.querySelector(".text-success") !== null).toBe(isGreen);
    expect(lengthBar?.querySelector("svg") !== null).toBe(isGreen);
    expect(lengthBar?.querySelector(".text-error") !== null).toBe(
      color === "text-error",
    );
    expect(passwordInput().getAttribute("aria-invalid")).toBe("false");
  });

  it("is refused by SignupForm when it's under 12 characters", async () => {
    renderWithQueryClient(<SignupForm />);

    fillInAndSubmit(EMAIL, SHORT_PASSWORD);

    // The rule is on the page from the start, so its text alone wouldn't show that the password was refused.
    await waitFor(() =>
      expect(passwordInput().getAttribute("aria-invalid")).toBe("true"),
    );
    const lengthBar = descriptionElementOf(passwordInput());
    expect(lengthBar?.textContent).toBe("At least 12 characters");
    expect(lengthBar?.querySelector("[style]")).not.toBeNull();
    expect(signUp).not.toHaveBeenCalled();
  });

  it("is sent by LoginForm even when it's under 12 characters, spaces included", async () => {
    vi.mocked(logIn).mockResolvedValue(USER);
    renderWithQueryClient(<LoginForm />);

    fillInAndSubmit(EMAIL, SHORT_PASSWORD);

    await waitFor(() => expect(logIn).toHaveBeenCalled());
    expect(vi.mocked(logIn).mock.calls[0][0].password).toBe(SHORT_PASSWORD);
  });
});

it("SignupForm offers the login page when the email is taken", async () => {
  vi.mocked(signUp).mockRejectedValue(apiError(409, "email_taken"));
  renderWithQueryClient(<SignupForm />);

  fillInAndSubmit(EMAIL, PASSWORD);

  const link = await screen.findByRole("link", { name: "Log in instead" });
  expect(link.getAttribute("href")).toBe("/login");
});

function fillInAndSubmit(email: string, password: string) {
  fireEvent.input(emailInput(), { target: { value: email } });
  fireEvent.input(passwordInput(), { target: { value: password } });
  fireEvent.click(submitButton());
}

function emailInput(): HTMLInputElement {
  return screen.getByLabelText("Email");
}

function passwordInput(): HTMLInputElement {
  return screen.getByLabelText("Password");
}

function submitButton(): HTMLButtonElement {
  return screen.getByRole("button", {
    name: /^(Log in|Sign up|Logging in\.\.\.|Signing up\.\.\.)$/,
  });
}

function typePassword(password: string) {
  fireEvent.input(passwordInput(), { target: { value: password } });
}

/** The text a screen reader reads out for this input: its hint or error. */
function descriptionOf(input: HTMLInputElement): string | null | undefined {
  return descriptionElementOf(input)?.textContent;
}

function descriptionElementOf(input: HTMLInputElement): HTMLElement | null {
  return document.getElementById(input.getAttribute("aria-describedby") ?? "");
}

function validationErrorOn(field: string) {
  return apiError(422, "validation_error", {
    fields: [{ field, message: BACKEND_MESSAGE }],
  });
}
