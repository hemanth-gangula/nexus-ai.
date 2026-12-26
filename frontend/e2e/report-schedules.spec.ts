import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// An analyst schedules a dataset's report, runs it now, sees the report and a
// notification, then pauses and deletes the schedule.
test("a report can be scheduled, run now, paused and deleted", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-report-schedules"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  await page.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
  await expect(page.getByTestId("dataset-row")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("view-reports-link").first().click();

  await expect(page.getByTestId("schedules-empty")).toBeVisible({ timeout: 20_000 });
  await page.getByTestId("report-format-select").selectOption("csv");
  await page.getByTestId("schedule-report-button").click();
  await page.getByTestId("schedule-frequency").selectOption("weekly");
  await page.getByTestId("schedule-weekday").selectOption("0");
  await page.getByTestId("schedule-time").fill("08:30");
  await page.getByTestId("schedule-save").click();

  const row = page.getByTestId("schedule-row");
  await expect(row.getByTestId("schedule-description")).toContainText(/CSV · Every Monday at 08:30 \(.+\)/);
  await expect(row.getByTestId("schedule-status")).toContainText("Next:");

  await row.getByTestId("schedule-run-now").click();
  await expect(page.getByText("Report generated. It's in the list below.")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("report-scheduled-badge")).toHaveCount(1);
  await expect(row.getByTestId("schedule-status")).toContainText(": done");

  await page.getByTestId("notification-bell").click();
  await expect(page.getByTestId("notification-item").first()).toContainText("Your scheduled report for sample-sales.csv is ready");
  await page.keyboard.press("Escape");

  await row.getByTestId("schedule-toggle").click();
  await expect(row.getByTestId("schedule-status")).toContainText("Paused");
  await row.getByTestId("schedule-toggle").click();
  await expect(row.getByTestId("schedule-status")).toContainText("Next:");

  page.once("dialog", (dialog) => dialog.accept());
  await row.getByTestId("schedule-delete").click();
  await expect(page.getByTestId("schedules-empty")).toBeVisible();
  // The report it made is kept.
  await expect(page.getByTestId("report-row")).toHaveCount(1);
});
