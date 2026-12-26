import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// Sales joined with a targets file on region: preview, then apply as a new dataset.
test("a dataset can be joined with another one in Clean / Transform", async ({ page }) => {
  test.setTimeout(150_000);
  await registerNewAccount(page, uniqueEmail("e2e-joins"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  const input = page.getByTestId("dataset-file-input");
  await input.setInputFiles(path.join(__dirname, "fixtures", "region-targets.csv"));
  await expect(page.getByTestId("dataset-row")).toHaveCount(1, { timeout: 30_000 });
  await input.setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
  await expect(page.getByTestId("dataset-row")).toHaveCount(2, { timeout: 30_000 });

  await page.getByTestId("dataset-row").filter({ hasText: "sample-sales.csv" }).getByTestId("view-etl-link").click();
  await page.getByTestId("add-step-join").click();
  const step = page.getByTestId("step-0");
  await expect(step.getByTestId("step-problem")).toHaveText("Choose the dataset to join.");
  await step.getByTestId("join-dataset").selectOption({ label: "region-targets.csv" });
  // The key is guessed from the matching column names (region / Region).
  await expect(step.getByLabel("Column in this dataset")).toHaveValue("region");
  await expect(step.getByLabel("Column in region-targets.csv")).toHaveValue("Region");
  await expect(step.getByTestId("step-problem")).toHaveCount(0);

  // A later step can use the joined columns.
  await page.getByTestId("add-step-filter_rows").click();
  const filter = page.getByTestId("step-1");
  await filter.getByLabel("Column").selectOption("manager");
  await filter.getByLabel("Condition").selectOption("not_null");

  await page.getByTestId("preview-button").click();
  const result = page.getByTestId("preview-result");
  await expect(result).toContainText("Joined with region-targets.csv on region = Region (keep every row of this dataset)");
  await expect(page.getByTestId("preview-table")).toContainText("manager");
  await expect(page.getByTestId("preview-table")).toContainText("Asha");
  await expect(page.getByTestId("preview-table")).not.toContainText("North");

  await page.getByTestId("etl-new-name").fill("sales with targets");
  await page.getByTestId("apply-button").click();
  await expect(page).toHaveURL(/\/dashboard\/datasets$/, { timeout: 30_000 });
  const joined = page.getByTestId("dataset-row").filter({ hasText: "sales with targets" });
  await expect(joined).toBeVisible();
  await expect(joined).toContainText("8 rows · 7 columns");
});
