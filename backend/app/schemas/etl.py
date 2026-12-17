import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.ingestion import DatasetOut


class TransformationStep(BaseModel):
    type: str
    params: dict[str, Any] = {}


class PreviewRequest(BaseModel):
    steps: list[TransformationStep]
    preview_rows: int = 20


class PreviewResponseOut(BaseModel):
    columns: list[str]
    rows: list[dict]
    row_count_before: int
    row_count_after: int
    step_summaries: list[str]


class ApplyRequest(BaseModel):
    steps: list[TransformationStep]
    new_dataset_name: str | None = None


class ApplyResponseOut(BaseModel):
    dataset: DatasetOut
    transformation_history_id: uuid.UUID
    step_summaries: list[str]


class TransformationHistoryOut(BaseModel):
    id: uuid.UUID
    source_dataset_id: uuid.UUID
    result_dataset_id: uuid.UUID
    steps: list[dict]
    step_summaries: list[str]
    row_count_before: int
    row_count_after: int
    created_at: datetime

    model_config = {"from_attributes": True}
