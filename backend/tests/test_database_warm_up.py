import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.core.database import warm_up_database


@pytest.mark.asyncio
async def test_warm_up_opens_a_connection(tmp_path):
    # A queue pool, as the real Postgres engine uses (SQLite defaults to no pooling).
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'warm.db'}", poolclass=AsyncAdaptedQueuePool)
    try:
        assert await warm_up_database(engine) is True
        assert engine.pool.checkedin() == 1  # the connection stays pooled for the first request
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_warm_up_failure_does_not_raise():
    engine = create_async_engine("sqlite+aiosqlite:///C:/no/such/dir/x.db")
    try:
        assert await warm_up_database(engine) is False
    finally:
        await engine.dispose()
