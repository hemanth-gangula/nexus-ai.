# API Documentation

Interactive docs are always available at `/api/docs` once the backend is running — treat that as the live source of truth over this file.

## Implemented

### Health
- `GET /api/v1/health` — app status, `database_configured`, `groq_configured` flags.

### Auth (`/api/v1/auth`)
- `POST /auth/register` — body `{email, password, full_name, organization_name}` → creates a new org (caller becomes OWNER) + user, returns `{access_token, refresh_token}`. 409 on duplicate email.
- `POST /auth/login` — body `{email, password}` → tokens. 401 on bad credentials.
- `POST /auth/refresh` — body `{refresh_token}` → new access token.
- `GET /auth/me` — bearer auth required → current user + memberships (org id/name/role).

### Ingestion (`/api/v1/ingestion`)
- `POST /ingestion/upload` — multipart form: `organization_id`, optional `dataset_name`/`sheet_name`, `file`. Bearer auth + membership required. Returns `{dataset, import_record, error_report}`. Note: the HTTP request succeeds (201) even when the *import* fails (e.g. bad file type) — check `import_record.status`.
- `GET /ingestion/datasets?organization_id=` — list datasets for an org.
- `GET /ingestion/datasets/{id}?organization_id=` — one dataset + its inferred columns.
- `GET /ingestion/datasets/{id}/preview?organization_id=` — first 50 rows, re-read from the stored file.
- `GET /ingestion/history?organization_id=` — full import audit trail, including failed attempts.

### ETL (`/api/v1/etl`)
- `POST /etl/datasets/{id}/preview?organization_id=` — body `{steps: [{type, params}], preview_rows}`. Applies the step sequence to an in-memory copy of the dataset and returns a row preview + before/after row counts + per-step summaries. **Never persists anything** — safe to call repeatedly while composing a pipeline. `type` is one of `rename_columns|filter_rows|convert_type|fill_missing|drop_duplicate_rows|aggregate|standardize_text`. 422 on an invalid column/step.
- `POST /etl/datasets/{id}/apply?organization_id=` — same body shape, minus `preview_rows`, plus optional `new_dataset_name`. Applies the steps and writes the result as a **brand-new dataset** (linked via `parent_dataset_id`) — the source dataset is never modified, so applying is always reversible by using the earlier dataset. Returns the new dataset + a `transformation_history_id`.
- `GET /etl/datasets/{id}/history?organization_id=` — full audit trail of every `apply` run against this dataset (steps, summaries, row counts before/after).

### Profiling (`/api/v1/profiling`)
- `GET /profiling/datasets/{id}?organization_id=` — re-reads the dataset's stored file and returns row/column counts, duplicate-row count, per-column statistics (nulls, cardinality, numeric min/max/mean/median/std-dev, IQR-based outlier count, type-match rate), and an explainable quality score: `{overall_score, components: {completeness, uniqueness, consistency}}`, each component carrying a human-readable explanation of how it was computed.

### Analytics (`/api/v1/analytics`)
- `GET /analytics/datasets/{id}/summary?organization_id=` — descriptive statistics (mean/std/quartiles/skew) per numeric column, plus a full correlation matrix.
- `POST /analytics/datasets/{id}/kpi?organization_id=` — body `{metric_column, groupby_column?, date_column?}`. Returns total/mean, an optional sum-by-group breakdown, and (if `date_column` given) a month-over-month comparison with growth rate and trend. If both `groupby_column` and `date_column` are given, also returns `top_contributors_to_change` — which groups drove the change, ranked by delta (correlation only, never presented as causation). 422 on an invalid/non-numeric column.
- `POST /analytics/datasets/{id}/chart?organization_id=` — body `{chart_type, x?, y?, color?, nbins?}`. `chart_type` is one of `bar|line|pie|histogram|scatter|box|heatmap|correlation_heatmap`. Returns a JSON-safe Plotly figure (`{data, layout}`) built from the dataset's real values. 400 on an unsupported chart type, 422 on a missing/invalid column for the chosen type.

### ML (`/api/v1/ml`)
- `POST /ml/datasets/{id}/forecast?organization_id=` — body `{date_column, metric_column, periods_ahead}`. Returns observed history + forecast points (each tagged `kind: "observed"|"forecast"`, never ambiguous), an honest backtest evaluation (MAE/MAPE on a held-out period, computed before the future is predicted), and a warning when history is short. 422 if fewer than 4 historical periods exist — refuses to produce a misleading forecast rather than guessing.
- `POST /ml/datasets/{id}/anomalies?organization_id=` — body `{columns, contamination}`. Multivariate anomaly detection via Local Outlier Factor (density-based). 422 on <10 complete rows.
- `POST /ml/datasets/{id}/segments?organization_id=` — body `{columns, n_clusters}`. KMeans segmentation on standardized features, with a silhouette score and plain-English explanation of what it means.

