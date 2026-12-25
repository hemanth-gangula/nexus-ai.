from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Bumped to sign the user out everywhere (password change, "sign out of
    # all devices"): access tokens carry it and stop validating once it moves.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")

    # Not a column. Set for a request authenticated with an organization API
    # key (app/api/deps.py); `get_membership` then limits what it can reach.
    api_key_scope = None
