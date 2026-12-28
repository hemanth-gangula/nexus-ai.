# Deployment

Status: **not deployed**. Nothing in this file describes a live deployment — it is a procedure to follow once the user approves public deployment, per project rules (no public deployment or paid service activation without explicit approval).

## Target architecture

- Frontend → Vercel
- Backend → Render
- Database → Neon PostgreSQL (already a managed cloud service by design)

## Pre-deployment checklist (none checked yet)

- [ ] Real Neon connection string issued and migrations applied
- [ ] Groq API key issued and `GROQ_API_KEY` set in Render env
- [ ] `APP_SECRET_KEY` / `JWT_SECRET_KEY` generated fresh for production (never reuse local dev values)
- [ ] CORS `CORS_ALLOWED_ORIGINS` set to the real Vercel domain
- [ ] Backend health check passing on Render
- [ ] Frontend build passing on Vercel with `NEXT_PUBLIC_API_BASE_URL` pointed at Render
- [ ] Full regression test suite passing

## Production images (added 2026-12-21)

- `infrastructure/docker/backend.Dockerfile`: Python 3.12 slim, runs as a non-root user, applies `alembic upgrade head` on start, then uvicorn with `WEB_CONCURRENCY` workers. Health check on `/api/v1/health`; use `/api/v1/health/ready` for load-balancer readiness.
- `infrastructure/docker/frontend.Dockerfile`: multi-stage Next.js `standalone` build, non-root. `NEXT_PUBLIC_API_BASE_URL` is a build argument (it is baked into the client bundle).
- `docker-compose.yml`: production-like local stack with persistent volumes for uploads and the embedding-model cache; n8n behind the `automation` profile.
- `.github/workflows/ci.yml`: backend tests, frontend lint/types/build, then both Docker image builds, on every push to `main` and every pull request.

Required production settings (the API refuses to start otherwise): `APP_ENV=production`, `JWT_SECRET_KEY` (≥32 random characters), `DATABASE_URL`, exact `CORS_ALLOWED_ORIGINS`.

Database: the `vector` extension (pgvector 0.8+) must be available; migration 0017 enables it. Neon has it.

Background jobs inside the API process: `ALERT_CHECK_INTERVAL_SECONDS` (default 900) and `RETENTION_CHECK_INTERVAL_SECONDS` (AI data retention, default 3600) `REPORT_SCHEDULE_CHECK_INTERVAL_SECONDS` (scheduled reports, default 300) and `EVAL_SCHEDULE_CHECK_INTERVAL_SECONDS` (scheduled AI evaluations, default 300). `0` turns one off.

Imports from a database or web API: in production the API refuses private addresses unless `IMPORT_ALLOW_PRIVATE_HOSTS=true`; leave it unset. It needs outbound access to the databases (PostgreSQL port, usually 5432) and APIs people import from. `IMPORT_MAX_ROWS` (default 500,000) caps one import.

Slack alerts: set `DATA_ENCRYPTION_KEY` (any long random string) so saved Slack webhooks don't depend on `JWT_SECRET_KEY`; `SLACK_WEBHOOK_HOSTS` defaults to `hooks.slack.com`. The API needs outbound HTTPS to Slack.

Session cookie settings: `REFRESH_COOKIE_SECURE` (on by default in production; can't be turned off there), `REFRESH_COOKIE_SAMESITE` (`lax` default; `none` only when frontend and API are on different sites and can't be proxied), `REFRESH_COOKIE_DOMAIN` (unset = the API's host only).

Not verified locally: Docker is not installed on the development machine, so the images were not built here. CI builds them.

Uploaded files live on local disk (`UPLOAD_STORAGE_PATH`). With more than one backend instance, or on a host with an ephemeral disk (Render's free tier), mount persistent storage or move uploads to object storage first.

## Step by step (when you approve going live)

1. **Database**: Neon is already in use. Create a separate Neon branch or project for production; don't share the development database.
2. **Email**: create a Resend account, verify your sending domain, create an API key. Until `RESEND_API_KEY` is set, production sends no reset emails (the API logs a warning instead).
3. **Backend on Render**: New → Blueprint → select this repository; Render reads `render.yaml`. Enter the values marked `sync: false`. The plan includes a 10 GB persistent disk for uploads (needs a paid instance; the free tier's disk is wiped on every deploy). Migrations run automatically on start.
4. **Frontend on Vercel**: import the repository and set the root directory to `frontend`. Then set `NEXT_PUBLIC_API_BASE_URL=/api/v1` and `API_PROXY_TARGET=https://<your-render-service>`. The frontend then serves the API from its own domain.
   - Why: sessions use an HttpOnly cookie for the refresh token (see `SECURITY.md`). `*.vercel.app` and `*.onrender.com` are different sites, so calling Render directly makes that cookie third-party. Safari blocks third-party cookies, so its users would be signed out on every reload.
   - Alternative: give both custom domains on one site (`app.example.com` and `api.example.com`). Then point `NEXT_PUBLIC_API_BASE_URL` at the API directly; the default `REFRESH_COOKIE_SAMESITE=lax` works.
5. **Connect them**: set `CORS_ALLOWED_ORIGINS` and `FRONTEND_BASE_URL` on Render to the Vercel URL, and redeploy.
6. **Check**: `/api/v1/health/ready` returns 200; register, upload a dataset, ask a question, request a password reset.

Running more than one backend instance: uploaded files live on one instance's disk, so either keep a single instance or move uploads to object storage (S3/R2) first.
