"""Dataset chat: ask questions and make previewed changes in a conversation."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai.groq_client import ChatClient, get_chat_client
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.membership import OrgRole
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.chat import (
    ChatApplyResponse,
    ChatConversationOut,
    ChatMessageOut,
    ChatSendRequest,
    ChatSendResponse,
    ChatSuggestionOut,
)
from app.schemas.ingestion import DatasetOut
from app.security.rate_limit import AI_LIMIT, limiter
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.chat_service import (
    ChatActionError,
    ChatNotFound,
    DatasetChatService,
    build_suggestions,
    load_frame,
)

router = APIRouter(prefix="/chat", tags=["chat"])


def _get_chat_client_dependency() -> ChatClient | None:
    return get_chat_client()


async def _dataset_or_404(session: AsyncSession, dataset_id: uuid.UUID, organization_id: uuid.UUID):
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return dataset


def _not_found(exc: ChatNotFound) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/datasets/{dataset_id}/suggestions", response_model=list[ChatSuggestionOut])
async def suggestions(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset = await _dataset_or_404(session, dataset_id, organization_id)
    df = await run_in_threadpool(load_frame, dataset)
    return build_suggestions(dataset, df)


@router.get("/datasets/{dataset_id}/conversations", response_model=list[ChatConversationOut])
async def list_conversations(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    await _dataset_or_404(session, dataset_id, organization_id)
    return await DatasetChatService(session, None).list_conversations(organization_id, dataset_id, current_user)


@router.get("/conversations/{conversation_id}/messages", response_model=list[ChatMessageOut])
async def conversation_messages(
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    service = DatasetChatService(session, None)
    try:
        conversation = await service.get_conversation(organization_id, conversation_id, current_user)
    except ChatNotFound as exc:
        raise _not_found(exc) from exc
    return await service.messages(conversation)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    service = DatasetChatService(session, None)
    try:
        conversation = await service.get_conversation(organization_id, conversation_id, current_user)
    except ChatNotFound as exc:
        raise _not_found(exc) from exc
    await service.delete_conversation(conversation)


@router.post("/datasets/{dataset_id}/messages", response_model=ChatSendResponse)
@limiter.limit(AI_LIMIT)  # each message spends real Groq quota
async def send_message(
    request: Request,
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ChatSendRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
):
    """Answers a question, or proposes a change for the person to apply. Never changes data itself."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset = await _dataset_or_404(session, dataset_id, organization_id)
    service = DatasetChatService(session, chat_client)
    try:
        conversation, messages = await service.send(
            organization_id, dataset, current_user, body.message, body.conversation_id
        )
    except ChatNotFound as exc:
        raise _not_found(exc) from exc
    return ChatSendResponse(
        conversation=ChatConversationOut.model_validate(conversation),
        messages=[ChatMessageOut.model_validate(m) for m in messages],
    )


@router.post("/messages/{message_id}/apply", response_model=ChatApplyResponse)
async def apply_change(
    message_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Applies a proposed change as a new dataset; the original stays as it was."""
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    service = DatasetChatService(session, None)
    try:
        conversation, message = await service.get_message(organization_id, message_id, current_user)
    except ChatNotFound as exc:
        raise _not_found(exc) from exc
    dataset = await _dataset_or_404(session, conversation.dataset_id, organization_id)
    try:
        new_dataset, history = await service.apply(organization_id, dataset, message, current_user)
    except ChatActionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.TRANSFORMATION_APPLIED, current_user, "dataset", new_dataset.id,
        {
            "source_dataset_id": str(dataset.id),
            "steps": [s["type"] for s in message.data["steps"]],
            "rows_before": history.row_count_before,
            "rows_after": history.row_count_after,
            "via": "chat",
        }, meta,
    )
    await session.refresh(message)
    return ChatApplyResponse(message=ChatMessageOut.model_validate(message), dataset=DatasetOut.model_validate(new_dataset))


@router.post("/messages/{message_id}/cancel", response_model=ChatMessageOut)
async def cancel_change(
    message_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    service = DatasetChatService(session, None)
    try:
        _, message = await service.get_message(organization_id, message_id, current_user)
        await service.cancel(message)
    except ChatNotFound as exc:
        raise _not_found(exc) from exc
    except ChatActionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return message
