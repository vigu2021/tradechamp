import { randomUUID } from "node:crypto";

import { expect, type Page, test } from "@playwright/test";

/** The account `backend/tests/e2e/reset.py` creates before each run. */
const EMAIL = "bob@example.com";
const PASSWORD = "correct horse battery";

test.describe("a visitor who isn't logged in is sent to the login page", () => {
  test("with no cookie", async ({ page }) => {
    await page.goto("/home");

    await expectLoginPage(page);
  });

  test("with a made-up cookie", async ({ page, context, baseURL }) => {
    await context.addCookies([
      { name: "tradechamp_session", value: "made-up", url: baseURL },
    ]);

    await page.goto("/home");

    await expectLoginPage(page);
  });
});

test("the landing page leads to both forms", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Log in" }).click();
  await expectLoginPage(page);

  await page.goto("/");
  await page.getByRole("link", { name: "Sign up" }).click();
  await expect(
    page.getByRole("heading", { name: "Create your account" }),
  ).toBeVisible();
});

test("the landing page draws its example, finished for visitors who want less motion", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });

  await page.goto("/");

  // Playing it would take 5 seconds to get here.
  await expect(page.getByText("Target hit, +2R")).toBeVisible({
    timeout: 2000,
  });
  await expectDrawing(page);
});

test("the login page draws its example in the left half, on wide screens only", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1100, height: 800 });
  await page.goto("/login");
  await expectDrawing(page);

  const formHalf = await page.getByRole("main").boundingBox();
  expect(formHalf?.x).toBeCloseTo(550, 0);
  expect(formHalf?.width).toBeCloseTo(550, 0);

  await page.setViewportSize({ width: 1099, height: 800 });

  await expect(page.locator("canvas")).toBeHidden();
  await expect(page.getByLabel("Email")).toBeVisible();
});

test("the login example doesn't play again on the signup page", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", ({ message }) => errors.push(message));
  await page.goto("/login");
  // The server's page already says "Watching", so wait until the animation has really started.
  await page.waitForFunction(() => sessionStorage.length > 0);

  await page.getByRole("link", { name: "Create an account" }).click();

  await expect(
    page.getByRole("heading", { name: "Create your account" }),
  ).toBeVisible();
  // Playing it would take 2 seconds to get here.
  await expect(page.getByText("Open, +0.7R")).toBeVisible({ timeout: 1000 });
  expect(errors).toEqual([]);
});

test("every page tells the browser not to be framed or guess file types", async ({
  request,
}) => {
  const headers = (await request.get("/login")).headers();

  expect(headers["content-security-policy"]).toBe("frame-ancestors 'none'");
  expect(headers["x-content-type-options"]).toBe("nosniff");
});

test("signing up logs you in", async ({ page }) => {
  const newEmail = `${randomUUID()}@example.com`;
  await page.goto("/signup");

  await submitForm(page, "Sign up", newEmail, PASSWORD);

  await expectHomePageOf(page, newEmail);
});

test("a wrong password is refused, then the right one works", async ({
  page,
}) => {
  await page.goto("/login");

  await submitForm(page, "Log in", EMAIL, "wrong password");
  await expect(page.getByText("Wrong email or password.")).toBeVisible();

  await submitForm(page, "Log in", EMAIL, PASSWORD);
  await expectHomePageOf(page, EMAIL);
});

test("switching between the forms forgets the typed password", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);

  await page.getByRole("link", { name: "Create an account" }).click();
  await expect(
    page.getByRole("heading", { name: "Create your account" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Log in" }).click();

  await expectLoginPage(page);
  await expect(
    page.getByLabel("Password", { exact: true }).filter({ visible: true }),
  ).toHaveValue("");
});

test("a visitor who is already logged in skips both forms", async ({
  page,
}) => {
  await logIn(page);

  for (const url of ["/login", "/signup"]) {
    await page.goto(url);
    await expectHomePageOf(page, EMAIL);
  }
});

test("the landing page leads a logged-in visitor into the app", async ({
  page,
}) => {
  await logIn(page);

  await page.goto("/");
  await expect(page.getByRole("link", { name: "Log in" })).toBeHidden();
  await page.getByRole("link", { name: "Open app" }).click();

  await expectHomePageOf(page, EMAIL);
});

test("logging out ends the login", async ({ page }) => {
  await logIn(page);

  await page.getByRole("button", { name: "Log out" }).click();
  await expectLoginPage(page);

  await page.goto("/home");
  await expectLoginPage(page);
});

test("Back after logging out shows nothing private", async ({ page }) => {
  await logIn(page);
  // Logging out replaces the current page in the history, so Back needs an earlier one to return to.
  await page.goto("/home?opened=again");
  await expectHomePageOf(page, EMAIL);
  await page.getByRole("button", { name: "Log out" }).click();
  await expectLoginPage(page);

  await page.goBack();

  await expectLoginPage(page);
  await expect(page.getByText(EMAIL)).toBeHidden();
});

test("Back never reuses the redirect Next.js gives its own background requests", async ({
  page,
  context,
  request,
}) => {
  await logIn(page);
  // Or the home page's own background requests could still be under way, and the redirect may not be kept.
  await page.waitForLoadState("networkidle");
  await context.clearCookies();
  // Next.js asks for the chart in the background, and that request is redirected to the login page.
  await page.getByRole("link", { name: "Open chart" }).click();
  await expectLoginPage(page);
  await page.goto("/signup");

  await page.goBack();

  await expectLoginPage(page);
  // Only that redirect is never kept: prefetches and pages still have the caching Next.js gives them.
  const prefetch = await request.get("/login", {
    headers: {
      rsc: "1",
      "next-router-prefetch": "1",
      "next-router-segment-prefetch": "/_tree",
    },
  });
  expect(prefetch.headers()["cache-control"]).not.toContain("no-store");
  const loginPage = await request.get("/login");
  expect(loginPage.headers()["cache-control"]).toContain("private");
});

async function logIn(page: Page) {
  await page.goto("/login");
  await submitForm(page, "Log in", EMAIL, PASSWORD);
  await expectHomePageOf(page, EMAIL);
}

async function submitForm(
  page: Page,
  buttonName: "Log in" | "Sign up",
  email: string,
  password: string,
) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: buttonName }).click();
}

async function expectHomePageOf(page: Page, email: string) {
  await expect(page).toHaveURL(/\/home(\?|$)/);
  await expect(page.getByText(email)).toBeVisible();
  await expect(page.getByText("Role: viewer")).toBeVisible();
}

async function expectLoginPage(page: Page) {
  await expect(page).toHaveURL("/login");
  await expect(page.getByRole("heading", { name: "Log in" })).toBeVisible();
}

/** The target's colour is on the canvas, so the drawing works and found its colours. */
async function expectDrawing(page: Page) {
  await expect
    .poll(() =>
      page.locator("canvas").evaluate((canvas: HTMLCanvasElement) => {
        const pixels = canvas
          .getContext("2d")
          ?.getImageData(0, 0, canvas.width, canvas.height).data;
        const [red, green, blue] = [0x62, 0xc4, 0xb3];
        return pixels?.some(
          (value, index) =>
            index % 4 === 0 &&
            value === red &&
            pixels[index + 1] === green &&
            pixels[index + 2] === blue,
        );
      }),
    )
    .toBe(true);
}
