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

### Profiling (`/api/v1/profiling`)
- `GET /profiling/datasets/{id}?organization_id=` — re-reads the dataset's stored file and returns row/column counts, duplicate-row count, per-column statistics (nulls, cardinality, numeric min/max/mean/median/std-dev, IQR-based outlier count, type-match rate), and an explainable quality score: `{overall_score, components: {completeness, uniqueness, consistency}}`, each component carrying a human-readable explanation of how it was computed.

All non-health endpoints return `403` if the caller isn't a member of the given `organization_id`, and `503 {"blocked_reason": "database_not_configured"}` if `DATABASE_URL` isn't set — never a raw, unexplained `500`.

## Planned endpoint groups (not yet implemented)

`/api/v1/organizations/*` (beyond what register creates), `/api/v1/users/*`, `/api/v1/etl/*`, `/api/v1/analytics/*`, `/api/v1/ml/*`, `/api/v1/ai/*`, `/api/v1/agents/*`, `/api/v1/rag/*`, `/api/v1/automation/*`, `/api/v1/reports/*`, `/api/v1/notifications/*`, `/api/v1/audit/*`.
