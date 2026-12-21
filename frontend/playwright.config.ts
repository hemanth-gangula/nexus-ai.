import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  // Compiles every route once before the tests (see e2e/global-setup.ts).
  globalSetup: "./e2e/global-setup.ts",
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: [
    ["list"],
    ["html", { outputFolder: "../browser-test-artifacts/html-report", open: "never" }],
    ["json", { outputFile: "../browser-test-artifacts/results.json" }],
  ],
  use: {
    baseURL: "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "on",
    video: "retain-on-failure",
  },
  // Default assertion timeout raised from Playwright's 5s default: most
  // assertions here wait on a real round trip to a cloud Neon database
  // (sometimes cold-starting), not a mocked/local one. Found via a real
  // failure - a KPI computation was still mid-flight ("Computing…",
  // disabled) when the 5s default elapsed, not actually broken.
  expect: { timeout: 10_000 },
  // Per-test budget: most tests register an account and then wait on several
  // round trips to remote Neon (see DASHBOARD_TIMEOUT in e2e/helpers.ts).
  timeout: 60_000,
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "..\\backend\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8000",
      cwd: "../backend",
      url: "http://localhost:8000/api/v1/health",
      reuseExistingServer: true,
      // The RAG module imports sentence-transformers/torch at startup,
      // which is considerably slower to import (cold) than the rest of
      // the app - 30s was enough before Module 8, not after. On 2026-12-21
      // one cold start took 83s and another passed 120s, hence 240s.
      timeout: 240_000,
    },
    {
      command: "npm run dev",
      url: "http://localhost:3000",
      reuseExistingServer: true,
      timeout: 60_000,
    },
  ],
});
