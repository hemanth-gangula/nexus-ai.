import uuid
from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


def enum_values(enum_cls):
    """Pass as `values_callable` to every `sqlalchemy.Enum(SomeStrEnum)`
    column. Without it, SQLAlchemy persists a Python enum member's `.name`
    (e.g. "OWNER") by default - not its `.value` ("owner") - which silently
    diverges from any hand-written migration that defines the native
    Postgres enum type using lowercase `.value` labels (as every migration
    in this project does, matching the lowercase values used throughout
    the API/frontend). Always use this for str Enum columns."""
    return [e.value for e in enum_cls]
