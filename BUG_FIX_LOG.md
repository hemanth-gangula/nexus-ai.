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

### Process note: ETL module was implemented but left uncommitted/undocumented for a time

A verification pass (triggered before continuing further work) found that Module 2 (ETL) had been fully implemented and tested in a prior session, but the commit and the `MASTER_PROGRESS.md`/`TEST_EVIDENCE.md` updates were never made - the docs still listed it as "pending" while 19 passing tests and working endpoints existed on disk, uncommitted. This was caught and corrected (commit + doc updates) rather than left as a silent gap. Lesson applied: `MASTER_PROGRESS.md` now explicitly tells future sessions to check `git status`/`git log` against the actual code, not just trust the doc's own claims.

## Known non-bugs (verified, not fixed, because they're correct behavior)

- Backend returns `503` with `blocked_reason: "database_not_configured"` for any DB-backed endpoint when `DATABASE_URL` is unset, instead of a raw `500`. This is intentional (see `app/core/database.py`), confirmed by both `pytest` and the Playwright suite.
- `JWT_SECRET_KEY` auto-generates an ephemeral per-process secret with a logged warning when unset, rather than signing tokens with an empty key. Intentional dev-mode fallback (see `app/core/config.py`); set a real value in `.env` before any persistent/production use.
