import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

const fixture = (name: string) => path.join(__dirname, "fixtures", name);

// Save analyses on two datasets, put them on one dashboard (from the
// Analytics page and from the dashboard's own picker), rearrange it, and
// check that it keeps its layout and runs each tile on its own dataset.
test("building a dashboard from saved analyses", async ({ page }) => {
  test.setTimeout(240_000);
  await registerNewAccount(page, uniqueEmail("e2e-dashboards"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

  // Nothing yet.
  await page.getByRole("link", { name: "Dashboards" }).first().click();
  await expect(page).toHaveURL(/\/dashboard\/dashboards$/);
  await expect(page.getByTestId("dashboards-empty")).toBeVisible({ timeout: 30_000 });

  await page.goto("/dashboard/datasets");
  const input = page.getByTestId("dataset-file-input");
  await input.setInputFiles(fixture("sample-sales.csv"));
  await expect(page.getByText("Imported 10 rows from sample-sales.csv")).toBeVisible({ timeout: 30_000 });
  await input.setInputFiles(fixture("region-targets.csv"));
  await expect(page.getByText("Imported 3 rows from region-targets.csv")).toBeVisible({ timeout: 30_000 });

  // Targets: a bar chart, saved.
  await page.getByTestId("dataset-row").filter({ hasText: "region-targets.csv" }).getByTestId("view-analytics-link").click();
  const builder = page.getByTestId("chart-builder");
  await builder.getByTestId("chart-draw").click();
  await expect(builder.getByTestId("chart-title")).toHaveText("Total target by Region", { timeout: 30_000 });
  await builder.getByTestId("save-chart").click();
  await page.getByTestId("analysis-save-confirm").click();
  await expect(page.getByTestId("saved-analysis")).toHaveCount(1);

  // Sales: a KPI and a pie, saved.
  await page.goto("/dashboard/datasets");
  await page.getByTestId("dataset-row").filter({ hasText: "sample-sales.csv" }).getByTestId("view-analytics-link").click();
  await page.getByTestId("metric-column-select").selectOption("revenue");
  await page.getByTestId("groupby-column-select").selectOption("region");
  await page.getByTestId("compute-kpi-button").click();
  await page.getByTestId("save-kpi").click();
  await page.getByTestId("analysis-save-confirm").click();
  await builder.getByTestId("chart-type-pie").click();
  await builder.getByTestId("chart-draw").click();
  await builder.getByTestId("save-chart").click();
  await page.getByTestId("analysis-name-input").fill("Revenue share");
  await page.getByTestId("analysis-save-confirm").click();
  const rows = page.getByTestId("saved-analyses").getByTestId("saved-analysis");
  await expect(rows).toHaveCount(2);

  // From the KPI's row: a new dashboard with it.
  const kpiRow = rows.filter({ hasText: "KPI ·" });
  await kpiRow.getByRole("button", { name: "Add Total revenue by region to a dashboard" }).click();
  await kpiRow.getByTestId("add-to-new-dashboard-name").fill("Weekly review");
  await kpiRow.getByTestId("add-to-new-dashboard").click();
  await expect(page.getByText("Added to “Weekly review”")).toBeVisible();
  await expect(kpiRow.getByTestId("saved-analysis-dashboards")).toHaveText(" · on 1 dashboard");
  // The pie, onto the same dashboard.
  const pieRow = rows.filter({ hasText: "Revenue share" });
  await pieRow.getByRole("button", { name: "Add Revenue share to a dashboard" }).click();
  await pieRow.getByTestId("add-to-dashboard-option").filter({ hasText: "Weekly review" }).click();
  await expect(pieRow.getByTestId("saved-analysis-dashboards")).toHaveText(" · on 1 dashboard");

  // The list shows it with two tiles.
  await page.goto("/dashboard/dashboards");
  const card = page.getByTestId("dashboard-card").filter({ hasText: "Weekly review" });
  await expect(card).toContainText("2 tiles");
  await card.click();
  await expect(page.getByTestId("dashboard-title")).toHaveText("Weekly review", { timeout: 30_000 });
  const tiles = page.getByTestId("dashboard-tile");
  const names = page.getByTestId("dashboard-tile-name");
  await expect(names).toHaveText(["Total revenue by region", "Revenue share"]);
  // The KPI runs on its dataset: all of sample-sales' revenue.
  await expect(tiles.first().getByTestId("analysis-result-kpi")).toContainText("11,201.5", { timeout: 30_000 });

  // The picker: the targets chart from the other dataset can be added; the others are already on.
  await page.getByTestId("dashboard-add-tile").click();
  const picker = page.getByTestId("tile-picker");
  await expect(picker.getByTestId("tile-picker-option")).toHaveCount(3);
  await expect(picker.getByTestId("tile-picker-option").filter({ hasText: "Revenue share" })).toContainText("On this dashboard");
  await picker.getByRole("button", { name: "Add Total target by Region" }).click();
  await expect(names).toHaveText(["Total revenue by region", "Revenue share", "Total target by Region"]);
  await expect(tiles.nth(2).getByTestId("dashboard-tile-summary")).toContainText("region-targets.csv");
  await expect(tiles.nth(2).locator(".js-plotly-plot")).toBeVisible({ timeout: 30_000 });
  await picker.getByRole("button", { name: "Done" }).click();

  // Rearrange: targets first and full width, then the pie off.
  await page.getByRole("button", { name: "Move Total target by Region earlier" }).click();
  await expect(names).toHaveText(["Total revenue by region", "Total target by Region", "Revenue share"]);
  await page.getByRole("button", { name: "Move Total target by Region earlier" }).click();
  await expect(names).toHaveText(["Total target by Region", "Total revenue by region", "Revenue share"]);
  await page.getByRole("button", { name: "Make Total target by Region full width" }).click();
  await expect(tiles.first()).toHaveAttribute("data-width", "full");
  await page.getByRole("button", { name: "Remove Revenue share from this dashboard" }).click();
  await expect(names).toHaveText(["Total target by Region", "Total revenue by region"]);

  // It keeps its layout.
  await page.reload();
  await expect(names).toHaveText(["Total target by Region", "Total revenue by region"], { timeout: 30_000 });
  await expect(tiles.first()).toHaveAttribute("data-width", "full");
  await expect(tiles.nth(1)).toHaveAttribute("data-width", "half");

  // Rename, then delete: the saved analyses stay.
  await page.getByRole("button", { name: "Rename dashboard" }).click();
  await page.getByLabel("Dashboard name").fill("Monday review");
  await page.getByLabel("Dashboard description").fill("Targets and revenue");
  await page.getByTestId("dashboard-edit-form").getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("dashboard-title")).toHaveText("Monday review");
  await expect(page.getByTestId("dashboard-description")).toHaveText("Targets and revenue");
  await page.getByRole("button", { name: "Delete dashboard" }).click();
  await page.getByTestId("dashboard-confirm-delete").getByRole("button", { name: "Delete dashboard" }).click();
  await expect(page).toHaveURL(/\/dashboard\/dashboards$/);
  await expect(page.getByTestId("dashboards-empty")).toBeVisible({ timeout: 30_000 });
  await page.goto("/dashboard/datasets");
  await page.getByTestId("dataset-row").filter({ hasText: "sample-sales.csv" }).getByTestId("view-analytics-link").click();
  await expect(rows).toHaveCount(2, { timeout: 30_000 });
  await expect(page.getByTestId("saved-analysis-dashboards")).toHaveCount(0);
});
