// @vitest-environment node

import { renderToReadableStream, renderToString } from "react-dom/server";
import { beforeEach, expect, it, vi } from "vitest";

import { ProtectedPage } from "@/features/auth/components/protected-page";
import { getCurrentUser } from "@/features/auth/current-user";
import { API_UNAVAILABLE_MESSAGE } from "@/lib/api/error-messages";
import type { UserResponse } from "@/lib/api/generated";

vi.mock("@/features/auth/current-user");

const USER: UserResponse = { id: 1, email: "ann@example.com", role: "viewer" };
const showUser = vi.fn((user: UserResponse) => <p>Private {user.email}</p>);

beforeEach(() => {
  showUser.mockClear();
});

it("shows nothing private while the login is being checked", () => {
  vi.mocked(getCurrentUser).mockReturnValue(new Promise(() => {}));

  // Unlike the real page, this never waits.
  const page = renderToString(<ProtectedPage>{showUser}</ProtectedPage>);

  expect(page).toContain("Loading...");
  expect(showUser).not.toHaveBeenCalled();
});

it("shows the page to a logged-in user", async () => {
  vi.mocked(getCurrentUser).mockResolvedValue({
    status: "signed-in",
    user: USER,
  });

  expect(await finishedPage()).toContain(USER.email);
});

it.each([
  [{ status: "api-unavailable" }, API_UNAVAILABLE_MESSAGE],
  [{ status: "failed", requestId: "r-1" }, "r-1"],
] as const)("shows a message instead of the page: %o", async (currentUser, message) => {
  vi.mocked(getCurrentUser).mockResolvedValue(currentUser);

  const page = await finishedPage();

  expect(page).toContain(message);
  expect(page).toContain("Try again");
  expect(showUser).not.toHaveBeenCalled();
});

async function finishedPage(): Promise<string> {
  const stream = await renderToReadableStream(
    <ProtectedPage>{showUser}</ProtectedPage>,
  );
  await stream.allReady;
  return new Response(stream).text();
}
