import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// Organization API keys against the live database: an owner creates a key,
// sees the secret once, the key works as a bearer token, and revoking it
// stops it working.
test.describe("organization API keys", () => {
  test("an owner creates a key that works until it is revoked", async ({ page, request }) => {
    test.setTimeout(90_000);
    await registerNewAccount(page, uniqueEmail("e2e-api-keys"));
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    await page.goto("/dashboard/api-keys");
    await page.getByTestId("api-key-name").fill("e2e key");
    await page.getByTestId("api-key-role").selectOption("viewer");
    await page.getByTestId("api-key-create").click();

    const secret = (await page.getByTestId("api-key-secret").textContent({ timeout: 15_000 }))?.trim() ?? "";
    expect(secret).toMatch(/^nxk_/);
    const row = page.getByTestId("api-key-row");
    await expect(row).toHaveCount(1);
    await expect(row).toHaveAttribute("data-prefix", secret.slice(0, 12));
    await expect(row).toContainText("viewer");

    const organizationId = await page.evaluate(
      () => JSON.parse(localStorage.getItem("nexus-ai-auth") ?? "{}").state.activeOrganizationId as string
    );
    const api = process.env.E2E_API_URL ?? "http://localhost:8000/api/v1";
    const url = `${api}/ingestion/datasets?organization_id=${organizationId}`;
    const headers = { Authorization: `Bearer ${secret}` };
    expect((await request.get(url, { headers })).status()).toBe(200);
    // Keys can't reach account endpoints.
    expect((await request.get(`${api}/auth/me`, { headers })).status()).toBe(403);

    page.once("dialog", (d) => d.accept());
    await page.getByTestId("api-key-revoke").click();
    await expect(page.getByTestId("api-key-list").getByTestId("api-key-row")).toHaveCount(0);
    expect((await request.get(url, { headers })).status()).toBe(401);
  });
});
