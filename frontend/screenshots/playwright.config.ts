import { defineConfig, devices } from "@playwright/test";

// Makes the README screenshots (docs/screenshots) from the running app:
//   npx playwright test --config screenshots/playwright.config.ts
// Needs the backend (port 8000) and frontend (port 3000) running. It registers
// a fresh demo account with made-up names and uses the sample files in e2e/fixtures.
export default defineConfig({
  testDir: ".",
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  timeout: 300_000,
  expect: { timeout: 30_000 },
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://localhost:3000",
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    colorScheme: "dark",
  },
});
