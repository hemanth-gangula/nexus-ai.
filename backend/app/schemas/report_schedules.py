import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.report import ReportFormat


class ReportScheduleCreate(BaseModel):
    dataset_id: uuid.UUID
    format: ReportFormat
    metric_column: str | None = None
    groupby_column: str | None = None
    date_column: str | None = None
    include_forecast: bool = False
    frequency: Literal["daily", "weekly", "monthly"]
    hour: int = Field(ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    timezone: str = Field(default="UTC", max_length=64)


class ReportScheduleUpdate(BaseModel):
    is_active: bool


class ReportScheduleOut(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str | None
    created_by_user_id: uuid.UUID
    created_by_email: str | None
    format: ReportFormat
    parameters: dict
    frequency: str
    weekday: int | None
    day_of_month: int | None
    hour: int
    minute: int
    timezone: str
    description: str
    is_active: bool
    next_run_at: datetime
    last_run_at: datetime | None
    last_status: str | None
    last_error: str | None
    last_report_id: uuid.UUID | None
    created_at: datetime
