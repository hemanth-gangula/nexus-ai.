import path from "path";

import { expect, test, type Locator, type Page } from "@playwright/test";

// README screenshots: a demo organization goes through the main features.
// Names are made up; the data is the sample files in e2e/fixtures.
const OUT = path.join(__dirname, "..", "..", "docs", "screenshots");
const FIXTURES = path.join(__dirname, "..", "e2e", "fixtures");

async function shot(page: Page, name: string) {
  await page.waitForTimeout(600); // let charts and transitions settle
  await page.screenshot({ path: path.join(OUT, `${name}.png`) });
}

/** Scrolls so `el` starts just below the sticky top bar, then takes the viewport. */
async function shotAt(page: Page, el: Locator, name: string, offset = 84) {
  await el.evaluate((node, off) => window.scrollTo(0, node.getBoundingClientRect().top + window.scrollY - off), offset);
  await shot(page, name);
}

async function datasetTab(page: Page, file: string, link: string) {
  await page.goto("/dashboard/datasets");
  await page.getByTestId("dataset-row").filter({ hasText: file }).getByTestId(link).click();
}

test("README screenshots", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading").first()).toBeVisible();
  await shot(page, "01-landing");

  await page.goto("/register");
  await page.getByTestId("organization_name").fill("Northwind Retail");
  await page.getByTestId("full_name").fill("Demo Analyst");
  await page.getByTestId("email").fill(`demo+${Date.now()}@example.com`);
  await page.getByTestId("password").fill("correct-horse-battery-staple");
  await page.getByTestId("submit").click();
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: 30_000 });

  await page.goto("/dashboard/datasets");
  // The page is ready (and listening for files) once the empty list has loaded.
  await expect(page.getByTestId("datasets-empty-state")).toBeVisible();
  const input = page.getByTestId("dataset-file-input");
  for (const [file, rows] of [["customers-current.csv", 40], ["sample-sales.csv", null], ["customers-churn.csv", 400]] as const) {
    await input.setInputFiles(path.join(FIXTURES, file));
    await expect(page.getByText(rows ? `Imported ${rows} rows from ${file}` : new RegExp(`Imported \\d+ rows from ${file}`))).toBeVisible();
  }
  await expect(page.getByTestId("dataset-row")).toHaveCount(3);
  await expect(page.locator("[data-sonner-toast]")).toHaveCount(0, { timeout: 20_000 });
  await page.mouse.move(0, 0);
  await shot(page, "03-datasets");

  // Profile: how each column's values are spread.
  await datasetTab(page, "customers-churn.csv", "view-profile-link");
  await expect(page.getByTestId("quality-score")).toBeVisible();
  const spread = page.getByTestId("column-distributions");
  await expect(spread.getByTestId("column-distribution")).toHaveCount(8);
  await shotAt(page, spread, "04-profile");

  // Analytics: a KPI with its chart, then the chart builder.
  await datasetTab(page, "sample-sales.csv", "view-analytics-link");
  await page.getByTestId("metric-column-select").selectOption("revenue");
  await page.getByTestId("groupby-column-select").selectOption("region");
  await page.getByTestId("compute-kpi-button").click();
  await expect(page.getByTestId("analytics-chart")).toBeVisible();
  await page.getByTestId("chart-builder").getByTestId("chart-draw").click();
  await expect(page.getByTestId("chart-builder").locator(".js-plotly-plot")).toContainText("East");
  await shotAt(page, page.getByTestId("kpi-result"), "05-analytics");

  // Prediction: churn, with drivers and the comparison to the baseline.
  await datasetTab(page, "customers-churn.csv", "view-ml-link");
  const prediction = page.getByTestId("prediction-section");
  await prediction.getByTestId("prediction-target").selectOption("churned");
  await prediction.getByTestId("run-prediction-button").click();
  await expect(prediction.getByTestId("prediction-summary")).toBeVisible({ timeout: 120_000 });
  await shotAt(page, prediction.getByTestId("prediction-summary"), "06-prediction", 78);

  // Clean / Transform: total revenue per region, previewed.
  await datasetTab(page, "sample-sales.csv", "view-etl-link");
  await page.getByTestId("add-step-aggregate").click();
  const step = page.getByTestId("step-0");
  await step.getByRole("button", { name: "region" }).click();
  await step.getByLabel("Column to summarise").selectOption("revenue");
  await page.getByTestId("preview-button").click();
  await expect(page.getByTestId("preview-table")).toContainText("revenue_sum");
  await shot(page, "07-clean-transform");

  // Ask AI (one live model call): the answer comes from a checked, read-only query.
  await datasetTab(page, "sample-sales.csv", "view-ai-link");
  await page.getByTestId("ai-question-input").fill("What is the total revenue for each region?");
  await page.getByTestId("ai-ask-button").click();
  const answer = page.getByTestId("ai-result");
  try {
    await expect(answer.locator("table")).toContainText("East", { timeout: 90_000 });
    await shot(page, "08-ask-ai");
  } catch {
    console.warn("Ask AI didn't answer (no model key or quota): 08-ask-ai.png not updated");
  }

  // The overview with data, and AI observability with the question logged.
  await page.goto("/dashboard");
  await expect(page.getByTestId("dashboard-heading")).toBeVisible();
  await page.waitForTimeout(2500);
  await shot(page, "02-overview");
  await page.goto("/dashboard/ai-observability");
  await expect(page.getByText("Response time (median)")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator(".js-plotly-plot").first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Loading chart…")).toHaveCount(0, { timeout: 60_000 });
  await page.waitForTimeout(1500);
  await shot(page, "09-ai-observability");
});
