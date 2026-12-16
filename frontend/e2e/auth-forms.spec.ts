import { expect, test } from "@playwright/test";

import { registerNewAccount, uniqueEmail } from "./helpers";

test("register form shows client-side validation errors on empty submit", async ({ page }) => {
  await page.goto("/register");
  await page.getByTestId("submit").click();
  await expect(page.getByRole("alert").first()).toBeVisible();
});

test("login form rejects an invalid email format", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("email").fill("not-an-email");
  await page.getByTestId("password").fill("whatever");
  await page.getByTestId("submit").click();
  await expect(page.getByRole("alert").first()).toBeVisible();
});

test("registering against a backend with no DATABASE_URL fails gracefully, not with a crash", async ({ page }) => {
  // This environment has no Neon credentials configured (documented blocker,
  // see MASTER_PROGRESS.md). The backend correctly returns 503 rather than a
  // raw 500 - this test verifies the frontend surfaces that cleanly (a
  // visible error toast, form stays usable, no uncaught exception) instead
  // of hanging or crashing. It intentionally does NOT assert a successful
  // register -> dashboard flow - that requires a configured database and is
  // tracked as BLOCKED until Neon credentials are provided.
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));

  const email = uniqueEmail("e2e-blocked");
  await registerNewAccount(page, email);

  await expect(page.getByRole("alert").first()).toBeVisible({ timeout: 10_000 });
  await expect(page).toHaveURL(/\/register$/);
  // The form must still be usable - not stuck in a disabled/loading state.
  await expect(page.getByTestId("submit")).toBeEnabled();

  expect(pageErrors, `Uncaught page errors: ${pageErrors.join("; ")}`).toEqual([]);
});
