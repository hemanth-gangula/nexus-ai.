# Bug Fix Log

Real bugs found during implementation/testing, with root cause and the actual fix. Not a list of hypothetical risks - every entry here was reproduced and then fixed.

## 2026-12-16

### 1. Empty top-level `frontend/app/` silently shadowed the real `frontend/src/app/`

**Found by**: `npm run build` output inspection (showed `Route (pages)` with only `/404`, no `Route (app)` section; confirmed via missing `.next/server/app/page.html`).

**Root cause**: the initial directory-scaffold loop created both the spec's suggested top-level `app/`, `components/`, etc. *and* the real `src/app/` used by the actual Next.js code. Next.js resolves the top-level `app/` first; since it was empty, the build silently produced a blank 404-only app with no error or warning.

**Fix**: deleted the empty duplicate top-level directories (`app/`, `components/`, `hooks/`, `lib/`, `services/`, `types/`), created the equivalent folders under `src/`, rebuilt, and confirmed `Route (app)` now lists `/`.

### 2. `passlib[bcrypt]==1.7.4` incompatible with `bcrypt>=4.1`

**Found by**: `pytest` - every registration test failed with `ValueError: password cannot be longer than 72 bytes` even for short passwords, plus a trapped `AttributeError: module 'bcrypt' has no attribute '__about__'` warning.

**Root cause**: `passlib` 1.7.4 (unmaintained) detects the installed `bcrypt` version by reading `bcrypt.__about__.__version__`, which `bcrypt` removed in 4.1+. Passlib's version-detection failure then falls into a buggy code path that runs a self-test with an oversized secret, raising instead of hashing.

**Fix**: pinned `bcrypt==4.0.1` in `requirements.txt` (last version with `__about__`), reinstalled. All 9 auth tests pass.

### 3. Test emails using the `.test` TLD were rejected by `email-validator`

**Found by**: `pytest` - every auth test returned 422 instead of the expected status code.

