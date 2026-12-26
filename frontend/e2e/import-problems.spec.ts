import fs from "fs";
import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// An upload with a duplicate and an empty row says so, and the problems
// report lists those rows by their row number in the file.
test("an upload with problems offers a downloadable problems report", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-import-problems"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");

  await page.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "with-problems.csv"));
  await expect(page.getByText("Imported 2 rows from with-problems.csv. Flagged: 1 duplicate row, 1 empty row.")).toBeVisible({
    timeout: 30_000,
  });

  const record = page.getByTestId("import-record").first();
  await expect(record).toContainText("imported with problems");
  await expect(record).toContainText("2/4 rows imported successfully · 1 duplicate row, 1 empty row");

  const [download] = await Promise.all([page.waitForEvent("download"), record.getByTestId("import-problems-download").click()]);
  expect(download.suggestedFilename()).toBe("with-problems-problems.csv");
  const text = fs.readFileSync(await download.path(), "utf-8").replace(/^\uFEFF/, "");
  expect(text.trim().split(/\r?\n/)).toEqual([
    "Row in file,Column,Problem,client,amount",
    "3,,Duplicate of an earlier row,Acme,10.0",
    "4,,Row is entirely empty,,",
  ]);

  // The dataset is the 2 imported rows; the profile still describes the whole file.
  await expect(page.getByTestId("dataset-row")).toContainText("2 rows");
  await page.getByTestId("view-profile-link").first().click();
  await expect(page.getByTestId("dataset-profile")).toContainText("4 rows in the uploaded file", { timeout: 20_000 });
  await expect(page.getByTestId("profile-flagged-note")).toBeVisible();

  // Analytics totals only the imported rows: 10 + 25, not 10 + 10 + 25.
  await page.goBack();
  await page.getByTestId("view-analytics-link").first().click();
  await page.getByTestId("metric-column-select").selectOption("amount");
  await page.getByTestId("compute-kpi-button").click();
  await expect(page.getByTestId("kpi-result")).toContainText("35");
});
