import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

const fixture = (name: string) => path.join(__dirname, "fixtures", name);

// Save a KPI and a chart under names, reopen them (also from a link), rename
// and delete one, and run a saved KPI on next month's upload, which has the
// same columns.
test("saving, reopening and reusing analyses", async ({ page, context }) => {
  test.setTimeout(180_000);
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await registerNewAccount(page, uniqueEmail("e2e-saved-analyses"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  const input = page.getByTestId("dataset-file-input");
  await input.setInputFiles(fixture("sample-sales.csv"));
  await expect(page.getByText("Imported 10 rows from sample-sales.csv")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("view-analytics-link").first().click();
  await expect(page).toHaveURL(/\/analytics$/);
  const julyAnalytics = page.url();

  const panel = page.getByTestId("saved-analyses");
  const rows = panel.getByTestId("saved-analysis");
  await expect(panel.getByTestId("saved-analyses-empty")).toBeVisible({ timeout: 30_000 });

  // A KPI: computed, then saved under the suggested name.
  await page.getByTestId("metric-column-select").selectOption("revenue");
  await page.getByTestId("groupby-column-select").selectOption("region");
  await page.getByTestId("compute-kpi-button").click();
  await expect(page.getByTestId("kpi-result")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("save-kpi").click();
  await expect(page.getByTestId("analysis-name-input")).toHaveValue("Total revenue by region");
  await page.getByTestId("analysis-save-confirm").click();
  await expect(rows).toHaveCount(1);
  await expect(rows.first().getByTestId("saved-analysis-name")).toHaveText("Total revenue by region");
  await expect(rows.first().getByTestId("saved-analysis-summary")).toHaveText("KPI · Total revenue by region");
  await expect(page.getByTestId("kpi-saved-as")).toHaveText("Saved as “Total revenue by region”");
  await expect(page).toHaveURL(/\?analysis=[0-9a-f-]+$/);
  const kpiLink = page.url();

  // The same name again is refused.
  await page.getByTestId("save-kpi").click();
  await page.getByTestId("analysis-save-confirm").click();
  await expect(page.getByText("This dataset already has an analysis called 'Total revenue by region'.")).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  // A chart: drawn, then saved under a name of our own.
  const builder = page.getByTestId("chart-builder");
  await builder.getByTestId("chart-type-pie").click();
  await builder.getByTestId("chart-draw").click();
  await expect(builder.getByTestId("chart-builder-result")).toBeVisible({ timeout: 30_000 });
  await builder.getByTestId("save-chart").click();
  await expect(page.getByTestId("analysis-name-input")).toHaveValue("Share of total revenue by region");
  await page.getByTestId("analysis-name-input").fill("Revenue share");
  await page.getByTestId("analysis-save-confirm").click();
  await expect(rows).toHaveCount(2);
  await expect(page.getByTestId("chart-saved-as")).toHaveText("Saved as “Revenue share”");
  const chartRow = rows.filter({ hasText: "Revenue share" });
  await expect(chartRow.getByTestId("saved-analysis-summary")).toHaveText("Pie chart · Share of total revenue by region");
  // Changing the chart: it's no longer the saved one.
  await builder.getByTestId("chart-type-bar").click();
  await builder.getByTestId("chart-draw").click();
  await expect(builder.getByTestId("chart-title")).toHaveText("Total revenue by region", { timeout: 30_000 });
  await expect(page.getByTestId("chart-saved-as")).toHaveCount(0);

  // Copy link puts this analysis's address on the clipboard.
  await chartRow.getByRole("button", { name: "Copy a link to Revenue share" }).click();
  await expect(page.getByText("Link copied")).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toMatch(/\/dashboard\/datasets\/[0-9a-f-]+\/analytics\?analysis=[0-9a-f-]+$/);

  // Open runs it again: the pie is drawn with the saved settings.
  await chartRow.getByTestId("saved-analysis-open").click();
  await expect(builder.getByTestId("chart-title")).toHaveText("Share of total revenue by region", { timeout: 30_000 });
  await expect(builder.getByTestId("chart-type-pie")).toHaveAttribute("aria-checked", "true");
  await expect(chartRow).toHaveAttribute("aria-current", "true");

  // A link to the KPI, in a fresh page: opened straight away.
  await page.goto(kpiLink);
  await expect(page.getByTestId("kpi-result")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("metric-column-select")).toHaveValue("revenue");
  await expect(page.getByTestId("groupby-column-select")).toHaveValue("region");
  await expect(page.getByTestId("kpi-saved-as")).toHaveText("Saved as “Total revenue by region”");

  // Rename the KPI; delete the chart (after confirming).
  const kpiRow = rows.filter({ hasText: "KPI ·" });
  await kpiRow.getByRole("button", { name: "Rename Total revenue by region" }).click();
  await kpiRow.getByTestId("saved-analysis-rename-input").fill("Regional revenue");
  await kpiRow.getByTestId("saved-analysis-rename-input").press("Enter");
  await expect(kpiRow.getByTestId("saved-analysis-name")).toHaveText("Regional revenue");
  await rows.filter({ hasText: "Revenue share" }).getByRole("button", { name: "Delete Revenue share" }).click();
  await panel.getByTestId("saved-analysis-confirm-delete").getByRole("button", { name: "Delete" }).click();
  await expect(rows).toHaveCount(1);

  // Next month's upload has the same columns: the saved KPI is offered there.
  await page.goto("/dashboard/datasets");
  await input.setInputFiles(fixture("sales-august.csv"));
  await expect(page.getByText("Imported 4 rows from sales-august.csv")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("dataset-row").filter({ hasText: "sales-august.csv" }).getByTestId("view-analytics-link").click();
  await expect(panel.getByTestId("saved-analyses-empty")).toBeVisible({ timeout: 30_000 });
  const other = panel.getByTestId("saved-analyses-other");
  await expect(other.getByTestId("saved-analysis")).toHaveCount(1);
  await expect(other).toContainText("From sample-sales.csv");
  await other.getByRole("button", { name: "Run here" }).click();
  // August's own total: 1500 + 700 + 420 + 880.
  await expect(page.getByTestId("kpi-result")).toContainText("3,500", { timeout: 30_000 });

  // A link to something that's gone says so.
  await page.goto(`${julyAnalytics}?analysis=00000000-0000-0000-0000-000000000000`);
  await expect(page.getByText("That saved analysis isn't available here", { exact: false })).toBeVisible({ timeout: 30_000 });
});
