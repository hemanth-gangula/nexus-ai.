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