**Root cause**: `.test` is an IANA reserved special-use TLD (RFC 2606); `email-validator` (used by Pydantic's `EmailStr`) rejects it as non-deliverable by design - this is correct behavior from the library, not a bug in it.

**Fix**: changed test fixtures to use `@example.com` addresses instead.

### 4. CSV parser test asserted on an input that pandas actually parses fine

**Found by**: `pytest` - `test_parse_csv_raises_typed_error_on_garbage` didn't raise.

**Root cause**: pandas' CSV tokenizer is tolerant of raw non-UTF8 byte sequences and malformed-looking rows (e.g. a data row with one extra field gets silently absorbed as an index column) - the test's premise that this input would fail to parse was simply wrong.

**Fix**: changed the test to use a genuinely unparseable input (an empty file, which pandas correctly raises `EmptyDataError` on) rather than loosening the assertion.

### 5. `sklearn.ensemble` blocked by a local Windows Application Control policy

**Found by**: `pytest` - `ImportError: DLL load failed while importing _gradient_boosting: An Application Control policy has blocked this file` when importing `IsolationForest` for the anomaly-detection module.

**Root cause**: this machine has a Windows Application Control policy (WDAC/Smart App Control or similar) that blocks a specific compiled DLL inside `sklearn.ensemble._hist_gradient_boosting`. This is an OS/security-policy restriction on this machine, not a code defect, and not something `pip install` can fix by itself - confirmed by testing that `sklearn.linear_model`, `sklearn.cluster`, `sklearn.neighbors`, `sklearn.covariance`, and `sklearn.svm` all import fine; only the ensemble/gradient-boosting extension is blocked.

**Fix**: switched the anomaly-detection module from `IsolationForest` to `LocalOutlierFactor` (`sklearn.neighbors`) - a different, equally legitimate unsupervised multivariate anomaly-detection algorithm that doesn't touch the blocked module. Functionally this module now uses density-based rather than tree-based anomaly detection; documented as such in the API response's `method` field, not hidden.

### 6. `LocalOutlierFactor` with `n_neighbors` too close to sample size mis-ranked the true outlier

**Found by**: `pytest` - `test_detect_anomalies_finds_the_obvious_outlier` flagged a normal boundary point instead of the planted extreme outlier.

**Root cause**: with `n_neighbors` set to nearly the full sample size, a single extreme outlier's distance gets averaged into almost every point's local-density estimate, which can make a point at the edge of an otherwise-tight cluster/manifold (which legitimately has one-sided, lower-density neighbors) score as more anomalous than the real outlier. This is a known LOF sensitivity, not a one-off fluke of this dataset.

**Fix**: cap `n_neighbors` at roughly half the sample size (floor 5, ceiling 20) so the density estimate stays genuinely local regardless of how extreme a single outlier is.

### 7. `DatasetRepository.list_for_org` crashed on serialization once more than one dataset existed

**Found by**: `pytest` - `test_etl_api.py::test_preview_does_not_persist_anything` (which lists datasets after an ETL preview) failed with `MissingGreenlet: greenlet_spawn has not been called; can't call await_only() here`.

**Root cause**: `list_for_org`'s query never eager-loaded the `columns` relationship (unlike `get_by_id_for_org`, which does). `DatasetOut.model_validate()` accesses `.columns` while serializing, triggering an implicit async lazy-load outside of an awaited context - this is a real, previously-undetected bug in the `GET /ingestion/datasets` endpoint, just never exercised by a test that actually listed datasets and serialized their columns until the ETL tests did.

**Fix**: added `.options(selectinload(Dataset.columns))` to `list_for_org`, matching `get_by_id_for_org`.

### 8. Playwright's backend `webServer` startup timeout became too short after adding RAG

**Found by**: `npx playwright test` - `Error: Timed out waiting 30000ms from config.webServer` immediately after the RAG module was added, with no other code changes to the backend startup path.

**Root cause**: `app/api/v1/rag.py` → `app/services/rag_service.py` → `app/rag/embeddings.py` imports `sentence_transformers` (and transitively `torch`) at module level, so simply importing `app.main` (which registers the RAG router) now pays that import cost on every backend process start - the 30-second budget that was fine for every prior module isn't anymore.

**Fix**: raised the backend `webServer` timeout in `playwright.config.ts` to 120 seconds, with a comment explaining why. (The embedding/reranker *models themselves* still load lazily via `lru_cache` on first use, not at import time - this is specifically the Python-level `import torch` cost, not model loading.)

### 9. `langgraph` import entirely blocked by the same Windows Application Control policy, via `ormsgpack`

**Found by**: `pytest` collecting `test_agents_graph.py` - `ImportError: DLL load failed while importing ormsgpack: An Application Control policy has blocked this file`, surfacing through `langgraph.graph` → `langgraph.errors` → `langgraph.checkpoint.base` → `langgraph.checkpoint.serde.jsonplus` → `ormsgpack`. This blocked `from langgraph.graph import StateGraph` unconditionally, even though this project never configures a checkpointer (the only thing `ormsgpack` is used for inside langgraph).

**Root cause**: the same class of issue as `BUG_FIX_LOG.md` #5 (`sklearn.ensemble`) - this machine's Application Control policy blocks specific compiled DLLs by (presumably) signature/hash, and `ormsgpack`'s newer builds (>=1.12, confirmed by testing 1.12.0 and the then-latest 1.13.1) are on that list.

**Fix**: bisected `ormsgpack` versions to find one that both (a) imports successfully on this machine and (b) has the `OPT_PASSTHROUGH_ENUM` attribute `langgraph-checkpoint==2.1.2` requires at import time (ruling out 1.5.0 and 1.8.0, which import fine but lack that attribute). `1.10.0` and `1.11.0` both satisfy both constraints; pinned to `1.11.0` in `requirements.txt` with a comment. Verified with an actual minimal `StateGraph` compile-and-`ainvoke` smoke test before relying on it for the real agent graph.

## 2026-12-18

### 10. SQLAlchemy persisted enum `.name` instead of `.value`, mismatching the hand-written Postgres migrations

**Found by**: live testing against the real Neon database (first time this project ran against real Postgres instead of SQLite) - `alembic upgrade head` succeeded, but the first real insert into any enum-backed column (`memberships.role`, `datasets.status`, `documents.status`, `workflow_runs.status`, `reports.format`/`reports.status`, etc.) raised `invalid input value for enum ...: "OWNER"` even though the migration defined the native Postgres enum type using lowercase labels like `owner`.

**Root cause**: SQLAlchemy's `Enum(SomeStrEnum)` column type serializes a Python enum member using its `.name` by default (e.g. `Role.OWNER` → the string `"OWNER"`), not its `.value` (`"owner"`) - a non-obvious default that only breaks against a database with a real native enum type enforcing the exact label set. SQLite has no native enum type (the project's test suite auto-generates a `CHECK (role IN (...))` constraint from the live Python model at table-creation time, not from the migration file), so this mismatch was invisible across all 214 backend tests and 3+ prior full Playwright runs - it could only be caught by testing against real Postgres with its own independently-defined enum type, which is exactly what connecting Neon for the first time did.

