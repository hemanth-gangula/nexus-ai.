import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// A workbook with several sheets asks which one to import, and the dataset's
// pages then show that sheet's data (they used to reopen the first sheet).
test("choosing a sheet from a multi-sheet workbook imports that sheet", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-excel-sheets"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");

  await page.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "multi-sheet.xlsx"));
  const picker = page.getByTestId("sheet-picker");
  await expect(picker).toContainText("multi-sheet.xlsx has 3 sheets", { timeout: 30_000 });
  const options = picker.getByTestId("sheet-option");
  await expect(options).toHaveCount(3);
  await expect(options.nth(0)).toContainText("3 rows · 2 columns · region, revenue");
  await expect(options.nth(2)).toContainText("Empty");
  await expect(options.nth(2).getByRole("radio")).toBeDisabled();

  await options.nth(1).getByRole("radio").check();
  await picker.getByTestId("sheet-import").click();
  await expect(page.getByText("Imported 2 rows from sheet Costs")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("dataset-row")).toHaveCount(1);
  await expect(page.getByTestId("dataset-row")).toContainText("multi-sheet.xlsx – Costs");

  // The dataset's own pages read the Costs sheet.
  await page.getByTestId("dataset-row").getByRole("link").first().click();
  await expect(page.getByText("sheet Costs")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("supplier").first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("region")).toHaveCount(0);
});

// Old-format .xls workbooks (Excel 97–2003) go through the same sheet picker.
test("an old .xls workbook lists its sheets and imports the chosen one", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-xls"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  await expect(page.getByText("CSV, XLSX or XLS")).toBeVisible();

  await page.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "legacy-workbook.xls"));
  const picker = page.getByTestId("sheet-picker");
  await expect(picker).toContainText("legacy-workbook.xls has 2 sheets", { timeout: 30_000 });
  const options = picker.getByTestId("sheet-option");
  await expect(options.nth(0)).toContainText("3 rows · 3 columns · region, revenue, order_date");
  await expect(options.nth(1)).toContainText("2 rows · 2 columns · supplier, amount");

  await picker.getByTestId("sheet-import").click();
  await expect(page.getByText("Imported 3 rows from sheet Sales")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("dataset-row")).toContainText("legacy-workbook.xls – Sales");

  await page.getByTestId("dataset-row").getByRole("link").first().click();
  await expect(page.getByText("sheet Sales")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("order_date").first()).toBeVisible({ timeout: 20_000 });
});
