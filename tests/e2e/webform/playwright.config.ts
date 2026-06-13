/**
 * Playwright config for the T043 web-form E2E suite.
 *
 * Scoped to this directory so the Python e2e tests under
 * `tests/e2e/*.py` are not disturbed by the Node toolchain. Run with:
 *
 *   cd tests/e2e/webform
 *   npm install
 *   STAGING_BASE_URL=https://<staging>.example.com \
 *   STAGING_API_TOKEN=...                          \
 *   STAGING_MAILBOX_API=...                        \
 *   STAGING_MAILBOX_TOKEN=...                      \
 *   npx playwright test
 *
 * Add `RUN_CHAOS=1` to enable the pod-kill scenario.
 */

import { defineConfig, devices } from "@playwright/test";

const BASE_URL = process.env.STAGING_BASE_URL ?? "http://localhost:3000";

export default defineConfig({
  testDir: ".",
  testMatch: /.*\.spec\.ts$/,
  timeout: 10 * 60 * 1000, // 10 min ceiling — chaos run is the slow one
  expect: { timeout: 30_000 },
  fullyParallel: false, // chaos test must not race the golden path
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ["list"],
    ["junit", { outputFile: "playwright-report/junit.xml" }],
    ["html", { outputFolder: "playwright-report/html", open: "never" }],
  ],
  use: {
    baseURL: BASE_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
    extraHTTPHeaders: { "x-e2e-source": "phase3-webform-e2e" },
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
  ],
});
