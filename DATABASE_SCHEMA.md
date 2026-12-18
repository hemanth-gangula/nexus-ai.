# Database Schema

Status: 10 of ~20 planned entities implemented, reflecting `backend/app/models/`. Migrations `0001` through `0004` were **hand-written** from these models (autogenerate needs a live DB this environment doesn't have) and have **not been run against any real database yet** — review them once Neon is connected before trusting them blindly.

## Implemented

### organizations
`id` UUID PK, `name`, `slug` (unique), timestamps.

### users
`id` UUID PK, `email` (unique), `hashed_password`, `full_name`, `is_active`, timestamps.

### memberships
`id` UUID PK, `user_id` FK, `organization_id` FK, `role` enum (owner/admin/analyst/viewer), unique on (user_id, organization_id), timestamps. This is the tenant-isolation boundary — see `SECURITY.md`.

### datasets
`id` UUID PK, `organization_id` FK, `created_by_user_id` FK, `name`, `source_type` enum (csv/excel/postgres/api), `original_filename`, `storage_path` (file on disk, not row data in Postgres), `status` enum (processing/ready/failed), `row_count`, `column_count`, `parent_dataset_id` FK (nullable, self-referential — set when this dataset was produced by an ETL `apply`), timestamps.

### dataset_columns
`id` UUID PK, `dataset_id` FK, `name`, `position`, `inferred_type`, `null_count`, `unique_count`, `sample_values` (JSON).

### import_records
`id` UUID PK, `dataset_id` FK (nullable — kept even when parsing fails before a dataset exists), `organization_id` FK, `uploaded_by_user_id` FK, `filename`, `status` (success/partial/failed), `total_rows`, `valid_rows`, `error_count`, `error_report` (JSON), `message`, timestamps. The full upload audit trail required by the spec — nothing is silently discarded.

### transformation_history
`id` UUID PK, `organization_id` FK, `source_dataset_id` FK → datasets, `result_dataset_id` FK → datasets, `applied_by_user_id` FK, `steps` (JSON — the exact step sequence applied), `step_summaries` (JSON — human-readable description of each step's effect), `row_count_before`, `row_count_after`, timestamps. One row per `apply` call; `preview` writes nothing here by design.

### rag_documents
`id` UUID PK, `organization_id` FK, `uploaded_by_user_id` FK, `filename`, `storage_path`, `status` enum (processing/ready/failed), `chunk_count`, `error_message`, timestamps.

### document_chunks
`id` UUID PK, `document_id` FK → rag_documents, `organization_id` FK, `chunk_index`, `page_number` (nullable), `text`, `embedding` (JSON — a 384-float list from the local `all-MiniLM-L6-v2` model).

**Upgrade path to native pgvector** (not yet done — tracked here deliberately): once Neon is connected, add a `vector(384)` column (via `pgvector.sqlalchemy.Vector`) alongside or in place of the JSON column, backfill it from the existing JSON embeddings, enable the `pgvector` Postgres extension, and switch `app/rag/retrieval.py`'s Python-side cosine similarity to a SQL `ORDER BY embedding <=> query_embedding LIMIT k` query with an IVFFlat/HNSW index. The JSON-based approach is correct today (verified by real embedding-model tests, see `TEST_EVIDENCE.md`) but doesn't scale past a small number of chunks per organization without this change.

### workflow_executions
`id` UUID PK, `organization_id` FK, `triggered_by_user_id` FK (nullable — inbound webhook executions have no associated user session), `workflow_name`, `direction` enum (outbound/inbound), `status` enum (pending_approval/success/failed), `payload` (JSON), `response` (JSON, nullable), `error_message`, timestamps. The audit trail for every n8n trigger attempt in either direction — see `SECURITY.md` for how inbound requests are authenticated.

## Planned (not yet modeled)

profiling_results, analytics_results, ml_models, ml_predictions, ai_conversations, ai_messages, agent_executions, reports, notifications, audit_logs, ai_evaluations.
