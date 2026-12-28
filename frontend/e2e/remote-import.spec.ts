import http from "http";
import type { AddressInfo } from "net";

import { expect, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// Import from a web API and from PostgreSQL, on the Datasets page.
//
// The "API" is a small server this test starts on 127.0.0.1. The backend
// allows private addresses outside production (IMPORT_ALLOW_PRIVATE_HOSTS
// unset), which is what makes importing from your own machine work in dev.
// No PostgreSQL runs here, so the database test checks what a person sees
// when the connection or the query is wrong; a real PostgreSQL import is
// covered by hand against Neon (TEST_EVIDENCE.md).

const ORDERS = {
  meta: { page: 1 },
  data: [
    { id: 1, customer: { name: "Ada", country: "UK" }, total: 120.5 },
    { id: 2, customer: { name: "Lin", country: "SG" }, total: 80 },
    { id: 3, customer: { name: "Sam", country: "US" }, total: 42.25 },
    { id: 4, customer: { name: "Kim", country: "KR" }, total: 99.9 },
  ],
};

let server: http.Server;
let base = "";
const authHeaders: (string | undefined)[] = [];

test.beforeAll(async () => {
  server = http.createServer((req, res) => {
    if (req.url === "/orders") {
      authHeaders.push(req.headers.authorization);
      if (req.headers.authorization !== "Bearer e2e-test-token") {
        res.writeHead(401).end();
        return;
      }
      res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify(ORDERS));
      return;
    }
    res.writeHead(404).end();
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

test.afterAll(async () => {
  await new Promise((resolve) => server.close(resolve));
});

test("imports nested JSON from a web API with a header", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-api-import"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  await expect(page.getByTestId("datasets-empty-state")).toBeVisible({ timeout: 30_000 });

  await page.getByTestId("remote-import-toggle").click();
  await page.getByTestId("remote-source-api").click();
  await page.getByTestId("api-url").fill(`${base}/orders`);

  // Without the key, the API's answer is explained.
  await page.getByTestId("remote-preview-button").click();
  await expect(page.getByTestId("remote-error")).toContainText("The API answered 401 Unauthorized. Check the header");

  await page.getByTestId("api-header-name").fill("Authorization");
  await page.getByTestId("api-header-value").fill("Bearer e2e-test-token");
  await page.getByTestId("remote-preview-button").click();
  const preview = page.getByTestId("remote-preview");
  await expect(page.getByTestId("remote-preview-summary")).toContainText("4 rows from 127.0.0.1/orders · 4 columns", {
    timeout: 30_000,
  });
  await expect(page.getByTestId("remote-error")).toHaveCount(0);
  await expect(preview.locator("th")).toHaveText(["id", "total", "customer.name", "customer.country"]);
  await expect(preview.locator("tbody tr")).toHaveCount(4);
  // Nothing saved by a preview.
  await expect(page.getByTestId("dataset-row")).toHaveCount(0);

  await page.getByTestId("remote-dataset-name").fill("Shop orders");
  await page.getByTestId("remote-import-button").click();
  await expect(page.getByText("Imported 4 rows into Shop orders")).toBeVisible({ timeout: 30_000 });
  const row = page.getByTestId("dataset-row").filter({ hasText: "Shop orders" });
  await expect(row).toContainText("4 rows · 4 columns · from Web API");
  // The key isn't kept in the form after the import.
  await expect(page.getByTestId("api-header-value")).toHaveValue("");
  await expect(page.getByText("4/4 rows imported successfully from 127.0.0.1/orders")).toBeVisible();
  expect(authHeaders).toEqual([undefined, "Bearer e2e-test-token", "Bearer e2e-test-token"]);

  // It works like any dataset: its profile shows the flattened columns.
  await row.getByRole("link", { name: "Profile" }).click();
  await expect(page.getByTestId("dataset-title")).toHaveText("Shop orders", { timeout: 30_000 });
  await expect(page.getByText("Web API", { exact: false }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "customer.country" })).toBeVisible({ timeout: 30_000 });
});

test("explains PostgreSQL connection and query problems", async ({ page }) => {
  test.setTimeout(120_000);
  await registerNewAccount(page, uniqueEmail("e2e-db-import"));
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  await page.goto("/dashboard/datasets");
  await expect(page.getByTestId("datasets-empty-state")).toBeVisible({ timeout: 30_000 });

  await page.getByTestId("remote-import-toggle").click();
  await expect(page.getByTestId("remote-source-postgres")).toHaveAttribute("aria-checked", "true");
  const preview = page.getByTestId("remote-preview-button");
  await expect(preview).toBeDisabled();

  // A query that changes data is refused before connecting.
  await page.getByTestId("pg-connection-url").fill("postgresql://reader:e2e-not-a-password@127.0.0.1:1/shop");
  await page.getByTestId("pg-query").fill("DELETE FROM orders");
  await preview.click();
  await expect(page.getByTestId("remote-error")).toHaveText(
    "Only SELECT queries can import data. This import never changes the database.",
  );

  // Nothing listens on port 1: the connection error says so.
  await page.getByTestId("pg-query").fill("SELECT * FROM orders");
  await preview.click();
  await expect(page.getByTestId("remote-error")).toContainText("Couldn't connect to 127.0.0.1:", { timeout: 30_000 });

  // The separate fields say what's missing.
  await page.getByTestId("pg-use-fields").click();
  await page.getByTestId("pg-host").fill("127.0.0.1");
  await page.getByTestId("pg-port").fill("1");
  await page.getByTestId("pg-database").fill("shop");
  await expect(preview).toBeDisabled();
  await page.getByTestId("pg-username").fill("reader");
  await page.getByTestId("pg-query").fill("SELECT 1; SELECT 2");
  await preview.click();
  await expect(page.getByTestId("remote-error")).toHaveText("Write one query only.");
  await expect(page.getByTestId("dataset-row")).toHaveCount(0);
});
