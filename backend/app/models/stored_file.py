from datetime import datetime

from sqlalchemy import DateTime, Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class StoredFile(Base):
    """A copy of an uploaded or generated file (dataset, document, report),
    kept in the database when FILE_STORE=database. Hosts whose disk is wiped
    on every restart (Render's free plan) lose the files on disk; the app
    restores them from here the next time they are read.

    `path` is the file's path under the uploads folder, such as
    "<organization id>/<dataset id>/sales.csv"."""

    __tablename__ = "stored_files"

    path: Mapped[str] = mapped_column(String(1024), primary_key=True)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
