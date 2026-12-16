# API Documentation

Status: 1 of many planned endpoints implemented. Full interactive docs are always available at `/api/docs` (Swagger UI) once the backend is running — treat that as the live source of truth over this file.

## Implemented

### `GET /api/v1/health`

Returns application health and configuration status (never fabricates a "connected" state):

```json
{
  "status": "ok",
  "app_env": "development",
  "database_configured": false,
  "groq_configured": false
}
```

## Planned endpoint groups (not yet implemented)

`/api/v1/auth/*`, `/api/v1/organizations/*`, `/api/v1/users/*`, `/api/v1/datasets/*`, `/api/v1/ingestion/*`, `/api/v1/etl/*`, `/api/v1/profiling/*`, `/api/v1/analytics/*`, `/api/v1/ml/*`, `/api/v1/ai/*`, `/api/v1/agents/*`, `/api/v1/rag/*`, `/api/v1/automation/*`, `/api/v1/reports/*`, `/api/v1/notifications/*`, `/api/v1/audit/*`.
