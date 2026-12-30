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


class DuplicateDatasetOut(BaseModel):
    """A dataset already made from the same file."""

    id: uuid.UUID
    name: str
    sheet_name: str | None
    row_count: int
    created_at: datetime
    uploaded_by: str | None


class DuplicateCheckRequest(BaseModel):
    organization_id: uuid.UUID
    sha256: str = Field(..., pattern=r"^[0-9a-fA-F]{64}$")
    # The file's size in bytes, so older uploads of that size can be fingerprinted.
    size: int | None = Field(default=None, ge=0)
    sheet_name: str | None = Field(default=None, max_length=255)


class ImportResultOut(BaseModel):
    dataset: DatasetOut | None
    import_record: ImportRecordOut
    error_report: list[dict]
    # Other datasets made from the same file (and sheet), newest first.
    duplicates: list[DuplicateDatasetOut] = []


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
    saved_analyses: int
    transformations: int
    derived_datasets: list[DerivedDatasetOut]
    # Whether the person asking may delete it: an admin, or the analyst who uploaded it.
    can_delete: bool


class PostgresConnectionIn(BaseModel):
    """A connection string, or the separate fields (which fill in what the
    string leaves out). Used for one request; never stored."""

    connection_url: str | None = Field(default=None, max_length=2000)
    host: str | None = Field(default=None, max_length=255)
    port: int | None = None
    database: str | None = Field(default=None, max_length=255)
    username: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, max_length=1000)
    sslmode: str | None = Field(default=None, max_length=20)


class DatabaseImportRequest(BaseModel):
    organization_id: uuid.UUID
    connection: PostgresConnectionIn
    query: str = Field(..., min_length=1, max_length=20000)
    dataset_name: str | None = Field(default=None, max_length=255)


class ApiImportRequest(BaseModel):
    organization_id: uuid.UUID
    url: str = Field(..., min_length=1, max_length=2000)
    header_name: str | None = Field(default=None, max_length=100)
    header_value: str | None = Field(default=None, max_length=4000)
    records_path: str | None = Field(default=None, max_length=255)
    dataset_name: str | None = Field(default=None, max_length=255)


class RemotePreviewOut(BaseModel):
    source: str
    columns: list[str]
    rows: list[dict]
    # Rows the import would bring in, when known (an API answer is read whole;
    # a database preview only reads its first rows).
    total_rows: int | None
