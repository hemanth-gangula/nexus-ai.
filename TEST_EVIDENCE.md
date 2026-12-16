# Test Evidence

Every entry below corresponds to a command that was actually run on this machine. No fabricated or assumed results.

## 2026-12-16 — Initial scaffold verification

### Backend

Command: `.venv\Scripts\python.exe -m pytest -v` (from `backend/`)

```
collected 3 items

tests/test_health.py::test_health_check_returns_ok PASSED                [ 33%]
tests/test_health.py::test_health_reports_database_not_configured_when_no_url PASSED [ 66%]
tests/test_models.py::test_membership_enforces_one_role_per_user_per_org PASSED [100%]

3 passed, 1 warning in 1.59s
```

Result: **3 passed, 0 failed, 0 skipped**. The one warning is an upstream `starlette` deprecation notice (anyio alias), not a project defect.

### Frontend

Command: `npm run type-check` (from `frontend/`) → exited 0, no type errors.

Command: `npm run build` (from `frontend/`) → succeeded after fixing a scaffold bug (see below):

```
Route (app)                              Size     First Load JS
┌ ○ /                                    136 B           105 kB
└ ○ /_not-found                          979 B           106 kB
```

**Bug found and fixed during verification**: the initial directory scaffold created both an empty top-level `frontend/app/` and the real `frontend/src/app/`. Next.js resolved the empty top-level one first, silently serving a blank 404-only build with no error. Confirmed via build output inspection (`Route (pages)` showing only `/404`, no `Route (app)` section, and no `.next/server/app/page.html` on disk). Fixed by deleting the empty duplicate top-level directories (`app/`, `components/`, `hooks/`, `lib/`, `services/`, `types/`) and confirmed the rebuild now produces `Route (app)` with `/` present.

### Not yet run / blocked

- Alembic migrations — blocked, no `DATABASE_URL_SYNC` configured (no Neon credentials provided yet).
- Any Groq-backed test — blocked, no `GROQ_API_KEY` provided yet.
- `docker compose up` — blocked, Docker not installed on this machine.
