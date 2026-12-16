# NEXUS AI — Master Progress Tracker

This file is the single source of truth for project status. It is updated after every meaningful change. If a session is interrupted, resume by reading this file + `TEST_EVIDENCE.md` + `BUG_FIX_LOG.md` + the actual codebase — never assume a module is done because it's listed in the original spec.

Last updated: 2026-12-16 (Module 3 — Data Profiling added)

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

## 2. In-Progress Modules

None actively mid-implementation at time of writing.

## 3. Pending Modules (per spec order)

- Module 2: ETL (transformation history / reversible transforms beyond the validation already in ingestion+profiling)
- Module 4: Analytics & BI (KPIs, Plotly charts)
- Module 5: Machine Learning (forecasting, anomaly detection, segmentation)
- Module 6: Generative AI / NL Analytics (Groq)
- Module 7: LangGraph Multi-Agent System
- Module 8: Enterprise RAG
- Module 9: n8n Automation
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
| Groq API key not provided | Blocks Module 6 (NL analytics) and any LangGraph agent that calls an LLM | User to provide when ready |
| Docker not installed | Cannot run/verify `docker-compose.yml` locally | Install Docker Desktop, or defer to deployment phase |
| Embedding provider not chosen | Blocks Module 8 (RAG) | Will default to local `sentence-transformers` (already in requirements.txt) unless told otherwise |
| n8n instance not set up | Blocks Module 9 verification | Defer to Module 9 |

## 5. Important Decisions

- Uploaded files are stored on disk (`UPLOAD_STORAGE_PATH`, per-org/per-dataset subfolders) with metadata (schema, row/column counts, import history) in the database — not raw row-by-row storage in Postgres. Analytics/ML modules will re-read the file via pandas.
- `bcrypt` pinned to `4.0.1` (not latest) due to a real incompatibility with `passlib==1.7.4` — see `BUG_FIX_LOG.md` #2.
- Initial Alembic migration was hand-written from the SQLAlchemy models rather than autogenerated, because autogenerate requires a live DB connection this environment doesn't have. It has not been executed against any database yet and should be reviewed once Neon is connected, before trusting it blindly.
- Browser E2E tests that cannot run due to the missing database are explicitly `test.skip()` with a stated reason — never deleted, never weakened to "pass" artificially.

## 6. Next Implementation Tasks

1. **Resolve the Neon credentials blocker** — this unblocks the most downstream work by far.
2. Module 2/3: ETL transformation history + a dedicated, explainable data-quality score.
3. Module 4: first real Plotly-backed analytics endpoints + chart components, computed from actually-uploaded datasets.
4. Continue frontend buildout for whichever backend module lands next, keeping the same real-API-only discipline (no hardcoded dashboard values).
