# Database Schema

Status: 3 of ~20 planned entities implemented. This file is updated as each Alembic migration is added — treat it as a reflection of `backend/app/models/`, not the full spec's entity list.

## Implemented

### organizations
- `id` UUID PK, `name`, `slug` (unique), timestamps

### users
- `id` UUID PK, `email` (unique), `hashed_password`, `full_name`, `is_active`, timestamps

### memberships
- `id` UUID PK, `user_id` FK → users, `organization_id` FK → organizations, `role` enum (owner/admin/analyst/viewer), unique on (user_id, organization_id), timestamps
- This is the tenant-isolation boundary — see `SECURITY.md`.

## Planned (not yet modeled)

datasets, data_sources, upload_history, dataset_schemas, transformation_history, profiling_results, analytics_results, ml_models, ml_predictions, ai_conversations, ai_messages, agent_executions, documents, document_chunks (pgvector embedding column), workflows, workflow_executions, reports, notifications, audit_logs, ai_evaluations.

No Alembic migration has been generated yet — migrations require a real `DATABASE_URL_SYNC` to autogenerate against, which has not been provided.
