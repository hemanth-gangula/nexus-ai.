import uuid
from datetime import datetime

from pydantic import BaseModel, Field, computed_field

from app.ingestion.problem_report import summarize_problems

from app.models.dataset import DatasetSourceType, DatasetStatus


class ColumnOut(BaseModel):
    name: str
    position: int
    inferred_type: str
    null_count: int
    unique_count: int
    sample_values: list[str]

    model_config = {"from_attributes": True}


class DatasetOut(BaseModel):
    id: uuid.UUID
    name: str
    source_type: DatasetSourceType
    original_filename: str
    sheet_name: str | None = None
    status: DatasetStatus
    row_count: int
    column_count: int
    created_at: datetime
    columns: list[ColumnOut] = []

    model_config = {"from_attributes": True}


class ExcelSheetOut(BaseModel):
    name: str
    rows: int
    columns: int
    column_names: list[str]


class ImportRecordOut(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID | None
    filename: str
    status: str
    total_rows: int
    valid_rows: int
    error_count: int
    message: str
    created_at: datetime
    # Read from the record to count problems; not sent (the download has the details).
    error_report: list[dict] | None = Field(default=None, exclude=True)

    @computed_field
    @property
    def problem_counts(self) -> dict[str, int]:
        """Flagged rows by kind: duplicate, empty, other (e.g. a file that couldn't be read)."""
        return summarize_problems(self.error_report)

    model_config = {"from_attributes": True}


class ImportResultOut(BaseModel):
    dataset: DatasetOut | None
    import_record: ImportRecordOut
    error_report: list[dict]


class DatasetPreviewOut(BaseModel):
    columns: list[str]
    rows: list[dict]
    total_rows: int
    previewed_rows: int


class DerivedDatasetOut(BaseModel):
    id: uuid.UUID
    name: str


class DatasetDeletionImpactOut(BaseModel):
    """What deleting a dataset takes with it, shown before confirming."""

    reports: int
    report_schedules: int
    alert_rules: int
    chats: int
    ml_models: int
    transformations: int
    derived_datasets: list[DerivedDatasetOut]
    # Whether the person asking may delete it: an admin, or the analyst who uploaded it.
    can_delete: bool
