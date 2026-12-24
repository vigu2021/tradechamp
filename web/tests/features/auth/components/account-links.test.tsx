import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccountLinks } from "@/features/auth/components/account-links";

const { cookiesMock } = vi.hoisted(() => ({ cookiesMock: vi.fn() }));
vi.mock("next/headers", () => ({ cookies: cookiesMock }));

afterEach(() => {
  cookiesMock.mockReset();
});

describe("AccountLinks", () => {
  it.each([
    ["a session cookie", ["tradechamp_session"], ["Open app /home"]],
    ["no cookies", [], ["Log in /login", "Sign up /signup"]],
    ["only other cookies", ["theme"], ["Log in /login", "Sign up /signup"]],
  ])("for a visitor with %s", async (_case, cookieNames, expectedLinks) => {
    cookiesMock.mockResolvedValue(new Set(cookieNames));

    render(await AccountLinks());

    const links = screen
      .getAllByRole("link")
      .map((link) => `${link.textContent} ${link.getAttribute("href")}`);
    expect(links).toEqual(expectedLinks);
  });
});
