import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// The organization-wide Reports and Alerts pages, against the live database.
// Alert emails go through the backend's email sender: with no RESEND_API_KEY
// in development it only writes them to the server log, so nothing is sent.
test.describe("organization-wide reports and alerts", () => {
  test("reports and alerts from a dataset show up org-wide, and a rule can email members", async ({ page }) => {
    test.setTimeout(120_000);
    await registerNewAccount(page, uniqueEmail("e2e-org-alerts"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    // Empty states first.
    await page.goto("/dashboard/reports");
    await expect(page.getByTestId("reports-empty-state")).toBeVisible({ timeout: 15_000 });
    await page.goto("/dashboard/alerts");
    await expect(page.getByTestId("org-alert-rules-empty")).toBeVisible({ timeout: 15_000 });

    await page.goto("/dashboard/datasets");
    await page.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
    await expect(page.getByText(/Imported \d+ rows/i)).toBeVisible({ timeout: 30_000 });

    // A report made from the dataset is listed org-wide.
    await page.getByTestId("view-reports-link").first().click();
    await page.getByTestId("generate-report-button").click();
    await expect(page.getByTestId("report-row").first()).toBeVisible({ timeout: 30_000 });
    await page.getByRole("link", { name: "Reports", exact: true }).first().click();
    await expect(page).toHaveURL(/\/dashboard\/reports$/);
    await expect(page.getByTestId("org-report-row")).toHaveCount(1, { timeout: 15_000 });
    await expect(page.getByTestId("org-report-row")).toContainText("sample-sales.csv");
    const download = page.waitForEvent("download");
    await page.getByTestId("org-report-download").click();
    expect((await download).suggestedFilename()).toMatch(/^nexus-report-.+\.pdf$/);

    // A rule created on the dataset, with the owner chosen for emails.
    await page.goto("/dashboard/datasets");
    await page.getByTestId("view-alerts-link").first().click();
    await page.getByTestId("alert-name-input").fill("Revenue over 1000");
    await page.getByTestId("alert-metric-column-select").selectOption("revenue");
    await page.getByTestId("alert-condition-select").selectOption("gt");
    await page.getByTestId("alert-threshold-value-input").fill("1000");
    const owner = page.getByTestId("alert-recipient-option").first();
    await owner.click();
    await expect(owner).toHaveAttribute("aria-checked", "true");
    await page.getByTestId("create-alert-rule-button").click();
    await expect(page.getByTestId("alert-rule-row")).toContainText("emails");

    // Org-wide: the rule, its recipients, and a check that triggers and emails.
    await page.goto("/dashboard/alerts");
    const rule = page.getByTestId("org-alert-rule-row");
    await expect(rule).toHaveCount(1, { timeout: 15_000 });
    await expect(page.getByTestId("tile-email-rules")).toHaveText("1");
    await rule.getByTestId("org-evaluate-rule").click();
    const event = page.getByTestId("org-alert-event-row");
    await expect(event).toHaveCount(1, { timeout: 15_000 });
    await expect(event).toContainText("breaches");
    await expect(event).toContainText("1 sent");
    await expect(page.getByTestId("tile-open-alerts")).toHaveText("1");

    // Turning emails off.
    await rule.getByTestId("org-edit-recipients").click();
    await page.getByTestId("alert-recipient-option").first().click();
    await page.getByTestId("org-save-recipients").click();
    await expect(page.getByTestId("org-rule-recipients")).toHaveText("no emails");
    await expect(page.getByTestId("tile-email-rules")).toHaveText("0");

    // Acknowledging moves it out of the open list.
    await event.getByTestId("org-acknowledge-alert").click();
    await expect(page.getByTestId("org-alert-events-empty")).toBeVisible();
    await expect(page.getByTestId("tile-open-alerts")).toHaveText("0");
  });

  test("an admin connects a Slack webhook, sees only its last characters, and disconnects it", async ({ page }) => {
    // Never sends a test message, so nothing is posted to Slack.
    test.setTimeout(90_000);
    await registerNewAccount(page, uniqueEmail("e2e-slack"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
    await page.goto("/dashboard/alerts");
    const card = page.getByTestId("slack-settings");
    await expect(page.getByTestId("slack-webhook-input")).toBeVisible({ timeout: 15_000 });

    await page.getByTestId("slack-webhook-input").fill("https://example.com/services/T1/B1/x");
    await page.getByTestId("slack-connect").click();
    await expect(page.getByText(/Paste a Slack incoming webhook URL/)).toBeVisible();

    await page.getByTestId("slack-webhook-input").fill("https://hooks.slack.com/services/T0E2E/B0E2E/e2eSecretPartQ4R2");
    await page.getByTestId("slack-channel-input").fill("#e2e-alerts");
    await page.getByTestId("slack-connect").click();
    await expect(page.getByTestId("slack-status")).toContainText("Connected to #e2e-alerts", { timeout: 15_000 });
    await expect(page.getByTestId("slack-status")).toContainText("…Q4R2");
    expect(await page.content()).not.toContain("e2eSecretPart");

    page.once("dialog", (d) => d.accept());
    await card.getByTestId("slack-disconnect").click();
    await expect(page.getByTestId("slack-webhook-input")).toBeVisible({ timeout: 15_000 });
  });
});
