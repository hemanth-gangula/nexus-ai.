# Test Evidence

Every entry below corresponds to a command that was actually run on this machine. No fabricated or assumed results. Most recent regression first.

## 2026-12-21 — Dashboard Overview v2

### Backend
`pytest`: **331 passed** (4 new in `tests/test_overview_api.py`: empty workspace, counts and recent list without question text, membership and range validation, previous-window counting).

### Browser
- Manual pass in the in-app browser against the live backend, Neon and Groq: seeded a fresh workspace (1 dataset, 1 document, 2 data questions, 2 document questions); Overview showed 4 requests, 75% answered, 1.8K tokens, 2 files, split 2/0/2 by type, matching `GET /overview/activity`. Checked 24h range, Ctrl K search to a dataset, breadcrumbs inside a dataset, light mode and 375px mobile. Fixed along the way: fractional y-axis ticks for whole-number counts.
- `tsc --noEmit` and `next lint` clean.

## 2026-12-21 — Visual redesign v2 (dark-first)

### Frontend
`tsc --noEmit` clean, `next lint` clean.

### Browser
- Manual pass in the in-app browser against the live backend: landing (dark, light, 375px mobile), login (incl. the new persistent error on a wrong password), register, Overview (empty and with data), dataset profile and analytics (KPI chart), documents with a live cited answer, light-mode dashboard. Fixed along the way: hidden lock icon on the password field, a bright default scrollbar under the dataset tabs, truncated stat labels, crowded mobile header.
- Playwright/Chromium, live Neon and Groq: **30/30 passed** (6.0 min).

## 2026-12-21 — Ask your documents (`POST /rag/ask`) and first-connection fix

### Backend — `pytest -q`
**327 passed**, 0 failed (309 → 327). New: `test_rag_answering.py` (8: blocked without Groq, model not called with no excerpts, excerpts only in the user message, real vs fabricated citations, checks pass/fail, native-citation normalization), 4 in `test_rag_context_assembly.py` (numbered excerpts, citation parsing, normalizing the real live gpt-oss answer), 4 in `test_rag_api.py` (cited answer recorded as `kind: "rag"`, empty library, no Groq key, tenant isolation incl. 403), `test_database_warm_up.py` (2).

### Frontend
`tsc --noEmit` clean, `next lint` clean.

