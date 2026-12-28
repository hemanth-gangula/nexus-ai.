import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// Deleting a dataset says what goes with it, removes it and its report, and an
// old link to it then says it doesn't exist.
test("deleting a dataset shows what goes with it, then removes it", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-dataset-delete"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");

  const input = page.getByTestId("dataset-file-input");
  await input.setInputFiles(path.join(__dirname, "fixtures", "region-targets.csv"));
  await expect(page.getByText("Imported 3 rows from region-targets.csv")).toBeVisible({ timeout: 30_000 });
  await input.setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
  await expect(page.getByTestId("dataset-row")).toHaveCount(2, { timeout: 30_000 });

  // A report made from sample-sales.csv (newest first, so the first row).
  const sales = page.getByTestId("dataset-row").filter({ hasText: "sample-sales.csv" });
  await sales.getByTestId("view-reports-link").click();
  await page.getByTestId("generate-report-button").click();
  await expect(page.getByTestId("report-row")).toHaveCount(1, { timeout: 30_000 });
  const datasetUrl = page.url();

  await page.goto("/dashboard/datasets");
  await sales.getByTestId("dataset-delete").click();
  const confirm = sales.getByTestId("dataset-delete-confirm");
  await expect(confirm.getByTestId("dataset-delete-impact")).toContainText("Also deleted: 1 report.", { timeout: 15_000 });

  // Cancel keeps it.
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("dataset-delete-confirm")).toHaveCount(0);
  await expect(page.getByTestId("dataset-row")).toHaveCount(2);

  await sales.getByTestId("dataset-delete").click();
  await sales.getByTestId("dataset-delete-confirm-button").click();
  await expect(page.getByText("Deleted sample-sales.csv")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("dataset-row")).toHaveCount(1);
  await expect(page.getByTestId("dataset-row")).toContainText("region-targets.csv");
  // The upload stays in Recent imports.
  await expect(page.getByTestId("import-record").filter({ hasText: "sample-sales.csv" })).toHaveCount(1);

  // Its report is gone from the organization's reports, and an old link says it doesn't exist.
  await page.goto("/dashboard/reports");
  await expect(page.getByTestId("reports-empty-state")).toBeVisible({ timeout: 15_000 });
  await page.goto(datasetUrl);
  await expect(page.getByTestId("dataset-not-found")).toContainText("This dataset doesn't exist", { timeout: 15_000 });
});
