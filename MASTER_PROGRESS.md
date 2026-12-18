# NEXUS AI — Master Progress Tracker

This file is the single source of truth for project status. It is updated after every meaningful change. If a session is interrupted, resume by reading this file + `TEST_EVIDENCE.md` + `BUG_FIX_LOG.md` + the actual codebase — never assume a module is done because it's listed in the original spec.

**Also always check `git status` and `git log` before trusting this file.** Module 2 (ETL) was fully implemented and tested in a prior session but left uncommitted and undocumented until a verification pass caught it — this file can lag the real code on disk if a session ends mid-module. When resuming, diff what's actually on disk/in tests against what's listed here before assuming either is authoritative.

Last updated: 2026-12-18 (Module 9 — n8n Automation added)

---

## 0. Pre-work (done)

See CHANGELOG.md for the full backup/cleanup/scaffold history. Summary: workspace backed up and verified, fresh monorepo scaffolded, Python 3.12.10 + Node 26/npm 11 + Git 2.55 confirmed, Docker **not installed** (blocker), git initialized.

## 1. Completed Modules

### Module 0 — Scaffold
FastAPI skeleton, async SQLAlchemy engine, fresh Next.js 15/React 19/TS/Tailwind frontend. See prior changelog entries.

### Module 12 (partial) — Auth & Security foundations
- Backend: register/login/refresh/me endpoints, JWT access+refresh tokens, bcrypt password hashing, `get_current_user` + `require_role` dependencies, tenant-isolation via `Membership`.
- Frontend: `/login`, `/register` pages (react-hook-form + zod validation, real API calls, toast error handling), zustand auth store (persisted, hydration-safe), `/dashboard` protected shell with sidebar + logout.
- **Not done yet**: password reset flow, refresh-token rotation on use, organization/user management UI, audit logging, rate limiting (slowapi is installed but not wired to any endpoint yet).
- Tests: 6 backend tests (`test_auth.py`), all passing. Browser-verified: validation errors, graceful 503 handling (see `BROWSER_TEST_REPORT.md`). Full register→dashboard success path is **blocked** pending Neon credentials (logic is tested via SQLite integration tests; the live browser path is not).

### Module 1 — Data Ingestion
- Backend: CSV/Excel parsing (`app/ingestion/parsers.py`), encoding detection (chardet), schema inference (type detection incl. datetime/boolean/numeric), row validation (duplicates and empty rows flagged, never silently dropped), file storage to disk, `Dataset`/`DatasetColumn`/`ImportRecord` models, upload/list/preview/history endpoints, tenant-isolation enforced (403 on cross-org access).
- Frontend: `/dashboard/datasets` page with drag-and-drop upload (react-dropzone), dataset list with status badges, error toasts.
- **Not done yet**: multi-sheet Excel selection UI (backend supports `sheet_name` param, no UI picker yet), PostgreSQL/REST API source connectors, downloadable error reports (error data exists in `ImportRecord.error_report`, no export endpoint yet), duplicate-dataset detection across uploads.
- Tests: 4 integration + 7 unit = 11 backend tests, all passing. Browser: upload flow is **blocked** (same DB blocker as above — explicitly `test.skip()`, not faked).

### Module 3 — Data Profiling & Quality
- Backend: column-level profiling (null %, cardinality, numeric stats incl. IQR-based outlier detection, type-match rate), dataset-level summary, and an **explainable** quality score — overall score is the average of three named, independently-inspectable sub-scores (completeness, uniqueness, consistency), each returned with a plain-English explanation of how it was calculated (per spec: "Make the quality score explainable"). Endpoint: `GET /profiling/datasets/{id}`.
- Frontend: `/dashboard/datasets/[id]/profile` page showing the score breakdown and a per-column stats table, linked from the dataset list.
- **Not done yet**: distribution histograms/visual charts (Module 4 territory), column-level drill-down UI, profiling history/trends over time.
- Tests: 6 unit + 3 integration = 9 backend tests, all passing. Browser: same DB blocker as ingestion — explicitly `test.skip()`.

