# Deployment

Status: **live since 2026-12-30.**

| Part | Where | Address |
|---|---|---|
| Frontend | Vercel project `nexus-ai` (Hobby) | https://nexus-ai-eta-livid.vercel.app |
| Backend | Render web service `nexus-ai-api` (free, Singapore, Blueprint `nexus-ai`) | https://nexus-ai-api-wvq8.onrender.com |
| Database | Neon project `nexus-ai-production` (free, Singapore), separate from development | — |

Pushing to `main` redeploys both. The live check on 2026-12-30 passed through the Vercel address: register, cookie refresh, CSV upload, profile, analytics summary, AI question (Groq), document upload and document question. Vercel refused the first deploy because Next.js 15.1.3 has CVE-2025-66478; the frontend now uses Next.js 15.1.12 and React 19.0.9.

The steps below are how it was set up.

## Target: free plans

- **Frontend → Vercel** (Hobby, free). It serves the app and proxies `/api/v1` to the backend, so the sign-in cookie is first-party.
- **Backend → Render** (free web service, Docker), Singapore region, next to the database.
- **Database → Neon** PostgreSQL with pgvector (free). Use a separate production branch.

## What the free backend plan means

Render's free web service has 512 MB of memory and 0.1 CPU. It sleeps after 15 minutes without visitors and takes about a minute to wake. Its disk is wiped whenever it sleeps or redeploys. `render.yaml` sets the API up for that:

| Setting | Why |
|---|---|
| `FILE_STORE=database` | Uploaded datasets and documents, Clean / Transform results and reports are also stored in the `stored_files` table (migration 0027). A file missing from disk after a wipe is restored from there when it's next read. |
| `RAG_MODEL_PRECISION=int8`, `RAG_MODEL_THREADS=1` | The 8-bit exports of the same embedding and reranker models: about 85 MB instead of 200 MB. Vectors are ~0.99 cosine to the full models'. Keep one precision per database. |
| `WARM_UP_ON_START=false` | Waking up is quicker; the first document question loads the models instead. |
| `WEB_CONCURRENCY=1` | The schedulers (alerts, reports, evaluations, retention) run in each worker without a shared lock. Two workers would run every scheduled job twice. |
| `MAX_UPLOAD_SIZE_MB=10`, `IMPORT_MAX_ROWS=100000` | Big files mean big DataFrames in memory. Neon's free plan also has 0.5 GB of storage, which the file copies share. |
| `DB_POOL_SIZE=3`, `DB_POOL_MAX_OVERFLOW=2` | Neon's free plan has a small connection limit. |

Measured on the development machine with these settings: about 415 MB with every model loaded (Windows; Linux usually reports less). Without them it was about 540 MB, which doesn't fit.

Limits of the free plan:
- The first visit after 15 idle minutes waits for the backend to wake (about a minute; Vercel waits up to 120 seconds).
- Scheduled reports, alerts and evaluations only run while it's awake.
- A large upload or a long agent run can still exceed 512 MB; Render then restarts the service.

The image downloads both model precisions at build time (`python -m app.rag.download_models`), so a waking container never fetches models. The container listens on `$PORT` (set by Render; 8000 otherwise) and runs `alembic upgrade head` before starting.

## Step by step

1. **Database (Neon)**: create a new, empty project (for example `nexus-ai-production`) in **AWS Asia Pacific (Singapore)**, so the live site doesn't share the development data. Click **Connect** and copy the connection string as shown (`postgresql://…?sslmode=require&channel_binding=require`). `DATABASE_URL` takes it as is: the API derives the asyncpg URL and, when `DATABASE_URL_SYNC` is unset, the psycopg one.
2. **Backend (Render)**: sign in to render.com with GitHub. Choose **New → Blueprint**, select the repository, and Render reads `render.yaml`. Enter the values marked `sync: false`:
   - `DATABASE_URL` (step 1)
   - `GROQ_API_KEY`
   - `CORS_ALLOWED_ORIGINS` and `FRONTEND_BASE_URL`: the Vercel address from step 3. Enter a placeholder first and update it after step 3.
   - `RESEND_API_KEY`: optional; without it emails are only logged.

   The secrets marked `generateValue` are created by Render. Wait for the deploy, then open `https://<service>.onrender.com/api/v1/health/ready`. It should return 200.
3. **Frontend (Vercel)**: sign in to vercel.com with GitHub. Import the repository and set **Root Directory** to `frontend`. Add these environment variables:
   - `NEXT_PUBLIC_API_BASE_URL=/api/v1`
   - `API_PROXY_TARGET=https://<service>.onrender.com`

   Deploy.
4. **Connect them**: set `CORS_ALLOWED_ORIGINS` and `FRONTEND_BASE_URL` on Render to the Vercel address (for example `https://nexus-ai.vercel.app`). Render redeploys.
5. **Check**: register, upload a dataset, open its Profile and Analytics pages, ask a data question, upload a document and ask it, and generate a report. Wait 15 minutes for the backend to sleep, then open the dataset again: it must still load, restored from the database.

## Other ways to run it

- `docker-compose.yml` runs the full stack on one machine (production-like, uploads on a volume). Set `RAG_MODEL_PRECISION` and `FILE_STORE` as needed.
- On a paid host with a persistent disk and 1 GB or more, use the defaults (`FILE_STORE=disk`, `RAG_MODEL_PRECISION=full`, warm-up on).

## Required production settings

The API refuses to start without these:
- `APP_ENV=production`
- `JWT_SECRET_KEY` (at least 32 random characters)
- `DATABASE_URL`
- exact `CORS_ALLOWED_ORIGINS`
- a sync database URL when `FILE_STORE=database` (`DATABASE_URL_SYNC`, or derived from a PostgreSQL `DATABASE_URL`)

Other notes:
- **pgvector**: the `vector` extension (0.8+) must be available; migration 0017 enables it. Neon has it.
- **Background jobs**: the intervals are `ALERT_CHECK_INTERVAL_SECONDS`, `RETENTION_CHECK_INTERVAL_SECONDS`, `REPORT_SCHEDULE_CHECK_INTERVAL_SECONDS` and `EVAL_SCHEDULE_CHECK_INTERVAL_SECONDS`. `0` turns one off.
- **Database and API imports**: private addresses are refused in production unless `IMPORT_ALLOW_PRIVATE_HOSTS=true`; leave it unset.
- **Slack**: set `DATA_ENCRYPTION_KEY` (Render generates one) so saved webhooks don't depend on `JWT_SECRET_KEY`.
- **Session cookie**: `REFRESH_COOKIE_SECURE` is on in production. Keep `REFRESH_COOKIE_SAMESITE=lax` with the Vercel proxy.
