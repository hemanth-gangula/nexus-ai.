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

## Known non-bugs (verified, not fixed, because they're correct behavior)

- Backend returns `503` with `blocked_reason: "database_not_configured"` for any DB-backed endpoint when `DATABASE_URL` is unset, instead of a raw `500`. This is intentional (see `app/core/database.py`), confirmed by both `pytest` and the Playwright suite.
- `JWT_SECRET_KEY` auto-generates an ephemeral per-process secret with a logged warning when unset, rather than signing tokens with an empty key. Intentional dev-mode fallback (see `app/core/config.py`); set a real value in `.env` before any persistent/production use.