### AI (`/api/v1/ai`)
- `POST /ai/datasets/{id}/ask?organization_id=` — body `{question}`. Translates the question into read-only SQL via Groq, validates it (see `SECURITY.md`), executes it via an in-memory DuckDB view of **only this one dataset** (never the application database), and asks Groq for a plain-English explanation grounded in the actual result rows. Response fields: `blocked` (true + `blocked_reason: "groq_not_configured"` if no `GROQ_API_KEY` is set — always 200, never a crash), `sql_rejected` (+ `rejection_reason`) if the model's SQL failed safety validation, `execution_failed` (+ `execution_error`) if the (validated, safe) SQL still failed at runtime (e.g. referenced a column that passed validation but doesn't exist), or on success: `generated_sql`, `validated_sql`, `columns`, `rows`, `row_count`, `explanation`.

### RAG (`/api/v1/rag`)
- `POST /rag/documents/upload?organization_id=` — multipart `file` (PDF/DOCX/TXT/CSV). Extracts text, chunks it (page-number provenance preserved), embeds every chunk with a local `sentence-transformers` model (no API key), and stores it. Returns the document with `status: "ready"` and `chunk_count`, or `status: "failed"` + `error_message` for an unsupported/corrupt file (never a 500).
- `GET /rag/documents?organization_id=` — list documents for an org.
- `DELETE /rag/documents/{id}?organization_id=` — 204 on success, 404 if not found.
- `POST /rag/search?organization_id=` — body `{query, document_ids?, top_k?, use_reranker?}`. Hybrid search (semantic + keyword) across all (or selected) documents' chunks, optionally reranked by a real cross-encoder model, returning ranked excerpts with `semantic_score`/`keyword_score`/`combined_score`/`rerank_score` and a `citations` list (document name + page + chunk index per result). Returns an empty `results` list (not an error) when no documents exist yet.

### Agents (`/api/v1/agents`)
- `POST /agents/ask?organization_id=` — body `{question, dataset_id?}`. Runs the full LangGraph multi-agent pipeline: a Supervisor (LLM-driven) decides which specialist agents to invoke and in what order, each runs against the real analytics/ML/NL-to-SQL/RAG modules already built, and a Reporting agent synthesizes a final answer with facts/predictions/assumptions/recommendations clearly separated. Returns `blocked`/`blocked_reason` (same pattern as `/ai/ask` — true if no `GROQ_API_KEY`), `plan` (the agents actually chosen), `execution_log` (per-agent status/duration/detail, for the "Multi-Agent Activity" UI), each specialist's raw result (only present for agents actually in the plan), and `final_answer`. `dataset_id` is optional — the Data Engineer/SQL Analyst/Business Analyst/Forecasting agents degrade gracefully with a clear note when no dataset is selected; RAG Research and Automation don't need one.

### Automation (`/api/v1/automation`)
- `POST /automation/trigger?organization_id=` — body `{workflow_name, workflow_path, payload, approved}`. Outbound trigger to n8n. **`approved` defaults to `false`** — an unapproved call records a `pending_approval` execution and sends nothing; only `approved: true` actually POSTs `payload` to `{N8N_BASE_URL}/webhook/{workflow_path}`. Always returns 201 with a `WorkflowExecution`, whose `status` is `pending_approval`/`success`/`failed` — a failed n8n connection is recorded honestly, never presented as success.
- `GET /automation/history?organization_id=` — full execution audit trail, both directions.
- `POST /automation/webhooks/{organization_id}` — inbound, **no bearer auth**. Authenticates via `X-Webhook-Signature: hex(HMAC-SHA256(N8N_WEBHOOK_SECRET, raw_body))`. 401 on a missing/invalid/unconfigured-secret signature (fails closed). Body `{workflow_name, payload}`; a verified request is recorded and acknowledged. See `workflows/n8n/README.md` for the full contract and importable workflow templates.

All non-health endpoints return `403` if the caller isn't a member of the given `organization_id`, and `503 {"blocked_reason": "database_not_configured"}` if `DATABASE_URL` isn't set — never a raw, unexplained `500`.

## Planned endpoint groups (not yet implemented)

`/api/v1/organizations/*` (beyond what register creates), `/api/v1/users/*`, `/api/v1/reports/*`, `/api/v1/notifications/*`, `/api/v1/audit/*`.
