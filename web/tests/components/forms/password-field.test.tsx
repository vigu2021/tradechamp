import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PasswordField } from "@/components/forms/password-field";

const RULE = "Use 12 to 128 characters.";
const ERROR = "Enter your password.";

describe("PasswordField", () => {
  it("shows and hides what was typed, in the same input", () => {
    render(<PasswordField label="Password" isBusy={false} />);
    const input = passwordInput();
    fireEvent.input(input, { target: { value: "a long password" } });

    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(input.type).toBe("text");

    fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(input.type).toBe("password");
    expect(passwordInput()).toBe(input);
    expect(input.value).toBe("a long password");
  });

  it("hides the password when the page is left, for the Back button", () => {
    render(<PasswordField label="Password" isBusy={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));

    fireEvent(window, new Event("pagehide"));

    expect(passwordInput().type).toBe("password");
  });

  it("describes the input with the rule, then with the error instead", () => {
    const { rerender } = render(
      <PasswordField label="Password" isBusy={false} hint={RULE} />,
    );
    expect(descriptionOf(passwordInput())).toBe(RULE);
    expect(passwordInput().getAttribute("aria-invalid")).toBe("false");

    rerender(
      <PasswordField
        label="Password"
        isBusy={false}
        hint={RULE}
        error={ERROR}
      />,
    );
    expect(descriptionOf(passwordInput())).toBe(ERROR);
    expect(passwordInput().getAttribute("aria-invalid")).toBe("true");
    expect(screen.queryByText(RULE)).toBeNull();
  });
});

function passwordInput(): HTMLInputElement {
  return screen.getByLabelText("Password");
}

function descriptionOf(input: HTMLInputElement): string | null | undefined {
  const id = input.getAttribute("aria-describedby") ?? "";
  return document.getElementById(id)?.textContent;
}
