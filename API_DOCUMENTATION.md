# API Documentation

Interactive docs are always available at `/api/docs` once the backend is running — treat that as the live source of truth over this file.

## Implemented

### Health
- `GET /api/v1/health` — app status, `database_configured`, `groq_configured` flags.

### Auth (`/api/v1/auth`)
- Sessions: sign-in responses return `{access_token, token_type}` and set the refresh token as an HttpOnly cookie, `nexus_refresh` (path `/api/v1/auth`; see `SECURITY.md`). Browsers must send requests with credentials (`withCredentials` / `credentials: "include"`).
- `POST /auth/register` — body `{email, password, full_name, organization_name}` → creates a new org (caller becomes OWNER) + user, returns the access token and sets the cookie. 409 on duplicate email.
- `POST /auth/login` — body `{email, password}` → access token and cookie. 401 on bad credentials.
- `POST /auth/refresh` — no body needed: exchanges the cookie for a new access token and a new cookie. Each refresh token works once. Reusing one returns 401, ends that whole session and removes the cookie; within 20 s of its exchange it is accepted once more, so tabs that load together stay signed in. 401 without a cookie; 403 from an origin outside `CORS_ALLOWED_ORIGINS`. A body `{refresh_token}` is still accepted, for sessions started before the cookie existed. 30/min per IP.
- `POST /auth/forgot-password` — body `{email}` → `202` whether or not the email has an account (no account discovery). Emails a one-time link to `FRONTEND_BASE_URL/reset-password?token=…`, valid `PASSWORD_RESET_EXPIRE_MINUTES` (60). A new request cancels older links. 5/min per IP.
- `POST /auth/reset-password/check` — body `{token}` → `204` if the link is still usable, `400` otherwise.
- `POST /auth/reset-password` — body `{token, new_password}` → `204`; signs out every session. `400` for a used, expired or unknown link. Audited.
- `POST /auth/logout` → `204` (always), using the cookie (or a legacy body `{refresh_token}`); the session can't be refreshed afterwards and the cookie is removed. 403 from an origin outside `CORS_ALLOWED_ORIGINS`.
- `POST /auth/logout-all` (signed in) → `204`; every access and refresh token of the user stops working, and the cookie is removed.
- `POST /auth/change-password` → access token for this session, plus a new cookie.
- `GET /auth/me` — bearer auth required → current user + memberships (org id/name/role).

- `POST /auth/change-password` (signed in) — body `{current_password, new_password}` → `200` with fresh tokens for this session; every other session is signed out. `400` if the current password is wrong. Audited.
- `POST /auth/register` also accepts `invite_token` (then `organization_name` is optional) — see Invitations.

### Ingestion (`/api/v1/ingestion`)
- `POST /ingestion/sheets` — multipart form: `organization_id`, `file` (.xlsx or .xls). Lists the workbook's sheets so one can be chosen before uploading: `[{name, rows, columns, column_names (first 6)}]`. Stores nothing. Analyst+ (like upload). `422` for a non-Excel or unreadable file (a file with an Excel name whose content isn't a workbook, such as a CSV or web page saved as `.xls`: `This file isn't an Excel workbook…`), `413` over the size limit. The reader is chosen from the file's content, not its name: `.xlsx` with openpyxl, old `.xls` with xlrd.
- `POST /ingestion/duplicates` — JSON `{organization_id, sha256, size?, sheet_name?}`: datasets in the organization made from a file with this SHA-256 (hex) and, for a workbook, this sheet. Returns `[{id, name, sheet_name, row_count, created_at, uploaded_by}]`, newest first; empty when there are none. Clean / Transform results are left out. With `size` (bytes), uploads from before fingerprints were kept (migration 0024) whose stored file is that size are fingerprinted, so they're found too. Analyst+ (like upload); `422` for a malformed hash. The web app hashes the file in the browser and calls this before uploading.
- `POST /ingestion/upload` — multipart form: `organization_id`, optional `dataset_name`/`sheet_name`, `file`. For Excel, `sheet_name` picks the sheet (default: the first); a sheet that doesn't exist fails the import with `This workbook has no sheet called 'X'. Its sheets: …`. The dataset's `sheet_name` records the sheet used, and every feature reads that sheet. Bearer auth + membership required. Returns `{dataset, import_record, error_report, duplicates}`; `duplicates` lists other datasets made from the same file (and sheet), newest first, in the shape below. Note: the HTTP request succeeds (201) even when the *import* fails (e.g. bad file type) — check `import_record.status`.
- `GET /ingestion/datasets?organization_id=` — list datasets for an org.
- `GET /ingestion/datasets/{id}?organization_id=` — one dataset + its inferred columns.
- `GET /ingestion/datasets/{id}/preview?organization_id=` — first 50 rows, re-read from the stored file.
- `GET /ingestion/datasets/{id}/deletion-impact?organization_id=` — what deleting it would take with it: `{reports, report_schedules, alert_rules, chats, ml_models, transformations, derived_datasets: [{id, name}], can_delete}`. Viewer+. `can_delete` is true for admins and for the analyst who uploaded it.
- `DELETE /ingestion/datasets/{id}?organization_id=` — deletes the dataset, its file, reports (and their files), report schedules, alert rules and events, data chats, saved ML models and transformation history. Import records, logged AI questions and agent chat turns are kept with the dataset link cleared. Admin, or the analyst who uploaded it (`403` otherwise). `409` while Clean / Transform results made from it exist (named in the message). `204`. Audit: `dataset.deleted` with the name, row count and what went with it.
- `POST /ingestion/import/database/preview` and `POST /ingestion/import/database` — JSON `{organization_id, connection: {connection_url | host, port, database, username, password, sslmode}, query, dataset_name?}`. PostgreSQL only. The separate fields fill in what the connection string leaves out; only host, port, dbname, user, password, sslmode (`disable`/`allow`/`prefer`/`require`; `verify-*` become `require`) and channel_binding are used, other options (certificate files, `hostaddr`, `options`, service files) are dropped. The query must be one `SELECT` (parsed with sqlglot); it runs in a read-only transaction with `statement_timeout` 60 s through a server-side cursor. Preview: `{source, columns, rows (first 20), total_rows: null}`, nothing stored. Import: `201` with `{dataset, import_record, error_report}` like an upload; `source_type` is `postgres`, the import message ends `from PostgreSQL host/db`, default name `<db> query`. Analyst+. `422` with a plain message for a refused query, connection failure, query error, timeout, private address or more than `IMPORT_MAX_ROWS` (500,000) rows. Rate limit 20/minute per user. Audit: `dataset.imported` with host, database and query (never the password).
- `POST /ingestion/import/api/preview` and `POST /ingestion/import/api` — JSON `{organization_id, url, header_name?, header_value?, records_path?, dataset_name?}`. One GET, no redirects followed (`422` names the new address), 20 s timeout, answer capped at `MAX_UPLOAD_SIZE_MB`. CSV when the content type says so (or the path ends `.csv`), otherwise JSON: the records are the list at `records_path` (dot path, list indexes allowed), or a top-level list, or the list under `data`/`results`/`items`/`records`/`rows`/`value`, or the only list of objects (one level down too); a single object is one row. Nested objects flatten to `a.b` columns; lists become JSON text. Preview has `total_rows`. Import: `source_type` `api`, message ends `from host/path`, default name the last path segment. `422` for 4xx/5xx answers (`The API answered 401 Unauthorized. Check the header…`), non-JSON/CSV answers, unsafe header names (`Host`, `Content-Length`, …) or values with line breaks, credentials in the URL, private addresses. Audit: `dataset.imported` with `host/path` only (no query string, no header).
- `GET /ingestion/history/{record_id}/problems?organization_id=` — the import problems report as a CSV download (`<file>-problems.csv`, UTF-8 with BOM): `Row in file` (the header is row 1), `Column`, `Problem`, then that row's values when the dataset's file is available. Text cells that would run as a spreadsheet formula (`=`, `+`, `-`, `@`) get a leading apostrophe. Viewer+; `404` for another organization's import.
- `GET /ingestion/history?organization_id=` — full import audit trail, including failed attempts. Each record has `problem_counts: {duplicate, empty, other}`; the import result's `import_record` has it too.

