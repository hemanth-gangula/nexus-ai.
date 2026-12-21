import type { FullConfig } from "@playwright/test";

// `next dev` compiles each route on its first request. In the serial suites
// that first compile lands inside a test, so a click "doesn't navigate" for
// 10-20s and a random test times out (BUG_FIX_LOG #19). Request every route
// once up front so they're compiled before any test runs. Dynamic segments
// take any id: these pages fetch their data client-side, so a dummy id still
// compiles the route without touching the database.
const DUMMY_ID = "00000000-0000-0000-0000-000000000000";

const ROUTES = [
  "/",
  "/login",
  "/register",
  `/invite/${DUMMY_ID}`,
  "/dashboard",
  "/dashboard/account",
  "/dashboard/agents",
  "/dashboard/ai-observability",
  "/dashboard/audit",
  "/dashboard/automation",
  "/dashboard/datasets",
  "/dashboard/documents",
  "/dashboard/team",
  ...["profile", "etl", "analytics", "ml", "ai", "reports", "alerts"].map(
    (tab) => `/dashboard/datasets/${DUMMY_ID}/${tab}`,
  ),
];

export default async function globalSetup(config: FullConfig) {
  const baseURL = config.projects[0]?.use.baseURL ?? "http://localhost:3000";
  const started = Date.now();
  for (const route of ROUTES) {
    try {
      // Sequential on purpose: parallel first-compiles just contend for CPU.
      await fetch(new URL(route, baseURL), { signal: AbortSignal.timeout(120_000) });
    } catch (error) {
      console.warn(`[warm-up] ${route}: ${String(error)}`);
    }
  }
  console.log(`[warm-up] compiled ${ROUTES.length} routes in ${((Date.now() - started) / 1000).toFixed(1)}s`);
}
