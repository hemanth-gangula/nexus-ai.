import path from "path";

import { Browser, expect, Page, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// Module 13 against the live backend + Neon + Groq. Uses exactly one real AI
// question (2 model calls) to keep the shared Groq quota intact; the
// evaluation run is covered by backend tests with a scripted model instead.
test.describe.configure({ mode: "serial" });

test.describe("AI observability", () => {
  let owner: Page;

  test.beforeAll(async ({ browser }: { browser: Browser }) => {
    owner = await (await browser.newContext()).newPage();
    await registerNewAccount(owner, uniqueEmail("e2e-obs-owner"));
    await expect(owner).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  });

  test.afterAll(async () => {
    await owner?.context().close();
  });

  test("an admin sees an empty dashboard with the model chain", async () => {
    await owner.getByTestId("nav-ai-observability").click();
    // On a cold dev server the first visit compiles this route, which kept the
    // page on Overview past 20s once (2026-12-21); wait for the route first.
    await expect(owner).toHaveURL(/\/dashboard\/ai-observability$/, { timeout: DASHBOARD_TIMEOUT });
    await expect(owner.getByTestId("tile-questions-value")).toHaveText("0", { timeout: 20_000 });
    await expect(owner.getByTestId("model-status")).toContainText("openai/gpt-oss-120b");
    await expect(owner.getByTestId("model-status")).toContainText("fallback");
    await expect(owner.getByText("No evaluation runs yet.")).toBeVisible();
    // Two test sets; switching changes the description and the button (no run: it spends quota).
    await expect(owner.getByTestId("run-eval-button")).toHaveText("Run data questions");
    await owner.getByTestId("eval-suite-rag_golden_v1").click();
    await expect(owner.getByTestId("eval-suite-help")).toContainText("13 fixed questions on 5 sample company documents");
    await expect(owner.getByTestId("run-eval-button")).toHaveText("Run document answers");

    // Run document answers automatically every day at 03:15 (saving runs nothing).
    await owner.getByTestId("eval-schedule-repeat").selectOption("daily");
    await owner.getByTestId("eval-schedule-time").fill("03:15");
    await owner.getByTestId("eval-schedule-save").click();
    await expect(owner.getByText(/Document answers will run every day at 03:15/)).toBeVisible();
    await expect(owner.getByTestId("eval-schedule-status")).toContainText("Next run");
    await expect(owner.getByTestId("eval-schedule-save")).toHaveCount(0);
    // Each test set has its own schedule.
    await owner.getByTestId("eval-suite-nl_sql_golden_v1").click();
    await expect(owner.getByTestId("eval-schedule-repeat")).toHaveValue("off");
    await owner.reload();
    await owner.getByTestId("eval-suite-rag_golden_v1").click();
    await expect(owner.getByTestId("eval-schedule-repeat")).toHaveValue("daily");
    await expect(owner.getByTestId("eval-schedule-time")).toHaveValue("03:15");
    await owner.getByTestId("eval-schedule-repeat").selectOption("off");
    await owner.getByTestId("eval-schedule-save").click();
    await expect(owner.getByText("Document answers won't run automatically")).toBeVisible();
    await expect(owner.getByTestId("eval-schedule-status")).toHaveCount(0);
  });

  test("a real AI answer shows its checks, takes feedback, and appears on the dashboard", async () => {
    test.setTimeout(150_000);
    await owner.goto("/dashboard/datasets");
    await owner.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
    await expect(owner.getByTestId("dataset-row")).toHaveCount(1, { timeout: 30_000 });
    await owner.getByTestId("view-ai-link").first().click();
    await owner.getByTestId("ai-question-input").fill("What is the total revenue for each region?");
    await owner.getByTestId("ai-ask-button").click();

    const quality = owner.getByTestId("answer-quality");
    await expect(quality).toBeVisible({ timeout: 100_000 });
    await expect(owner.getByTestId("quality-check")).toHaveCount(4);
    await expect(owner.getByTestId("ai-result")).toContainText("East");

    await owner.getByTestId("feedback-helpful").click();
    await expect(owner.getByTestId("feedback-thanks")).toBeVisible();

    await owner.goto("/dashboard/ai-observability");
    await expect(owner.getByTestId("tile-questions-value")).toHaveText("1", { timeout: 20_000 });
    await expect(owner.getByTestId("tile-feedback-value")).toHaveText("100%");
    await expect(owner.getByTestId("purpose-table")).toContainText("nl_sql.generate_sql");
    await expect(owner.getByTestId("purpose-table")).toContainText("chat.plan");

    const row = owner.getByTestId("interaction-row");
    await expect(row).toHaveCount(1);
    await expect(row.getByTestId("interaction-outcome")).toHaveText("answered");
    await row.getByRole("button").first().click();
    // The chat plans the message (question or change), then writes and explains the SQL.
    await expect(owner.getByTestId("llm-call-row")).toHaveCount(3);

    await owner.getByRole("button", { name: "Show as table" }).click();
    await expect(owner.getByTestId("daily-table")).toBeVisible();
  });
});
