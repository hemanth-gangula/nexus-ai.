# Architecture

Status: all modules built (see MASTER_PROGRESS.md). The README has a diagram of how the parts connect.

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

## Agent architecture (Module 7, implemented)

A real `langgraph.graph.StateGraph` (`app/agents/graph.py`), not a fixed pipeline dressed up as one. Flow: a Supervisor node asks the injected LLM client for a JSON plan — a subset and order of specialist agents to run, chosen per-question, not predetermined — then `app/agents/nodes.py::route_next` is registered as the conditional-edge router after the supervisor *and* after every specialist node, so the graph's actual execution path branches at runtime based on that plan (verified by test: an agent not in the plan genuinely never executes — its result key is absent from the final state). Each specialist node is a thin wrapper around an already-built, already-tested module rather than new logic: Data Engineer → `app.profiling`, SQL Analyst → `app.services.ai_service` (Module 6's validated NL-to-SQL pipeline), Business Analyst → `app.analytics.kpi`, Forecasting → `app.ml.forecasting`, RAG Research → `app.services.rag_service` (Module 8's hybrid+reranked retrieval). The Automation agent (`app/agents/automation.py`) asks the LLM which of the n8n workflows the request calls for (data quality check, revenue alert, weekly report; never "Ask the AI agents", which would loop back) and records it as a pending-approval request, exactly like "Request run" on the Automation page. It never sends anything to n8n: an admin approves it (`POST /automation/executions/{id}/approve`). Unknown names from the LLM are ignored in favour of plain keywords; viewers get a suggestion but no request. A Reporting node synthesizes the final answer, explicitly instructed to separate facts/predictions/assumptions/recommendations. Every node appends a timed, statused entry to `execution_log` — this is what the "Multi-Agent Activity" frontend page renders, not a cosmetic trace. Blocked/degradation behavior mirrors Module 6 exactly: no `GROQ_API_KEY` → the Supervisor short-circuits straight to a blocked Reporting result, no sub-agent calls at all.

Agent dependencies (the dataframe, chat client, and document-search function) are bundled in `app/agents/context.py::AgentContext` and closed over by the compiled graph's node functions — kept separate from `AgentState` (a plain TypedDict) so the state itself stays loggable/traceable JSON while the heavy, non-serializable objects never need to round-trip through it.

## Why no local Postgres in docker-compose

The spec requires Neon (managed Postgres) as the application database, not a local container — `docker-compose.yml` intentionally has no `db` service.
