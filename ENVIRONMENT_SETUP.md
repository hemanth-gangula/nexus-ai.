# Environment Setup

## Verified on this machine (2026-12-16)

| Requirement | Status |
|---|---|
| Windows 11 Pro | OK |
| Python 3.12 | Installed via `winget install Python.Python.3.12` → 3.12.10, available as `py -3.12` (separate from the machine's pre-existing Python 3.14 default) |
| Node.js | v26.13.0 (pre-existing) |
| npm | 11.20.0 (pre-existing) |
| Git | 2.55.0 (pre-existing) |
| Docker | **Not installed** — local `docker-compose` runs are blocked until installed |

## Backend

```bash
cd backend
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` (repo root) to `.env` and fill in:
- `DATABASE_URL` / `DATABASE_URL_SYNC` — Neon Postgres connection strings (not yet provided)
- `GROQ_API_KEY` — Groq API key (not yet provided)
- `APP_SECRET_KEY`, `JWT_SECRET_KEY` — generate with `python -c "import secrets; print(secrets.token_urlsafe(64))"`

Optional, for small servers (all off by default; see `DEPLOYMENT.md`):
- `FILE_STORE=database`: also keep a copy of every uploaded or generated file in the database, and restore files missing from disk.
- `RAG_MODEL_PRECISION=int8`, `RAG_MODEL_THREADS=1`: the 8-bit document-search models, about half the memory.
- `WARM_UP_ON_START=false`: load the models on first use instead of at startup.

The document-search models (`all-MiniLM-L6-v2` and the ms-marco cross-encoder, run with ONNX Runtime through `fastembed`) download on first use, into `FASTEMBED_CACHE_PATH` if set. `python -m app.rag.download_models` fetches them ahead of time.

Run the API: `uvicorn app.main:app --reload --app-dir backend`
Run tests: `pytest` (from `backend/`)

## Frontend

```bash
cd frontend
npm install
npm run dev
```

## Docker

Docker is not currently installed on this machine. `docker-compose.yml` is written and structurally complete but has **not been run or verified locally**. Install Docker Desktop for Windows, then from the repo root:

```bash
docker compose up --build
```