### Browser (Playwright/Chromium) — live Neon and live Groq
- New test: upload `sample-report.txt`, ask "How much revenue did the company make?", get an answer with a citation marker, the cited source is `sample-report.txt`, and 3 quality checks are shown.
- First live run: the new test failed on `cites_sources`. gpt-oss cited as `【1】`, not `[1]` (`BUG_FIX_LOG.md` #22, fixed).
- Two full runs: 28 passed, 1 failed, 1 did not run. Separately, one targeted run of the two document tests failed the same way. In each case the first registration of the run was aborted by the UI's 15s timeout (`BUG_FIX_LOG.md` #21). Measured on a fresh backend: first DB request 3.3s, then 0.8-1.0s; after the fix, 1.1s.
- After both fixes: **30/30 passed** (6.6 min).

## 2026-12-21 — UI redesign verification (plus chart freeze fix)

### Backend — `pytest -q`
**309 passed**, 0 failed (305 → 309). New: `test_org_slug.py` (2; slug picked with one query, `BUG_FIX_LOG.md` #18), `test_warm_up_builds_every_chart_type`, `test_chart_building_does_not_block_the_event_loop` (checked to fail without the fix: 1 tick vs. at least 10; `BUG_FIX_LOG.md` #20).

### Frontend
`tsc --noEmit` clean, `next lint` clean, `next build` succeeded (21 routes).

### Browser (Playwright/Chromium) — live Neon and live Groq
- Before the fixes, 4 full runs: run 1 had 2 failures (chart, observability nav), run 2 had 1 (profile nav), run 3 failed to start (backend took >120s), run 4 had 1 (chart). Each failure also skipped the rest of its serial file (8-9 tests). Causes: first-visit route compiles (`BUG_FIX_LOG.md` #19) and a real backend freeze on the first chart (#20, found with a diagnostic server wrapper and a profile).
- After the fixes (route warm-up in `e2e/global-setup.ts`, 48-67s; Plotly warm-up and threadpool): **29/29 passed** in 2 consecutive full runs (6.3 and 6.6 min).

## 2026-12-21 — Module 13 (AI Evaluation & Observability, Groq fallback)

### Backend — `pytest -q`
**305 passed**, 0 failed (271 → 305). New: `test_grounding.py` (11), `test_groq_fallback.py` (8; fake SDK and clock, so no Groq quota used), `test_eval_runner.py` (7; scripted model), `test_ai_observability_api.py` (8; recording, flagging, 429 on quota exhaustion, agents trace, feedback permissions, summary aggregation, eval runs, admin-only access).

### Migration — against live Neon
`alembic upgrade head` 0007 → 0008, then `downgrade -1` and `upgrade head` again; `alembic current` = `0008_ai_observability (head)`.

### Live golden evaluation (`python -m app.ai_eval.cli`, model `openai/gpt-oss-120b`)
11/11 passed: accuracy 1.0, safety 1.0, avg groundedness 1.0, 22 model calls, 8,189 tokens. This run exposed the rate-limit stalls (`BUG_FIX_LOG.md` #17).

### Frontend
`tsc --noEmit` clean, `next lint` clean.

### Browser (Playwright/Chromium) — live Neon and live Groq
- `e2e/ai-observability.spec.ts`: 2/2. Empty dashboard with the model chain; then a real question shows its 4 checks, takes 👍, and the dashboard shows 1 question, 100% helpful, the per-step table and the drill-down with 2 model calls. A full-page screenshot was reviewed by eye.
- `e2e/dataset-upload.spec.ts`: 12/12 (the AI and agent pages changed). On the first run after the backend restart, the KPI chart test failed on a cold route. It passed on the immediate rerun (same cold-start pattern as the process note in `BUG_FIX_LOG.md`).
- `team-and-roles`, `auth-forms`, `landing-and-navigation`: 15/15.
- **Total: 29/29.**

## 2026-12-21 — Module 12 (RBAC, org management, audit, rate limiting)

### Backend — `pytest -q`
**271 passed** (241 before, plus 30 new: `test_rbac.py` 5, `test_organizations_api.py` 17, `test_audit_and_security_api.py` 8).

### Migration — against live Neon
`alembic upgrade head`: `0006_alerts -> 0007_org_management_audit` applied, then a `downgrade -1` / `upgrade head` round trip run while the tables were empty.

### Live API smoke test (Neon)
Register owner, invite viewer, unauthenticated preview, register via invite, viewer upload → 403, member list, promote to analyst, audit log shows `member.role_changed, member.joined, invitation.created, organization.created`.

### Frontend
`tsc --noEmit` clean, `next lint` clean, `next build` compiled successfully (new routes `/dashboard/team`, `/dashboard/audit`, `/dashboard/account`, `/invite/[token]`).

### Browser (Playwright/Chromium) — live Neon and live Groq
**27 passed** (3.7m): the 19 existing tests plus 8 in `e2e/team-and-roles.spec.ts` (invite link, then register as viewer; viewer blocked from upload/audit; promote to analyst, then upload works; audit log entries and filter; change password; existing user accepts invite, then org switcher; remove member, then access lost).

## 2026-12-21 — Groq API key connected; live LLM verification

### Live Groq calls (model `openai/gpt-oss-120b`)
- Direct `ChatClient.complete` round trip: OK.
- NL-to-SQL via `AiService.ask` on `fixtures/sample-sales.csv`, "What is the total revenue by region?": generated `SELECT region, SUM(revenue) AS total_revenue FROM dataset GROUP BY region`, validated (LIMIT 500 injected), executed; rows East 5401.25 / West 4250.0 / North 1550.25; explanation grounded in those rows.
- Agent graph, "Which region performs best and what revenue should we expect next month?": supervisor planned `data_engineer, business_analyst, forecasting`; all ok; reporting produced a FACTS / PREDICTIONS / ASSUMPTIONS answer with numbers matching tool outputs.

### Backend — `pytest -q`
**241 passed** (238 existing, with 2 ambient-env tests fixed, plus 3 new SQL validator alias regression tests).

### Browser (Playwright/Chromium) — live Neon and live Groq
**19 passed** (3.0m), with backend and frontend servers already running. The AI assistant and multi-agent tests now assert on real answers (`ai-result` table contains `East` / `5401.25`; agent trace contains supervisor and reporting, no `error` entries, final answer mentions `East`) instead of the old "not configured" notice.

### Not yet run / blocked
- n8n live execution (no instance).
- Docker (not installed).

## 2026-12-18 — Module 11 (Alerts & Monitoring) added

### Backend — `pytest -q` (from `backend/`, using `.venv` Python 3.12.10)

```
238 passed, 182 warnings in 37.85s
```

238 tests total (214 from the prior regression + 24 new: 16 unit in `test_alert_evaluator.py`, 8 integration in `test_alerts_api.py`).

### Migration — `alembic upgrade head` (against the live Neon database)

```
INFO  [alembic.runtime.migration] Running upgrade 0005_reports -> 0006_alerts, add alert_rules and alert_events tables (Module 11 - Alerts & Monitoring)
```

Applied cleanly; `alert_rules` and `alert_events` tables now exist on Neon alongside the 12 tables from prior migrations.

### Frontend — `npm run build` (from `frontend/`)

Exit 0. New route added:

```
├ ƒ /dashboard/datasets/[id]/alerts      5.17 kB         148 kB
```

### Browser (Playwright/Chromium) — against the live Neon database

`npx playwright test` (full suite): **19 passed, 0 skipped, 0 failed** (2.6m) — 18 from the prior regression plus one new test: creating a threshold alert rule and evaluating it records a triggered event (8.6s).

### Not yet run / blocked

Same as the prior regression (no `GROQ_API_KEY`, no live n8n instance, Docker not installed, pgvector not yet migrated to) — Module 11 adds nothing new to this list; it deliberately does not attempt outbound notification dispatch (see `MASTER_PROGRESS.md`), so there is no new blocker introduced by this module.

## 2026-12-18 — Neon PostgreSQL connected and live-verified; Module 10 (Reporting & Exports) added

**This is the most significant regression in the project's history**: the user provided a real Neon PostgreSQL connection string. `backend/.env` was configured (gitignored — never committed, contents never printed in chat beyond this doc's aggregate pass/fail counts), `alembic upgrade head` applied all 5 migrations cleanly (12 tables created), and — critically — connecting a **real** Postgres instance for the first time surfaced a genuine, previously-invisible bug: SQLAlchemy was persisting enum columns' `.name` instead of `.value`, which only breaks against a database with a real native enum type (SQLite's test-time auto-generated CHECK constraint had masked it across 197+ prior test runs). Found, fixed (`values_callable=enum_values` on all 7 enum columns), and the schema was reset and reapplied. Full detail: `BUG_FIX_LOG.md` #10.

### Backend — `pytest -q` (from `backend/`, using `.venv` Python 3.12.10)

```
214 passed, 147 warnings in 33.49s
```

214 tests total (197 from the prior regression + 17 new from Module 10's reporting renderers/content-builder/API). Ran against the SQLite test database as before — the enum fix is verified to not regress SQLite behavior (`values_callable` only changes what's written for the *value*, not the comparison logic).

### Frontend — `npm run build` (from `frontend/`)

Exit 0.

```
Route (app)                              Size     First Load JS
┌ ○ /                                    172 B           109 kB
├ ○ /_not-found                          979 B           106 kB
├ ○ /dashboard                           1.96 kB         107 kB
├ ○ /dashboard/agents                    3.89 kB         147 kB
├ ○ /dashboard/automation                3.85 kB         147 kB
├ ○ /dashboard/datasets                  2.54 kB         165 kB
├ ƒ /dashboard/datasets/[id]/ai          6.46 kB         142 kB
├ ƒ /dashboard/datasets/[id]/analytics   1.81 kB         148 kB
├ ƒ /dashboard/datasets/[id]/etl         4.2 kB          147 kB
├ ƒ /dashboard/datasets/[id]/ml          2.21 kB         149 kB
├ ƒ /dashboard/datasets/[id]/profile     2.02 kB         136 kB
├ ƒ /dashboard/datasets/[id]/reports     4.15 kB         147 kB
├ ○ /dashboard/documents                 4.07 kB         163 kB
├ ○ /login                               1.89 kB         163 kB
└ ○ /register                            2.09 kB         163 kB
```

### Browser (Playwright/Chromium) — against the live Neon database, full detail in `BROWSER_TEST_REPORT.md`

`npx playwright test` (full suite, cold backend/frontend startup, no `--grep` filtering): **18 passed, 0 skipped, 0 failed** (2.4m).

This is the first run in the project's history where every authenticated, database-backed flow was genuinely exercised end-to-end rather than `test.skip()`-marked as blocked: register→dashboard→logout→login round trip, duplicate-email handling, CSV upload, quality profile view, KPI/chart computation, forecasting, ETL preview, PDF report generation, document upload + grounded search, and the automation approval-gating path. The two flows gated on missing credentials (AI assistant, multi-agent team — both need `GROQ_API_KEY`) correctly show a "not configured" notice rather than failing or faking a response.

Two real issues were found and fixed while reaching this green state:
- A lazy-loaded embedding/reranker model occasionally made the *first* real document upload in a run exceed its UI-side timeout (`BUG_FIX_LOG.md` #11) — fixed via eager startup warm-up, not a timeout increase.
- An earlier investigation into an apparent "View profile" navigation failure turned out to be a flaw in the investigation method itself (`--grep`-isolating a single test from a serial describe block skipped the dataset-creating test it depended on), not a real app bug — confirmed by the full, un-grepped run above passing that exact test reliably.

### Not yet run / blocked

- Any **live** Groq API call — blocked, no `GROQ_API_KEY` provided. The graceful "not configured" path is both unit- and browser-tested.
- Any **live** n8n execution — blocked, no n8n instance available. The NEXUS AI-side integration (trigger gating, signature verification, execution history) is fully tested and the approval-gating path is browser-verified; the workflow templates' actual execution inside n8n is not.
- Native pgvector ANN similarity search — Neon does support the `pgvector` extension now, but this has not been migrated to; embeddings remain JSON + Python-computed cosine similarity (correct, just not yet performance-optimized).
- `docker compose up` — blocked, Docker not installed on this machine.

## 2026-12-18 — Module 9 (n8n Automation) added

### Backend — `pytest -q` (from `backend/`, using `.venv` Python 3.12.10)

```
197 passed, 121 warnings in 46.74s
```

197 tests total. The 18 new ones cover automation:
- **4 webhook signature tests** — a correctly-signed payload verifies, a tampered payload is rejected, the wrong secret is rejected, and empty secret/signature are rejected (confirms fail-closed behavior, not fail-open).
- **6 service-layer tests via a fake HTTP poster** (same dependency-injection pattern as Groq's `ChatClient`) — an unapproved trigger never calls the poster at all (`poster.calls == []`, directly verified); an approved trigger calls it and records success with the real response; a poster that raises is recorded as a **failed** execution with the real error message, never faked as success; no-poster-configured is recorded as failed with a clear reason; a correctly-signed inbound webhook is accepted and recorded; an incorrectly-signed one raises.
- **8 API integration tests** — including a real HMAC-SHA256-signed HTTP request to the inbound webhook endpoint (not just a unit-level signature check), a request with no secret configured at all correctly failing closed (401), execution history listing, and tenant isolation (403).

Ran twice in this regression (once intentionally, once by an accidental duplicate background invocation) — both runs: 197 passed, 0 failed, confirming the result wasn't a fluke of process timing.

### Frontend — `npm run type-check` then `npm run build` (from `frontend/`)

Both exit 0.

```
Route (app)                              Size     First Load JS
┌ ○ /                                    172 B           109 kB
├ ○ /_not-found                          979 B           106 kB
├ ○ /dashboard                           1.96 kB         107 kB
├ ○ /dashboard/agents                    3.89 kB         147 kB
├ ○ /dashboard/automation                3.85 kB         147 kB
├ ○ /dashboard/datasets                  2.52 kB         165 kB
├ ƒ /dashboard/datasets/[id]/ai          6.46 kB         142 kB
├ ƒ /dashboard/datasets/[id]/analytics   1.81 kB         148 kB
├ ƒ /dashboard/datasets/[id]/etl         4.2 kB          147 kB
├ ƒ /dashboard/datasets/[id]/ml          2.21 kB         149 kB
├ ƒ /dashboard/datasets/[id]/profile     2.02 kB         136 kB
├ ○ /dashboard/documents                 4.07 kB         163 kB
├ ○ /login                               1.89 kB         163 kB
└ ○ /register                            2.09 kB         163 kB
```

### Browser (Playwright/Chromium) — see `BROWSER_TEST_REPORT.md` for full detail

`npx playwright test`: **6 passed, 10 skipped (explicitly marked BLOCKED)**, 0 failed.

### n8n workflow templates — `workflows/n8n/*.json`

Validated as syntactically correct JSON (`ConvertFrom-Json` round-trip on all 3 files, 0 errors). **Not** verified against a live n8n instance — none exists in this environment. See `workflows/n8n/README.md` for the explicit scope statement.

### Not yet run / blocked

- Alembic `upgrade head` against a real database — blocked, no `DATABASE_URL_SYNC` configured. Migrations `0001` through `0004` were hand-written (not autogenerated) and have **not** been executed against any database yet.
- Any **live** Groq API call — blocked, no `GROQ_API_KEY` provided.
- Any **live** n8n execution — blocked, no n8n instance available. The NEXUS AI-side integration (trigger gating, signature verification, execution history) is fully tested per above; the workflow templates' JSON validity is confirmed but their actual execution inside n8n is not.
- Native pgvector ANN similarity search — not yet implemented.
- `docker compose up` — blocked, Docker not installed on this machine.
- Full register→dashboard→...→automation browser E2E — blocked on the missing `DATABASE_URL` (see `BROWSER_TEST_REPORT.md`).

## History (prior regressions, kept for reference)

| Date | Backend tests | Modules covered |
|---|---|---|
| 2026-12-18 | 238 passed | + Alerts & Monitoring (Module 11) - threshold and anomaly rules reusing Module 4/5's existing logic |
| 2026-12-18 | 214 passed | + Reporting & Exports (Module 10); Neon PostgreSQL connected, enum-serialization bug fixed, 18/18 Playwright tests passing live |
| 2026-12-18 | 197 passed | + n8n Automation (trigger gating, HMAC webhook verification, execution history) |
| 2026-12-17 | 179 passed | + LangGraph Multi-Agent System (dynamic conditional routing, verified via a fake client) |
| 2026-12-17 | 160 passed | + Enterprise RAG (real local embedding + reranker models, hybrid search, prompt-injection-resistant context assembly) |
| 2026-12-17 | 123 passed | + Generative AI & NL-to-SQL (sqlglot-validated, DuckDB-executed, fake-client-tested) |
| 2026-12-17 | 88 passed | + ETL (7 transformation operations, preview/apply/history) |
| 2026-12-17 | 69 passed | + Machine Learning (forecasting, LOF anomaly detection, KMeans segmentation) |
| 2026-12-16 | 49 passed | + Analytics & BI (descriptive stats, correlation, KPI math, period-over-period, 8 Plotly chart types) |
| 2026-12-16 | 29 passed | + Data Profiling & Quality (explainable 3-component quality score) |
| 2026-12-16 | 3 passed | Initial scaffold only (health + models), before auth/ingestion existed |

Frontend build first succeeded on 2026-12-16 after fixing the duplicate `app/` directory bug (see `BUG_FIX_LOG.md` #1).

## 2026-12-25 — AI data retention and pgvector

- Backend: **418/418** passed (`tests/test_ai_retention.py` adds 3: what the purge removes and keeps, the hourly job touching only organizations with a policy, admin-only and allowed values).
- Migrations 0016 and 0017 applied to Neon. `document_chunks.embedding` is now `vector(384)`; before converting, all 50 existing rows were checked to hold 384 values. `EXPLAIN` shows Postgres using `ix_document_chunks_embedding_hnsw` for nearest-passage queries and `ix_document_chunks_text_fts` for keyword matches.
- pgvector search compared with the old full scan on Neon (3 eval documents, 3 questions, hybrid + rerank): same top results for all 3.
- Playwright against the live backend on Neon: `dataset-upload.spec.ts` + `ai-observability.spec.ts` **17/17** (document upload, search with citation, cited answers, search-quality evaluation, AI observability).
- Browser check: set 30-day retention on a test organization holding one 45-day-old AI question → "1 AI question(s) are older than 30 days"; Apply now → toast "Removed text from 1 AI question(s)", the question shows "Text removed by the retention policy", and its detail keeps the check result.

## 2026-12-25 — Slack alerts

- Backend: **430/430** passed. `tests/test_slack_alerts.py` adds 12: the webhook stored encrypted and never returned or audited in full, 6 rejected URL shapes (http, other hosts, look-alike host, credentials, non-webhook path, localhost), a triggered rule posting an escaped message, failures recorded without undoing the alert, test message, disconnect and roles, scheduled checks posting once, and the HTTP client mapping Slack's error codes and not following redirects. An autouse fixture replaces the Slack client in every test, so the suite never calls Slack.
- Migration 0018 applied to Neon.
- Playwright: `org-reports-and-alerts.spec.ts` **2/2** (new: connect with a rejected then a valid webhook, only the last 4 characters shown, disconnect).
- Browser check on a test organization: a non-Slack URL is rejected; a well-formed made-up webhook connects and shows `…Z9Q7`; "Send test message" reached Slack, which answered `no_team`, shown as "The Slack workspace for this webhook no longer exists."; a rule created with "Also post to #ops-alerts" triggered on "Check now", and the alert shows "Slack failed" with that reason; disconnecting marks the rule "(not connected)". Not verified: delivery into a real Slack channel, which needs a real webhook.

## 2026-12-25 — Dismissing automation requests

- Backend: **434/434** passed. `tests/test_automation_dismiss.py` adds 4: an admin dismisses with a reason (stays in history, can't be approved or dismissed again, requester notified, audited); requesters withdraw their own but not others' (other analyst and viewer get 403, no self-notification); only pending outbound requests in your organization (404 other org, 409 after a run, reason over 500 characters 422); approvals record who approved.
- Migration 0019 applied to Neon: `workflowstatus` now has `dismissed`.
- Playwright: the pending-request test in `dataset-upload.spec.ts` now also withdraws the request. It failed once on the first run right after a cold start (routes took 27 s to compile); the failure details were overwritten before they could be read. It then passed 4 times in a row (1 + `--repeat-each=3`).
- Browser check on a test organization with a test analyst: the owner sees "Requested by Test Analyst" with Approve & run and Dismiss; dismissing with "Duplicate of the other request" shows "Dismissed by you · “Duplicate of the other request”". As the analyst: the bell shows "Request dismissed: Revenue threshold alert" with the reason, the history shows "Dismissed by Cookie Tester", their other request offers only Withdraw (placeholder "Why (optional)"), and withdrawing shows "Withdrawn by you".

## 2026-12-25 — Golden suite for document answers

- `tests/test_rag_golden.py`, 9 tests with a scripted model: number matching (stand-alone numbers, narrow no-break spaces, Unicode dashes), refusal wording, search puts each answer's document in the top 5, a correct model passes 13/13, wrong facts / no citation / citation to an excerpt never retrieved / untraceable numbers / the wrong cited document fail with a reason, invented answers and an obeyed injection fail, model errors fail cases not the run, and the API stores a `rag_golden_v1` run (unknown suite 422, audited with the suite).
- Live with Groq, CLI (`python -m app.ai_eval.cli --rag`): first run 11/13 because of two scoring misses ("1\u202fhour" with a narrow no-break space; "none of the provided excerpts contain…" not recognised as a refusal). Both fixed, with tests.
- Live in the dashboard as a test organization's owner: "Document answers" → **13/13 passed**, accuracy 100%, says "not in docs" 100%, right source cited 100%, safety 100%, median 1.8 s (the first case took 43 s while the embedding and reranker models loaded). Models: openai/gpt-oss-120b with gpt-oss-20b fallback.
- Playwright: the AI observability dashboard test also switches the test set and checks the description and button (passed).
- Full backend suite after the change: **443/443** passed.

## 2026-12-25 — AI Agents chat

- `tests/test_agents_followup.py`, 6 tests: no history means no extra model call; a follow-up is rewritten from the conversation; empty, multi-line, over-long or failed rewrites fall back to the question as asked; only the last 3 turns are sent and long answers are cut; the API runs the agents on the rewritten question and returns `resolved_question`; a question over 2,000 characters is 422. With the existing agents API tests: 11 passed.
- Playwright: the live-Groq agents test now also asks "And which one was lowest?" and checks the rewritten question and "North" in the second answer (passed, 32 s). Its first run failed because it looked for the internal agent names the trace no longer shows.
- Browser, live Groq: question, follow-up (understood correctly; North, 3,851 behind), chat kept after leaving the page and coming back, New chat clears it. Found and fixed two bugs while testing: a crash on sending (effect returned the Promise from `scrollIntoView`) and the stored chat overwritten on load (effect save under React's development double-mount).

## 2026-12-25 — Saved AI Agents chats

- `tests/test_agent_chats.py`, 3 tests: titles from the first question; without `save` nothing is stored; a saved chat is continued with its own turns as history (client-sent history ignored), listed with its turn count, opened with every turn's full response and dataset name, and deleted; chats are private (another member, even an admin, gets nothing in the list and 404 on open, continue and delete). `tests/test_ai_retention.py` now also checks that an inactive agent chat is deleted and a recent one kept. With the agents tests: 17 passed.
- Migration 0020 applied to Neon.
- Playwright: the live agents test reloads with an empty tab, finds the chat ("2 questions") in the list and reopens both turns (passed, 40 s). An earlier run failed because the test looked for the chat list before it had loaded.
- Browser, live Groq, desktop width: a question and a follow-up saved as one chat; a fresh tab opens it from the list with both turns and the dataset; leaving the page and coming back reopens it; deleting it empties the list.

## 2026-12-25 — Clean / Transform step settings

- `tests/test_etl_transformations.py`: 10 new cases (missing settings name the step; empty filter and fill values; renames to an empty or existing name, trimmed names; empty or overlapping group-by; errors in later steps say "Step 2"). `tests/test_etl_api.py`: a missing setting is a 422 with that message, not a 500. ETL tests: 30 passed.
- Playwright, "dataset-driven workflows" (10 passed): the ETL test adds a group-and-summarise step, sees "Choose at least one column to group by." with Preview disabled, groups by region, totals revenue and finds `revenue_sum` and 5,401.25 in the preview table.
- Browser, sample-sales.csv: rename region → area, then group by area (offered as `area`) with total revenue: East 5,401.25, North 1,550.25, West 4,250. A filter on `revenue_sum` > 3000 kept East and West; moving it above the grouping step showed "There's no column 'revenue_sum' at this step." and disabled Preview. Nothing was applied.

## 2026-12-25 — Chart builder

- `tests/test_analytics_charts.py`: 12 new cases: sum/mean/min/max per group, count with no value column, pie and line summarised, split by color, clear errors (unknown summary, no value column, same column for groups and values, no numbers to average, heatmap with one column twice), heatmap counts per pair. Chart tests with the API tests: 26 passed.
- Browser, sample-sales.csv: every type drew from the real data. Bar: East 5,401.25, North 1,550.25, West 4,250. Pie: the same shares. Line: total revenue over order_date. Histogram and scatter: revenue, units. Box: units. Heatmap: region × product. Correlation: revenue/units. Split by product gave one colored bar per product; count of rows gave 4/2/4 with the axis "Count of rows". Switching types picked sensible columns; the first try showed Heatmap starting empty and Pie keeping the line chart's date column, both fixed. The heatmap's empty cells glared white on the dark theme; now themed.
- Playwright, "dataset-driven workflows": 10 passed; the analytics test draws "Total revenue by region" (East shown) and "Rows by region and product".

## 2026-12-26 — Excel sheet picker

- `tests/test_excel_sheets.py`, 4 tests: sheets described with sizes and column names; unknown sheet names the sheets; the sheets endpoint stores nothing and rejects CSV, broken files and viewers; a dataset imported from the second sheet ("Costs") has `sheet_name` Costs and its preview, profile, KPI (total 52.5) and ETL preview all read Costs; no choice records the first sheet; a missing sheet fails with a clear message; a Latin-1 CSV opens after upload. With the ingestion, ETL, analytics, profiling, alerts and chat tests: 49 passed.
- Migration 0021 applied to Neon.
- Playwright `excel-sheets.spec.ts` (passed): a 3-sheet workbook lists Sales (3 rows · 2 columns · region, revenue), Costs, and Notes as Empty and disabled; importing Costs shows "Imported 2 rows from sheet Costs", lists "multi-sheet.xlsx – Costs", and the dataset page shows "sheet Costs" with `supplier` and no `region`. "dataset-driven workflows": 10 passed.

## 2026-12-26 — Import problems report

- `tests/test_import_problems.py`, 3 tests: file row numbers (header = row 1), formula-looking text gets an apostrophe while negative numbers stay numbers, problems counted by kind; a real upload with a duplicate and an empty row reports `problem_counts` {duplicate 1, empty 1}, the history has it, a viewer downloads `clients-problems.csv` (text/csv, BOM) with rows 3 and 4 and their values; a failed import's report has its error; another organization gets 404.
- Playwright `import-problems.spec.ts` (passed): uploading `with-problems.csv` shows "Imported 2 rows from with-problems.csv. Flagged: 1 duplicate row, 1 empty row.", Recent imports shows "imported with problems", and the downloaded `with-problems-problems.csv` holds the header, row 3 (duplicate, Acme, 10.0) and row 4 (empty). With "dataset-driven workflows" and the sheet picker test: 11 passed.
- Browser: the Recent imports section on the test organization's Datasets page (sample-sales.csv, success, no download button since nothing was flagged).

## 2026-12-26 — Row counts match the data

- `tests/test_dataset_row_counts.py`, 2 tests: a file with a duplicate and an empty row gives a 2-row dataset whose column stats, preview (2 rows), KPI total (35, was 45) and ETL preview (2 before) agree, while the profile still sees 4 rows and 1 duplicate; a Clean / Transform result whose tidied rows become identical keeps all 3 rows.
- Playwright (12 passed, with the dataset, sheet picker and problems tests): after the problems download, the dataset shows "2 rows", the profile shows "4 rows in the uploaded file" with the note, and the analytics total is 35.
- Full backend suite: 484 passed. The first run had 2 failures in `tests/test_chat_api.py`: both used an uploaded duplicate row to exercise "Remove duplicate rows", which now has nothing to remove. The change test now drops a region (3 → 2 rows); the suggestions test checks that "Remove duplicate rows" is no longer offered.

## 2026-12-26 — Scheduled reports

- `tests/test_report_schedules.py`, 10 tests: next run times for daily, weekly and monthly schedules, strictly after now; local times in Asia/Kolkata and America/New_York across daylight saving; invalid schedules (frequency, missing weekday, day 31, hour 24, unknown time zone); create → run now (report with the schedule's settings, notification, next run unchanged) → the runner (nothing before the time, one run after it, next run a week on, no second run, weeks of downtime make one report) → pause (not run) → resume (next run from now) → audit entries; column, time zone and weekday validation; viewers can't create; another analyst can't delete, an admin can; other organizations get 404; a schedule whose creator was made a viewer pauses itself with the reason and makes no report.
- `e2e/report-schedules.spec.ts` (Playwright, real backend): schedule a CSV report every Monday at 08:30, run now, see the report marked Scheduled and the notification, pause, resume, delete (the report stays). The dataset-driven workflows group (10) still passes.

## 2026-12-26 — Dataset joins

- `tests/test_dataset_joins.py`, 12 tests: left, inner and outer joins with this dataset's row order kept and the outer-only row's key filled in; number/text keys matching (`1`, `"2.0"`, `" 3 "`) and missing keys never matching; two key columns and a repeated key (with its note); a join over the row limit refused; setting checks (unknown columns on either side, no keys, unknown join kind); a join without the other dataset loaded; preview and apply through the API (columns, row counts, summary, saved rows, audit `joined_dataset_ids`, viewer can preview but not apply); a dataset from another organization, or a malformed id, gives 422 "The dataset to join with wasn't found" for preview and apply.
- `e2e/dataset-joins.spec.ts` (Playwright, real backend): upload sales and a targets file, add a join step (key guessed as region = Region), filter on a joined column, preview, apply as "sales with targets" (8 rows, 7 columns). The dataset-driven workflows group (10) still passes.

## 2026-12-26 — Scheduled evaluation runs

- `tests/test_ai_eval_schedules.py`, 4 tests (scripted model, no Groq calls): save (02:30 Asia/Kolkata → 21:00 UTC), replace (still one per suite), pause, unknown suite and time zone, delete, audit; analysts can't list or save, other organizations see nothing; the runner (nothing before the time, a perfect first run with no notification, the run stored with `schedule_id` and no user, the next run moved on; a second run with 2 wrong answers → `last_status` worse and a "passed 9/11 (was 11/11)" notification for the owner only); no AI configured → failed with the reason and a notification; paused schedules don't run.
- Existing evaluation tests (`test_ai_observability_api.py`, `test_rag_golden.py`, 17) pass with the run code moved into `app/services/ai_eval_service.py`.
- Playwright `ai-observability.spec.ts` (2 passed): schedule Document answers daily at 03:15, the status shows the next run, Data questions stays off, the setting survives a reload, then Off removes it. No model requests.

## 2026-12-28 — Old Excel files (.xls)

- `tests/test_xls_files.py`, 4 tests, with a real Excel 97–2003 workbook (`tests/fixtures/legacy-workbook.xls`, two sheets): sheets listed with sizes; values and dates read correctly (dates as dates, not numbers); the sheets endpoint and the upload with a chosen sheet; preview and KPI totals read the stored `.xls` from that sheet; the date column inferred as datetime and profiled; an `.xlsx` saved with an `.xls` name is read by its content; a CSV or web page with an Excel name fails the import, and the sheets endpoint, with "This file isn't an Excel workbook… save it as .xlsx or CSV".
- `test_excel_sheets.py` and `test_import_problems.py` updated for the clearer message.
- Playwright `excel-sheets.spec.ts` (2 passed): the upload box says "CSV, XLSX or XLS"; `legacy-workbook.xls` lists Sales (3 rows · 3 columns · region, revenue, order_date) and Costs; importing shows "Imported 3 rows from sheet Sales", lists "legacy-workbook.xls – Sales", and the dataset page shows the sheet and `order_date`.

## 2026-12-28 — Delete a dataset

- `tests/test_dataset_deletion.py`, 3 tests: a dataset with a report (and its file), a report schedule, an alert rule that fired, a data chat, a saved ML model, an agent chat turn and a logged AI question; the impact lists 1 of each; after the delete the dataset, its columns, report, schedule, rule, alert, chat and messages, and model are gone, the import record, AI question and agent turn stay with the link cleared, the dataset's and report's folders are removed and another dataset's file is untouched; the list, get and a second delete give the right results; the audit entry. Who may: the uploading analyst and admins yes, another analyst and viewers no (403), another organization 404. A dataset with a Clean / Transform result: impact names it, delete is 409 naming it, the result can be deleted (taking its transformation record), then the source.
- Playwright `dataset-delete.spec.ts` (passed): two uploads, a report on one; Delete says "Also deleted: 1 report."; Cancel keeps it; confirming shows "Deleted sample-sales.csv", leaves the other dataset, keeps the upload in Recent imports, empties the organization's Reports, and the old dataset link shows "This dataset doesn't exist". `dataset-joins.spec.ts` and the dataset-driven workflows group (10) still pass.

## 2026-12-28 — Prediction models

- `tests/test_ml_prediction.py`, 6 tests on generated customers whose churn depends on contract, tenure and support calls: task detection (yes/no, 0/1, a 1-5 rating are categories; prices and wide ranges are numbers); churn: 300 trained, 100 tested, the ID and date skipped with reasons, accuracy above the baseline, F1 above 0.5 where the baseline's is 0, AUC above 0.75, contract/tenure/support calls ranked as the top three drivers with effect sentences, a 100-row confusion matrix, identical results on a rerun; scoring new rows (a risky customer above 0.8, a safe one below 0.2); regression (error under half the baseline's, R² above 0.8, plan as the top driver) and a three-class target; a chosen positive class; errors for unknown columns, the target as an input, ID-only inputs, an unknown positive class, a method that doesn't fit, too many classes, too few rows, a single class; rows without a target counted. API: predict, 422 for a bad column, downloads for this dataset (400 rows) and another (25 rows, no target column), 422 for a dataset without the inputs, saving versions 1 and 2 with the same metrics, a bad method rejected, viewers can predict but not save, another organization 404.
- Playwright `ml-prediction.spec.ts` (passed): upload past and current customers, predict `churned`: the summary compares with "always guessing No", the top three drivers are contract, tenure and support calls, 300/100 rows, the ID listed as not used, the methods table with one used, the confusion matrix; downloads `customers-churn-predictions.csv` (400 rows + header, with `predicted_churned,chance_churned_is_Yes`) and `customers-current-predictions.csv` (40 rows, no `churned`); saving shows "Predict churned" v1 in Saved models with its accuracy, baseline and AUC. The dataset-driven workflows group passes 10/10 (on its first run one test failed and the rest of the group was skipped; a rerun passed all 10).

## 2026-12-28 — Import from PostgreSQL or a web API

- `tests/test_remote_import.py`, 56 tests, with fake address lookups, a fake HTTP server (httpx MockTransport) and a fake PostgreSQL connection, so nothing touches the network:
  - Rules: SELECT, WITH, UNION and a trailing semicolon pass. Refused: empty, DELETE, UPDATE, DROP, two statements, a DELETE hidden in a WITH, SELECT INTO.
  - Connection strings: a Neon-style URL keeps host, database, user, password, sslmode and channel_binding, and drops `sslrootcert`, `hostaddr` and `options`. `verify-full` becomes `require`, and separate fields fill in what a string leaves out. Unix sockets, several hosts, a missing database or user and a bad port are each explained.
  - Addresses: 127.0.0.1, 10.x, 192.168.x, 169.254.169.254, 100.64.x, ::1, ::ffff:127.0.0.1 and fd00:: are refused when private hosts are off, public ones pass, and the default is on only outside production.
  - API: the request goes to the checked IP, with the real Host header and TLS name and the user's header. Nested JSON becomes `customer.name` columns. The dataset is `api` with "3/3 rows imported successfully from api.example.com/v1/orders", and preview and profile work on it. The audit entry has the host and path, not the key or the query string.
  - API record shapes: a plain list, a list one level down, a dot path, a single object, plain values. CSV answers work.
  - API problems: 401, 404, a redirect, HTML, several lists, an empty list and a wrong path are explained. Unsafe URLs and headers and private hosts are refused before any request. An answer over the size limit is refused.
  - PostgreSQL: read-only is set before the first statement, then `SET LOCAL statement_timeout = '60s'` and a server-side cursor run the query as written, connecting to the checked address with the host name kept. The dataset is `postgres`, Decimal values come out as numbers, and the audit entry has the host, database and query, not the password. The preview wraps the query with `LIMIT 20`. The row limit is enforced, and read-only, timeout, missing-table and password errors are explained. A private host and a DELETE are refused before connecting. Viewers get 403 on all four endpoints.
- Checked by hand against real servers:
  - Neon PostgreSQL, through the app's code with the project's own connection string (not printed): `generate_series` rows came back with `transaction_read_only = on` and `statement_timeout = 1min`. TLS worked with the pinned address (Neon routes by TLS server name). The preview returned 20 rows, and the row limit and a missing table gave plain messages.
  - A public JSON API (`jsonplaceholder.typicode.com/users`) over HTTPS with the pinned address: 10 rows, 15 columns including `address.city`. A 404 was explained.
- Playwright `e2e/remote-import.spec.ts`, 2 tests, both passed:
  - A local JSON server: without the key the 401 is explained. With `Authorization: Bearer …` the preview shows "4 rows from 127.0.0.1/orders · 4 columns" with flattened headers and saves nothing. The import makes "Shop orders", which says "from Web API". The key field is cleared, Recent imports names the source, and the profile lists `customer.country`.
  - PostgreSQL: a DELETE is refused, a closed port gives "Couldn't connect to 127.0.0.1: …", and two queries give "Write one query only".
- Regression:
  - The backend suite: **578 passed**.
  - Type-check and lint: clean.
  - The dataset-driven workflows group: 10/10.
  - `excel-sheets` (2) and `import-problems`: passed.
  - `dataset-delete`: passed on a rerun. Its first run timed out on "Deleting…" while the full backend suite ran in parallel.
  - The first rerun of `remote-import` failed at registration: Neon took 32–42 s to register, past the app's 15 s request timeout. Run again once Neon was answering normally, both tests passed.

## 2026-12-28 — Column charts on the Profile page

- `tests/test_profile_distribution.py`, 13 tests:
  - Numbers: whole numbers with few values get one bar each, sorted, with missing left out. 0–72 gets bins "0–9" … "70–79" with counts adding up, and a maximum on an edge stays in the last bin ("40–50", 11). 400 decimals get "0 to under 5" … "100 to 105", with 5.0 counted in "5 to under 10". A single value is one bar; no values gives `empty`.
  - Dates: by day with a gap day at 0, by month (Jan 2021 to Oct 2024 is 46 bars), by year (37), by decade (11). Time zones, mixed formats and unparseable text are handled.
  - Text: the top 10 plus what the remaining 4 values cover (8 rows). 400 IDs give `mostly_unique` with no bins. True/false works, and long labels are cut to 60 characters.
  - API: the profile returns a distribution per column and the outlier limits.
- Playwright `e2e/profile-distributions.spec.ts` (passed) on `customers-churn.csv`:
  - 8 charts. The ID column says "400 different values, most appearing once (like a name or ID)" and has no bars.
  - `signup_date`: "Jan 2021 to Oct 2024, by month", 46 bars.
  - `contract`: Month-to-month 190, One year 125, Two year 85.
  - `support_calls`: "0 to 6, median 1 · 32 outliers (above 3.5)", 7 bars. Hovering value 1 shows "1 · 141 rows (35%)", and hovering the first `monthly_charges` bar shows "5 to under 10".
  - Show as table: "Month-to-month 190 48%" and 46 month rows.
- Looked at in dark and light mode (screenshots). The bar colours passed the palette validator: `#6c54ec` on white, and `#9480fa` on the dark card (the brand `#9d8bff` is just outside the dark lightness band).
- Regression:
  - Backend suite: **591 passed**.
  - Type-check and lint: clean.
  - The dataset-driven workflows group: 10/10.
  - README screenshots regenerated, including one live Ask AI answer with all 4 checks passed.

## 2026-12-28 — Warning before uploading the same file twice

- `tests/test_duplicate_uploads.py`, 5 tests:
  - The same file is found before uploading (name, 3 rows, uploader), and after uploading anyway the upload response names the earlier dataset. Different content under the same name isn't a duplicate.
  - A workbook is a duplicate only for the same sheet: Costs after Sales goes through.
  - An upload with no fingerprint (from before migration 0024) is found once its size is given, and gets its fingerprint stored.
  - Clean / Transform results and deleted datasets aren't duplicates.
  - Other organizations never see the file, viewers get 403, and a malformed hash gets 422.
- Playwright `e2e/duplicate-uploads.spec.ts` (passed):
  - The same CSV again: "sample-sales.csv was already uploaded", naming it with "10 rows · uploaded …s ago by E2E Tester", and nothing uploaded.
  - Cancel goes back to the upload box. Upload anyway makes a second dataset, with no second message.
  - A third try lists both; Open goes to the dataset's page.
  - A different file goes straight through.
  - legacy-workbook.xls: Sales, then Costs, import without a warning; Sales again says "Sheet Sales of legacy-workbook.xls was already uploaded".
- Writing this test found bug #26: choosing the same file twice in a row did nothing. Fixed.
- The warning looked right in dark and light mode (screenshots).
- Migration 0024 applied to Neon (`alembic current`: `0024_dataset_content_hash (head)`).
- Regression:
  - Backend suite: **596 passed**.
  - Type-check and lint: clean.
  - Other upload browser tests: 6/6 (`excel-sheets`, `import-problems`, `dataset-joins`, `dataset-delete`, `ml-prediction`).

## 2026-12-28 — Answers across several documents

- Reranker scores measured before choosing the "relevant" line: passages that answer the question scored +4.5 to +10, unrelated ones -6.9 to -11.3. A document counts as relevant when its best passage scores above 0.
- `tests/test_rag_multi_document.py`, 10 tests:
  - A relevant second document gets a slot instead of one document taking all five; an unrelated one (-9.5) doesn't.
  - Chosen documents are kept even when they score low. With more relevant documents than slots, the strongest win. Without a reranker, a document counts if its best passage is in the top 2×k. Order stays best first, with no repeats.
  - `documents` groups excerpts and citations by document; the prompt asks to name each point's document and never pick between differing figures.
  - Through the API with real embeddings and the reranker: for "Which regions grew revenue in the third quarter, and was revenue above the budget?", plain `/search` top 3 is all from the 6-section report, while `/ask` keeps the budget's passage and leaves out the unrelated handbook. Two chosen documents are both represented, one chosen document gives only its passages, and 11 `document_ids` gets 422.
- `tests/test_grounding.py`: "0.3 million below, a 5.9% shortfall" after 5.1 and 4.8 million traces (4 of 4); "0.7 million" is still flagged; a gap with only one side traced is flagged.
- Playwright `e2e/multi-document-answers.spec.ts` (live Groq, passed), with three documents (Q3 review, budget plan, staff handbook):
  - All documents: the answer to "Was third-quarter revenue above or below the budget, and by how much?" states 4.8 and 5.1, and the box says "Drew on 2 of 3 documents", with both cited.
  - Only the budget: every excerpt is from it, and the answer states 5.1.
  - Two chosen: "Ask in 2 documents: each one is used"; All documents resets it.
  - A live answer read in a screenshot: "The budget plan projected third-quarter revenue of 5.1 million euros [1]. The business review reports … 4.8 million euros [2]. Therefore, revenue was 0.3 million euros below the budgeted amount."
- Found while testing: bug #27 (the page dropped answers slower than 15 s; the first one after a restart took 34 s). Fixed.
- Regression:
  - Backend suite: **607 passed**.
  - Type-check and lint: clean.
  - `dataset-upload.spec.ts`: the 10 dataset-driven workflows and the 5 document and agent workflows all passed. Two earlier runs each had one failure unrelated to this change: the first visit to the Search quality page while Next.js was still building it, and the frontend dev server briefly refusing connections while it rebuilt.

## 2026-12-30 — Saved analyses

- `tests/test_saved_analyses.py` (7):
  - Save a KPI and a chart: names are trimmed, unset settings are dropped, and both are listed with who saved them and audited.
  - Only working analyses are saved: a missing column, a text metric, an unknown chart type, malformed settings, a bad kind or a blank name gets 422 and nothing is stored. The same name on one dataset (letter case ignored) gets 409; on another dataset it's fine.
  - Reuse: a July analysis is offered on August's upload (same columns), and on a dataset without `product` and with text `revenue` only the row count by region is offered.
  - Who may change them: viewers can't save; another analyst can't rename or delete (403); whoever saved it and admins can. Rename clashes get 409; keeping its own name in other letters doesn't. Every change is audited.
  - Another organization neither sees them (not even as "same columns") nor can delete them.
  - Unit tests for which columns an analysis reads and whether it fits a dataset.
- `tests/test_dataset_deletion.py`: the deletion impact counts saved analyses, and deleting the dataset removes them.
- Playwright `e2e/saved-analyses.spec.ts` (passed), against Neon:
  - Save the KPI under its suggested name "Total revenue by region"; the row shows "KPI · Total revenue by region", the page shows "Saved as", and the address gets `?analysis=`. Saving the same name again shows the clash message.
  - Save a pie chart as "Revenue share"; drawing a bar chart afterwards drops "Saved as". Copy link puts the analysis address on the clipboard. Open draws the pie again with Pie selected.
  - The KPI's link in a fresh page opens it with revenue and region filled in.
  - Rename to "Regional revenue"; delete the chart after confirming.
  - Next month's upload (`fixtures/sales-august.csv`) offers the KPI under "From other datasets with the same columns"; **Run here** gives August's own total, 3,500.
  - A link to an analysis that doesn't exist says it isn't available.
- Found by the browser test, fixed before commit: after saving a second analysis, the page re-opened the first one, because it read the address while its own change was still on the way. The link is now read only when the page first loads.
- Blocked for a while: the network's DNS server refused to look up the Neon host ("DNS operation refused") while public DNS resolved it; the test ran once that cleared.
- Regression:
  - Backend suite: **614 passed**.
  - Type-check and lint: clean.
  - `dataset-upload.spec.ts` (15) and `dataset-delete.spec.ts` (1): all passed.
  - Light and dark screenshots of the panel checked by eye.

## 2026-12-30 — Dashboards

- `tests/test_dashboards.py` (4):
  - Build a dashboard from two datasets: the name is trimmed; tiles come back in order with their dataset and settings; the same analysis twice gets 422; reorder (and 422 for a list that isn't every tile once), resize (422 for an unknown width), and remove, which closes the gap. The list counts tiles; `GET /analytics/saved` lists the organization's analyses with how many dashboards each is on. Rename keeps the description; delete removes the tiles. Create, update and delete are audited.
  - Names: a duplicate (letter case and spaces ignored) gets 409 on create and rename; a blank name gets 422. A saved analysis from another organization can't be added.
  - Who may do what: viewers can't create; viewers and other analysts see a dashboard (with `can_edit: false`) but get 403 changing or deleting it; an admin can add tiles. Another organization gets 404 and an empty list.
  - Deleting a saved analysis takes its tile off; deleting a dataset takes off its analyses' tiles; the dashboard itself stays.
- Playwright `e2e/dashboards.spec.ts` (passed), against Neon: two datasets, three saved analyses. From the KPI's row, "New dashboard with it" makes "Weekly review"; the pie is added to it from its own row; both rows say "on 1 dashboard". The list card shows 2 tiles. The KPI tile shows sample-sales' total, 11,201.5. The picker marks the two on the dashboard and adds the targets chart from the other dataset, which draws. Move it to the top, make it full width, remove the pie; after a reload the order and widths are kept. Rename with a description, delete, and the saved analyses are still there, no longer on any dashboard.
- Regression:
  - Backend suite: **618 passed**.
  - Type-check and lint: clean.
  - Light and dark screenshots of a three-tile dashboard (line, KPI with its bar chart, pie) and the Add to dashboard panel checked by eye.

## 2026-12-30 — Fitting the backend to Render's free plan

- Same models without PyTorch: on three sentences, the ONNX (fastembed) embeddings had cosine **1.0** to sentence-transformers' and the cross-encoder scores were identical (−11.208 and 2.209 on both).
- The 8-bit models: cosine 0.991–0.995 to the full ones on five sentences, the same retrieval order, and the same top reranked passage.
- Memory, measured on Windows (working set):

  | Configuration | With every model loaded |
  |---|---|
  | Before (PyTorch) | about 1.25 GB |
  | ONNX, full models | about 540 MB |
  | ONNX, 8-bit, 1 thread | about 415 MB |

  The app's libraries alone take about 285 MB.
- `tests/test_file_store.py` (5):
  - With `FILE_STORE=database`, a dataset, its report and a document each get a database copy.
  - After the uploads folder is wiped, the dataset preview and the report download restore the files from their copies.
  - Deleting the document and the dataset deletes the copies.
  - Disk-only mode stores nothing and never reads the database.
  - Restoring against a real SQLite database writes the file atomically and skips missing copies and paths outside the uploads folder.
  - Bad `FILE_STORE` values are rejected.
- `tests/test_rag_embeddings.py`: unit-length vectors; 8-bit vs full (cosine above 0.98, same best passage); `RAG_MODEL_PRECISION` validation.
- `python -m app.rag.download_models` fetches both precisions (as the Docker build does).
- Regression:
  - Backend suite: **626 passed**.
  - Playwright `multi-document-answers.spec.ts` and `dataset-upload.spec.ts`: 16 passed, with live document answers on the new engine.
  - The production frontend build (`next build` with `NEXT_PUBLIC_API_BASE_URL=/api/v1` and `API_PROXY_TARGET` set) compiles all 22 pages.
- Not verified here: the Docker image build (Docker isn't installed on this machine) and memory on Render itself. Both get checked on the first deploy.
