# NEXUS AI

**A business intelligence platform where AI shows its work.**

**Live demo:** https://nexus-ai-eta-livid.vercel.app (free hosting: the first request after 15 idle minutes takes about a minute while the server wakes up)

Upload spreadsheets and documents, then profile, clean, chart, forecast and predict from them, or ask questions in plain English. Every AI answer comes with the SQL that produced it, the rows behind it and automatic checks that its numbers really come from your data.

![Ask AI: a plain-English question answered from a checked, read-only query](docs/screenshots/08-ask-ai.png)

## What it does

| Area | What you get |
|---|---|
| **Data import** | CSV and Excel (`.xlsx`, `.xls`) with a sheet picker, or straight from a PostgreSQL query or a web API (JSON or CSV), previewed first. Encoding detection, schema inference, duplicate and empty rows flagged with a downloadable problems report, and a warning before the same file is uploaded twice |
| **Profiling** | A quality score (completeness, uniqueness, consistency), per-column types, missing values, unique counts and outliers, and a chart of how every column's values are spread (histograms, date timelines, top values) |
| **Clean / Transform** | Filter, fill, tidy text, change types, rename, remove duplicates, group and summarise, and join another dataset. Every step is previewed first, and applying makes a new dataset, so the original is never changed |
| **Analytics** | KPIs, grouped totals and a chart builder (bar, line, pie, histogram, scatter, box, heatmap, correlation); save them by name, share a link, rerun on next month's upload, and pin them onto **dashboards** that mix datasets and run live |
| **Machine learning** | **Prediction**: classification and regression (for example churn), scored on held-out rows against a baseline, with the drivers explained and predictions downloadable for new rows. **Forecasting** with backtests, **anomaly detection** and **segmentation**. A model registry keeps versions you can compare |
| **Ask AI** | Plain-English questions become a single validated, read-only SQL query, run on the one dataset you chose. The answer shows the SQL, the result rows and its checks |
| **Documents (RAG)** | PDF, DOCX and TXT search with hybrid retrieval (embeddings plus keywords) and a cross-encoder reranker. Answers cite their sources, draw on several documents at once (naming which document each point comes from and showing where they disagree), or only the ones you choose |
| **AI agents** | A LangGraph supervisor plans a run across six specialist agents (data engineer, SQL analyst, business analyst, forecasting, document research, automation) and reports facts, predictions and assumptions separately |
| **Reports and alerts** | PDF, Excel, CSV and JSON reports, on demand or on a schedule. Threshold and anomaly alerts appear in the app, by email and on Slack |
| **Automation** | n8n workflows: outgoing requests need an admin's approval, and incoming webhooks are signed with HMAC |
| **AI observability** | Every question is logged with its outcome, speed, tokens and checks. Fixed evaluation suites for data questions and document answers can run on a schedule, and admins are told if answers get worse |
| **Teams and security** | Organizations with owner, admin, analyst and viewer roles, invitations, an audit log, API keys, rate limits, an HttpOnly refresh cookie and AI data retention |

## Screenshots

| | |
|---|---|
| ![Overview](docs/screenshots/02-overview.png) **Overview**: workspace activity and AI usage | ![Datasets](docs/screenshots/03-datasets.png) **Datasets**: import, then open any tool |
| ![Profile](docs/screenshots/04-profile.png) **Profile**: how every column's values are spread | ![Analytics](docs/screenshots/05-analytics.png) **Analytics**: KPIs and the chart builder |
| ![Prediction](docs/screenshots/06-prediction.png) **Prediction**: churn model against a baseline, with drivers | ![Clean / Transform](docs/screenshots/07-clean-transform.png) **Clean / Transform**: preview before applying |
| ![AI observability](docs/screenshots/09-ai-observability.png) **AI observability**: quality, speed and usage | ![Landing page](docs/screenshots/01-landing.png) **Landing page** |

The screenshots are made from the running app by a script (`frontend/screenshots/capture.spec.ts`) with a demo organization and the sample files in `frontend/e2e/fixtures`.

## How the AI stays honest

These are the design choices that matter most:

- **Read-only SQL, checked by a parser.** The model's SQL is parsed with `sqlglot` and rejected unless it is a single `SELECT` on the allowed dataset. It then runs in DuckDB against that one dataset, never against the application database.
- **Numbers are checked against the data.** A deterministic check, with no second model acting as judge, looks for every number in an answer in the result rows. It allows for rounding, thousands separators, percentages, totals and shares. Untraceable numbers are flagged in the answer and counted on the observability page. (Writing this README caught a real case: the model wrote "1.55 million" for 1,550.25. The check flagged it, and the explanation prompt now keeps numbers at their real scale.)
- **Predictions are labelled as predictions.** Agents report facts, predictions and assumptions separately. ML scores are always shown next to a baseline, on rows the model never saw.
- **Imports can't reach the server's own network.** Database and API imports refuse private addresses in production and connect only to the address they checked. Queries run read-only, and passwords and keys are never stored.
- **Changes need approval.** The AI can propose a data change, but it is shown first and only saved, as a new dataset, when a person applies it. Automation requests wait for an admin.
- **Measured over time.** Golden evaluation suites (11 data questions including unsafe requests, and 13 document questions) score the live model, and can run on a schedule.

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>Next.js 15 + React 19] -->|REST, JWT + HttpOnly refresh cookie| API[FastAPI]
    API --> DB[(Neon PostgreSQL<br/>+ pgvector)]
    API --> FS[(Uploaded files)]
    API --> DUCK[DuckDB<br/>read-only queries]
    API --> ML[pandas + scikit-learn]
    API --> RAG[ONNX Runtime<br/>embeddings + reranker]
    API --> AG[LangGraph agents]
    AG --> LLM[Groq LLM<br/>with fallback models]
    API --> LLM
    API -->|approved requests| N8N[n8n workflows]
    N8N -->|HMAC-signed webhooks| API
    API --> MAIL[Email: Resend]
    API --> SLACK[Slack]
    SCHED[Background schedulers<br/>alerts, reports, evaluations, retention] --> API
```

- **Backend**: Python 3.12, FastAPI, Pydantic v2, async SQLAlchemy 2, Alembic (27 migrations), pandas, scikit-learn, DuckDB, sqlglot, LangGraph, fastembed (ONNX Runtime).
- **Frontend**: Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, TanStack Query, Zustand, Plotly.
- **Data**: Neon PostgreSQL with pgvector. Every query is scoped to the caller's organization, and every endpoint checks the caller's role.
- **AI**: Groq (`openai/gpt-oss-120b`, with fallback models when one is rate-limited), `all-MiniLM-L6-v2` embeddings, the `ms-marco-MiniLM-L-6-v2` cross-encoder reranker.
- **Ops**: Docker Compose, a GitHub Actions CI workflow, and a Render blueprint (`render.yaml`) for the free plan: files are kept in the database and the 8-bit search models fit 512 MB (see `DEPLOYMENT.md`).

More detail: [ARCHITECTURE.md](ARCHITECTURE.md), [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), [SECURITY.md](SECURITY.md).

## Testing

- **630 backend tests** (pytest) cover every module: SQL safety, number checks, tenant isolation, roles, schedulers and ML quality (for example, the churn model must beat the baseline and find the real drivers).
- **52 browser tests** (Playwright) run against the real app and database, including live AI answers.
- **Type-check and lint** (TypeScript, ESLint) are clean.

Each feature's test runs are recorded with dates in [TEST_EVIDENCE.md](TEST_EVIDENCE.md), and the bugs found along the way, with their root causes, are in [BUG_FIX_LOG.md](BUG_FIX_LOG.md).

## Run it locally

Requirements: Python 3.12, Node 20, a PostgreSQL database with pgvector (for example a free Neon project) and, for the AI features, a Groq API key.

```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy ..\.env.example .env       # set DATABASE_URL, JWT_SECRET_KEY, GROQ_API_KEY
alembic upgrade head
uvicorn app.main:app --port 8000

# Frontend (another terminal)
cd frontend
npm install
npm run dev                     # http://localhost:3000
```

Then create an account at `http://localhost:3000/register` and upload `frontend/e2e/fixtures/customers-churn.csv` to try prediction, or `sample-sales.csv` for analytics and Ask AI.

```bash
# Tests
cd backend && .venv\Scripts\python -m pytest -q     # backend (uses in-memory SQLite)
cd frontend && npx playwright test                  # browser tests (servers running)
```

Full setup, including optional email, Slack and n8n: [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

## Project layout

```
backend/app/
  api/v1/        REST endpoints (139 routes)
  ingestion/ etl/ profiling/ analytics/ ml/   data features
  ai/ agents/ rag/ ai_eval/ observability/    AI features and their checks
  alerts/ reporting/ automation/ integrations/
  models/ schemas/ repositories/ services/ security/
backend/tests/   pytest suite
frontend/src/    Next.js pages and components
frontend/e2e/    Playwright browser tests and sample data
workflows/n8n/   importable n8n workflows
docs/            screenshots
```

## Documentation

- [USER_GUIDE.md](USER_GUIDE.md): how to use every page
- [API_DOCUMENTATION.md](API_DOCUMENTATION.md): every endpoint
- [MASTER_PROGRESS.md](MASTER_PROGRESS.md): what's built, module by module, and what isn't yet
- [CHANGELOG.md](CHANGELOG.md): changes by date
