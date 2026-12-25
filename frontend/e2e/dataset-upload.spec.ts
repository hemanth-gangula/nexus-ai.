import path from "path";

import { expect, test, type Page } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// As of 2026-12-18, backend/.env holds a real Neon DATABASE_URL, so these
// flows run against a live database instead of being BLOCKED. As of
// 2026-12-21 it also holds a real GROQ_API_KEY, so the AI assistant and
// multi-agent tests make real LLM calls and assert on real answers. Still
// BLOCKED: a live n8n instance (automation's *approved* trigger path) - that
// assertion checks the honest pending/not-configured state, not a faked
// success. (The no-key "blocked" path is covered by backend tests, which
// force it explicitly.)
//
// Tests run in serial mode sharing one page/dataset, since most of them
// depend on a dataset that was uploaded by an earlier test in this file -
// Playwright gives each test() a fresh page by default, so without `serial`
// mode and a shared `page` fixture, each test would start from a blank
// dashboard with no dataset to click into.
test.describe.configure({ mode: "serial" });

test.describe("dataset-driven workflows against the real database", () => {
  let page: Page;

  test.beforeAll(async ({ browser }) => {
    page = await browser.newPage();
    await registerNewAccount(page, uniqueEmail("e2e-dataset-flow"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
    await page.goto("/dashboard/datasets");
  });

  test.afterAll(async () => {
    await page.close();
  });

  test("uploading a real CSV through the dropzone creates and lists a dataset", async () => {
    const fileInput = page.getByTestId("dataset-file-input");
    await fileInput.setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
    await expect(page.getByText(/Imported \d+ rows/i)).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("dataset-row")).toHaveCount(1);
  });

  test("uploading an unsupported file type reports failure without crashing the page", async () => {
    const fileInput = page.getByTestId("dataset-file-input");
    await fileInput.setInputFiles(path.join(__dirname, "fixtures", "unsupported.txt"));
    await expect(page.getByTestId("dataset-dropzone")).toBeVisible();
    // react-dropzone's accept filter blocks this client-side - still just 1
    // dataset from the previous test, not a second (failed) one.
    await expect(page.getByTestId("dataset-row")).toHaveCount(1);
  });

  test("viewing a dataset's quality profile shows the explainable score breakdown", async () => {
    await page.getByTestId("view-profile-link").first().click();
    await expect(page.getByTestId("quality-score")).toBeVisible();
    await expect(page.getByTestId("profile-column-row")).toHaveCount(5);
    await page.goBack();
  });

  test("computing a KPI on the analytics page renders a real chart from dataset values", async () => {
    await page.getByTestId("view-analytics-link").first().click();
    await page.getByTestId("metric-column-select").selectOption("revenue");
    await page.getByTestId("groupby-column-select").selectOption("region");
    await page.getByTestId("compute-kpi-button").click();
    await expect(page.getByTestId("kpi-result")).toBeVisible();
    // The chart is a second round trip after the KPI one, so it gets the same
    // headroom as uploads. (It used to hang here for real: BUG_FIX_LOG #20.)
    await expect(page.getByTestId("analytics-chart")).toBeVisible({ timeout: 30_000 });

    // The chart builder: one bar per region with its total, then a heatmap.
    const builder = page.getByTestId("chart-builder");
    await builder.getByTestId("chart-draw").click();
    await expect(builder.getByTestId("chart-title")).toHaveText("Total revenue by region");
    await expect(builder.locator(".js-plotly-plot")).toContainText("East", { timeout: 30_000 });
    await builder.getByTestId("chart-type-heatmap").click();
    await builder.getByTestId("chart-draw").click();
    await expect(builder.getByTestId("chart-title")).toHaveText("Rows by region and product");
    await page.goBack();
  });

  test("running a forecast on the ML page renders observed vs. forecast points", async () => {
    await page.getByTestId("view-ml-link").first().click();
    await page.getByTestId("forecast-date-column").selectOption("order_date");
    await page.getByTestId("forecast-metric-column").selectOption("revenue");
    await page.getByTestId("run-forecast-button").click();
    await expect(page.getByTestId("forecast-result")).toBeVisible();
    await page.goBack();
  });

  test("saving two forecast methods versions them and compares them side by side", async () => {
    await page.getByTestId("view-ml-link").first().click();
    await expect(page.getByTestId("model-registry-empty")).toBeVisible();
    await page.getByTestId("forecast-date-column").selectOption("order_date");
    await page.getByTestId("forecast-metric-column").selectOption("revenue");

    await page.getByTestId("compare-forecast-methods").click();
    await expect(page.getByTestId("forecast-compare-row")).toHaveCount(3);

    for (const method of ["linear_trend", "naive"]) {
      await page.getByTestId("forecast-method").selectOption(method);
      await page.getByTestId("run-forecast-button").click();
      await expect(page.getByTestId("forecast-result")).toContainText(method === "naive" ? "Naive" : "Linear trend");
      await page.getByTestId("save-forecast-model").click();
    }
    const rows = page.getByTestId("model-row");
    await expect(rows).toHaveCount(2);
    await expect(rows.first()).toContainText("v2");

    await page.getByTestId("model-compare-checkbox").nth(0).check();
    await page.getByTestId("model-compare-checkbox").nth(1).check();
    await expect(page.getByTestId("model-compare")).toContainText("Comparing 2 models");
    await expect(page.getByTestId("model-compare-best").first()).toBeVisible();

    await rows.first().getByTestId("model-accuracy-button").click();
    await expect(page.getByTestId("model-accuracy")).toContainText("Upload newer data");
    await page.goBack();
  });

  test("previewing an ETL transformation shows a non-destructive row-count change", async () => {
    await page.getByTestId("view-etl-link").first().click();
    await page.getByTestId("add-step-drop_duplicate_rows").click();
    await page.getByTestId("preview-button").click();
    await expect(page.getByTestId("preview-result")).toBeVisible();

    // Steps have real settings: total revenue per region.
    await page.getByTestId("add-step-aggregate").click();
    const step = page.getByTestId("step-1");
    await expect(step.getByTestId("step-problem")).toHaveText("Choose at least one column to group by.");
    await expect(page.getByTestId("preview-button")).toBeDisabled();
    await step.getByRole("button", { name: "region" }).click();
    await step.getByLabel("Column to summarise").selectOption("revenue");
    await page.getByTestId("preview-button").click();
    const table = page.getByTestId("preview-table");
    await expect(table).toContainText("revenue_sum");
    await expect(table).toContainText("5,401.25");
    await page.goBack();
  });

  test("asking the AI assistant a question returns a real, query-grounded answer (live Groq)", async () => {
    test.setTimeout(120_000);
    await page.getByTestId("view-ai-link").first().click();
    await page.getByTestId("ai-question-input").fill("What is the total revenue for each region?");
    await page.getByTestId("ai-ask-button").click();
    // Real LLM round trip (generate SQL -> validate -> DuckDB -> explain).
    const result = page.getByTestId("ai-result");
    await expect(result).toBeVisible({ timeout: 60_000 });
    // East's revenue in fixtures/sample-sales.csv sums to 5401.25 - this
    // comes from the executed query's rows, not from the model's prose.
    await expect(result.locator("table")).toContainText("East");
    // The chat formats numbers with thousands separators.
    await expect(result.locator("table")).toContainText("5,401.25");
    await page.goBack();
  });

  test("generating a PDF report lists it for download", async () => {
    await page.getByTestId("view-reports-link").first().click();
    await page.getByTestId("generate-report-button").click();
    await expect(page.getByTestId("report-row").first()).toBeVisible();
    await expect(page.getByTestId("download-report-button").first()).toBeVisible();
    await page.goBack();
  });

  test("creating and evaluating a threshold alert rule records a triggered event", async () => {
    await page.getByTestId("view-alerts-link").first().click();
    await page.getByTestId("alert-name-input").fill("Revenue over 1000");
    await page.getByTestId("alert-metric-column-select").selectOption("revenue");
    await page.getByTestId("alert-condition-select").selectOption("gt");
    await page.getByTestId("alert-threshold-value-input").fill("1000");
    await page.getByTestId("create-alert-rule-button").click();
    await expect(page.getByTestId("alert-rule-row")).toHaveCount(1);

    await page.getByTestId("evaluate-alert-rule-button").click();
    await expect(page.getByTestId("alert-event-row").first()).toBeVisible();
    await expect(page.getByTestId("alert-event-row").first()).toContainText("breaches");
    await page.goBack();
  });
});

test.describe("document and agent workflows against the real database", () => {
  test("uploading a document and searching returns a grounded excerpt with a citation", async ({ page }) => {
    await registerNewAccount(page, uniqueEmail("e2e-rag-flow"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    await page.goto("/dashboard/documents");
    const fileInput = page.getByTestId("document-file-input");
    await fileInput.setInputFiles(path.join(__dirname, "fixtures", "sample-report.txt"));
    await expect(page.getByTestId("document-row")).toHaveCount(1, { timeout: 30_000 });

    await page.getByTestId("document-search-input").fill("How much revenue did the company make?");
    await page.getByTestId("document-search-button").click();
    await expect(page.getByTestId("search-results")).toBeVisible();
  });

  test("asking a question about uploaded documents returns a cited answer (live Groq)", async ({ page }) => {
    test.setTimeout(150_000);
    await registerNewAccount(page, uniqueEmail("e2e-rag-ask"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    await page.goto("/dashboard/documents");
    await page.getByTestId("document-file-input").setInputFiles(path.join(__dirname, "fixtures", "sample-report.txt"));
    await expect(page.getByTestId("document-row")).toHaveCount(1, { timeout: 30_000 });

    await page.getByTestId("document-ask-input").fill("How much revenue did the company make?");
    await page.getByTestId("document-ask-button").click();
    await expect(page.getByTestId("document-ask-result")).toBeVisible({ timeout: 90_000 });
    await expect(page.getByTestId("document-ask-answer")).not.toBeEmpty();
    // The answer cites the uploaded report, and the cited excerpt is listed as a source.
    await expect(page.getByTestId("citation-marker").first()).toBeVisible();
    await expect(page.locator('[data-testid="document-ask-source"][data-cited="true"]').first()).toContainText(
      "sample-report.txt"
    );
    await expect(page.getByTestId("quality-check")).toHaveCount(3);
  });

  test("labelling a test question and running the search quality evaluation scores retrieval", async ({ page }) => {
    test.setTimeout(150_000);
    await registerNewAccount(page, uniqueEmail("e2e-rag-eval"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    await page.goto("/dashboard/documents");
    await page.getByTestId("document-file-input").setInputFiles(path.join(__dirname, "fixtures", "sample-report.txt"));
    await expect(page.getByTestId("document-row")).toHaveCount(1, { timeout: 30_000 });

    await page.getByTestId("search-quality-link").click();
    // First visit compiles the page in dev mode: give it the dashboard's headroom.
    await expect(page.getByTestId("eval-no-cases")).toBeVisible({ timeout: DASHBOARD_TIMEOUT });
    await expect(page.getByTestId("run-evaluation")).toBeDisabled();

    await page.getByTestId("eval-question").fill("How much money did we make in the third quarter?");
    await page.getByTestId("eval-expected").fill("$5.2 million");
    await page.getByTestId("add-eval-case").click();
    await expect(page.getByTestId("eval-case")).toContainText("1 matching passage");

    await page.getByTestId("eval-k").selectOption("1");
    await page.getByTestId("run-evaluation").click();
    await expect(page.getByTestId("eval-metric-hit_rate")).toHaveText("100%", { timeout: 60_000 });
    await expect(page.getByTestId("eval-mode-row")).toHaveCount(4);
    await expect(page.getByTestId("eval-case-result")).toHaveAttribute("data-hit", "true");
  });

  test("asking the multi-agent team about a dataset runs agents and returns a synthesized answer (live Groq)", async ({ page }) => {
    test.setTimeout(240_000);
    await registerNewAccount(page, uniqueEmail("e2e-agent-flow"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    await page.goto("/dashboard/datasets");
    await page.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
    await expect(page.getByText(/Imported \d+ rows/i)).toBeVisible({ timeout: 30_000 });

    await page.goto("/dashboard/agents");
    const select = page.getByTestId("agent-dataset-select");
    await expect(select.locator("option")).toHaveCount(2);
    await select.selectOption({ index: 1 });
    await page.getByTestId("agent-question-input").fill("Which region has the highest total revenue?");
    await page.getByTestId("agent-ask-button").click();

    const log = page.getByTestId("agent-execution-log");
    await expect(log).toBeVisible({ timeout: 90_000 });
    await expect(log).toContainText("Supervisor");
    await expect(log).toContainText("Final answer");
    await expect(log.locator("li", { hasText: /^error / })).toHaveCount(0);
    await expect(page.getByTestId("agent-final-answer")).toContainText("East", { timeout: 10_000 });

    // A follow-up is understood from the conversation and shown as a full question.
    await page.getByTestId("agent-question-input").fill("And which one was lowest?");
    await page.getByTestId("agent-question-input").press("Enter");
    await expect(page.getByTestId("agent-turn")).toHaveCount(2, { timeout: 90_000 });
    await expect(page.getByTestId("agent-resolved-question")).toContainText(/region/i);
    await expect(page.getByTestId("agent-final-answer").nth(1)).toContainText("North");

    // The chat is saved: after a reload it's in the list and opens with both turns.
    await page.evaluate(() => sessionStorage.clear());
    await page.reload();
    await expect(page.getByTestId("agent-question-input")).toBeVisible();
    await expect(page.getByTestId("agent-turn")).toHaveCount(0);
    // Desktop width: the chat list is in the sidebar.
    await expect(page.getByTestId("agent-conversation")).toHaveCount(1, { timeout: 20_000 });
    await expect(page.getByTestId("agent-conversation")).toContainText("2 questions");
    await page.getByTestId("agent-conversation").click();
    await expect(page.getByTestId("agent-turn")).toHaveCount(2, { timeout: 20_000 });
  });

  test("requesting a workflow trigger without approval is recorded as pending", async ({ page }) => {
    await registerNewAccount(page, uniqueEmail("e2e-automation-flow"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    await page.goto("/dashboard/automation");
    await page.getByTestId("trigger-workflow-button").click();
    await expect(page.getByTestId("automation-history-row").first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("automation-history-row").first()).toContainText("Needs approval");
    await expect(page.getByTestId("automation-requested-by").first()).toHaveText("Requested by you");

    // The person who asked can withdraw it; it stays in the history, closed.
    await page.getByTestId("dismiss-pending-button").first().click();
    await page.getByTestId("dismiss-reason-input").fill("Asked by mistake");
    await page.getByTestId("confirm-dismiss-button").click();
    const row = page.getByTestId("automation-history-row").first();
    await expect(row).toHaveAttribute("data-status", "dismissed", { timeout: 15_000 });
    await expect(page.getByTestId("automation-dismissed-by").first()).toContainText("Withdrawn by you");
    await expect(page.getByTestId("automation-dismissed-by").first()).toContainText("Asked by mistake");
    await expect(row.getByTestId("approve-pending-button")).toHaveCount(0);
  });
});