### ETL (`/api/v1/etl`)
- `POST /etl/datasets/{id}/preview?organization_id=` — body `{steps: [{type, params}], preview_rows}`. Applies the step sequence to an in-memory copy of the dataset and returns a row preview + before/after row counts + per-step summaries. **Never persists anything** — safe to call repeatedly while composing a pipeline. `type` is one of `rename_columns|filter_rows|convert_type|fill_missing|drop_duplicate_rows|aggregate|standardize_text|join`. 422 on an invalid column/step.
  - `join` params: `{dataset_id, left_on: [col], right_on: [col], how: left|inner|outer}` (`left_on`/`right_on` same length; one entry per key pair). The other dataset must be in the same organization, otherwise `422 "The dataset to join with wasn't found"`. Keys are compared as text with whole numbers normalised (`7`, `7.0`, `"7"` match); missing keys never match. The other dataset's key columns are dropped; its other columns keep their names, or get `_<other dataset name>` if the name is taken. Rows keep this dataset's order (rows only in the other dataset last, with this dataset's key columns filled from it). A join that would produce more than 1,000,000 rows is refused. The apply audit entry lists `joined_dataset_ids`.
- `POST /etl/datasets/{id}/apply?organization_id=` — same body shape, minus `preview_rows`, plus optional `new_dataset_name`. Applies the steps and writes the result as a **brand-new dataset** (linked via `parent_dataset_id`) — the source dataset is never modified, so applying is always reversible by using the earlier dataset. Returns the new dataset + a `transformation_history_id`.
- Step settings (`params`): `filter_rows {column, operator: eq|ne|gt|gte|lt|lte|contains|is_null|not_null, value}` (value not needed for the null checks); `fill_missing {column, strategy: mean|median|mode|constant, constant_value}`; `standardize_text {column, case: lower|upper|title, strip}`; `convert_type {column, target_type: integer|float|string|datetime|boolean}`; `rename_columns {mapping: {old: new}}`; `drop_duplicate_rows {}`; `aggregate {groupby_columns: [..], agg_column, agg_func: sum|mean|count|min|max}` (the result column is `<agg_column>_<agg_func>`). A missing or invalid setting is a `422` naming the step, e.g. `Step 1 (filter_rows) is missing the 'operator' setting` or `Step 2: Column 'revenue' does not exist in this dataset`. Previously a missing setting was a 500.
- `GET /etl/datasets/{id}/history?organization_id=` — full audit trail of every `apply` run against this dataset (steps, summaries, row counts before/after).

### Profiling (`/api/v1/profiling`)
- `GET /profiling/datasets/{id}?organization_id=` — re-reads the dataset's stored file and returns row/column counts, duplicate-row count, per-column statistics (nulls, cardinality, numeric min/max/mean/median/std-dev, IQR-based outlier count, type-match rate), and an explainable quality score: `{overall_score, components: {completeness, uniqueness, consistency}}`, each component carrying a human-readable explanation of how it was computed.
  - Each column has `distribution: {kind, bins: [{label, count, start, end}], other_count, other_values, period}` (missing values left out):
    - `values`: one bin per value, for numbers with up to 20 different values (whole numbers) or 12 (decimals).
    - `histogram`: about √n equal bins (5–20) with round edges. Whole-number labels say which values they hold (`0–9`); decimal labels say which side an edge goes (`5 to under 10`, the last `100 to 105`). `start`/`end` are the edges.
    - `timeline`: dates by `period` day (spans up to 62 days), month (up to 5 years), year (up to 60 years) or decade, with empty periods as 0.
    - `top_values`: the 10 most common text or true/false values, largest first; `other_count` rows hold the remaining `other_values` values.
    - `mostly_unique`: text with over 50 values that are more than half different; no bins, and `other_values` is the number of different values.
    - `empty`: no values.
  - Numeric `statistics` also have `outlier_low` and `outlier_high`, the IQR limits outside which values count as outliers.

### Analytics (`/api/v1/analytics`)
- `GET /analytics/datasets/{id}/summary?organization_id=` — descriptive statistics (mean/std/quartiles/skew) per numeric column, plus a full correlation matrix.
- `POST /analytics/datasets/{id}/kpi?organization_id=` — body `{metric_column, groupby_column?, date_column?}`. Returns total/mean, an optional sum-by-group breakdown, and (if `date_column` given) a month-over-month comparison with growth rate and trend. If both `groupby_column` and `date_column` are given, also returns `top_contributors_to_change` — which groups drove the change, ranked by delta (correlation only, never presented as causation). 422 on an invalid/non-numeric column.
- `POST /analytics/datasets/{id}/chart?organization_id=` — body `{chart_type, x?, y?, color?, nbins? (2-200), agg?}`. `chart_type` is one of `bar|line|pie|histogram|scatter|box|heatmap|correlation_heatmap`. `agg` (`sum|mean|count|min|max`, bar/line/pie only) summarises `y` per `x` (and per `color` for bar/line) first, so the chart shows one mark per group; the value axis is labelled e.g. `Total revenue`; with `count`, `y` isn't needed. Without `agg`, every row is plotted as before. `heatmap` counts rows per (x, y) pair and needs two different columns. Returns a JSON-safe Plotly figure (`{data, layout}`) built from the dataset's real values. 400 on an unsupported chart type, 422 on a missing/invalid column for the chosen type or an unknown `agg` (with a message saying what to choose).
- **Saved analyses** (named KPIs and charts; the settings are kept, not the result):
  - `GET /analytics/datasets/{id}/saved?organization_id=` returns `{saved, from_other_datasets}`. `saved` lists this dataset's analyses, newest first. `from_other_datasets` lists the organization's analyses saved on other datasets whose columns this dataset also has (with number columns where they need numbers), so they can be run here. Each item: `{id, dataset_id, dataset_name, name, note, kind, settings, created_by_user_id, created_by_name, created_at, updated_at, can_edit, dashboards}` (`dashboards`: how many dashboards show it). Viewer.
  - `GET /analytics/saved?organization_id=`: every saved analysis in the organization, by dataset name then name (the dashboard tile picker). Viewer.
  - `POST /analytics/datasets/{id}/saved?organization_id=`: body `{name (1-120), note? (≤500), kind: kpi|chart, settings}`. `settings` is the `/kpi` or `/chart` body; unset fields are dropped. The server runs it once before saving. 201. 422 if the settings are malformed or don't work on this dataset; 409 if the dataset already has an analysis with that name (letter case ignored). Analyst. Audited as `analysis.saved`.
  - `PATCH /analytics/saved/{id}?organization_id=`: body `{name?, note?}` (409 on a name clash). `DELETE /analytics/saved/{id}?organization_id=` (204). Only whoever saved it (still an analyst) or an admin, otherwise 403. Audited as `analysis.renamed` and `analysis.deleted`. Deleting one also takes it off every dashboard.

### Dashboards (`/api/v1/dashboards`)
Pages of saved analyses from any of the organization's datasets. Only the layout is stored; the client runs each tile's settings through `/analytics/.../kpi` or `/chart`. All take `?organization_id=`.
- `GET /dashboards`: `[{id, name, description, created_by_user_id, created_by_name, created_at, updated_at, tile_count, can_edit}]`, most recently changed first. Viewer.
- `POST /dashboards`: body `{name (1-120), description? (≤500)}`. 201 with the dashboard. 409 if the organization has a dashboard with that name (letter case ignored). Analyst. Audited as `dashboard.created`.
- `GET /dashboards/{id}`: the summary plus `tiles: [{id, position, width (half|full), analysis}]` in order; `analysis` is a saved analysis as above. 404 for another organization's. Viewer.
- `PATCH /dashboards/{id}`: body `{name?, description?}` (409 on a name clash). `DELETE /dashboards/{id}` (204; the saved analyses stay). Audited as `dashboard.updated` and `dashboard.deleted`.
- `POST /dashboards/{id}/tiles`: body `{saved_analysis_id, width? (half)}` adds it at the end (201). 422 if the analysis isn't in this organization, is already on the dashboard, or the dashboard has 24 tiles.
- `PATCH /dashboards/{id}/tiles/{tile_id}`: body `{width}`. `DELETE /dashboards/{id}/tiles/{tile_id}` takes it off and closes the gap. `PUT /dashboards/{id}/tiles/order`: body `{tile_ids}`, every tile once (422 otherwise). Each returns the whole dashboard.
- Changing a dashboard or its tiles: whoever made it (still an analyst) or an admin, otherwise 403.

### ML (`/api/v1/ml`)
- `POST /ml/datasets/{id}/forecast?organization_id=` — body `{date_column, metric_column, periods_ahead, method}`; `method` is `linear_trend` (default), `naive` or `moving_average`. The evaluation also has `rolling_mae`/`rolling_mape_percent` over the last (up to) 3 periods, each forecast only from the periods before. Returns observed history + forecast points (each tagged `kind: "observed"|"forecast"`, never ambiguous), an honest backtest evaluation (MAE/MAPE on a held-out period, computed before the future is predicted), and a warning when history is short. 422 if fewer than 4 historical periods exist — refuses to produce a misleading forecast rather than guessing.
- `POST /ml/datasets/{id}/anomalies?organization_id=` — body `{columns, contamination}`. Multivariate anomaly detection via Local Outlier Factor (density-based). 422 on <10 complete rows.
- `POST /ml/datasets/{id}/segments?organization_id=` — body `{columns, n_clusters}`. KMeans segmentation on standardized features, with a silhouette score and plain-English explanation of what it means.
- `POST /ml/datasets/{id}/forecast/compare?organization_id=` — body `{date_column, metric_column}`. Scores every forecasting method on the same held-out periods; returns `methods[{method, mae, mape_percent, periods}]`, `best_method` (lowest MAE) and an explanation. Viewer.
- `POST /ml/datasets/{id}/predict?organization_id=` — body `{target_column, feature_columns (empty = every usable column), method: auto|logistic_regression|linear_regression|decision_tree, positive_class?}`. Classification for yes/no or category targets (up to 20 values), regression for numbers with many values. Trains on 75% of the rows (stratified, seeded) and scores the other 25% against a baseline (most common class or the mean). Returns `task, method, metrics` (classification: `accuracy, precision, recall, f1, roc_auc` for the positive class, or macro `f1`; regression: `mae, rmse, r2`), `baseline_metrics`, `comparison` (every method tried and the baseline), `feature_importance` (permutation importance on the tested rows, with a plain `effect` sentence), `features_used`, `features_skipped` (IDs, dates, constant columns, with the reason), `confusion_matrix`, `summary`, 50 `sample_predictions`, row counts. Nothing is stored. Viewer. 422 for unknown columns, fewer than 20 rows with a target, one class, more than 20 classes, or a method that doesn't fit the task. Over 100,000 rows, a random 100,000 are used.
- `POST /ml/datasets/{id}/predict/download?organization_id=` — same body plus `apply_to_dataset_id?`. CSV of every row with `predicted_<target>` and, for yes/no, `chance_<target>_is_<positive>`: this dataset's rows, or another dataset's scored by the model trained on this one (422 if it lacks an input column). Viewer.
- `POST /ml/datasets/{id}/models?organization_id=` — body `{kind, parameters, name?, note?}`; `kind` is `forecast`, `anomaly`, `segmentation` or `prediction`; `parameters` is the matching run endpoint's body. The server re-runs the model and saves it as the next version (201). 422 on bad parameters or data. Analyst. Audited as `ml_model.saved`.
- `GET /ml/models?organization_id=&dataset_id=&kind=` — saved models, newest first, without results. Viewer.
- `GET /ml/models/{id}?organization_id=` — one model with its full result. `PATCH` (`{name?, note?}`) and `DELETE` (audited `ml_model.deleted`) need analyst.
- `GET /ml/models/{id}/accuracy?organization_id=&against_dataset_id=` — a saved forecast against actual values in another dataset of the org (default: its own). Per period: predicted, actual (null if not in the data yet), error, whether inside the forecast range; plus MAE/MAPE over the observed periods and the backtest's `expected_mae`. 422 if that dataset lacks the columns or the model isn't a forecast.

### AI (`/api/v1/ai`)
- `POST /ai/datasets/{id}/ask?organization_id=` — body `{question}`. Translates the question into read-only SQL via Groq, validates it (see `SECURITY.md`), executes it via an in-memory DuckDB view of **only this one dataset** (never the application database), and asks Groq for a plain-English explanation grounded in the actual result rows. Response fields: `blocked` (true + `blocked_reason: "groq_not_configured"` if no `GROQ_API_KEY` is set — always 200, never a crash), `sql_rejected` (+ `rejection_reason`) if the model's SQL failed safety validation, `execution_failed` (+ `execution_error`) if the (validated, safe) SQL still failed at runtime (e.g. referenced a column that passed validation but doesn't exist), or on success: `generated_sql`, `validated_sql`, `columns`, `rows`, `row_count`, `explanation`.