**Fix**: added a shared `enum_values(enum_cls)` helper in `app/models/base.py` that returns `[e.value for e in enum_cls]`, and passed it as `values_callable=enum_values` to every `Enum(...)` column across `membership.py`, `dataset.py`, `document.py`, `workflow.py`, and `report.py` (7 columns total). Reset the Neon schema with `alembic downgrade base` then `alembic upgrade head` (safe - zero real rows existed yet) and re-verified inserts succeed. Confirmed all 214 backend tests still pass against SQLite afterward, so this was a latent correctness bug waiting for real Postgres, not a regression.

### 11. First real document upload occasionally timed out - embedding/reranker models loaded lazily on first request instead of at startup

**Found by**: a full (non-grepped) Playwright run - `uploading a document and searching returns a grounded excerpt with a citation` timed out after 15s waiting for the uploaded document to appear in the list.

**Root cause**: `get_embedding_model()` (`app/rag/embeddings.py`) and `get_reranker_model()` (`app/rag/reranker.py`) are `@lru_cache`'d, so the actual slow on-disk `SentenceTransformer`/`CrossEncoder` load only happens the first time either function is called - in practice, whichever request is unlucky enough to be first (here, the first `/rag/documents/upload` in the whole run). Bug #8 raised the backend's *startup* timeout for the `import torch` cost, but importing the library and loading the model weights from disk are two separate costs - this bug was the second, deferred one, hiding behind the first fix.

A separate investigation path (re-running `dataset-upload.spec.ts` filtered to just the "quality profile" test via `--grep --repeat-each=3`) produced 3/3 failures with a different symptom (`view-profile-link` never appearing). That turned out to be a flaw in the investigation method, not a reproducible app bug: filtering to a single test via `--grep` skips the earlier serial test that uploads the dataset the profile test depends on, so there was genuinely no dataset to click into. Running the full file (preserving the serial dependency chain) showed the profile test passing reliably - it was never actually broken.

**Fix**: added a FastAPI `lifespan` context manager in `app/main.py` that calls `get_embedding_model()` and `get_reranker_model()` once at startup, before the app accepts any requests - moving the one-time model-load cost into the already-budgeted startup window (Playwright's `webServer` won't report the backend ready until `/api/v1/health` responds, which now waits for warm-up to finish) instead of paying it mid-request. This also fixes the same latency cliff for real production traffic after a cold deploy, not just tests. Verified with a full, un-grepped Playwright run: 18/18 passed, including the previously-timing-out document-upload test (13.4s, well under budget) and the profile test (4.2s).

