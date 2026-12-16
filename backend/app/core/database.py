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
