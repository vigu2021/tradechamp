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
  await expect(page.getByRole("heading", { name: "Sign up" })).toBeVisible();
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
  await expect(page.getByRole("heading", { name: "Sign up" })).toBeVisible();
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