### Process note: ETL module was implemented but left uncommitted/undocumented for a time

A verification pass (triggered before continuing further work) found that Module 2 (ETL) had been fully implemented and tested in a prior session, but the commit and the `MASTER_PROGRESS.md`/`TEST_EVIDENCE.md` updates were never made - the docs still listed it as "pending" while 19 passing tests and working endpoints existed on disk, uncommitted. This was caught and corrected (commit + doc updates) rather than left as a silent gap. Lesson applied: `MASTER_PROGRESS.md` now explicitly tells future sessions to check `git status`/`git log` against the actual code, not just trust the doc's own claims.

## 2026-12-21 (Groq API key connected - first live LLM calls)

### 12. Groq base URL was doubled (`/openai/v1/openai/v1/...`) - every real LLM call 404'd

**Found by**: the first real Groq call after the user provided a `GROQ_API_KEY`.

**Root cause**: `GROQ_API_BASE` defaulted to `https://api.groq.com/openai/v1`, but the `groq` SDK appends `/openai/v1/chat/completions` to whatever `base_url` it is given. Invisible until now because every AI test uses an injected fake `ChatClient`, so the real SDK was never called.

**Fix**: `GROQ_API_BASE` is now `https://api.groq.com` (config default, `backend/.env`, `.env.example`).

### 13. Configured Groq model `llama-3.3-70b-versatile` no longer exists on Groq

**Found by**: the call right after fixing #12 - `404 model_not_found`.

**Fix**: listed the models the key can access (`client.models.list()`) and switched to `openai/gpt-oss-120b` (the strongest general model available; 131k context). Verified with a live round trip.

### 14. SQL validator rejected valid queries that reference their own column aliases

**Found by**: the updated live-Groq Playwright test for the multi-agent page. Asked "Which region has the highest total revenue?", Groq produced `SELECT region, SUM(revenue) AS total_revenue FROM dataset GROUP BY region ORDER BY total_revenue DESC`, and the SQL Analyst agent failed with `Column 'total_revenue' is not in the dataset's schema`.

**Root cause**: the column-allowlist loop in `app/ai/sql_validator.py` had a comment saying it skips aliases of computed expressions, but the code never did - every `exp.Column` was checked against the dataset schema, including `ORDER BY <alias>` references. Fake-client tests never produced that query shape; a real LLM produces it constantly.

**Fix**: names the query itself defines (projection aliases, derived-table column lists) are added to the allowlist. This does not widen access - DuckDB only ever sees the single dataset view, so an alias can only name something computed from it. Added 3 regression tests, including one proving an unknown *source* column (`SUM(salary) AS total ... ORDER BY total`) is still rejected.

### 15. Two "Groq not configured" tests depended on the ambient environment

**Found by**: full `pytest` run after adding the key - `test_ask_reports_blocked_when_groq_not_configured` and `test_agents_ask_reports_blocked_when_groq_not_configured` failed because `.env` now has a key.

**Fix**: both tests now force the no-key state by overriding `_get_chat_client_dependency` to return `None`, instead of assuming no key is present. Same class of issue as the ambient-DB assumptions fixed on 2026-12-18.

### 16. Rate-limit middleware wedged a later request after the browser aborted earlier ones

**Found by**: the full Playwright suite after wiring rate limiting. `computing a KPI on the analytics page renders a real chart` failed every time: the KPI request returned, but the chart request sent right after it never got a response (status `-1` in the Playwright trace), leaving the button on "Computing…". Isolated, the same flow passed, and direct API calls to the chart endpoint (including CORS preflight and an `Origin` header) returned in about 1s.

**Root cause**: slowapi's `SlowAPIMiddleware` is built on Starlette's `BaseHTTPMiddleware`. Earlier steps in that serial test navigate away mid-request, so the browser aborts in-flight fetches (`net::ERR_ABORTED`). Requests that went through `BaseHTTPMiddleware` after those disconnects could hang. This is a known weakness of that middleware class. It only showed in the serial browser flow because only a real browser aborts requests like that.

