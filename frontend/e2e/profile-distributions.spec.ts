import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// The Profile page draws how each column's values are spread: ranges for
// numbers, periods for dates, top values for text, nothing for IDs. Hovering
// a bar gives its count, and "Show as table" lists the numbers.
test("the profile shows how each column's values are spread", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-profile-dist"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  await expect(page.getByTestId("datasets-empty-state")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "customers-churn.csv"));
  await expect(page.getByTestId("dataset-row")).toHaveCount(1, { timeout: 30_000 });
  await page.getByTestId("dataset-row").getByRole("link", { name: "Profile" }).click();

  const section = page.getByTestId("column-distributions");
  await expect(section).toBeVisible({ timeout: 30_000 });
  const cards = section.getByTestId("column-distribution");
  await expect(cards).toHaveCount(8);
  const card = (name: string) => cards.filter({ has: page.getByTestId("column-distribution-name").getByText(name, { exact: true }) });

  // An ID column: no bars, and why.
  await expect(card("customer_id").getByTestId("column-distribution-caption")).toHaveText(
    "400 different values, most appearing once (like a name or ID)",
  );
  await expect(card("customer_id").getByTestId("distribution-bar")).toHaveCount(0);

  // Dates by month, gaps kept: Jan 2021 to Oct 2024 is 46 months.
  await expect(card("signup_date").getByTestId("column-distribution-caption")).toHaveText("Jan 2021 to Oct 2024, by month");
  await expect(card("signup_date").getByTestId("distribution-bar")).toHaveCount(46);

  // Text: most common first, with counts.
  const contract = card("contract");
  await expect(contract.getByTestId("distribution-bar")).toHaveText([
    /Month-to-month\s*190/,
    /One year\s*125/,
    /Two year\s*85/,
  ]);

  // A count column: one bar per value, and its outliers named on the side they're on.
  const calls = card("support_calls");
  await expect(calls.getByTestId("column-distribution-caption")).toHaveText("0 to 6, median 1 · 32 outliers (above 3.5)");
  await expect(calls.getByTestId("distribution-bar")).toHaveCount(7);
  await calls.getByTestId("distribution-bar").nth(1).hover();
  await expect(calls.getByTestId("distribution-tooltip")).toHaveText("1 · 141 rows (35%)");

  // Decimals in round ranges.
  const charges = card("monthly_charges");
  await charges.getByTestId("distribution-bar").first().hover();
  await expect(charges.getByTestId("distribution-tooltip")).toContainText("5 to under 10 · ");

  // The same numbers as tables.
  await page.getByTestId("distributions-table-toggle").click();
  await expect(contract.getByTestId("distribution-table").locator("tbody tr").first()).toHaveText(/Month-to-month\s*190\s*48%/);
  await expect(card("signup_date").getByTestId("distribution-table").locator("tbody tr")).toHaveCount(46);
  await expect(page.getByTestId("distributions-table-toggle")).toHaveText("Show as charts");
});
