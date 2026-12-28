import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

const fixture = (name: string) => path.join(__dirname, "fixtures", name);

// Uploading a file that's already a dataset asks first: cancel, open the
// existing one, or upload anyway. Another file, or another sheet of the same
// workbook, goes straight through.
test("uploading the same file again warns first", async ({ page }) => {
  test.setTimeout(150_000);
  await registerNewAccount(page, uniqueEmail("e2e-duplicates"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  await expect(page.getByTestId("datasets-empty-state")).toBeVisible({ timeout: 30_000 });
  const input = page.getByTestId("dataset-file-input");
  const rows = page.getByTestId("dataset-row");

  await input.setInputFiles(fixture("sample-sales.csv"));
  await expect(page.getByText("Imported 10 rows from sample-sales.csv")).toBeVisible({ timeout: 30_000 });
  await expect(rows).toHaveCount(1);

  // Same file again: a warning naming the earlier upload, and nothing uploaded.
  await input.setInputFiles(fixture("sample-sales.csv"));
  const warning = page.getByTestId("duplicate-warning");
  await expect(page.getByTestId("duplicate-title")).toHaveText("sample-sales.csv was already uploaded", { timeout: 30_000 });
  await expect(warning.getByTestId("duplicate-match")).toHaveCount(1);
  await expect(warning.getByTestId("duplicate-match")).toContainText(/sample-sales\.csv · 10 rows · uploaded \d+s ago by E2E Tester/);
  await expect(rows).toHaveCount(1);

  // Cancel: back to the upload box.
  await page.getByTestId("duplicate-cancel").click();
  await expect(warning).toHaveCount(0);
  await expect(page.getByTestId("dataset-dropzone")).toBeVisible();

  // Upload anyway: a second dataset, without a second "already uploaded" message.
  await input.setInputFiles(fixture("sample-sales.csv"));
  await page.getByTestId("duplicate-upload-anyway").click();
  await expect(rows).toHaveCount(2, { timeout: 30_000 });
  await expect(page.getByText("This file was already uploaded as", { exact: false })).toHaveCount(0);

  // Now both are listed; Open goes to one of them.
  await input.setInputFiles(fixture("sample-sales.csv"));
  await expect(warning.getByTestId("duplicate-match")).toHaveCount(2, { timeout: 30_000 });
  await warning.getByTestId("duplicate-open").first().click();
  await expect(page).toHaveURL(/\/dashboard\/datasets\/[0-9a-f-]+\/profile$/);
  await expect(page.getByTestId("dataset-title")).toHaveText("sample-sales.csv", { timeout: 30_000 });

  // A different file goes straight through.
  await page.goto("/dashboard/datasets");
  await input.setInputFiles(fixture("region-targets.csv"));
  await expect(page.getByText("Imported 3 rows from region-targets.csv")).toBeVisible({ timeout: 30_000 });
  await expect(warning).toHaveCount(0);

  // A workbook: another sheet is a different dataset, the same sheet isn't.
  await input.setInputFiles(fixture("legacy-workbook.xls"));
  await page.getByTestId("sheet-option").filter({ hasText: "Sales" }).click();
  await page.getByTestId("sheet-import").click();
  await expect(rows).toHaveCount(4, { timeout: 30_000 });
  await input.setInputFiles(fixture("legacy-workbook.xls"));
  await page.getByTestId("sheet-option").filter({ hasText: "Costs" }).click();
  await page.getByTestId("sheet-import").click();
  await expect(rows).toHaveCount(5, { timeout: 30_000 });
  await input.setInputFiles(fixture("legacy-workbook.xls"));
  await page.getByTestId("sheet-option").filter({ hasText: "Sales" }).click();
  await page.getByTestId("sheet-import").click();
  await expect(page.getByTestId("duplicate-title")).toHaveText("Sheet Sales of legacy-workbook.xls was already uploaded", {
    timeout: 30_000,
  });
  await expect(warning.getByTestId("duplicate-match")).toContainText("legacy-workbook.xls – Sales");
});
