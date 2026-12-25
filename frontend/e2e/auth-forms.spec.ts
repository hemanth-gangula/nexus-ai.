import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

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

// As of 2026-12-18, backend/.env holds a real Neon DATABASE_URL, so the
// register -> dashboard flow actually runs against a live database - the
// graceful-503-when-unconfigured behavior this used to test is still
// covered at the backend level (see backend/tests/test_health.py and
// test_auth.py, which explicitly force the unconfigured case via
// monkeypatch rather than relying on the ambient environment).

test("full register -> dashboard -> logout -> login round trip against the real Neon database", async ({ page }) => {
  const email = uniqueEmail("e2e-roundtrip");

  await registerNewAccount(page, email);

  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await expect(page.getByTestId("dashboard-heading")).toContainText("E2E Tester");
  await expect(page.getByTestId("current-user-email")).toHaveText(email);

  await page.getByTestId("logout").click();
  await expect(page).toHaveURL(/\/login$/);

  await page.getByTestId("email").fill(email);
  await page.getByTestId("password").fill("correct-horse-battery-staple");
  await page.getByTestId("submit").click();

  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByTestId("current-user-email")).toHaveText(email);
});

test("the session survives a reload through the HttpOnly cookie, with no token in localStorage", async ({ page, context }) => {
  const email = uniqueEmail("e2e-cookie");
  await registerNewAccount(page, email);
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

  const stored = await page.evaluate(() => localStorage.getItem("nexus-ai-auth") ?? "");
  expect(stored).not.toContain("eyJ"); // no JWT of any kind
  expect(await page.evaluate(() => document.cookie)).not.toContain("nexus_refresh");
  const cookie = (await context.cookies()).find((c) => c.name === "nexus_refresh");
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.path).toBe("/api/v1/auth");

  await page.reload();
  await expect(page.getByTestId("current-user-email")).toHaveText(email, { timeout: DASHBOARD_TIMEOUT });

  // Signing out removes the cookie, so a reload no longer restores anything.
  await page.getByTestId("logout").click();
  await expect(page).toHaveURL(/\/login$/);
  await expect
    .poll(async () => (await context.cookies()).some((c) => c.name === "nexus_refresh"), { timeout: 10_000 })
    .toBe(false);
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
});

test("registering with an already-used email shows a clear error, not a crash", async ({ page }) => {
  const email = uniqueEmail("e2e-duplicate");

  await registerNewAccount(page, email);
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.getByTestId("logout").click();

  await registerNewAccount(page, email);
  await expect(page.getByText(/already exists/i)).toBeVisible();
  await expect(page).toHaveURL(/\/register$/);
});