### Module 4 — Analytics & BI
- Backend: descriptive statistics (mean/std/quartiles/skew per numeric column), correlation matrix, KPI computation (total/mean/group breakdown), period-over-period comparison (month-over-month, growth rate, trend direction) when a date column is given, and a "top contributors to the change" breakdown by group — directly supporting the spec's example scenario (identifying which products/regions drove a revenue change). Explicitly presented as correlation, not causation (see code comment + frontend copy). Plotly chart builder (`app/analytics/charts.py`) supporting bar/line/pie/histogram/scatter/box/heatmap/correlation-heatmap, built from the real uploaded dataset and returned as JSON-safe Plotly figures. Endpoints: `GET /analytics/datasets/{id}/summary`, `POST /analytics/datasets/{id}/kpi`, `POST /analytics/datasets/{id}/chart`.
- Frontend: `/dashboard/datasets/[id]/analytics` — column selectors (metric/groupby/date) populated from the dataset's real inferred schema, KPI stat cards, contributor breakdown list, and a live Plotly bar chart (via `react-plotly.js`, dynamically imported client-only since Plotly needs `window`).
- **Not done yet**: time-series/trend chart presets beyond the generic builder, exploratory-analysis UI (histograms/box plots aren't wired into any page yet, though the backend supports them), saved/named analyses.
- Tests: 15 unit (descriptive stats, correlation, KPI math, period-over-period, contributor ranking, all 8 chart-type code paths) + 5 integration = 20 backend tests, all passing. Browser: same DB blocker — explicitly `test.skip()`.

### Module 5 — Machine Learning
- Backend: time-series forecasting (linear-trend model, with an honest backtest-on-held-out-period evaluation computed *before* the future is ever predicted — real train/eval separation, not just a vibe check; refuses to forecast with fewer than 4 historical periods rather than producing a misleading prediction), multivariate anomaly detection (Local Outlier Factor — see below for why not IsolationForest), and customer/row segmentation (KMeans on standardized features, with a silhouette score and a plain-English explanation of what it means). Three endpoints under `/ml`.
- **Environment issue found and resolved**: this machine's Windows Application Control policy blocks a compiled DLL inside `sklearn.ensemble` (confirmed: `sklearn.linear_model`, `sklearn.cluster`, `sklearn.neighbors`, `sklearn.covariance`, `sklearn.svm` all import fine — only ensemble/gradient-boosting is blocked). Anomaly detection was switched from `IsolationForest` to `LocalOutlierFactor`, a different but equally legitimate algorithm, documented as such rather than hidden. Full detail in `BUG_FIX_LOG.md` #5–6 (including a real LOF neighbor-count bug found and fixed along the way).
- Frontend: `/dashboard/datasets/[id]/ml` with three sections (forecast with an observed-vs-forecast line chart, anomaly detection with a multi-column picker, segmentation with cluster-profile cards), all wired to the real backend.
- **Not done yet**: model persistence/versioning/registry, prediction history, model comparison (spec section 9, items 8–10) — current implementation computes on demand rather than storing trained models; churn prediction and generic classification/regression are not implemented (no labeled training data available in any sample dataset yet to justify them).
- Tests: 18 unit + 5 integration = 23 backend tests, all passing. Browser: same DB blocker — explicitly `test.skip()`.

### Module 2 — ETL
- Backend: 7 transformation operations (rename columns, filter rows, convert type, fill missing, drop duplicates, aggregate/group-by, standardize text), each a pure function sharing one code path between preview and apply so they can never drift apart. `POST /etl/datasets/{id}/preview` is fully non-destructive (in-memory only, never touches disk or the DB). `POST /etl/datasets/{id}/apply` never mutates the source dataset — it writes the result as a brand-new `Dataset` row + file, linked via `parent_dataset_id`, so the original upload is always preserved and reversible by simply using the earlier dataset. `GET /etl/datasets/{id}/history` returns the full audit trail (steps + summaries + row counts before/after).
- **Correction**: this module was fully implemented and tested in a prior working session but was left uncommitted and undocumented (caught by a verification pass before continuing further work — see `git log`). It is now committed and reflected here accurately.
- A real latent bug was found and fixed while adding its tests: `DatasetRepository.list_for_org` never eager-loaded `.columns`, causing a `MissingGreenlet` crash the first time anything actually listed more than one dataset while serializing columns. Full detail in `BUG_FIX_LOG.md` #7.
- Frontend: `/dashboard/datasets/[id]/etl` — a step builder (add/remove/configure steps), live non-destructive preview, apply (creates a new versioned dataset), and transformation history, all wired to the real API.
- **Not done yet**: join operations between two datasets, UI for picking filter operator/value and aggregate group-by columns (currently column pickers only, not full parameter forms), an "undo" UI (reversibility currently means "go use the earlier dataset," not a one-click undo button).
- Tests: 15 unit + 4 integration = 19 backend tests, all passing. Browser: same DB blocker — explicitly `test.skip()`.

### Module 6 — Generative AI & Natural-Language-to-SQL
- **Architecture decision**: NL-to-SQL queries a single dataset's data (loaded into an ephemeral in-memory DuckDB view), not the raw Postgres tenant database — confirmed with the user before building. This is safer by construction (physically cannot leak cross-tenant data, since DuckDB only ever sees the one already-membership-checked dataset's dataframe) and matches how data actually lives in this app (uploaded files, not shared relational business tables).
- Backend: `app/ai/sql_validator.py` parses model-generated SQL with `sqlglot` (a real parser, not fragile regex) and rejects anything that isn't a single plain `SELECT`/`WITH...SELECT` — explicitly blocks `INSERT/UPDATE/DELETE/DROP/ALTER/ATTACH/PRAGMA/COPY/MERGE/GRANT` and multi-statement batches, enforces a table allowlist (only the `dataset` view, CTEs excepted) and an optional column allowlist, and caps/injects a `LIMIT`. `app/ai/query_engine.py` executes only already-validated SQL via DuckDB against the dataframe, with a thread-based timeout. The chat client is injected (`app/ai/groq_client.py` defines a minimal `ChatClient` protocol), so `app/services/ai_service.py`'s full NL→SQL→validate→execute→explain orchestration is unit-tested with a deterministic fake client — zero real network calls or API keys needed to verify the logic. `POST /ai/datasets/{id}/ask` returns `blocked: true` cleanly when `GROQ_API_KEY` isn't set, mirroring the DB-not-configured pattern.
- Frontend: `/dashboard/datasets/[id]/ai` — a question box, a clear "not configured" notice when blocked, a clear "rejected for safety" notice when the model's SQL fails validation, and (when working) the explanation plus the executed query and result table.
- **Not done yet**: live verification against the real Groq API (blocked, no key provided — the safety-critical validator/engine and the service orchestration logic are fully tested; only the actual LLM call itself is unverified), conversation history/follow-up questions, SQL explanation-of-existing-query (as opposed to NL question → new query), suggested-analyses feature.
- Tests: 20 (SQL validator) + 5 (query engine) + 6 (AI service with fake client) + 4 (API, including one using FastAPI's dependency-override mechanism to inject a fake client end-to-end) = 35 backend tests, all passing. Browser: same DB blocker as other modules, **plus** a documented second-layer blocker (Groq key) that would apply even once DB is unblocked — explicitly `test.skip()`.

### Module 8 — Enterprise RAG
- **Verified before building**: confirmed this machine has working network access to HuggingFace Hub by actually downloading and running both a sentence-transformer embedding model and a cross-encoder reranker model before writing any RAG code — this module uses **real local models**, not mocks, and is genuinely end-to-end tested (not just logic-tested like Module 6's Groq dependency).
- Backend: text extraction for PDF/DOCX/TXT/CSV (`app/rag/text_extraction.py`), character-window chunking with page-number provenance (`app/rag/chunking.py`), embeddings via a local `sentence-transformers` model — `all-MiniLM-L6-v2`, 384-dim, no API key (`app/rag/embeddings.py`), hybrid search combining cosine similarity + keyword overlap (`app/rag/retrieval.py`), real cross-encoder reranking via `cross-encoder/ms-marco-MiniLM-L-6-v2` (`app/rag/reranker.py`), and prompt-injection-resistant context assembly that structurally wraps retrieved content in `<excerpt>` tags inside the user message (never the system role) with an explicit instruction to treat embedded "instructions" as data to report, not commands to obey (`app/rag/context_assembly.py`). Endpoints: upload/list/delete documents, and `POST /rag/search` returning ranked, cited excerpts.
- **Embeddings are stored as JSON, not native pgvector** — this environment has no live Postgres to target a `vector` column against, and JSON works identically on the SQLite test DB and on Neon. Cosine similarity is computed in Python. Documented upgrade path to native pgvector ANN search once Neon is connected (see `DATABASE_SCHEMA.md`) — correctness today, performance headroom later.
- Frontend: `/dashboard/documents` — drag-and-drop upload, document list, and a search box showing grounded excerpts with their source document/page.
- **Not done yet**: wiring RAG retrieval into an actual Groq-backed "ask a question grounded in my documents" answer (currently `/rag/search` returns ranked excerpts only; combining that with Groq's explanation step is natural follow-on work once both modules are joined, likely in Module 7's RAG Research Agent), retrieval evaluation metrics (precision/recall against a labeled eval set), multi-document cross-referencing in one answer.
- Tests: 31 unit tests (6 text extraction, 5 chunking, 8 retrieval math, 6 context-assembly/prompt-injection, 6 using the **real** embedding+reranker models — genuine semantic similarity and reranking verified, not asserted against a mock) + 6 integration tests (upload→chunk→embed round trip, unsupported-type handled as a failed-status document not a 500, search correctly retrieves the semantically relevant document over an unrelated one with accurate citations, empty-corpus search returns empty results not an error, list/delete, tenant isolation). All passing.
- Found and fixed a real bug while adding this module: Playwright's backend startup timeout (30s) became too short once RAG's `sentence-transformers`/`torch` import weight was added to the backend's import chain — see `BUG_FIX_LOG.md` #8.

### Module 7 — LangGraph Multi-Agent System
- Backend: a real `langgraph.graph.StateGraph` (not a hand-rolled if/else chain) with a Supervisor node and six specialist nodes (Data Engineer, SQL Analyst, Business Analyst, Forecasting, RAG Research, Automation) plus a Reporting node that synthesizes the final answer. Genuine **dynamic conditional routing**: the Supervisor asks the injected LLM client for a JSON plan (a subset and order of specialist agents to run — not a fixed pipeline), and `app/agents/nodes.py::route_next` is used as the `path_func` for `add_conditional_edges` after the supervisor and after every specialist node, so the graph topology actually branches based on the plan at runtime, verified by test (agents **not** in the plan never appear in the execution log — their result key is simply absent, not run-and-discarded).
- Each specialist node wraps an already-built, already-tested service rather than re-implementing anything: Data Engineer → `app.profiling.profiler`, SQL Analyst → `app.services.ai_service.AiService` (same validated NL-to-SQL pipeline as Module 6), Business Analyst → `app.analytics.kpi` (with default-column inference for free-text questions that don't name a specific metric), Forecasting → `app.ml.forecasting` (correctly and gracefully declines when there's insufficient history, same as the standalone module), RAG Research → `app.services.rag_service.RagService.search` (same hybrid+reranked retrieval as Module 8). Automation is an **honest stub** — Module 9 (n8n) doesn't exist yet, so it reports `status: "not_available"` rather than faking a workflow trigger, while still modeling the `requires_human_approval` flag the spec calls for on sensitive actions.
- Execution tracing: every node appends a timed, statused entry (`ok`/`error`/`skipped` + a human-readable detail + duration in ms) to `execution_log`, returned to the API caller — this is what powers the "Multi-Agent Activity" frontend page, not a cosmetic log.
- Error handling: nodes catch their own service-layer exceptions (e.g. `InsufficientDataError`, `InvalidMetricColumnError`) and record a graceful "skipped"/"error" entry rather than crashing the whole graph; the graph still reaches Reporting with whatever partial results exist.
- Blocked/graceful-degradation: mirrors Module 6 exactly — if no `GROQ_API_KEY` is configured, the Supervisor immediately reports `blocked: true` and the graph short-circuits to Reporting with no sub-agent calls at all (never a partial, confusing run).
- **Found and fixed a second Windows Application Control policy block** (after Module 5's `sklearn.ensemble` one): `langgraph`'s import chain pulls in `ormsgpack` for its (here, unused) checkpoint serialization, and `ormsgpack>=1.12` is blocked on this machine. Bisected to `ormsgpack==1.11.0` — new enough for `langgraph-checkpoint`'s required API, old enough to import — and verified with a standalone `StateGraph` smoke test before trusting it for the real graph. See `BUG_FIX_LOG.md` #9.
- Frontend: `/dashboard/agents` — a question box with an optional dataset selector, a live execution trace (agent/status/duration), and the final synthesized answer.
- **Not done yet**: Visualization agent (chart *recommendation*, as distinct from the chart *building* Module 4 already does) is not implemented as a separate agent; retries on transient node failure (errors are caught and logged, not automatically retried); true human-in-the-loop approval UI for the Automation node (the flag exists in the stub's output, but there's no automation yet to actually gate).
- Tests: 6 (supervisor plan parsing) + 3 (default-column inference) + 6 (full graph execution via a fake client — blocked case, single-agent plan, multi-agent ordered plan, empty plan, no-dataset-selected graceful handling, automation stub) + 4 (API integration, including one exercising the full pipeline end-to-end through FastAPI's dependency-override mechanism) = 19 backend tests, all passing. Browser: same blockers as Module 6 (DB, then independently Groq) — explicitly `test.skip()`.

### Module 9 — n8n Automation
- **Honest scoping given no n8n instance exists**: built the full integration *infrastructure* on the NEXUS AI side — outbound trigger, inbound webhook receiver, execution history — and real, importable n8n workflow JSON templates, but did not and could not verify actual execution against a live n8n instance. Every claim below is about what's implemented and tested on the NEXUS AI side; `workflows/n8n/README.md` states the live-n8n gap explicitly.
- Backend: `POST /automation/trigger` — outbound, **requires explicit `approved: true`** before anything is sent to n8n (per spec: "Do not execute sensitive external actions without user authorization"); an unapproved call is recorded as `pending_approval` with zero HTTP calls made, verified by test. When approved, POSTs to `{N8N_BASE_URL}/webhook/{path}` via an injectable `HttpPoster` (same dependency-injection pattern as the Groq `ChatClient`) — a connection failure (e.g. no n8n actually running) is recorded as a **failed** execution with the real error message, never faked as success.
- `POST /automation/webhooks/{organization_id}` — inbound, no bearer auth (external callers don't have a user session); authenticates via HMAC-SHA256 signature (`X-Webhook-Signature` header, constant-time comparison to prevent timing attacks), verified to fail closed both on a wrong signature and when no secret is configured at all. A valid request is recorded and acknowledged — it does not yet dispatch to an internal business action (e.g. auto-triggering a re-profile), which is a clearly documented next step, not something implemented and merely untested.
- `GET /automation/history` — full execution audit trail (both directions, with status and error messages) — the spec's "execution history and failure information" requirement.
- `workflows/n8n/*.json` — three real, JSON-valid n8n workflow exports (scheduled dataset analysis + data-quality notification, revenue threshold alert, webhook-triggered agent task) targeting the real `/analytics`, `/profiling`, and `/agents` endpoints already built, plus a README documenting import steps, required n8n environment variables, and the exact signature contract.
- Frontend: `/dashboard/automation` — workflow picker, a "request" vs. "approved trigger" button pair that makes the approval gate visible and operable, and execution history.
- **Not done yet**: live verification against a real n8n instance (no instance available — see above); dispatch-by-`workflow_name` for inbound webhooks to an actual internal action; scheduled-report and anomaly-notification workflow templates (structurally identical to the revenue-alert template, swapping the endpoint and threshold condition — documented in the README rather than duplicated).
- Tests: 4 (webhook HMAC signing/verification, including constant-time-comparison-relevant wrong-secret and wrong-signature cases) + 6 (service layer via a fake poster — approval gating, honest failure recording, no-poster-configured case, both webhook paths) + 8 (API integration, including real HMAC-signed HTTP requests and tenant isolation) = 18 backend tests, all passing.

## 2. In-Progress Modules

None actively mid-implementation at time of writing.

## 3. Pending Modules (per spec order)

- Module 5 (remainder): model registry/versioning, prediction history, model comparison
- Module 8 (remainder): join RAG retrieval with Groq-backed answer synthesis in a dedicated endpoint (the agent graph's RAG Research node already does this internally, but there's no standalone "ask my documents and get an LLM answer" endpoint outside the agent system); retrieval evaluation metrics
- Module 9 (remainder): live n8n verification once an instance exists; inbound-webhook dispatch to real internal actions
- Module 10: Reporting & Exports
- Module 11: Alerts & Monitoring
- Module 12 (remainder): org/user management, RBAC UI, audit logs, rate limiting wiring
- Module 13: AI Evaluation & Observability
- Module 14: remaining ~20 of 25 frontend pages
- Module 15: Deployment & DevOps (configs written, nothing deployed)

## 4. Known Blockers

| Blocker | Impact | Resolution needed |
|---|---|---|
| **Neon PostgreSQL `DATABASE_URL` not configured** | This is now the critical-path blocker. Every module past basic auth/ingestion logic needs real persistence to be meaningfully verified — browser E2E of any authenticated flow is blocked, Alembic migrations have never been run against a real DB, and further modules (profiling, analytics, ML) will all need real stored datasets to operate on. | User to provide a Neon connection string (or confirm proceeding further without one is acceptable for now) |
| Groq API key not provided | Blocks live verification of Module 6 (NL analytics is fully built/tested via a fake client; only the real LLM call is unverified) and will block any LangGraph agent that calls an LLM | User to provide when ready |
| Docker not installed | Cannot run/verify `docker-compose.yml` locally | Install Docker Desktop, or defer to deployment phase |
| n8n instance not set up | Blocks live verification of Module 9 (the NEXUS AI-side integration — trigger gating, webhook signing/verification, execution history — is fully built and tested; only "does n8n, running for real, actually execute these workflow templates" is unverified) | User to stand up an n8n instance and import `workflows/n8n/*.json` when ready |

## 5. Important Decisions

- Uploaded files are stored on disk (`UPLOAD_STORAGE_PATH`, per-org/per-dataset subfolders) with metadata (schema, row/column counts, import history) in the database — not raw row-by-row storage in Postgres. Analytics/ML modules will re-read the file via pandas.
- `bcrypt` pinned to `4.0.1` (not latest) due to a real incompatibility with `passlib==1.7.4` — see `BUG_FIX_LOG.md` #2.
- Initial Alembic migration was hand-written from the SQLAlchemy models rather than autogenerated, because autogenerate requires a live DB connection this environment doesn't have. It has not been executed against any database yet and should be reviewed once Neon is connected, before trusting it blindly.
- Browser E2E tests that cannot run due to the missing database are explicitly `test.skip()` with a stated reason — never deleted, never weakened to "pass" artificially.
- RAG embeddings are stored as JSON (not native pgvector) because there is no live Postgres in this environment to target a `vector` column against; cosine similarity is computed in Python. This is correct today and has a documented, low-effort upgrade path once Neon is connected (see `DATABASE_SCHEMA.md`) — not a shortcut that needs unwinding, just a deferred performance optimization.
- RAG uses real local models (`sentence-transformers` for embeddings, a cross-encoder for reranking) rather than mocks, after confirming this machine has working HuggingFace Hub network access. This is a meaningfully stronger verification bar than Module 6's Groq dependency (which is tested via a fake client, since Groq has no local/offline equivalent).
- Automation's outbound HTTP client is injectable (`HttpPoster` protocol), same pattern as Groq's `ChatClient` — this is why the trigger/approval/failure-recording logic is fully unit-tested despite there being no real n8n to call.
- Inbound automation webhooks authenticate via HMAC-SHA256 signature, not a bearer token — external callers (n8n, or any webhook source) don't have a NEXUS AI user session, so this mirrors how real-world webhook security actually works (e.g. Stripe, GitHub webhooks), not an ad-hoc choice.

## 6. Next Implementation Tasks

1. **Resolve the Neon credentials blocker** — this unblocks the most downstream work by far.
2. Module 10: Reporting & Exports (PDF/Excel/CSV/JSON), drawing on the agent system's fact/prediction/assumption/recommendation separation already established in Module 7's Reporting node.
3. Module 12 (remainder): organization/user management UI, audit logging, rate-limiting wiring (`slowapi` is installed, unused).
4. Module 11: Alerts & Monitoring, which can build on Module 9's `WorkflowExecution` audit trail and Module 9/5's existing anomaly/threshold-detection logic.
5. Continue frontend buildout for whichever backend module lands next, keeping the same real-API-only discipline (no hardcoded dashboard values).
