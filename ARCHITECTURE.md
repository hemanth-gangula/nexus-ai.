# Architecture

Status: foundational skeleton. Expands as each module lands.

## Monorepo

```
backend/app/
  api/v1/        versioned REST routers
  core/          settings, db engine/session
  models/        SQLAlchemy ORM models
  schemas/       Pydantic request/response schemas
  repositories/  data access layer (tenant-isolation enforced here)
  services/      business logic
  ingestion/ etl/ profiling/ analytics/ ml/ ai/ agents/ rag/ automation/
  reporting/ monitoring/ security/ integrations/   one package per module (Sections 5-17 of spec)
frontend/src/
  app/           Next.js App Router pages
  components/ hooks/ lib/ services/ types/
```

## Request flow (current)

`frontend` → `axios` client (`src/lib/api-client.ts`) → `backend` FastAPI (`/api/v1/*`) → (future) repository layer → Neon Postgres.

## NL-to-SQL architecture (Module 6, implemented)

A confirmed design decision: NL-to-SQL queries a single dataset, not the raw Postgres application database. Flow: `app/services/ai_service.py` loads the one authorized dataset's dataframe → asks Groq (via an injectable `ChatClient`) to generate SQL against a table literally named `dataset` → `app/ai/sql_validator.py` parses and validates the SQL with `sqlglot` (SELECT-only, table/column allowlist, row-limit cap) → `app/ai/query_engine.py` executes it via an ephemeral in-memory DuckDB connection holding *only* that dataframe → Groq is asked again for a plain-English explanation grounded in the actual result rows. No step in this path ever has a connection to the real application database, so there is no mechanism by which this feature could leak cross-tenant or cross-table data, independent of how well the validator works. See `SECURITY.md` for the full guarantee list.

## Agent architecture (planned, Module 7)

LangGraph supervisor graph coordinating: Data Engineer, SQL Analyst, Business Analyst, Visualization, Forecasting, Root Cause Analysis, RAG Research, Automation, and Reporting agents, with shared typed state, conditional routing, retries, and human-approval checkpoints for sensitive actions. Not yet implemented — see `MASTER_PROGRESS.md`.

## Why no local Postgres in docker-compose

The spec requires Neon (managed Postgres) as the application database, not a local container — `docker-compose.yml` intentionally has no `db` service.
