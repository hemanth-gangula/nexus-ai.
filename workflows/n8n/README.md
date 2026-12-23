# n8n Workflow Templates

Status: **templates only, not verified against a live n8n instance.** This environment has no n8n installed (see `MASTER_PROGRESS.md`). The backend integration contract these templates target (`/api/v1/automation/*`, `/api/v1/analytics/*`, `/api/v1/profiling/*`, `/api/v1/agents/*`) is real, implemented, and tested (see `TEST_EVIDENCE.md`) — what's unverified is specifically "does n8n, running for real, execute these JSON exports correctly end-to-end." Treat these as a correct starting point to import and adapt, not a claim that they've been run.

## Templates

| File | Spec requirement it covers | Trigger |
|---|---|---|
| `scheduled_dataset_analysis.json` | Scheduled dataset analysis + data-quality notifications | Daily schedule |
| `revenue_threshold_alert.json` | Revenue threshold alerts | Every 6 hours |
| `webhook_triggered_task.json` | Webhook-triggered workflows + approved AI task execution | Inbound webhook |

Not yet templated (tracked in `MASTER_PROGRESS.md`): scheduled reports (removed from the app's list until a template exists), anomaly notifications specifically (the pattern is identical to `revenue_threshold_alert.json` — swap the `/analytics/.../kpi` call for `/ml/.../anomalies` and the threshold condition for `anomaly_count > 0`).

## Run n8n locally

- With Docker: `docker compose --profile automation up n8n` → http://localhost:5678.
- Without Docker (Node.js 20+): `npx n8n@1.80.0` → http://localhost:5678.

The backend's `N8N_BASE_URL` defaults to `http://localhost:5678`. The Automation page shows whether NEXUS AI can reach it.

## Starting a workflow from NEXUS AI

Every template listens on a webhook that matches the app's list (`GET /api/v1/automation/workflows`):

| Workflow in the app | Template | Webhook |
|---|---|---|
| Dataset quality check | `scheduled_dataset_analysis.json` | `/webhook/scheduled-dataset-analysis` (plus its daily schedule) |
| Revenue threshold alert | `revenue_threshold_alert.json` | `/webhook/revenue-alert` (plus its 6-hour schedule) |
| Ask the AI agents | `webhook_triggered_task.json` | `/webhook/nexus-ai-trigger` |

A workflow must be **Active** in n8n for its webhook to answer; otherwise the app records "no active workflow listens on …". The first two answer immediately and keep running in n8n; the steps after the webhook call back into the NEXUS AI API, so they need the credentials in step 4 below.

## How to import

1. Open your own n8n instance (`N8N_BASE_URL` in `.env`).
2. Workflows → Import from File → select one of the JSON files above.
3. Set these n8n environment variables (Settings → Variables, or your n8n deployment's env):
   - `NEXUS_API_BASE_URL` — e.g. `https://your-nexus-backend.onrender.com`
   - `NEXUS_ORGANIZATION_ID` — the UUID of the organization to operate on
   - `NEXUS_DATASET_ID` — the UUID of the dataset to analyze (where applicable)
   - `NEXUS_WEBHOOK_SIGNATURE` — see "Inbound signature" below; in practice you'll usually compute this with an n8n Code/Function node (HMAC-SHA256) rather than a static variable
   - `NEXUS_REVENUE_COLUMN`, `NEXUS_DATE_COLUMN`, `NEXUS_ALERT_THRESHOLD_PERCENT` — for the revenue alert template
4. Set up an n8n credential of type "Header Auth" carrying `Authorization: Bearer <a real NEXUS AI access token>` for any node calling an authenticated NEXUS AI endpoint.
5. Test manually in n8n before activating the schedule/webhook.

## Integration contract (matches the real backend — see `API_DOCUMENTATION.md`)

### Outbound: NEXUS AI → n8n

`POST /api/v1/automation/trigger` (bearer auth, membership-checked) — body `{workflow_name, workflow_path, payload, approved}`. **Nothing is sent to n8n unless `approved: true`** — per spec, sensitive external actions require explicit authorization; an unapproved call is recorded as `pending_approval` and nothing is dispatched. When approved, NEXUS AI POSTs `payload` as JSON to `{N8N_BASE_URL}/webhook/{workflow_path}`.

### Inbound: n8n (or anything) → NEXUS AI

`POST /api/v1/automation/webhooks/{organization_id}` — no bearer auth (external callers don't have a user session); authenticates instead via an HMAC-SHA256 signature header:

```
X-Webhook-Signature: hex(HMAC-SHA256(N8N_WEBHOOK_SECRET, raw_request_body))
```

Body: `{"workflow_name": "...", "payload": {...}}`. An invalid or missing signature returns `401` — verified to fail closed even with no secret configured (see `test_automation_api.py`). A valid request is recorded in the execution history (`GET /api/v1/automation/history`) and acknowledged; it does **not** yet dispatch to an internal business action (e.g. automatically re-running an analysis) — that dispatch-by-workflow_name logic is a documented next step, not implemented, so this capability is honestly "receive, verify, and audit-log," not "fully wired automation."

### Execution history

`GET /api/v1/automation/history?organization_id=` returns every trigger attempt (both directions), with `status` (`pending_approval`/`success`/`failed`) and `error_message` — the audit trail the spec requires.
