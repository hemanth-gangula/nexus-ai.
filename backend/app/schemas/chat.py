import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.ingestion import DatasetOut


class ChatSendRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None


class ChatMessageOut(BaseModel):
    id: uuid.UUID
    role: str
    kind: str
    content: str
    data: dict[str, Any]
    status: str | None
    interaction_id: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatConversationOut(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChatSendResponse(BaseModel):
    conversation: ChatConversationOut
    messages: list[ChatMessageOut]


class ChatApplyResponse(BaseModel):
    message: ChatMessageOut
    dataset: DatasetOut


class ChatSuggestionOut(BaseModel):
    text: str
    hint: str | None
    kind: str
