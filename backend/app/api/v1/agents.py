import time
import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.agents.context import AgentContext
from app.agents.followup import standalone_question
from app.agents.graph import run_agent_graph
from app.ai.groq_client import ChatClient, get_chat_client
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.agents import (
    AgentAskRequest,
    AgentAskResponseOut,
    AgentConversationDetailOut,
    AgentConversationOut,
    AgentTurnOut,
)
from app.services.agent_chat_service import AgentChatNotFound, AgentChatService
from app.services.rag_service import RagService
from app.models.membership import OrgRole
from app.security.rbac import require_org_role, role_at_least
from app.automation.catalog import WORKFLOWS
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.automation_service import AutomationService
from app.observability.checks import evaluate_agents
from app.observability.recording import record_failure, traced
from app.security.rate_limit import AI_LIMIT, limiter
from app.services.ai_observability_service import AIObservabilityService

router = APIRouter(prefix="/agents", tags=["agents"])


def _get_chat_client_dependency() -> ChatClient | None:
    return get_chat_client()


@router.post("/ask", response_model=AgentAskResponseOut)
@limiter.limit(AI_LIMIT)  # each call spends real Groq quota
async def ask_agents(
    request: Request,
    organization_id: uuid.UUID,
    body: AgentAskRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
    meta: RequestMeta = Depends(get_request_meta),
):
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)

    chats = AgentChatService(session)
    conversation = None
    if body.conversation_id:
        try:
            conversation = await chats.get(organization_id, current_user.id, body.conversation_id)
        except AgentChatNotFound:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat not found") from None
        # A saved chat's own turns are the history, not what the client sends.
        history = [
            {"question": t.question, "answer": t.response.get("final_answer") or ""}
            for t in conversation.turns
            if t.response.get("final_answer")
        ]
    else:
        history = [t.model_dump() for t in body.history]

    df: pd.DataFrame | None = None
    columns: list[dict] = []
    dataset_name: str | None = None
    if body.dataset_id:
        dataset = await DatasetRepository(session).get_by_id_for_org(uuid.UUID(body.dataset_id), organization_id)
        if dataset is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
        df = (
            pd.read_csv(dataset.storage_path)
            if dataset.source_type.value == "csv"
            else pd.read_excel(dataset.storage_path)
        )
        columns = [{"name": c.name, "inferred_type": c.inferred_type} for c in dataset.columns]
        dataset_name = dataset.name

    rag_service = RagService(session)

    async def document_search_fn(query: str) -> dict:
        return await rag_service.search(organization_id, query, top_k=3)

    async def request_workflow_fn(workflow_name: str, payload: dict) -> dict:
        # Same as "Request run" on the Automation page: recorded as pending
        # approval, nothing is sent to n8n.
        workflow = WORKFLOWS[workflow_name]
        execution = await AutomationService(session, poster=None).trigger_outbound(
            organization_id, current_user.id, workflow.name, workflow.path, payload, approved=False
        )
        await AuditService(session).record_and_commit(
            organization_id, AuditAction.WORKFLOW_TRIGGER_REQUESTED, current_user, "workflow_execution", execution.id,
            {"workflow_name": workflow.name, "status": execution.status.value, "requested_by": "ai_agents"}, meta,
        )
        return {"execution_id": str(execution.id)}

    client, trace = traced(chat_client)
    context = AgentContext(
        df=df,
        columns=columns,
        chat_client=client,
        document_search_fn=document_search_fn,
        # Requesting a run needs analyst access, as on the Automation page.
        request_workflow_fn=request_workflow_fn if role_at_least(membership.role, OrgRole.ANALYST) else None,
    )
    obs = AIObservabilityService(session)
    dataset_uuid = uuid.UUID(body.dataset_id) if body.dataset_id else None
    started = time.perf_counter()
    question = body.question
    try:
        question = await run_in_threadpool(standalone_question, client, history, body.question)
        result = await run_agent_graph(context, question, str(organization_id), body.dataset_id)
    except Exception as exc:
        http_error = await record_failure(
            obs, exc, organization_id=organization_id, user_id=current_user.id, kind="agents",
            dataset_id=dataset_uuid, question=question, trace=trace,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        if http_error is not None:
            raise http_error from exc
        raise
    latency_ms = int((time.perf_counter() - started) * 1000)

    checks, grounding = evaluate_agents(result, question)
    sql_result = result.get("sql_analyst_result") or {}
    interaction = await obs.record_interaction(
        organization_id=organization_id,
        user_id=current_user.id,
        kind="agents",
        dataset_id=dataset_uuid,
        question=question,
        outcome="blocked" if result.get("blocked") else "answered",
        trace=trace,
        total_latency_ms=latency_ms,
        answer=result.get("final_answer"),
        generated_sql=sql_result.get("validated_sql") or sql_result.get("generated_sql"),
        checks=checks,
        grounding=grounding,
    )
    response = AgentAskResponseOut(
        **result,
        resolved_question=question if question != body.question else None,
        interaction_id=interaction.id,
        checks=checks,
        grounding=grounding,
    )
    if conversation is not None or body.save:
        if conversation is None:
            conversation = await chats.create(organization_id, current_user.id, body.question)
        await chats.add_turn(
            conversation,
            question=body.question,
            dataset_id=dataset_uuid,
            dataset_name=dataset_name,
            response=response.model_dump(mode="json", exclude={"conversation_id"}),
            interaction_id=interaction.id,
        )
        response.conversation_id = conversation.id
    return response


def _conversation_out(conversation, turn_count: int) -> AgentConversationOut:
    return AgentConversationOut(
        id=conversation.id,
        title=conversation.title,
        turn_count=turn_count,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.get("/conversations", response_model=list[AgentConversationOut])
async def list_conversations(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Your saved agent chats in this organization, most recent first (up to 100)."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    rows = await AgentChatService(session).list_for_user(organization_id, current_user.id)
    return [_conversation_out(conv, count) for conv, count in rows]


@router.get("/conversations/{conversation_id}", response_model=AgentConversationDetailOut)
async def get_conversation(
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    try:
        conv = await AgentChatService(session).get(organization_id, current_user.id, conversation_id)
    except AgentChatNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat not found") from None
    return AgentConversationDetailOut(
        **_conversation_out(conv, len(conv.turns)).model_dump(),
        turns=[
            AgentTurnOut(
                id=t.id,
                question=t.question,
                dataset_id=t.dataset_id,
                dataset_name=t.dataset_name,
                created_at=t.created_at,
                result=AgentAskResponseOut(**t.response, conversation_id=conv.id),
            )
            for t in conv.turns
        ],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    chats = AgentChatService(session)
    try:
        conv = await chats.get(organization_id, current_user.id, conversation_id)
    except AgentChatNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat not found") from None
    await chats.delete(conv)
