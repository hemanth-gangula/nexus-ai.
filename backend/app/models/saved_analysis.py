import uuid

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class SavedAnalysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A named KPI or chart from the Analytics page. It keeps the settings,
    not the result: opening it runs it again, so it always shows the
    dataset's current values, and it can be run on another dataset that
    has the same columns."""

    __tablename__ = "saved_analyses"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    note: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # kpi | chart
    # The KPI request (metric_column, groupby_column, date_column) or the chart
    # request (chart_type, x, y, color, nbins, agg), exactly as the API takes it.
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