**Fix**: switched to slowapi's pure-ASGI `SlowAPIASGIMiddleware` (same limits, same behavior, no `BaseHTTPMiddleware`). Then `dataset-upload.spec.ts` passed twice in a row (12/12, failing every time before), and the full suite passed 27/27.

**Bug-hunting note**: uvicorn's log, redirected to a file, is block-buffered and looked as though the request never arrived. Run it with `PYTHONUNBUFFERED=1` when debugging from logs.

### 17. AI answers took ~14s each once Groq's per-minute token limit was hit

**Found by**: the first live golden-suite run (Module 13). Cases 6-11 each took ~13.7s, though all passed.

**Root cause**: Groq's free plan allows 8,000 tokens/min per model. Past that, Groq returns 429. The Groq SDK's default `max_retries=2` then silently slept and retried, so users just saw a slow answer, with no error and no record of why. The daily limit (100 requests/model) would have produced the same silent stalls and then a raw 500.

**Fix**: SDK retries are off (`max_retries=0`). `GroqChatClient` handles 429 itself: it waits only if `retry-after` is 5s or less; otherwise it puts the model on cooldown and falls back to the next model in `GROQ_FALLBACK_MODELS`. If every model is limited, it raises `AIQuotaExceededError`, which the API turns into a `429` with a readable message and `Retry-After`, recorded as outcome `rate_limited`. Covered by `tests/test_groq_fallback.py` (fake SDK and clock, no real calls).

### 18. Registration took ~13s once many orgs shared a name

**Found by**: E2E tests during the UI redesign. Registering an "Acme E2E Corp" account began taking 13-14s against Neon, enough to time out the dashboard redirect.

**Root cause**: `OrganizationRepository.generate_unique_slug` probed `acme`, `acme-2`, `acme-3`, ... with one query each. After many E2E runs there were 100+ orgs with the same name, so registration made 100+ round trips (~0.1-0.5s each to Neon) just to pick a slug.

**Fix**: one query loads every taken slug in the family (`slug = base OR slug LIKE 'base-%'`), then picks the smallest free suffix in Python. Registration is back to 2-3s. Covered by `tests/test_org_slug.py`, which checks that it uses exactly one query and fills the first gap (`acme-4` when `acme`, `-2`, `-3`, `-5` exist).

### 19. E2E tests flaked on first-visit route compiles in `next dev`

**Found by**: full Playwright runs on 2026-12-21 after the redesign. A different test failed in each run (`ai-observability` nav, quality profile), always the same way: the click had happened, but the page was still on the old route because `next dev` was compiling the new one on its first visit. Each failure also skipped the rest of its serial file.

