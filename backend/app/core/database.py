from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings
from app.core.exceptions import DatabaseNotConfiguredError

settings = get_settings()


class Base(DeclarativeBase):
    pass


def _build_engine():
    if not settings.database_configured:
        # No real DB configured yet — tests/dev can still import the app without crashing.
        # Any attempt to actually use a session will fail loudly, which is correct:
        # we must not silently fall back to SQLite/JSON for application data.
        return None
    return create_async_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_pool_max_overflow,
        pool_pre_ping=True,
    )


engine = _build_engine()
AsyncSessionLocal = (
    async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession) if engine else None
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    if AsyncSessionLocal is None:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not configured. Set it in backend/.env to a real Neon Postgres "
            "connection string before using any database-backed endpoint."
        )
    async with AsyncSessionLocal() as session:
        yield session


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """For work that runs after the response (background tasks), which can't
    use the request's session: it is closed by then."""
    if AsyncSessionLocal is None:
        raise DatabaseNotConfiguredError("DATABASE_URL is not configured.")
    return AsyncSessionLocal


async def warm_up_database(db_engine=None) -> bool:
    """Opens the pool's first connection at startup (BUG_FIX_LOG #21).

    The first connection to remote Neon costs a TLS handshake, asyncpg's
    setup queries and, if the compute was suspended, its wake-up: about 2.5s
    on an idle machine, and past the UI's 15s request timeout under load.
    Without this, that cost landed on whichever request came first (in
    testing, a registration). Best effort: a database that is down at startup
    is reported by the first real request, as before, not by a crash here.
    Returns whether the connection succeeded."""
    import logging

    from sqlalchemy import text

    db_engine = db_engine if db_engine is not None else engine
    if db_engine is None:
        return False
    try:
        async with db_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # noqa: BLE001 - startup must not fail on this
        logging.getLogger(__name__).warning("Database warm-up failed: %s", exc)
        return False
