import { expect, type Page, test, type WebSocketRoute } from "@playwright/test";

/** The account and coin `backend/tests/e2e/reset.py` creates before each run. */
const EMAIL = "bob@example.com";
const PASSWORD = "correct horse battery";
const COIN = "BTC/USDT";

const MINUTE_MS = 60_000;
const DAY_MS = 86_400_000;
const TIMEFRAME_LENGTHS_MS: Record<string, number> = {
  "1m": MINUTE_MS,
  "5m": 5 * MINUTE_MS,
  "15m": 15 * MINUTE_MS,
  "1h": 60 * MINUTE_MS,
  "4h": 240 * MINUTE_MS,
  "1d": DAY_MS,
};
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
      const binance = await pretendBinance(page);
      await page.route("**/api/chart/**", async (route) => {
        await new Promise((resolve) => setTimeout(resolve, NETWORK_DELAY_MS));
        await route.continue();
      });
      await logIn(page);
      await page.getByRole("link", { name: "Open chart" }).click();
      await expect(chartOf(page)).toHaveAccessibleDescription(/close/);
      await expect(page.getByRole("button", { name: COIN })).toBeVisible();

      await test.step("the price moves live, and says so when it can't", async () => {
        await expect.poll(() => binance.sendPrice("50000.5")).toBe(true);
        await expect(page).toHaveTitle(/^50,000\.5/);

        await binance.goDown();

        await expect(page.getByText("Not live.")).toBeVisible();
        binance.comeBack();
        await expect(page.getByText("Not live.")).toBeHidden();
      });

      await test.step("dragging back always shows older candles", async () => {
        await switchTo(page, "1m");
        await timeOnScreen(page);
        await chartOf(page).hover();
        for (let i = 0; i < 20; i++) {
          // As slow as a person: the chart zooms once per frame.
          await page.mouse.wheel(0, 100);
          await page.waitForTimeout(50);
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
        await page.getByLabel("Date", { exact: true }).fill(day);
        await page.getByRole("button", { name: "Go", exact: true }).click();
        const startOfDay = new Date(`${day}T00:00`).getTime();
        await expect.poll(() => firstDayOnScreen(page)).toBe(day);

        await switchTo(page, "15m");

        await expect(page).toHaveURL(/timeframe=15m/);
        expect(await firstDayOnScreen(page)).toBe(day);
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
        await expect.poll(() => timeOnScreen(page)).toBeGreaterThan(oldTime);

        await switchTo(page, "1h");

        expect(await timeOnScreen(page)).toBeGreaterThan(oldTime);
      });
    });
  });
}

/** So the tests never depend on the real one. Its price stays the one last sent. */
async function pretendBinance(page: Page) {
  let isDown = false;
  let tradeCount = 1;
  let connection: { socket: WebSocketRoute; candleStart: () => number } | null =
    null;

  await page.route("https://fapi.binance.com/**", (route) => {
    const { searchParams } = new URL(route.request().url());
    const openTime = Number(searchParams.get("startTime"));
    const prices = ["1000", "1000", "1000", "1000"];
    return route.fulfill({
      json: [[openTime, ...prices, "1", openTime + 1, "1", 1]],
      headers: { "access-control-allow-origin": "*" },
    });
  });
  await page.routeWebSocket(/fstream\.binance\.com/, async (socket) => {
    if (isDown) {
      await socket.close();
      return;
    }
    const timeframe = socket.url().split("_").at(-1) ?? "";
    const lengthMs = TIMEFRAME_LENGTHS_MS[timeframe] ?? MINUTE_MS;
    const candleStart = () => Date.now() - (Date.now() % lengthMs);
    connection = { socket, candleStart };
    socket.onMessage((message) => {
      const { id } = JSON.parse(String(message));
      socket.send(JSON.stringify({ result: [], id }));
    });
  });

  return {
    /** False while the chart isn't connected. */
    sendPrice(price: string): boolean {
      if (!connection) {
        return false;
      }
      tradeCount += 1;
      const candle = {
        t: connection.candleStart(),
        o: price,
        h: price,
        l: price,
        c: price,
        v: "1",
        n: tradeCount,
      };
      connection.socket.send(JSON.stringify({ E: Date.now(), k: candle }));
      return true;
    },
    async goDown() {
      isDown = true;
      await connection?.socket.close();
      connection = null;
    },
    comeBack() {
      isDown = false;
    },
  };
}

async function logIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
}

function chartOf(page: Page) {
  return page.getByRole("img", { name: /candles/ });
}

/** "Go to" starts from the day at the left edge. */
async function firstDayOnScreen(page: Page): Promise<string> {
  await page.getByRole("button", { name: "Go to a date" }).click();
  const day = await page.getByLabel("Date", { exact: true }).inputValue();
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Date", { exact: true })).toBeHidden();
  return day;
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
  // The description starts with the candle's time: "Mon 5 Aug 2024 13:15, open ...".
  const readTime = async () => {
    const values = await chartOf(page).getAttribute("aria-description");
    return Date.parse(values?.split(",")[0] ?? "");
  };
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
