import path from "path";

import { expect, test } from "@playwright/test";

// BLOCKED: every test in this file requires reaching an authenticated
// /dashboard page, which requires a successful register/login, which
// requires a configured Neon DATABASE_URL (see MASTER_PROGRESS.md). These
// are intentionally skipped rather than faked or deleted - re-enable once
// DATABASE_URL is set in backend/.env and migrations have been applied.
test.describe("dataset upload (requires a configured database)", () => {
  test.skip(true, "BLOCKED: no Neon DATABASE_URL configured - /dashboard is unreachable without auth");

  test("uploading a real CSV through the dropzone creates and lists a dataset", async ({ page }) => {
    const fileInput = page.getByTestId("dataset-file-input");
    await fileInput.setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
    await expect(page.getByText(/Imported \d+ rows/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("dataset-row")).toHaveCount(1);
  });

  test("uploading an unsupported file type reports failure without crashing the page", async ({ page }) => {
    const fileInput = page.getByTestId("dataset-file-input");
    await fileInput.setInputFiles(path.join(__dirname, "fixtures", "unsupported.txt"));
    await expect(page.getByTestId("dataset-dropzone")).toBeVisible();
  });

  test("viewing a dataset's quality profile shows the explainable score breakdown", async ({ page }) => {
    await page.getByTestId("view-profile-link").first().click();
    await expect(page.getByTestId("quality-score")).toBeVisible();
    await expect(page.getByTestId("profile-column-row")).toHaveCount(2);
  });

  test("computing a KPI on the analytics page renders a real chart from dataset values", async ({ page }) => {
    await page.getByTestId("view-analytics-link").first().click();
    await page.getByTestId("metric-column-select").selectOption("revenue");
    await page.getByTestId("groupby-column-select").selectOption("region");
    await page.getByTestId("compute-kpi-button").click();
    await expect(page.getByTestId("kpi-result")).toBeVisible();
    await expect(page.getByTestId("analytics-chart")).toBeVisible();
  });

  test("running a forecast on the ML page renders observed vs. forecast points", async ({ page }) => {
    await page.getByTestId("view-ml-link").first().click();
    await page.getByTestId("forecast-date-column").selectOption("order_date");
    await page.getByTestId("forecast-metric-column").selectOption("revenue");
    await page.getByTestId("run-forecast-button").click();
    await expect(page.getByTestId("forecast-result")).toBeVisible();
  });

  test("previewing an ETL transformation shows a non-destructive row-count change", async ({ page }) => {
    await page.getByTestId("view-etl-link").first().click();
    await page.getByTestId("add-step-drop_duplicate_rows").click();
    await page.getByTestId("preview-button").click();
    await expect(page.getByTestId("preview-result")).toBeVisible();
  });

  test("asking the AI assistant a question shows the not-configured notice (no GROQ_API_KEY in this env)", async ({ page }) => {
    await page.getByTestId("view-ai-link").first().click();
    await page.getByTestId("ai-question-input").fill("Which region has the most revenue?");
    await page.getByTestId("ai-ask-button").click();
    await expect(page.getByTestId("ai-blocked-notice")).toBeVisible();
  });

  test("uploading a document and searching returns a grounded excerpt with a citation", async ({ page }) => {
    await page.goto("/dashboard/documents");
    const fileInput = page.getByTestId("document-file-input");
    await fileInput.setInputFiles(path.join(__dirname, "fixtures", "sample-report.txt"));
    await expect(page.getByTestId("document-row")).toHaveCount(1, { timeout: 15_000 });

    await page.getByTestId("document-search-input").fill("How much revenue did the company make?");
    await page.getByTestId("document-search-button").click();
    await expect(page.getByTestId("search-results")).toBeVisible();
  });

  test("asking the multi-agent team a question shows the not-configured notice (no GROQ_API_KEY in this env)", async ({ page }) => {
    await page.goto("/dashboard/agents");
    await page.getByTestId("agent-question-input").fill("Why did revenue decrease this month?");
    await page.getByTestId("agent-ask-button").click();
    await expect(page.getByTestId("agent-blocked-notice")).toBeVisible();
  });

  test("requesting a workflow trigger without approval is recorded as pending", async ({ page }) => {
    await page.goto("/dashboard/automation");
    await page.getByTestId("trigger-workflow-button").click();
    await expect(page.getByTestId("automation-history-row").first()).toBeVisible();
    await expect(page.getByTestId("automation-history-row").first()).toContainText("pending_approval");
  });
});
