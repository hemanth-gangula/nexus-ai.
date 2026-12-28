import fs from "fs";
import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// Churn prediction end to end: train and test on past customers, see what drives
// churn, download predictions for them and for current customers, save the model.
// customers-churn.csv: 400 customers whose churn depends on contract, tenure and
// support calls; customers-current.csv: 40 customers with no answer yet.
test("predicting churn: train and test, drivers, downloads and the registry", async ({ page }) => {
  test.setTimeout(150_000);
  await registerNewAccount(page, uniqueEmail("e2e-predict"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");

  const input = page.getByTestId("dataset-file-input");
  await input.setInputFiles(path.join(__dirname, "fixtures", "customers-current.csv"));
  await expect(page.getByText("Imported 40 rows from customers-current.csv")).toBeVisible({ timeout: 30_000 });
  await input.setInputFiles(path.join(__dirname, "fixtures", "customers-churn.csv"));
  await expect(page.getByText("Imported 400 rows from customers-churn.csv")).toBeVisible({ timeout: 30_000 });

  await page.getByTestId("dataset-row").filter({ hasText: "customers-churn.csv" }).getByTestId("view-ml-link").click();
  const section = page.getByTestId("prediction-section");
  await expect(section.getByTestId("prediction-target")).toBeVisible({ timeout: 20_000 });
  await section.getByTestId("prediction-target").selectOption("churned");
  await section.getByTestId("run-prediction-button").click();

  const result = section.getByTestId("prediction-result");
  await expect(result.getByTestId("prediction-summary")).toContainText("predicting churned", { timeout: 30_000 });
  await expect(result.getByTestId("prediction-summary")).toContainText(/Right for \d+% of rows it never saw, versus \d+% by always guessing No/);
  await expect(result.getByTestId("prediction-accuracy")).toContainText("Baseline");
  // The columns that drive churn come first; the ID and the date aren't used.
  const drivers = result.getByTestId("prediction-driver");
  await expect(drivers).toHaveCount(5);
  const top = await Promise.all([0, 1, 2].map(async (i) => (await drivers.nth(i).locator("span").first().textContent())?.trim()));
  expect(new Set(top)).toEqual(new Set(["contract", "tenure_months", "support_calls"]));
  await expect(result.getByTestId("prediction-data-note")).toContainText("Trained on 300 rows, tested on 100");
  await expect(result.getByTestId("prediction-data-note")).toContainText("customer_id (is different in almost every row");
  await expect(result.getByTestId("prediction-comparison")).toContainText("Baseline: always guess No");
  await expect(result.getByTestId("prediction-comparison").getByText("used")).toHaveCount(1);
  await expect(result.getByTestId("prediction-confusion")).toBeVisible();
  await result.screenshot({ path: path.join(__dirname, "..", "test-results", "prediction-result.png") });

  // Predictions for these customers, then for the current ones.
  let download = page.waitForEvent("download");
  await result.getByTestId("download-predictions").click();
  let file = await download;
  expect(file.suggestedFilename()).toBe("customers-churn-predictions.csv");
  let lines = fs.readFileSync(await file.path(), "utf8").trim().split(/\r?\n/);
  expect(lines).toHaveLength(401);
  expect(lines[0]).toContain("predicted_churned,chance_churned_is_Yes");

  await result.getByTestId("predict-other-dataset").selectOption({ label: "customers-current.csv" });
  download = page.waitForEvent("download");
  await result.getByTestId("download-other-predictions").click();
  file = await download;
  expect(file.suggestedFilename()).toBe("customers-current-predictions.csv");
  lines = fs.readFileSync(await file.path(), "utf8").trim().split(/\r?\n/);
  expect(lines).toHaveLength(41);
  expect(lines[0]).not.toContain(",churned,");
  expect(lines[0]).toContain("predicted_churned");

  // Saved to the registry as a prediction model.
  await result.getByTestId("save-prediction-model").click();
  await expect(page.getByText("Saved “Predict churned” as v1")).toBeVisible({ timeout: 20_000 });
  const row = page.getByTestId("model-row").filter({ hasText: "Predict churned" });
  await expect(row).toHaveCount(1, { timeout: 15_000 });
  await expect(row).toContainText(/Right for \d+% of held-out rows \(baseline \d+%\), AUC/);
});