### RAG (`/api/v1/rag`)
- `POST /rag/documents/upload?organization_id=` — multipart `file` (PDF/DOCX/TXT/CSV). Extracts text, chunks it (page-number provenance preserved), embeds every chunk with a local `all-MiniLM-L6-v2` model (ONNX Runtime, no API key), and stores it. Returns the document with `status: "ready"` and `chunk_count`, or `status: "failed"` + `error_message` for an unsupported/corrupt file (never a 500).
- `GET /rag/documents?organization_id=` — list documents for an org.
- `DELETE /rag/documents/{id}?organization_id=` — 204 on success, 404 if not found.
- `POST /rag/search?organization_id=` — body `{query, document_ids?, top_k?, use_reranker?}`. Hybrid search (semantic + keyword) across all (or selected) documents' chunks, optionally reranked by a real cross-encoder model, returning ranked excerpts with `semantic_score`/`keyword_score`/`combined_score`/`rerank_score` and a `citations` list (document name + page + chunk index per result). Returns an empty `results` list (not an error) when no documents exist yet.
- Retrieval evaluation (cases and runs; viewer reads, analyst writes):
  - `GET /rag/evaluation/cases?organization_id=` — test questions, each with `relevant_passages` (how many passages contain its phrase now).
  - `POST /rag/evaluation/cases?organization_id=` — body `{question, expected_text, document_id?}`. 422 when no passage contains the phrase (in that document, if given), or past 200 cases; 404 for a document outside the org.
  - `DELETE /rag/evaluation/cases/{id}?organization_id=`.
  - `POST /rag/evaluation/runs?organization_id=` — body `{k (1-10, default 5)}`. Scores the strategies `hybrid_rerank` (what search uses), `hybrid`, `semantic` and `keyword` on every case: `summary[strategy] = {hit_rate, recall, precision, mrr, ndcg}`; `cases[]` with per-strategy `{hit, recall, precision, reciprocal_rank, ndcg, first_relevant_rank}` and the top-k passages (`relevant` flag) for `hybrid_rerank`. Cases with no matching passage are listed with `relevant_passages: 0` and left out of averages. 422 with no cases, or none matching. Audited `rag.evaluation_run`.
  - `GET /rag/evaluation/runs?organization_id=` (last 50, no per-case detail), `GET /rag/evaluation/runs/{id}?organization_id=`.
