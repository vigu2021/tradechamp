import { expect, type Page, test } from "@playwright/test";

/** The account and coin `backend/tests/e2e/reset.py` creates before each run. */
const EMAIL = "bob@example.com";
const PASSWORD = "correct horse battery";
const COIN = "BTC/USDT";

const MINUTE_MS = 60_000;
const DAY_MS = 86_400_000;
const NETWORK_DELAY_MS = 300;
/** More than two requests of 1000 candles, so the chart has to load more on the way. */
const MINUTES_TO_DRAG_BACK = 2500;
const MAX_DRAGS = 60;

const PHONE = {
  viewport: { width: 390, height: 780 },
  hasTouch: true,
  isMobile: true,
};

for (const { device, screen } of [
  { device: "a laptop", screen: { viewport: { width: 1280, height: 800 } } },
  { device: "a phone", screen: PHONE },
]) {
  test.describe(() => {
    test.use(screen);
    test(`reading a coin's history on ${device}`, async ({ page }) => {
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
        await timeOnScreen(page);
        await chartOf(page).focus();
        for (let i = 0; i < 8; i++) {
          // As slow as a person: the chart zooms once per frame.
          await page.keyboard.press("-", { delay: 50 });
        }
        const startTime = await timeOnScreen(page);
        const endTime = startTime - MINUTES_TO_DRAG_BACK * MINUTE_MS;
        let lastTime = startTime;
        for (let i = 0; i < MAX_DRAGS && lastTime > endTime; i++) {
          await drag(page, "to older candles");
          const time = await timeOnScreen(page);
          expect(time).toBeLessThan(lastTime);
          lastTime = time;
        }
        expect(lastTime).toBeLessThanOrEqual(endTime);
        await expect(
          page.getByText("Couldn't load more candles."),
        ).toBeHidden();
      });

      const day = new Date(Date.now() - 5 * DAY_MS).toISOString().slice(0, 10);
      await test.step("Go to opens a date, and a switch keeps it", async () => {
        await page.getByRole("button", { name: "Go to a date" }).click();
        await page.getByLabel("From").fill(day);
        await page.getByRole("button", { name: "Go", exact: true }).click();
        const startOfDay = new Date(`${day}T00:00`).getTime();
        await expect.poll(() => leftEdgeInAddress(page)).toBe(startOfDay);

        await switchTo(page, "15m");

        await expect(page).toHaveURL(/timeframe=15m/);
        expect(leftEdgeInAddress(page)).toBe(startOfDay);
        expect(await timeOnScreen(page)).toBeGreaterThan(startOfDay);
      });

      await test.step("dragging forwards shows newer candles", async () => {
        await switchTo(page, "1m");
        const time = await timeOnScreen(page);
        await drag(page, "to newer candles");
        expect(await timeOnScreen(page)).toBeGreaterThan(time);
      });

      await test.step("goes back to the newest, and a switch stays there", async () => {
        const oldTime = await timeOnScreen(page);
        const newestButton = page.getByRole("button", {
          name: "Newest candle",
        });
        if (screen === PHONE) {
          await newestButton.tap();
        } else {
          await expect(newestButton).toBeHidden();
          await chartOf(page).click({ button: "right" });
          await page.getByRole("button", { name: "Reset chart" }).click();
        }
        await expect(page).not.toHaveURL(/from=/);

        await switchTo(page, "1h");

        expect(await timeOnScreen(page)).toBeGreaterThan(oldTime);
        await expect(page).not.toHaveURL(/from=/);
      });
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

function leftEdgeInAddress(page: Page): number {
  return Date.parse(new URL(page.url()).searchParams.get("from") ?? "");
}

async function switchTo(page: Page, timeframe: string) {
  await page
    .getByRole("button", { name: timeframe, exact: true })
    .filter({ visible: true })
    .click();
  // The name changes once the new candles are on screen.
  await expect(chartOf(page)).toHaveAccessibleName(
    new RegExp(`, ${timeframe}$`),
  );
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
