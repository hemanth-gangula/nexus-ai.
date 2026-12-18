# Browser Test Report (Playwright / Chromium)

Every result below is from an actual `npx playwright test` run against the real running app (backend on :8000, frontend on :3000) on this machine. Screenshots, videos, and traces for every test are saved under `frontend/test-results/` and an HTML report under `browser-test-artifacts/html-report/`.

## 2026-12-18 (latest — Module 9 automation view added)

Command: `npx playwright test` (from `frontend/`)

```
Running 16 tests using 1 worker

ok  register form shows client-side validation errors on empty submit
ok  login form rejects an invalid email format
ok  registering against a backend with no DATABASE_URL fails gracefully, not with a crash
-   uploading a real CSV through the dropzone creates and lists a dataset        (SKIPPED - BLOCKED)
-   uploading an unsupported file type reports failure without crashing         (SKIPPED - BLOCKED)
-   viewing a dataset's quality profile shows the explainable score breakdown   (SKIPPED - BLOCKED)
-   computing a KPI on the analytics page renders a real chart from dataset values (SKIPPED - BLOCKED)
-   running a forecast on the ML page renders observed vs. forecast points      (SKIPPED - BLOCKED)
-   previewing an ETL transformation shows a non-destructive row-count change   (SKIPPED - BLOCKED)
-   asking the AI assistant a question shows the not-configured notice         (SKIPPED - BLOCKED)
-   uploading a document and searching returns a grounded excerpt w/ citation  (SKIPPED - BLOCKED)
-   asking the multi-agent team a question shows the not-configured notice     (SKIPPED - BLOCKED)
-   requesting a workflow trigger without approval is recorded as pending      (SKIPPED - BLOCKED)
ok  landing page loads and shows the two auth entry points
ok  nav links route to login and register
ok  dashboard redirects to login when not authenticated

6 passed, 10 skipped (2.3m)
```

### What's actually verified

- Landing page renders, no console errors, both CTA buttons route correctly.
- Unauthenticated access to `/dashboard` correctly redirects to `/login` (no auth bypass).
- Client-side form validation (zod + react-hook-form) fires correctly on both register and login forms for empty/malformed input.
- **Graceful degradation under a real, present blocker**: with no `DATABASE_URL` configured, submitting the register form hits the backend's `/auth/register` endpoint, which returns a clean `503 {"blocked_reason": "database_not_configured"}` (see `app/main.py`'s exception handler). The frontend surfaces this as a visible error toast, the form remains enabled and usable, and there are zero uncaught page errors. This was verified, not assumed - the first test run asserted a successful register→dashboard flow and failed with evidence (screenshot + accessibility snapshot) showing the form intact and an `alert`-role toast present, which is what led to rewriting the test to match actual, correct behavior instead of weakening or deleting it.

### What's BLOCKED, and why

- `dataset-upload.spec.ts` (10 tests: upload success, unsupported file type, profiling, analytics/KPI, ML/forecast, ETL preview, AI assistant, document upload+search, multi-agent ask, automation trigger) - explicitly `test.skip()` with a stated reason, not deleted or faked. Every one of these flows lives behind `/dashboard`, which requires a successful login, which requires a working database. Until a real Neon `DATABASE_URL` is set in `backend/.env` and migrations are applied, there is no way to reach these pages in a browser, so there is nothing a browser test can honestly verify here beyond "the page redirects away," which is already covered by the navigation-guard test.
- Full register→dashboard→logout→login round trip - not run end-to-end for the same reason. The ingestion API itself is already integration-tested against SQLite in `backend/tests/test_ingestion_api.py` (20/20 passing), so the *logic* is verified; what's blocked is specifically the *browser-driven, real-database* path.
- The AI assistant and multi-agent tests are both doubly blocked: even once a `DATABASE_URL` is set, they would still only be able to verify the "not configured" notice, since `GROQ_API_KEY` is a second, independent blocker. The safety-critical SQL validation, service orchestration, and agent-graph routing logic are all already thoroughly tested at the backend level with a fake client (see `TEST_EVIDENCE.md`) - what remains unverified end-to-end is specifically the real model's output quality.
- The document upload/search test is **only** blocked by the database, unlike the AI/agent tests - RAG's embedding and reranker models are real and local, already genuinely verified at the backend level (see `TEST_EVIDENCE.md`); once a database is connected, this specific test should pass with no further blockers.
- The automation trigger test is also **only** blocked by the database - the "request without approval" path it exercises never calls n8n at all (that's the point of the approval gate), so it has no further Groq-style blocker; a future test of the *approved* trigger path would additionally be blocked by the absence of a real n8n instance.
- Any report-generation workflow - not implemented yet (see `MASTER_PROGRESS.md`), so there is nothing to browser-test.

### Console / network errors observed

None, on any page that was actually reachable. No unhandled exceptions, no failed asset loads, no CORS errors.

### Artifacts

- HTML report: `browser-test-artifacts/html-report/index.html`
- Raw JSON results: `browser-test-artifacts/results.json`
- Per-test screenshots/videos/traces: `frontend/test-results/`