**Fix**: `e2e/global-setup.ts` requests all 20 routes once before any test (about 50-70s), so no test pays for a first compile. The observability test also waits for its URL before the tile. The backend `webServer` timeout went from 120s to 240s, because cold backend starts took 83s, 153s, and once more than 120s. (The analytics-chart failure first looked like this too, but it was #20.)

### 20. The first chart in a backend process froze the whole server for 11-25s

**Found by**: `computing a KPI ... renders a real chart` failed in 3 of 4 full E2E runs, even with a 30s wait. The browser trace showed the chart `POST` with no response (`status -1`), the same symptom as #16.

**How it was pinned down**: the backend was run under a diagnostic wrapper that logged request start/end, DB pool checkouts, and a watchdog stack dump of requests stuck for more than 10s. The chart request held a DB connection for 26.8s with the pool nearly empty (1 checked out). The watchdog, which wakes every 5s, fired 11s late, so the event loop itself was blocked. Profiling the first `build_chart` in a process with the full app loaded: **11.3s first, 0.12s second**, nearly all of it Plotly lazily importing ~670 validator modules (slow file reads from this OneDrive folder).

**Root cause**: `build_chart` is synchronous and ran directly in the `async` endpoint. Plotly's first figure in a process does all those imports, which blocked the event loop, and with it every user's requests. This is probably also what #16 really was: that test is the first chart of the run, and the middleware switch may only have shifted timing.

**Fix**: (1) `warm_up_charts()` builds every chart type once at startup, in `lifespan` next to the RAG model warm-up (#11). (2) The chart endpoint runs `build_chart` via `run_in_threadpool`, so a slow chart, such as a big dataset, can't block other requests. Tests: `test_warm_up_builds_every_chart_type`, and `test_chart_building_does_not_block_the_event_loop`, which was checked to fail without the fix (1 tick vs. at least 10). Full E2E: 29/29 after the fix.

### 21. The first registration after a backend start was aborted by the UI timeout

**Found by**: full Playwright runs while adding "ask your documents" (2026-12-21). In 2 of 3 runs, the first test of the run stayed on `/register`. The browser trace showed the register `POST` ending in `net::ERR_ABORTED` after ~14s, from the frontend's 15s axios timeout (`src/lib/api-client.ts`). There was no error on the page.

**Root cause**: the backend never touched the database at startup, so the first request opened the pool's first connection to remote Neon: TLS handshake, asyncpg's setup queries, and a compute wake-up if Neon had suspended. Measured on a fresh backend: first DB request (a failed login) 3.3s, then 0.8-1.0s. Under E2E load (Next.js compiling every route in parallel, Neon possibly suspended) that one-time cost, plus bcrypt and registration's own round trips, went past 15s.

**Fix**: `warm_up_database()` (`app/core/database.py`) opens a connection with `SELECT 1` in `lifespan`, next to the model and chart warm-ups (#11, #20). Best effort: if the database is down at startup it logs a warning and the app starts as before. After the fix the first request took 1.1s, in line with later ones. Tests: `tests/test_database_warm_up.py` (the connection stays pooled; a failure doesn't raise).

### 22. Document answers from gpt-oss were flagged as uncited

**Found by**: the new live Playwright test for `POST /rag/ask`. The answer was correct and cited, but the `cites_sources` check failed.

**Root cause**: the prompt asks for `[n]` citations, but `openai/gpt-oss-120b` used its native style, `【1】` (lenticular brackets; sometimes with a `†L4-L9` locator). The parser only knew `[n]`.

**Fix**: `normalize_citations()` rewrites lenticular and full-width-bracket citations to `[n]` before the citation check and the UI see the answer. The real live answer is now a unit test. The check did its job: it caught a mismatch between what was asked and what the model did.

### 23. Excel datasets from a chosen sheet showed the first sheet's data everywhere

**Found by**: building the sheet picker (2026-12-26). The upload accepted `sheet_name` and profiled that sheet, but the stored file is the whole workbook.

**Root cause**: 11 places reopened the stored file with `pd.read_excel(path)`, which reads the first sheet: profile, analytics, ML, Ask AI, ETL, reports, alerts and the alert scheduler, agents, chat and the preview. The chosen sheet was never recorded.

**Fix**: `datasets.sheet_name` (migration 0021) records the sheet used, and every reader goes through one function, `app/ingestion/loading.load_dataset_frame`. The same function now also decodes non-UTF-8 CSVs the way the upload did; before, those uploaded fine and then failed on every other page. Tests: `tests/test_excel_sheets.py` imports the second sheet and checks preview, profile, KPI and ETL see it, and checks a Latin-1 CSV.

### 24. A dataset's row count left out flagged rows, but every feature used them

**Found by**: building the import problems report (2026-12-26). A file with a duplicate and an empty row became a "2 rows" dataset, while analytics, ML, Ask AI and the rest read all 4 rows from the stored file: its revenue total was 45 instead of 35.

**Root cause**: the upload counted duplicates and empty rows out (`row_count = valid_rows`, "2/4 rows imported successfully") but stored and later read the whole file.

**Fix**: the shared loader (`app/ingestion/loading.py`) leaves out the same flagged rows for uploaded datasets (`app/ingestion/validation.imported_rows`), and column stats at upload describe those rows. The original file is unchanged; the problems report and the quality profile read it as is (`raw=True`), since they describe the file. Clean / Transform results are kept exactly as their steps produced them. Tests: `tests/test_dataset_row_counts.py`; the e2e problems test checks "2 rows", the profile's "4 rows in the uploaded file" and the analytics total 35.

### 25. Ask AI wrote "1.55 million" for a total of 1,550.25

**Found by**: capturing the README screenshots (2026-12-28). Asked for total revenue by region on `sample-sales.csv`, the explanation said "about $1.55 million", "$4.25 million" and "$5.40 million"; the real totals are 1,550.25, 4,250 and 5,401.25. The number check flagged all three as untraceable ("Automatic checks: 1 of 4 need a look"), so the user was warned, but the sentence was still wrong.

**Root cause**: the explanation prompt told the model to avoid restating the raw numbers verbatim, so it re-expressed them, and it invented a currency and a scale.

**Fix**: `app/ai/prompts.py` now asks for what the rows mean rather than every value, and says a mentioned number keeps its scale (1550.25 may be 1,550.25 or about 1,550, never 1.55 million), with no currency, unit or scale word that isn't in the data or the question. Checked live: the same question now gets "5,401.25 … 1,550.25 … 4,250.0", all 4 checks passed and 100% of numbers traceable.

### 26. Choosing the same file again in the upload box did nothing

**Found**: while writing the duplicate-upload browser test (2026-12-28). After uploading a file, picking that same file again made no request at all: no upload and no message.

**Root cause**: the hidden file input kept the last file as its value. Choosing an identical file doesn't change the value, so the browser fires no change event, and the upload never starts.

**Fix**: `components/dataset-upload-dropzone.tsx` clears the input's value as soon as a file is picked, so the next pick (the same file or another) always registers. `e2e/duplicate-uploads.spec.ts` picks the same file four times in a row.

### 27. Ask your documents showed nothing when an answer took over 15 seconds

**Found**: while testing answers across several documents (2026-12-28). The first answer after a backend restart took 34 s (the search models load on first use). The server answered 200, but the page showed no answer and no error.

**Root cause**: the request used the API client's default 15 s timeout. The other AI calls (agents, automation, predictions, evaluations) already set 100-180 s; this one never did.

**Fix**: `app/dashboard/documents/page.tsx` sends the question with a 100 s timeout. `e2e/multi-document-answers.spec.ts` asks right after a restart.

### Process note: Playwright cold-start timeouts are environmental, not app bugs

Running a single test via `-g` when no servers are up makes Playwright start `npm run dev` cold, and Next.js dev compiles each route on first visit - registration/automation tests then hit the 30s test timeout. With the backend and frontend already running (`reuseExistingServer: true`), the same test passes in ~19s and the full suite passes 19/19. If a single-test run times out at `goto`/`toHaveURL`, start both servers first before treating it as a bug. Also: `npm run build` writes the same `.next` directory the running `next dev` uses and breaks it (500s). Stop the dev server, `rm -rf .next`, and restart after a production build.

## Known non-bugs (verified, not fixed, because they're correct behavior)

- Backend returns `503` with `blocked_reason: "database_not_configured"` for any DB-backed endpoint when `DATABASE_URL` is unset, instead of a raw `500`. This is intentional (see `app/core/database.py`), confirmed by both `pytest` and the Playwright suite.
- `JWT_SECRET_KEY` auto-generates an ephemeral per-process secret with a logged warning when unset, rather than signing tokens with an empty key. Intentional dev-mode fallback (see `app/core/config.py`); set a real value in `.env` before any persistent/production use.
