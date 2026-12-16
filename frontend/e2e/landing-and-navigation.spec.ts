import { expect, test } from "@playwright/test";

test("landing page loads and shows the two auth entry points", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "NEXUS AI" })).toBeVisible();
  await expect(page.getByTestId("nav-login")).toBeVisible();
  await expect(page.getByTestId("nav-register")).toBeVisible();

  expect(consoleErrors, `Unexpected console errors on landing page: ${consoleErrors.join("; ")}`).toEqual([]);
});

test("nav links route to login and register", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("nav-login").click();
  await expect(page).toHaveURL(/\/login$/);

  await page.goto("/");
  await page.getByTestId("nav-register").click();
  await expect(page).toHaveURL(/\/register$/);
});

test("dashboard redirects to login when not authenticated", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
});
