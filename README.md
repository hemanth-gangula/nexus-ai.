# NEXUS AI

**Enterprise Autonomous Business Intelligence & AI Operations Platform**

> Status: early scaffold. See `MASTER_PROGRESS.md` for exactly what is implemented vs. pending — do not assume a feature exists because it's described below without checking that file first.

NEXUS AI combines traditional data analytics (ingestion, ETL, profiling, BI, ML) with autonomous AI agents (LangGraph multi-agent orchestration, Groq-backed NL analytics, enterprise RAG) so a business user can upload data, ask questions in natural language, and get grounded, traceable answers — never fabricated metrics or sources.

## Stack

- **Backend**: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x (async), Alembic
- **Database**: Neon PostgreSQL + pgvector
- **Frontend**: Next.js 15, TypeScript, React 19, Tailwind CSS
- **AI**: Groq (chat), independent embedding model (RAG), LangGraph (agents)
- **Automation**: n8n
- **Infra**: Docker Compose, Vercel (frontend), Render (backend)

## Monorepo layout

```
backend/     FastAPI app, Alembic migrations, pytest suite
frontend/    Next.js app
workflows/   n8n workflow definitions
infrastructure/  Dockerfiles, deployment configs
docs/        Architecture, schema, API, security, deployment docs
scripts/     One-off operational scripts
```

## Local setup

See `ENVIRONMENT_SETUP.md` for full instructions. Quick start:

```bash
# Backend
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy ..\.env.example ..\.env   # fill in real values
uvicorn app.main:app --reload

# Frontend
cd frontend
npm install
npm run dev
```

## Documentation index

- `MASTER_PROGRESS.md` — authoritative status tracker
- `ARCHITECTURE.md` — system design
- `DATABASE_SCHEMA.md` — entity model
- `API_DOCUMENTATION.md` — endpoint reference
- `SECURITY.md` — security model and controls
- `DEPLOYMENT.md` — deployment procedure
- `ENVIRONMENT_SETUP.md` — local dev environment setup
- `USER_GUIDE.md` — end-user guide
- `CHANGELOG.md` — notable changes
- `TEST_EVIDENCE.md` — actual test run results, with dates
