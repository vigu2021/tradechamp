import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BackButtonGuard } from "@/features/auth/components/back-button-guard";

const reload = vi.fn();

beforeEach(() => {
  vi.stubGlobal("location", { reload });
  render(
    <BackButtonGuard>
      <button type="button">Private</button>
    </BackButtonGuard>,
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  reload.mockReset();
});

describe("BackButtonGuard", () => {
  it("shows its content until the page is left", () => {
    expect(privateContent()).not.toBeNull();

    window.dispatchEvent(new Event("pagehide"));

    expect(privateContent()).toBeNull();
  });

  it("reloads a page the browser brought back from memory", () => {
    window.dispatchEvent(pageShow({ persisted: true }));

    expect(reload).toHaveBeenCalledOnce();
  });

  it("doesn't reload a page that loaded normally", () => {
    window.dispatchEvent(pageShow({ persisted: false }));

    expect(reload).not.toHaveBeenCalled();
  });
});

/** Found by role, which skips hidden elements. */
function privateContent(): HTMLElement | null {
  return screen.queryByRole("button", { name: "Private" });
}

function pageShow({ persisted }: { persisted: boolean }): Event {
  return Object.assign(new Event("pageshow"), { persisted });
}
