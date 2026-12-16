# Database Schema

Status: 6 of ~20 planned entities implemented, reflecting `backend/app/models/`. Migration `0001_initial_schema.py` was **hand-written** from these models (autogenerate needs a live DB this environment doesn't have) and has **not been run against any real database yet** — review it once Neon is connected before trusting it blindly.

## Implemented

### organizations
`id` UUID PK, `name`, `slug` (unique), timestamps.

### users
`id` UUID PK, `email` (unique), `hashed_password`, `full_name`, `is_active`, timestamps.

### memberships
`id` UUID PK, `user_id` FK, `organization_id` FK, `role` enum (owner/admin/analyst/viewer), unique on (user_id, organization_id), timestamps. This is the tenant-isolation boundary — see `SECURITY.md`.

### datasets
`id` UUID PK, `organization_id` FK, `created_by_user_id` FK, `name`, `source_type` enum (csv/excel/postgres/api), `original_filename`, `storage_path` (file on disk, not row data in Postgres), `status` enum (processing/ready/failed), `row_count`, `column_count`, timestamps.

### dataset_columns
`id` UUID PK, `dataset_id` FK, `name`, `position`, `inferred_type`, `null_count`, `unique_count`, `sample_values` (JSON).

### import_records
`id` UUID PK, `dataset_id` FK (nullable — kept even when parsing fails before a dataset exists), `organization_id` FK, `uploaded_by_user_id` FK, `filename`, `status` (success/partial/failed), `total_rows`, `valid_rows`, `error_count`, `error_report` (JSON), `message`, timestamps. The full upload audit trail required by the spec — nothing is silently discarded.

## Planned (not yet modeled)

transformation_history, profiling_results, analytics_results, ml_models, ml_predictions, ai_conversations, ai_messages, agent_executions, documents, document_chunks (pgvector embedding column), workflows, workflow_executions, reports, notifications, audit_logs, ai_evaluations.
