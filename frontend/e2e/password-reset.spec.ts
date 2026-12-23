import { expect, test } from "@playwright/test";

// The emailed link itself is covered by backend tests (tests/test_password_reset.py);
// here: the pages a user sees before and after it.
test("login links to forgot password, which confirms without revealing whether the account exists", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("forgot-password-link").click();
  await expect(page).toHaveURL(/\/forgot-password$/, { timeout: 30_000 });
  await page.getByTestId("email").fill("nobody-e2e@example.com");
  await page.getByTestId("submit").click();
  await expect(page.getByTestId("forgot-password-sent")).toContainText("nobody-e2e@example.com", { timeout: 15_000 });
});

test("an invalid reset link explains itself and offers a new one", async ({ page }) => {
  await page.goto("/reset-password?token=not-a-real-token-value");
  await expect(page.getByTestId("reset-link-invalid")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("link", { name: "Request a new link" })).toHaveAttribute("href", "/forgot-password");
});
