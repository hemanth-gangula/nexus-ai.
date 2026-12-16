import { Page } from "@playwright/test";

export function uniqueEmail(prefix: string): string {
  // Date.now() is fine here - this runs in the Playwright test process, not
  // inside an orchestration script with its own restrictions.
  return `${prefix}+${Date.now()}@example.com`;
}

export async function registerNewAccount(page: Page, email: string) {
  await page.goto("/register");
  await page.getByTestId("organization_name").fill("Acme E2E Corp");
  await page.getByTestId("full_name").fill("E2E Tester");
  await page.getByTestId("email").fill(email);
  await page.getByTestId("password").fill("correct-horse-battery-staple");
  await page.getByTestId("submit").click();
}
