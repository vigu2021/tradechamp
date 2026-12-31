import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { logOut } from "@/features/auth/api";
import { LogoutButton } from "@/features/auth/components/logout-button";
import { apiError } from "@/tests/support/api-error";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

vi.mock("@/features/auth/api");

const replace = vi.fn();

beforeEach(() => {
  vi.stubGlobal("location", { replace });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

describe("LogoutButton", () => {
  it("loads the login page, and stays disabled until it has", async () => {
    const answer = Promise.withResolvers<void>();
    vi.mocked(logOut).mockReturnValue(answer.promise);
    renderWithQueryClient(<LogoutButton />);

    fireEvent.click(logoutButton());
    await waitFor(() => expect(logoutButton().disabled).toBe(true));
    expect(replace).not.toHaveBeenCalled();

    answer.resolve();
    await waitFor(() =>
      expect(replace).toHaveBeenCalledExactlyOnceWith("/login"),
    );
    expect(logoutButton().disabled).toBe(true);
    expect(logOut).toHaveBeenCalledOnce();
  });

  it("loads the login page also if another page was opened meanwhile", async () => {
    const answer = Promise.withResolvers<void>();
    vi.mocked(logOut).mockReturnValue(answer.promise);
    const { unmount } = renderWithQueryClient(<LogoutButton />);

    fireEvent.click(logoutButton());
    await waitFor(() => expect(logOut).toHaveBeenCalledOnce());
    unmount();
    answer.resolve();

    await waitFor(() =>
      expect(replace).toHaveBeenCalledExactlyOnceWith("/login"),
    );
  });

  it("stays on the page and says so when it fails", async () => {
    vi.mocked(logOut).mockRejectedValue(apiError(503, "service_unavailable"));
    renderWithQueryClient(<LogoutButton />);

    fireEvent.click(logoutButton());

    expect(
      await screen.findByText("Service unavailable, try again."),
    ).toBeDefined();
    expect(replace).not.toHaveBeenCalled();
    expect(logoutButton().disabled).toBe(false);
  });
});

function logoutButton(): HTMLButtonElement {
  return screen.getByRole("button", { name: "Log out" });
}
