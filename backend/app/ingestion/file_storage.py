"""Where uploaded and generated files live.

Files are written to disk under UPLOAD_STORAGE_PATH and read from there.
With FILE_STORE=database a copy of each file is also kept in the
`stored_files` table, in the same transaction as the row that points to it,
and a file missing from disk (a host that wipes its disk on restart, such as
Render's free plan) is restored from that copy the next time it is read.
"""

import logging
import uuid
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.stored_file import StoredFile

settings = get_settings()
logger = logging.getLogger("nexus.files")


def save_upload(organization_id: uuid.UUID, dataset_id: uuid.UUID, filename: str, raw_bytes: bytes) -> str:
    """Persists the raw uploaded file to disk under a per-org/per-dataset
    path and returns the path actually written, so it can be stored as
    Dataset.storage_path and re-opened later by analytics/ETL modules."""
    directory = Path(settings.upload_storage_path) / str(organization_id) / str(dataset_id)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / filename
    destination.write_bytes(raw_bytes)
    return str(destination)


def keeps_copies() -> bool:
    return settings.file_store == "database"


def storage_key(path: str) -> str | None:
    """The file's path under the uploads folder ("org/id/name"), or None for a
    path outside it."""
    if not path:
        return None
    root = Path(settings.upload_storage_path).resolve()
    try:
        return Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        return None


async def store_upload(
    session: AsyncSession, organization_id: uuid.UUID, owner_id: uuid.UUID, filename: str, raw_bytes: bytes
) -> str:
    """save_upload, plus the database copy when FILE_STORE=database. The copy
    is added to `session`, so it commits (or rolls back) with its owner."""
    path = save_upload(organization_id, owner_id, filename, raw_bytes)
    key = storage_key(path)
    if keeps_copies() and key:
        await session.merge(StoredFile(path=key, size=len(raw_bytes), content=raw_bytes))
    return path


async def forget_copies(session: AsyncSession, paths: list[str]) -> None:
    """Deletes the database copies of these files (part of `session`)."""
    keys = [k for k in (storage_key(p) for p in paths) if k]
    if keys:
        await session.execute(delete(StoredFile).where(StoredFile.path.in_(keys)))


@lru_cache
def _sync_engine():
    # Reads happen in plain (non-async) code, such as loading a DataFrame, so
    # restoring uses a small synchronous connection of its own.
    return create_engine(settings.database_url_sync, pool_pre_ping=True, pool_size=1, max_overflow=1)


def _fetch_copy(key: str) -> bytes | None:
    with _sync_engine().connect() as connection:
        return connection.execute(select(StoredFile.content).where(StoredFile.path == key)).scalar_one_or_none()


def ensure_local(path: str) -> None:
    """Makes sure the file is on disk, restoring it from its database copy
    when FILE_STORE=database and it's missing. Otherwise does nothing, and the
    caller's own read reports the missing file as before."""
    if not path or Path(path).exists() or not keeps_copies():
        return
    key = storage_key(path)
    if key is None:
        return
    content = _fetch_copy(key)
    if content is None:
        logger.warning("No stored copy of missing file %s", key)
        return
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".restoring")
    temporary.write_bytes(content)
    temporary.replace(destination)  # never leave a half-written file behind
    logger.info("Restored %s from the database (%d bytes)", key, len(content))
