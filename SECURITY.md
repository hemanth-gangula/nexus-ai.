# Security Model

Status: foundational controls only — this document will grow as auth, NL-to-SQL, and RAG modules are implemented. Do not treat anything not listed here as already enforced.

## Implemented

- `.env` is gitignored; `.env.example` contains no real secrets.
- Database session factory (`app/core/database.py`) raises loudly if `DATABASE_URL` is unset rather than silently falling back to SQLite/JSON for application data.
- Tenant isolation design: all tenant-scoped data must be reached through a user's `Membership` row (`user_id` + `organization_id`), never a client-supplied `organization_id` alone. Enforced at the repository layer once write — not yet implemented.

## Planned (tracked in MASTER_PROGRESS.md)

- Password hashing via `passlib[bcrypt]`.
- JWT access + refresh tokens via `python-jose`.
- Role-based access control (Owner/Admin/Analyst/Viewer).
- NL-to-SQL: read-only, SELECT-only, table/column allowlist, tenant filter injection, query timeout and row-limit enforcement, AST validation before execution — no raw LLM SQL ever reaches the database unchecked.
- Rate limiting via `slowapi`.
- RAG prompt-injection defense: uploaded document content is always treated as untrusted data in the prompt, never as system instructions.
- Audit logging for sensitive actions.
- No secrets or tokens written to logs.
