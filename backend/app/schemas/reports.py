import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.report import ReportFormat


class GenerateReportRequest(BaseModel):
    format: ReportFormat
    metric_column: str | None = None
    groupby_column: str | None = None
    date_column: str | None = None
    include_forecast: bool = False


class ReportOut(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    format: ReportFormat
    parameters: dict
    created_at: datetime

    model_config = {"from_attributes": True}
