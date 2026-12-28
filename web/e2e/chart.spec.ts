import { expect, type Page, test } from "@playwright/test";

/** The account and coin `backend/tests/e2e/reset.py` creates before each run. */
const EMAIL = "bob@example.com";
const PASSWORD = "correct horse battery";
const COIN = "BTC/USDT";

const DAY_MS = 86_400_000;
const NETWORK_DELAY_MS = 300;
const DRAG_COUNT = 12;

for (const { device, viewport } of [
  { device: "a laptop", viewport: { width: 1280, height: 800 } },
  { device: "a phone", viewport: { width: 390, height: 780 } },
]) {
  test(`reading a coin's history on ${device}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.route("**/api/market-data/**", async (route) => {
      await new Promise((resolve) => setTimeout(resolve, NETWORK_DELAY_MS));
      await route.continue();
    });
    await logIn(page);
    await page.getByRole("link", { name: "Open chart" }).click();
    await expect(chartOf(page)).toHaveAttribute("aria-valuetext", /close/);
    await expect(page.getByRole("button", { name: COIN })).toBeVisible();

    await test.step("dragging back always shows older candles", async () => {
      await switchTo(page, "1m");
      let lastTime = await timeOnScreen(page);
      for (let i = 0; i < DRAG_COUNT; i++) {
        await drag(page, "to older candles");
        const time = await timeOnScreen(page);
        expect(time).toBeLessThan(lastTime);
        lastTime = time;
      }
      await expect(page.getByText("Couldn't load more candles.")).toBeHidden();
    });

    const day = new Date(Date.now() - 5 * DAY_MS).toISOString().slice(0, 10);
    await test.step("Go to opens a date, and a switch keeps it", async () => {
      await page.getByRole("button", { name: "Go to a date" }).click();
      await page.getByLabel("From").fill(day);
      await page.getByRole("button", { name: "Go", exact: true }).click();
      await expect(page).toHaveURL(/from=/);
      const from = new URL(page.url()).searchParams.get("from");

      await switchTo(page, "15m");

      await expect(page).toHaveURL(/timeframe=15m/);
      expect(new URL(page.url()).searchParams.get("from")).toBe(from);
    });

    await test.step("dragging forwards shows newer candles", async () => {
      await switchTo(page, "1m");
      const time = await timeOnScreen(page);
      await drag(page, "to newer candles");
      expect(await timeOnScreen(page)).toBeGreaterThan(time);
    });

    await test.step("Latest goes back, and a switch stays there", async () => {
      await page.getByRole("button", { name: "Latest" }).click();
      await expect(page).not.toHaveURL(/from=/);

      await switchTo(page, "1h");

      await expect(page.getByRole("button", { name: "Latest" })).toBeHidden();
      await expect(page).not.toHaveURL(/from=/);
    });
  });
}

async function logIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
}

function chartOf(page: Page) {
  return page.getByRole("slider");
}

async function switchTo(page: Page, timeframe: string) {
  await page
    .getByRole("button", { name: timeframe, exact: true })
    .filter({ visible: true })
    .click();
  await expect(page.getByText("Loading...")).toBeHidden();
}

/** The open time of the last candle on screen, once the pointer is off the chart and two readings agree. */
async function timeOnScreen(page: Page): Promise<number> {
  await page.mouse.move(0, 0);
  const readTime = async () =>
    Number(await chartOf(page).getAttribute("aria-valuenow"));
  let time = Number.NaN;
  await expect
    .poll(async () => {
      const earlierTime = time;
      time = await readTime();
      return time === earlierTime;
    })
    .toBe(true);
  return time;
}

async function drag(
  page: Page,
  direction: "to older candles" | "to newer candles",
) {
  const box = await chartOf(page).boundingBox();
  if (!box) {
    throw new Error("The chart isn't on the page.");
  }

  const left = box.x + box.width * 0.1;
  const right = box.x + box.width * 0.7;
  const y = box.y + box.height / 2;
  const [start, end] =
    direction === "to older candles" ? [left, right] : [right, left];
  await page.mouse.move(start, y);
  await page.mouse.down();
  await page.mouse.move(end, y, { steps: 5 });
  await page.mouse.up();
}
