import enum
import uuid

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin, enum_values


class DatasetSourceType(str, enum.Enum):
    CSV = "csv"
    EXCEL = "excel"
    POSTGRES = "postgres"
    API = "api"


class DatasetStatus(str, enum.Enum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Dataset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "datasets"
    __table_args__ = (Index("ix_datasets_org_content_sha256", "organization_id", "content_sha256"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[DatasetSourceType] = mapped_column(
        SAEnum(DatasetSourceType, values_callable=enum_values), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    # Excel only: the sheet the data was imported from (the stored file is the whole workbook).
    sheet_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # SHA-256 of the uploaded file (hex), to warn before the same file is uploaded
    # again. NULL for Clean / Transform results and for datasets from before it
    # existed (filled in on demand by IngestionService.find_duplicates).
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[DatasetStatus] = mapped_column(
        SAEnum(DatasetStatus, values_callable=enum_values), nullable=False, default=DatasetStatus.PROCESSING
    )
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    column_count: Mapped[int] = mapped_column(Integer, default=0)
    parent_dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id"), nullable=True, index=True
    )

    columns: Mapped[list["DatasetColumn"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan", order_by="DatasetColumn.position"
    )
    import_records: Mapped[list["ImportRecord"]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )


class DatasetColumn(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "dataset_columns"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    inferred_type: Mapped[str] = mapped_column(String(50), nullable=False)
    null_count: Mapped[int] = mapped_column(Integer, default=0)
    unique_count: Mapped[int] = mapped_column(Integer, default=0)
    sample_values: Mapped[list] = mapped_column(JSON, default=list)

    dataset: Mapped["Dataset"] = relationship(back_populates="columns")


class ImportRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per upload attempt - the audit trail required by the spec,
    kept even for failed imports so nothing is silently discarded."""

    __tablename__ = "import_records"

    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id"), nullable=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # success | failed | partial
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    error_report: Mapped[list] = mapped_column(JSON, default=list)
    message: Mapped[str] = mapped_column(Text, default="")

    dataset: Mapped["Dataset | None"] = relationship(back_populates="import_records")


class TransformationHistory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Records one applied ETL step. Transformations are never applied
    in place - `source_dataset_id` is the input, `result_dataset_id` is a
    brand-new Dataset row with its own file on disk, so the original is
    always preserved and the lineage is fully reconstructable."""

    __tablename__ = "transformation_history"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    source_dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id"), nullable=False, index=True
    )
    result_dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id"), nullable=False)
    applied_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    steps: Mapped[list] = mapped_column(JSON, default=list)
    step_summaries: Mapped[list] = mapped_column(JSON, default=list)
    row_count_before: Mapped[int] = mapped_column(Integer, default=0)
    row_count_after: Mapped[int] = mapped_column(Integer, default=0)
