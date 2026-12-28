import path from "path";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

const fixture = (name: string) => path.join(__dirname, "fixtures", name);

// A question that needs two documents is answered from both, with each point
// attributed (live Groq). Choosing one document keeps the answer to it.
test("an answer can draw on several documents, or only the ones chosen", async ({ page }) => {
  test.setTimeout(300_000);
  await registerNewAccount(page, uniqueEmail("e2e-multidoc"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/documents");
  const input = page.getByTestId("document-file-input");
  for (const name of ["q3-business-review.txt", "budget-plan.txt", "staff-handbook.txt"]) {
    await input.setInputFiles(fixture(name));
    await expect(page.getByText(`Indexed ${name}`)).toBeVisible({ timeout: 60_000 });
  }
  await expect(page.getByTestId("document-row")).toHaveCount(3);

  // All documents: the review and the budget both reach the answer.
  const scope = page.getByTestId("ask-scope");
  await expect(page.getByTestId("ask-scope-all")).toHaveAttribute("aria-pressed", "true");
  await expect(scope).toContainText("Ask in all documents: each one relevant to the question is used");
  await page.getByTestId("document-ask-input").fill("Was third-quarter revenue above or below the budget, and by how much?");
  await page.getByTestId("document-ask-button").click();
  const answer = page.getByTestId("document-ask-answer");
  await expect(answer).toBeVisible({ timeout: 120_000 });
  await expect(answer).toContainText("4.8");
  await expect(answer).toContainText("5.1");
  const used = page.getByTestId("document-ask-documents");
  await expect(used).toContainText("Drew on 2 of");
  for (const name of ["q3-business-review.txt", "budget-plan.txt"]) {
    await expect(used.getByTestId("document-ask-document").filter({ hasText: name })).toContainText("cited as [");
  }
  await expect(page.getByTestId("answer-quality")).toBeVisible();

  // Only the budget: every excerpt is from it, and there's no per-document summary.
  await page.getByTestId("ask-scope-document").filter({ hasText: "budget-plan.txt" }).click();
  await expect(page.getByTestId("ask-scope-all")).toHaveAttribute("aria-pressed", "false");
  await expect(scope).toContainText("Ask in 1 document");
  await page.getByTestId("document-ask-input").fill("What revenue is planned for the third quarter?");
  await page.getByTestId("document-ask-button").click();
  await expect(answer).toContainText("5.1", { timeout: 120_000 });
  const sources = page.getByTestId("document-ask-source");
  await expect(sources.first()).toBeVisible();
  for (const text of await sources.allTextContents()) expect(text).toContain("budget-plan.txt");
  await expect(used).toHaveCount(0);

  // Two chosen: the label says each is used; All documents resets it.
  await page.getByTestId("ask-scope-document").filter({ hasText: "staff-handbook.txt" }).click();
  await expect(scope).toContainText("Ask in 2 documents: each one is used");
  await page.getByTestId("ask-scope-all").click();
  await expect(scope).toContainText("Ask in all documents");
});
