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

## Agent architecture (planned, Module 7)

LangGraph supervisor graph coordinating: Data Engineer, SQL Analyst, Business Analyst, Visualization, Forecasting, Root Cause Analysis, RAG Research, Automation, and Reporting agents, with shared typed state, conditional routing, retries, and human-approval checkpoints for sensitive actions. Not yet implemented — see `MASTER_PROGRESS.md`.

## Why no local Postgres in docker-compose

The spec requires Neon (managed Postgres) as the application database, not a local container — `docker-compose.yml` intentionally has no `db` service.
