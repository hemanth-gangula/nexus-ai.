# Database Schema

Status: 10 of ~20 planned entities implemented, reflecting `backend/app/models/`. Migrations `0001` through `0004` were **hand-written** from these models (autogenerate needs a live DB this environment doesn't have) and have **not been run against any real database yet** — review them once Neon is connected before trusting them blindly.

## Implemented

### organizations
`id` UUID PK, `name`, `slug` (unique), `ai_retention_days` (nullable: how long AI text is kept; migration 0016), `ai_retention_last_run_at`, `slack_webhook_encrypted` (Fernet-encrypted Slack webhook URL), `slack_channel_label`, `slack_connected_at` (migration 0018), timestamps.

### users
`id` UUID PK, `email` (unique), `hashed_password`, `full_name`, `is_active`, `token_version` (int, migration 0009: bumped to sign out everywhere), timestamps.

### memberships
`id` UUID PK, `user_id` FK, `organization_id` FK, `role` enum (owner/admin/analyst/viewer), unique on (user_id, organization_id), timestamps. This is the tenant-isolation boundary — see `SECURITY.md`.

### datasets
`id` UUID PK, `organization_id` FK, `created_by_user_id` FK, `name`, `source_type` enum (csv/excel/postgres/api), `original_filename`, `storage_path` (file on disk, not row data in Postgres), `sheet_name` (Excel only, migration 0021: the sheet imported from; the stored file is the whole workbook; NULL for CSV and for Excel datasets imported before 0021, which came from the first sheet), `status` enum (processing/ready/failed), `row_count`, `column_count`, `parent_dataset_id` FK (nullable, self-referential — set when this dataset was produced by an ETL `apply`), timestamps.

### dataset_columns
`id` UUID PK, `dataset_id` FK, `name`, `position`, `inferred_type`, `null_count`, `unique_count`, `sample_values` (JSON).

### import_records
`id` UUID PK, `dataset_id` FK (nullable — kept even when parsing fails before a dataset exists), `organization_id` FK, `uploaded_by_user_id` FK, `filename`, `status` (success/partial/failed), `total_rows`, `valid_rows`, `error_count`, `error_report` (JSON), `message`, timestamps. The full upload audit trail required by the spec — nothing is silently discarded.

### transformation_history
`id` UUID PK, `organization_id` FK, `source_dataset_id` FK → datasets, `result_dataset_id` FK → datasets, `applied_by_user_id` FK, `steps` (JSON — the exact step sequence applied), `step_summaries` (JSON — human-readable description of each step's effect), `row_count_before`, `row_count_after`, timestamps. One row per `apply` call; `preview` writes nothing here by design.

### rag_documents
`id` UUID PK, `organization_id` FK, `uploaded_by_user_id` FK, `filename`, `storage_path`, `status` enum (processing/ready/failed), `chunk_count`, `error_message`, timestamps.

### document_chunks
`id` UUID PK, `document_id` FK → rag_documents, `organization_id` FK, `chunk_index`, `page_number` (nullable), `text`, `embedding` (pgvector `vector(384)` from the local `all-MiniLM-L6-v2` model; a JSON list on the SQLite test database, see `app/models/types.py`).

Indexes (migration 0017, Postgres only): `ix_document_chunks_embedding_hnsw` (HNSW, `vector_cosine_ops`) and `ix_document_chunks_text_fts` (GIN on `to_tsvector('simple', text)`). Search asks Postgres for the 100 nearest passages plus every passage sharing a word with the question, then ranks only those (`DocumentRepository.candidate_chunks`). The HNSW index is shared by all organizations, so the query sets `hnsw.iterative_scan = relaxed_order` to keep reading until it has enough of this organization's passages. Requires the `vector` extension (pgvector 0.8+; Neon has it).

### workflow_executions
`id` UUID PK, `organization_id` FK, `triggered_by_user_id` FK (nullable — inbound webhook executions have no associated user session), `workflow_name`, `direction` enum (outbound/inbound), `status` enum (pending_approval/success/failed/dismissed), `payload` (JSON), `response` (JSON, nullable), `error_message`, `decided_by_user_id` FK and `decided_at` (who approved or dismissed a pending request, migration 0019), `dismiss_reason`, timestamps. The audit trail for every n8n trigger attempt in either direction — see `SECURITY.md` for how inbound requests are authenticated.

### organization_invitations (migration 0007)
`organization_id`, `email` (lowercased), `role` (reuses the `orgrole` enum), `token_hash` (SHA-256, unique — the raw token is never stored), `invited_by_user_id`, `expires_at` (7 days), `accepted_at`/`accepted_by_user_id`, `revoked_at`. Status is derived from those timestamps, not stored.

### audit_logs (migration 0007)
`organization_id`, `actor_user_id`, `actor_email` (denormalized so the trail survives removal), `action` (dotted string like `member.role_changed`, not a DB enum, so new actions need no migration), `resource_type`, `resource_id`, `details` (JSONB), `ip_address`, `user_agent`, `created_at` (set in Python with microsecond precision for stable ordering). Indexed on `(organization_id, created_at)` and `action`.

### ai_interactions (migration 0008)
One row per AI question: `organization_id`, `user_id`, `kind` (nl_sql | agents), `dataset_id`, `question`, `outcome`, `answer_preview`, `generated_sql`, `error_message`, `total_latency_ms`, `llm_call_count`, prompt/completion/total tokens, `checks` (JSON list), `checks_passed`, `grounding` (JSON), `groundedness_score`, `feedback_rating` (1/-1), `feedback_comment`, `feedback_at`, `content_purged_at` (set when the retention policy cleared the text; migration 0016). Indexed on `(organization_id, created_at)`.

### ai_llm_calls (migration 0008)
One row per model call: `organization_id`, `interaction_id` **or** `eval_run_id`, `purpose`, `model` (the model that answered), `fallback_from` (the rate-limited primary, if any), `status`, `latency_ms`, tokens, `error_message`, `response_preview` (500 chars).

### ai_eval_runs / ai_eval_results (migration 0008)
A run: `suite`, `model`, `status`, `case_count`, `passed_count`, `metrics` (JSON), `triggered_by_user_id`, `completed_at`. Its results: `position`, `case_id`, `category` (accuracy | safety), `question`, `passed`, `reason`, `generated_sql`, `actual_rows_preview`, `expected` (JSON), `groundedness_score`, `latency_ms`, `total_tokens`.

### refresh_tokens (migration 0009)
`id` (the token's `jti`), `user_id`, `family_id` (one per sign-in), `expires_at`, `revoked_at`, `user_agent`, timestamps. A row is revoked when the token is exchanged, signed out, or its family is revoked after reuse.

### reports
`organization_id`, `dataset_id`, `generated_by_user_id`, `format` (pdf | excel | csv | json), `storage_path`, `parameters` (JSON: metric, group-by and date columns, forecast), timestamps.

### alert_rules / alert_events
A rule: `organization_id`, `dataset_id`, `created_by_user_id`, `name`, `metric_type` (threshold | anomaly), `severity`, `is_active`, threshold fields (`metric_column`, `aggregation`, `condition`, `threshold_value`), `anomaly_columns` (JSON), `email_recipient_ids` (JSON list of member user ids, migration 0013), `notify_slack` (bool, migration 0018). An event: `alert_rule_id`, `organization_id`, `observed_value`, `message`, `severity`, `status` (triggered | acknowledged | resolved), `details` (JSON; `emails: {sent, failed}` when emails went out, `slack: {sent, error, at}` when the rule posts to Slack), timestamps.

### rag_eval_cases / rag_eval_runs (migration 0015)
A case: `organization_id` (cascade), `created_by_user_id`, `question`, `expected_text` (a phrase the relevant passage contains), `document_id` (optional; not a foreign key, so a deleted document leaves the case unmatched and reported rather than gone), timestamps. A run: `organization_id` (cascade), `created_by_user_id`, `k`, `cases_scored`, `cases_skipped`, `passages` (searched), `summary` (JSON: per strategy, `hit_rate`, `recall`, `precision`, `mrr`, `ndcg`), `cases` (JSON: per question, per-strategy scores and the top-k passages of the search in use), timestamps.

### ml_models (migration 0014)
A saved ML run: `organization_id` and `dataset_id` (both cascade), `created_by_user_id`, `kind` (forecast | anomaly | segmentation), `name`, `target` (the metric, or the sorted columns used), `version` (counts up per org, dataset, kind and target), `method`, `parameters` (JSON, the run endpoint's body), `metrics` (JSON), `result` (JSON; anomalies capped at 100, per-row segment assignments dropped), `dataset_rows`, `note`, timestamps.

### saved_analyses (migration 0025)
A named KPI or chart from the Analytics page: `organization_id` and `dataset_id` (both cascade), `created_by_user_id`, `name` (unique per dataset, ignoring case; checked by the service), `note`, `kind` (kpi | chart), `settings` (JSON: the `/analytics/.../kpi` or `/chart` body, unset fields dropped), timestamps. Only the settings are kept: opening one runs it again on the current data. Deleted with its dataset.

### dashboards / dashboard_tiles (migration 0026)
A dashboard: `organization_id` (cascade), `created_by_user_id`, `name` (unique per organization, ignoring case; checked by the service), `description`, timestamps. A tile: `dashboard_id` and `saved_analysis_id` (both cascade), `position` (order, from 0, kept without gaps), `width` (half | full). A tile holds no results: it runs its saved analysis on the dataset's current data. Deleting a saved analysis or its dataset deletes its tiles (the services do it too, for databases without foreign-key enforcement).

### stored_files (migration 0027)
Copies of uploaded and generated files (datasets, documents, Clean / Transform results, reports), used only with `FILE_STORE=database`: `path` (primary key: the file's path under the uploads folder, `<organization id>/<owner id>/<file name>`), `size`, `content` (bytes), `created_at`. Written in the same transaction as the row that points to the file; deleted with the dataset or document. A file missing from disk is restored from here when read (hosts that wipe their disk, such as Render's free plan).
### api_keys (migration 0012)
`organization_id` (cascade), `created_by_user_id`, `name`, `prefix` (first 12 characters, for display), `key_hash` (SHA-256 of the secret, unique), `role` (viewer | analyst | admin), `expires_at`, `last_used_at` (updated at most once a minute), `revoked_at`, timestamps.

### agent_conversations / agent_turns (migration 0020)
An AI Agents chat: `organization_id`, `user_id` (owner; private), `title` (first question), timestamps. Its turns: `position` (order), `question` (as asked), `dataset_id` (nullable) and `dataset_name` (as it was then), `response` (JSON: the full `/agents/ask` response shown: plan, trace, specialist results, answer, checks, `resolved_question`), `interaction_id` (AI observability record). Deleted by AI data retention when the chat had no activity for the period.

### chat_conversations / chat_messages (migration 0011)
A conversation: `organization_id`, `dataset_id`, `user_id` (owner; private), `title` (first message), timestamps. Its messages: `position` (order), `role` (user | assistant), `kind` (text | answer | change | reply | error), `content`, `data` (JSON: query result or change proposal), `status` (proposed | applied | cancelled, changes only), `interaction_id` (AI observability record).

### password_reset_tokens (migration 0010)
`user_id`, `token_hash` (SHA-256 of the emailed token; the token itself is never stored), `expires_at`, `used_at`, timestamps.

### notifications (migration 0009)
One row per recipient: `organization_id`, `user_id`, `kind` (`alert.triggered`, `member.joined`), `title`, `body`, `link`, `read_at`, timestamps.

## Planned (not yet modeled)

profiling_results, analytics_results, ai_conversations, ai_messages, agent_executions.
