import { defineConfig, devices } from "@playwright/test";

const SITE_URL = "http://localhost:3100";
const BACKEND_URL = "http://127.0.0.1:8100";
const IS_CI = Boolean(process.env.CI);

/**
 * End-to-end tests: a real browser against a production build and a real backend, with ports and stores of their
 * own, so your dev servers and data are never touched. Every address is set here, so none comes from
 * `backend/.env`. The passwords are the local-only ones in `compose.yaml`.
 */
export default defineConfig({
  testDir: "e2e",
  forbidOnly: IS_CI,
  // The retry only shows whether a failure is flaky: a flaky test still fails the run.
  retries: IS_CI ? 1 : 0,
  failOnFlakyTests: IS_CI,
  // The tests share one account, and wrong passwords tried at the same moment would lock it.
  workers: 1,
  reporter: IS_CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: SITE_URL, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: devices["Desktop Chrome"] }],
  webServer: [
    {
      name: "backend",
      cwd: "../backend",
      command:
        "uv run python -m tests.e2e.reset && uv run uvicorn app.main:create_app --factory --port 8100 --no-access-log",
      url: `${BACKEND_URL}/health`,
      env: {
        WEB_ORIGIN: SITE_URL,
        DATABASE_URL:
          "postgresql+psycopg://tradechamp:tradechamp@127.0.0.1:5432/tradechamp_e2e",
        VALKEY_URL: "redis://127.0.0.1:6382/1",
        SESSION_COOKIE_SECURE: "false",
        LOG_LEVEL: "WARNING",
      },
      reuseExistingServer: false,
    },
    {
      name: "web",
      command: "bun run build && bun run start --port 3100",
      url: `${SITE_URL}/login`,
      env: { BACKEND_URL },
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
});