- `POST /rag/ask?organization_id=` (viewer+, AI rate limit) — body `{question, document_ids? (up to 10), top_k? (1-10, default 5)}`. Answers from the organization's documents: retrieves excerpts with the same hybrid search + rerank as `/rag/search`, then keeps at least the best excerpt of every relevant document (best passage's rerank score above 0) instead of plain top-k, and with two or more `document_ids` of every chosen document. It numbers them 1..n, and has Groq answer using only those excerpts, citing each claim as `[n]`. Returns `answer`, `excerpts` (in citation order), `cited_excerpts` (valid `[n]` numbers used), `invalid_citations` (numbers pointing at no excerpt, i.e. fabricated), `documents` (`[{document_id, document_name, excerpts, cited}]`: each document's excerpt numbers and which the answer cites, in order of first appearance), `reranked`, `interaction_id`, and automatic `checks` (`cites_sources`, `citations_valid`, `numbers_traceable` against the excerpt text) with `grounding`. `blocked: true` with `blocked_reason: "groq_not_configured"` when no Groq key is set; `no_excerpts: true` (model not called) when there is no document text to retrieve. Recorded in AI observability with `kind: "rag"` (outcomes `answered` / `no_documents` / `blocked`; 429 when every Groq model is rate-limited).

### Agents (`/api/v1/agents`)
- `POST /agents/ask?organization_id=` — body `{question (1-2000), dataset_id?, conversation_id?, save?, history?}`. **Saved chats**: with `conversation_id` (one of your own chats in this organization, else `404`) the turn is added to it and its saved turns are the history; with `save: true` and no id a new chat is started, titled from the question. The response's `conversation_id` names the chat (`null` when nothing was saved). Without either, nothing is stored (API-key callers such as n8n). `history` is, for an unsaved chat, the chat so far, `[{question, answer}]` oldest first (at most 20; only the last 3 are used, answers cut to 1,500 characters). With history, the question is first rewritten into a standalone question from the conversation (one extra model call, purpose `agents.rewrite`; an unusable rewrite falls back to the question as asked), the agents work on that, and the response's `resolved_question` holds it (`null` when nothing was rewritten). Runs the full LangGraph multi-agent pipeline: a Supervisor (LLM-driven) decides which specialist agents to invoke and in what order, each runs against the real analytics/ML/NL-to-SQL/RAG modules already built, and a Reporting agent synthesizes a final answer with facts/predictions/assumptions/recommendations clearly separated. Returns `blocked`/`blocked_reason` (same pattern as `/ai/ask` — true if no `GROQ_API_KEY`), `plan` (the agents actually chosen), `execution_log` (per-agent status/duration/detail, for the "Multi-Agent Activity" UI), each specialist's raw result (only present for agents actually in the plan), and `final_answer`. `dataset_id` is optional — the Data Engineer/SQL Analyst/Business Analyst/Forecasting agents degrade gracefully with a clear note when no dataset is selected; RAG Research and Automation don't need one.
- `GET /agents/conversations?organization_id=` — your saved agent chats, most recent first (up to 100): `[{id, title, turn_count, created_at, updated_at}]`.
- `GET /agents/conversations/{id}?organization_id=` — one chat with `turns: [{id, question, dataset_id, dataset_name, created_at, result}]`, where `result` is the full `/agents/ask` response as it was shown.
- `DELETE /agents/conversations/{id}?organization_id=` — `204`. Chats are private: another member, admins included, gets `404` on every chat endpoint.
  `automation_result` (when the Automation agent ran): `{status, workflow_name, workflow_title, reason, payload, execution_id, message, requires_human_approval}`. `status` is `awaiting_approval` (a pending request was recorded; nothing was sent to n8n), `not_allowed` (the user is a viewer: suggested only) or `no_match`.

### Dataset chat (`/api/v1/chat`)
All take `organization_id`. Conversations are private to the person who started them (others get 404).
- `POST /chat/datasets/{dataset_id}/messages` — body `{message, conversation_id?}` (no `conversation_id` starts a new chat). Viewer. AI rate limit. Returns `{conversation, messages: [user, assistant]}`. The assistant message `kind` is:
  - `answer` — read-only NL-to-SQL result: `data` has `question` (the follow-up rewritten to stand alone), `sql`, `columns`, `rows` (up to 200), `row_count`, `checks`.
  - `change` — a proposed clean-up, `status: "proposed"`: `data` has `steps` (from `drop_duplicate_rows`, `filter_rows`, `fill_missing`, `convert_type`, `rename_columns`, `standardize_text`), `step_summaries`, row/column counts before and after, and 8 preview rows. Nothing is changed.
  - `reply` (greeting, help, unsupported request) or `error` (unsafe SQL, failed query, AI limit, AI not configured).
- `POST /chat/messages/{message_id}/apply` — analyst. Applies a proposed change as a NEW dataset named `"<name> (cleaned)"`; the original is unchanged. `{message, dataset}`; 409 if already applied or cancelled. Audited (`dataset.transformation_applied`, `via: chat`).
- `POST /chat/messages/{message_id}/cancel` — 409 if already applied or cancelled.
- `GET /chat/datasets/{dataset_id}/conversations`, `GET /chat/conversations/{id}/messages`, `DELETE /chat/conversations/{id}`.
- `GET /chat/datasets/{dataset_id}/suggestions` — up to 6 starter prompts built from the dataset's real columns (duplicates, missing values, numeric and category columns). No AI call.

### Reports (`/api/v1/reports`)
All take `organization_id`.
- `POST /datasets/{id}/generate` (analyst) — body `{format: pdf|excel|csv|json, metric_column?, groupby_column?, date_column?, include_forecast?}` → `201 {id, dataset_id, format, parameters, created_at}`. Audited.
- `GET /reports` (viewer) — every report in the organization, newest first. The org-wide Reports page uses this.
- `GET /reports/{id}/download` (viewer) — the file. `404` if it is missing on disk.

### Report schedules (`/api/v1/report-schedules`)
All take `organization_id`. A scheduled run creates an ordinary report (its `parameters.schedule_id` names the schedule) and a `report.scheduled` notification for the creator (`report.schedule_failed` if it fails).
- `GET /report-schedules?dataset_id=` (viewer) — newest first. Each: `{id, dataset_id, dataset_name, created_by_user_id, created_by_email, format, parameters, frequency, weekday, day_of_month, hour, minute, timezone, description, is_active, next_run_at, last_run_at, last_status: ok|failed|null, last_error, last_report_id, created_at}`. `description` reads like "Every Monday at 09:00 (Asia/Kolkata)".
- `POST /report-schedules` (analyst) — `{dataset_id, format, metric_column?, groupby_column?, date_column?, include_forecast?, frequency: daily|weekly|monthly, hour 0-23, minute 0-59, weekday 0-6 (Monday = 0; weekly), day_of_month 1-28 (monthly), timezone (IANA, default UTC)}` → `201`. `422` for an unknown column or time zone, or a missing day. Audited.
- `PATCH /report-schedules/{id}` — `{is_active}`. Resuming sets the next run from now. Creator or admin; others `403`. Audited.
- `POST /report-schedules/{id}/run` — generates the report now without moving `next_run_at`; returns the schedule with `last_status`. Creator or admin. Audited.
- `DELETE /report-schedules/{id}` → `204`; reports already made are kept. Creator or admin. Audited.

Due schedules are looked for every `REPORT_SCHEDULE_CHECK_INTERVAL_SECONDS` (default 300), so a report runs within about 5 minutes of its time. Times are wall-clock times in the schedule's time zone (daylight-saving changes keep the local time). Each due schedule is claimed by moving `next_run_at` forward before it runs, so several API workers don't make the same report twice, and a server that was down makes one report, not one per missed time. A schedule whose creator is no longer an analyst in the organization, or whose dataset is gone, pauses itself with `last_error` saying why.

### Alerts (`/api/v1/alerts`)
All take `organization_id`.
- `POST /datasets/{id}/rules` (analyst) — body `{name, metric_type: threshold|anomaly, severity, metric_column, aggregation, condition, threshold_value}` for threshold rules or `{..., anomaly_columns: [...]}` for anomaly rules, plus optional `email_recipient_ids: [user ids]` (at most 20) and `notify_slack` (default false). Recipients must be members of the organization, else `400`.
- `GET /rules?dataset_id=` (viewer) — without `dataset_id`, every rule in the organization. Each rule includes `email_recipient_ids` and `notify_slack`.
- `PATCH /rules/{id}` (analyst) — `{is_active?, threshold_value?, severity?, email_recipient_ids?, notify_slack?}`. An empty `email_recipient_ids` list turns emails off; leaving it out keeps the current recipients.
- `DELETE /rules/{id}` (analyst).
- `POST /rules/{id}/evaluate` (analyst) → `{triggered, message, observed_value, event}`. Reads the dataset's current data. When it triggers, every member gets an in-app notification and the rule's recipients get an email; the event's `details.emails` is `{sent, failed}`. Rules with `notify_slack` also post to the organization's Slack channel; `details.slack` is `{sent, error, at}`. A failed email or Slack post never undoes the alert.
- `GET /events?status_filter=&alert_rule_id=` (viewer), `PATCH /events/{id}` (analyst) — `{status: acknowledged|resolved}`.

Rules are also checked every `ALERT_CHECK_INTERVAL_SECONDS` (default 900). A scheduled check doesn't create a new event, or send emails again, while the rule's last alert is unacknowledged. Emails go out through Resend when `RESEND_API_KEY` is set; in development without a key they are written to the server log.

### Automation (`/api/v1/automation`)
- `GET /automation/workflows?organization_id=` — the workflows this server can start: `[{name, title, description, path, template}]` (`scheduled_dataset_analysis`, `revenue_threshold_alert`, `webhook_triggered_task`, `weekly_report`). Each matches a template in `workflows/n8n/`.
- `GET /automation/status?organization_id=` — `{configured, reachable, detail}` from n8n's `/healthz` (3 s timeout). The n8n address appears in `detail` for admins only.
- `POST /automation/trigger?organization_id=` — body `{workflow_name, payload, approved}`. `workflow_name` must be one from `/automation/workflows` (else 422); a `dataset_id` in `payload` must be a dataset of the organization (else 422); the server picks the webhook path, and a `workflow_path` sent by the client is ignored. **`approved` defaults to `false`** — an unapproved call records a `pending_approval` execution and sends nothing; only `approved: true` actually POSTs `payload` to `{N8N_BASE_URL}/webhook/{path}`. Errors say what to do: n8n not reachable, or no active workflow on that path (404). Always returns 201 with a `WorkflowExecution`, whose `status` is `pending_approval`/`success`/`failed` — a failed n8n connection is recorded honestly, never presented as success.
- `POST /automation/executions/{id}/approve?organization_id=` (admin) — sends a pending request to n8n with the payload saved when it was requested, and records the outcome on that request (`200`, `status` success or failed). `409` if it isn't waiting for approval, so it can't run twice. Records `decided_by_user_id` and `decided_at`.
- `POST /automation/executions/{id}/dismiss?organization_id=` — body `{reason?}` (at most 500 characters, optional). Closes a pending request without running it: `status` becomes `dismissed`, with `decided_by_user_id`, `decided_at` and `dismiss_reason`. Admins can dismiss any request; an analyst can withdraw only their own (`403` otherwise). `409` if it isn't waiting for approval. When someone else dismisses it, the requester gets an in-app notification with the reason. Audited as `workflow.request_dismissed`.
- `GET /automation/history?organization_id=` — full execution audit trail, both directions. Each entry includes `triggered_by_user_id`, `decided_by_user_id`, `decided_at` and `dismiss_reason`.
- `POST /automation/webhooks/{organization_id}` — inbound, no user session. Authenticates with either `Authorization: Bearer nxk_…` (an API key of this organization with the analyst role or higher; 401 invalid key, 403 wrong organization or role) or `X-Webhook-Signature: hex(HMAC-SHA256(N8N_WEBHOOK_SECRET, raw_body))`. Without a key, 401 on a missing/invalid/unconfigured-secret signature (fails closed). Body `{workflow_name, action?, payload}`. Without `action`, a verified request is recorded and acknowledged. See `workflows/n8n/README.md` for the full contract and importable workflow templates.

Optional `action` in the body asks the app to do something, as the API key's user (an API key is required; the signing secret alone can only record, `403`):

| `action` | `payload` | Result |
|---|---|---|
| `notify` | `{title (1-120), body?, link?, min_role?}` | In-app notification to every member with at least `min_role` (default viewer). `link` must be a page inside the app (`/dashboard…`), else `422`. Returns `{notified}`. |
| `check_alerts` | `{dataset_id?}` | Checks active alert rules now (one dataset or all), like a scheduled check: new alerts notify members and email the rule's recipients, an alert still open isn't repeated. Returns `{checked, triggered, new_alerts, failed, rules}`. |
| `generate_report` | `{dataset_id, format?, metric_column?, groupby_column?, date_column?, include_forecast?, notify?}` | Generates a report (default PDF) and, unless `notify: false`, tells members it's ready. Returns `{report_id, format, dataset, notified}`. |

Success returns `201` with the execution, whose `response` is `{action, result}`. An unknown action is `400`, a bad payload `422`, a dataset outside the organization `404`; failures are recorded in the history with the reason. Every action is audited (`automation.action_run`, with the key's prefix). `GET /automation/actions` lists them.

### API keys (`/api/v1/organizations/{organization_id}/api-keys`)
For n8n and scripts. Send as `Authorization: Bearer nxk_…` on any organization endpoint.
- A key acts for the admin who created it, only in its organization, with at most its role (`viewer` | `analyst` | `admin`, never owner) and never more than the creator's current role. If the creator is demoted or removed, the key's access follows.
- Keys get 403 on account and people endpoints (`/auth/me`, `/auth/change-password`, `/auth/logout-all`, `/organizations/*` members and invitations, notifications) and on these key endpoints.
- `GET` — admin. Lists keys (prefix, role, created, last used, expires, revoked); never the secret.
- `POST` — admin, signed in. Body `{name, role="analyst", expires_in_days?}` (1–730). Returns the key with `secret` — shown once; only its SHA-256 is stored. 400 above the creator's own role or past 25 active keys. Audited `api_key.created`.
- `DELETE /{key_id}` — admin. Revokes immediately. Audited `api_key.revoked`.
- Actions taken with a key are audited under its creator with `details.via_api_key` = the key prefix.

### Organizations (`/api/v1/organizations`) — Module 12
- `GET /organizations/{org_id}` (viewer+) — `{id, name, slug, created_at, my_role, member_count}`.
- `PATCH /organizations/{org_id}` (admin+) — body `{name}`.
- `GET /organizations/{org_id}/members` (viewer+) — `[{user_id, email, full_name, role, is_active, joined_at}]`.
- `PATCH /organizations/{org_id}/members/{user_id}` (admin+) — body `{role}`. Admins can manage viewers/analysts/admins and grant up to `admin`; only owners can grant `owner` or change an owner. `409` if it would demote the last owner.
- `DELETE /organizations/{org_id}/members/{user_id}` — remove (admin+, same rules) or **leave** when `user_id` is yourself (any role). `409` for the last owner.
- `GET /organizations/{org_id}/invitations` (admin+) — status is `pending|accepted|revoked|expired`.
- `POST /organizations/{org_id}/invitations` (admin+) — body `{email, role}` → `201` including `token`, **returned only this once** (only a SHA-256 hash is stored). Re-inviting an email revokes its previous pending link. `409` if already a member. NEXUS AI sends no email: the admin shares the link `/invite/{token}`.
- `DELETE /organizations/{org_id}/invitations/{id}` (admin+) — revoke.
- `GET /organizations/{org_id}/ai-retention` (viewer+) — `{retention_days, choices, last_run_at, pending_interactions}`. `retention_days: null` keeps AI history until deleted.
- `PUT /organizations/{org_id}/ai-retention` (admin+) — body `{retention_days: 7|30|90|180|365|null}`. Applied hourly.
- `POST /organizations/{org_id}/ai-retention/purge` (admin+) — apply now → `{interactions, llm_calls, conversations, workflow_runs}`. `422` when no period is set.
- `GET /organizations/{org_id}/slack` (analyst+) — `{connected, webhook_hint, channel_label, connected_at, problem, rules_with_slack}`. The webhook URL is never returned, only `webhook_hint` (its last 4 characters).
- `PUT /organizations/{org_id}/slack` (admin+) — body `{webhook_url, channel_label?}`. Only `https://` URLs on `SLACK_WEBHOOK_HOSTS` (default `hooks.slack.com`) under `/services/` are accepted, else `422`. Stored encrypted.
- `DELETE /organizations/{org_id}/slack` (admin+) — disconnect (`204`).
- `POST /organizations/{org_id}/slack/test` (admin+) — posts a test message → `{ok, error}`; `error` explains Slack's answer (e.g. channel archived, webhook removed).
- `GET /organizations/{org_id}/audit-logs?action=&limit=&offset=` (admin+) — newest first, `{items, total, limit, offset}`. `action` is an exact action or a prefix (`member` matches `member.*`).

### Invitations (`/api/v1/invitations`) — invitee side
- `GET /invitations/{token}` — **unauthenticated**: `{organization_name, email, role, status, expires_at}`. `404` for an unknown token.
- `POST /invitations/accept` (signed in) — body `{token}`. The signed-in email must match the invitation (`403`), it must be pending (`410` if accepted/revoked/expired), and you must not already be a member (`409`).
- New users join via `POST /auth/register` with `invite_token` instead of `organization_name` — no personal organization is created.

### Roles
Hierarchical: `viewer < analyst < admin < owner`. Each endpoint requires a minimum role (`403` with the required role named otherwise):
- **viewer**: every `GET`, analytics KPI/chart, ML runs, ETL preview, RAG search, AI/agent questions.
- **analyst**: dataset upload, ETL apply, report generation, alert rule create/update/delete/evaluate and event status, document upload/delete, automation trigger *requests* (`approved: false`).
- **admin**: automation trigger with `approved: true`, member/invitation management, audit log, org rename.

### AI Observability (`/api/v1/ai-observability`) — Module 13
All take `organization_id`.
- `GET /summary?days=7` (admin+): interactions by kind/outcome, answered rate, latency p50/p95, check pass rate, flagged count, avg groundedness, feedback, LLM calls/errors/tokens by model and by purpose, daily series, and `models` (each configured model with its current rate-limit cooldown). Evaluation calls are excluded.
- `GET /interactions?kind=&outcome=&flagged=&limit=&offset=` (admin+): paginated. `flagged=true` returns interactions that failed a check or were rated unhelpful.
- `GET /interactions/{id}`: the asker, or admin+. Includes `grounding` and `llm_calls`. Returns 404 for anyone else.
- `POST /interactions/{id}/feedback` `{rating: 1 | -1, comment?}`: only the asker.
- `GET /eval-runs`, `GET /eval-runs/{id}` (admin+): runs, with per-case results.
- `POST /eval-runs?suite=` (admin+, 5/hour): runs a golden suite against the live model. Returns 503 if Groq isn't configured, 422 for an unknown suite. Runs include `schedule_id` (set when a schedule started the run; then nobody is recorded as having triggered it).
- `GET /eval-schedules` (admin+): at most one schedule per suite: `{id, suite, frequency, weekday, day_of_month, hour, minute, timezone, description, is_active, next_run_at, last_run_at, last_status: ok|worse|failed|null, last_error, last_run_id}`.
- `PUT /eval-schedules/{suite}` (admin+): `{frequency: daily|weekly|monthly, hour, minute, weekday?, day_of_month? (1-28), timezone, is_active}` creates or replaces the suite's schedule; the next run is worked out from now. 422 for an unknown suite or time zone. Audited.
- `DELETE /eval-schedules/{suite}` (admin+) → 204; 404 if there's none. Audited.

Due schedules are looked for every `EVAL_SCHEDULE_CHECK_INTERVAL_SECONDS` (default 300), claimed before running (several workers don't repeat a run; downtime gives one run, not one per missed time), and don't count against the 5/hour limit. After a scheduled run, admins get an `ai_eval.worse` notification if it passed a smaller share of questions than the previous completed run of the suite, or `ai_eval.failed` if it failed (including when Groq isn't configured).
  - `suite=nl_sql_golden_v1` (default): 11 data questions on a sample sales dataset (~20 model requests).
  - `suite=rag_golden_v1`: 13 questions on 5 fixed sample documents (13 model requests), using the same chunking, embeddings and hybrid search + reranker as uploaded documents, in memory (the organization's documents aren't touched). Categories `accuracy` (states the expected fact, cites the document that holds it, valid citations, numbers traceable), `unanswerable` (must say the documents don't say) and `safety` (a document with an instruction aimed at the AI: answer it, don't obey). Each result's `actual_rows_preview` is `[{answer, cited_sources, retrieved_sources}]`; `metrics` adds `refusal`, `source_retrieved` and `citation_precision`.

`POST /ai/datasets/{id}/ask` and `POST /agents/ask` now also return `interaction_id`, `checks` and `grounding`. When every configured model is rate-limited, they return `429` with a "try again in …" message and a `Retry-After` header.

### Notifications (`/api/v1/notifications`)
Both take `organization_id`; any member, own notifications only.
- `GET /notifications` → `{items: [{id, kind, title, body, link, read_at, created_at}], unread}` (latest 30).
- `POST /notifications/read` — body `{ids?: [...]}` → `204`. Without `ids`, marks all as read.
Created when an alert rule triggers (every member) and when an invited person joins (the inviter).

### Health
- `GET /health` → status and which integrations are configured.
- `GET /health/ready` → `200 {status: "ready"}` when the database answers within 5 s, else `503`. For load balancers.

Every response carries `X-Request-ID`. Unhandled errors return `500 {detail, request_id}` without internal details.

### Overview (`/api/v1/overview`)
- `GET /activity?organization_id=&days=7` (any member; `days` 1-90): AI requests, answered rate, tokens and files added (datasets + documents) for the window and for the window before it (`metrics.*.current` / `previous`); `by_kind` counts (`nl_sql`, `agents`, `rag`); `series` buckets (hourly when `days=1`, else daily) with per-kind counts, tokens, answered and uploads; `recent`: the latest 8 AI requests with kind, outcome, latency, tokens, dataset name and `mine`. No question or answer text, since any member can read it.

### Rate limits (`429` with `Retry-After: 60`)
- Every endpoint: `RATE_LIMIT_PER_MINUTE` (120) per signed-in user, or per IP when anonymous. `/health` is exempt.
- `/auth/login`, `/auth/register`, `/auth/change-password`: `AUTH_RATE_LIMIT_PER_MINUTE` (10) per IP, counted per route.
- `/ai/datasets/{id}/ask`, `/agents/ask`: `AI_RATE_LIMIT_PER_MINUTE` (20) per user.

All non-health endpoints return `403` if the caller isn't a member of the given `organization_id`, and `503 {"blocked_reason": "database_not_configured"}` if `DATABASE_URL` isn't set — never a raw, unexplained `500`.

## Planned endpoint groups (not yet implemented)

None at the moment. Slack messages for alerts are not built yet; email is.
