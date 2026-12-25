# n8n Workflow Templates

Status (2026-12-25): **verified end to end against a real n8n 2.50.** Started from the NEXUS AI Automation page, all four workflows run in n8n, call back into the NEXUS AI API with an organization API key, and report results back (see `MASTER_PROGRESS.md`).

## Templates

| File | Spec requirement it covers | Trigger |
|---|---|---|
| `scheduled_dataset_analysis.json` | Scheduled dataset analysis + data-quality notifications | Daily schedule |
| `revenue_threshold_alert.json` | Revenue threshold alerts | Every 6 hours |
| `webhook_triggered_task.json` | Webhook-triggered workflows + approved AI task execution | Inbound webhook |
| `weekly_report.json` | Scheduled reports | Every Monday 08:00 |

Not yet templated (tracked in `MASTER_PROGRESS.md`): scheduled reports (removed from the app's list until a template exists), anomaly notifications specifically (the pattern is identical to `revenue_threshold_alert.json` — swap the `/analytics/.../kpi` call for `/ml/.../anomalies` and the threshold condition for `anomaly_count > 0`).

## Run n8n locally

- With Docker: `docker compose --profile automation up n8n` → http://localhost:5678.
- Without Docker: n8n 2.x needs Node.js 24 or newer. `npm install n8n@2` fails on Windows without a C++ compiler (the optional Kafka module), so install with `npm install n8n@2 --ignore-scripts`, then `npm rebuild sqlite3 msgpackr-extract`.
- From the CLI, no n8n account needed: `n8n import:workflow --separate --input=workflows/n8n`, then `n8n publish:workflow --id=<id>` for each (`n8n list:workflow` shows the ids).
- Start with `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` (the templates read `$env.*`; n8n 2.x blocks that by default) and `NEXUS_API_BASE_URL=http://localhost:8000`.
- Webhooks register a few seconds after "Editor is now accessible"; a call before that gets a 404.

The backend's `N8N_BASE_URL` defaults to `http://localhost:5678`. The Automation page shows whether NEXUS AI can reach it.

## Starting a workflow from NEXUS AI

Every template listens on a webhook that matches the app's list (`GET /api/v1/automation/workflows`):

| Workflow in the app | Template | Webhook |
|---|---|---|
| Dataset quality check | `scheduled_dataset_analysis.json` | `/webhook/scheduled-dataset-analysis` (plus its daily schedule) |
| Revenue threshold alert | `revenue_threshold_alert.json` | `/webhook/revenue-alert` (plus its 6-hour schedule) |
| Ask the AI agents | `webhook_triggered_task.json` | `/webhook/nexus-ai-trigger` |
| Weekly report | `weekly_report.json` | `/webhook/weekly-report` (plus its Monday schedule) |

A workflow must be **Active** in n8n for its webhook to answer; otherwise the app records "no active workflow listens on …". The first two answer immediately and keep running in n8n; the steps after the webhook call back into the NEXUS AI API, so they need the credentials in step 4 below.

## How to import

1. Open your own n8n instance (`N8N_BASE_URL` in `.env`).
2. Workflows → Import from File → select one of the JSON files above.
3. Set these n8n environment variables (Settings → Variables, or your n8n deployment's env):
   - `NEXUS_API_BASE_URL` — e.g. `https://your-nexus-backend.onrender.com`
   - `NEXUS_ORGANIZATION_ID` — the UUID of the organization to operate on
   - `NEXUS_DATASET_ID` — the UUID of the dataset to analyze (where applicable)
   - `NEXUS_REVENUE_COLUMN`, `NEXUS_DATE_COLUMN`, `NEXUS_ALERT_THRESHOLD_PERCENT` — for the revenue alert template
4. In NEXUS AI, open **API keys** (admins) and create an **analyst** key. In n8n, create a **Header Auth** credential named `NEXUS AI API key` with header name `Authorization` and value `Bearer nxk_…`, and select it on every HTTP Request node (the templates reference it by that name; from the CLI, `n8n import:credentials` with id `nexusApiKey` matches them automatically). The same key authenticates the report-back to `/automation/webhooks/{organization_id}`, so no HMAC signature is needed.
5. Test manually in n8n before activating the schedule/webhook.

## Integration contract (matches the real backend — see `API_DOCUMENTATION.md`)

### Outbound: NEXUS AI → n8n

`POST /api/v1/automation/trigger` (bearer auth, membership-checked) — body `{workflow_name, workflow_path, payload, approved}`. **Nothing is sent to n8n unless `approved: true`** — per spec, sensitive external actions require explicit authorization; an unapproved call is recorded as `pending_approval` and nothing is dispatched. When approved, NEXUS AI POSTs `payload` as JSON to `{N8N_BASE_URL}/webhook/{workflow_path}`. A pending request (from the Automation page or the AI agents) is approved with `POST /api/v1/automation/executions/{id}/approve` (admin), which sends the payload saved with the request. When the payload has a `dataset_id` (it must be one of the organization's datasets), the quality check and weekly report use that dataset instead of `NEXUS_DATASET_ID`.

### Inbound: n8n (or anything) → NEXUS AI

`POST /api/v1/automation/webhooks/{organization_id}` — external callers have no user session. They authenticate with an organization API key (`Authorization: Bearer nxk_…`, analyst role or higher; what the templates use) or with an HMAC-SHA256 signature header:

```
X-Webhook-Signature: hex(HMAC-SHA256(N8N_WEBHOOK_SECRET, raw_request_body))
```

Body: `{"workflow_name": "...", "action": "...", "payload": {...}}`. An invalid or missing signature returns `401` — verified to fail closed even with no secret configured (see `test_automation_api.py`). Every request is recorded in the execution history (`GET /api/v1/automation/history`).

Without `action` the request is only recorded. With one, the app does something, as the API key's user (actions need an API key):

- `notify` — a notification in every member's bell. The quality check and revenue alert use it, so their findings show up in the app.
- `check_alerts` — checks alert rules now, emailing recipients of any new alert.
- `generate_report` — generates a report and tells members. The weekly report uses it.

Payloads and errors are in `API_DOCUMENTATION.md` (Automation).

### Execution history

`GET /api/v1/automation/history?organization_id=` returns every trigger attempt (both directions), with `status` (`pending_approval`/`success`/`failed`) and `error_message` — the audit trail the spec requires.
