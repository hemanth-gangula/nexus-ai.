import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.context import AgentContext
from app.agents.graph import run_agent_graph
from app.ai.groq_client import ChatClient, get_chat_client
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.agents import AgentAskRequest, AgentAskResponseOut
from app.services.rag_service import RagService

router = APIRouter(prefix="/agents", tags=["agents"])


def _require_membership(current_user: User, organization_id: uuid.UUID):
    if not any(m.organization_id == organization_id for m in current_user.memberships):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a member of this organization"
        )


def _get_chat_client_dependency() -> ChatClient | None:
    return get_chat_client()


@router.post("/ask", response_model=AgentAskResponseOut)
async def ask_agents(
    organization_id: uuid.UUID,
    body: AgentAskRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
):
    _require_membership(current_user, organization_id)

    df: pd.DataFrame | None = None
    columns: list[dict] = []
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

    rag_service = RagService(session)

    async def document_search_fn(query: str) -> dict:
        return await rag_service.search(organization_id, query, top_k=3)

    context = AgentContext(df=df, columns=columns, chat_client=chat_client, document_search_fn=document_search_fn)
    result = await run_agent_graph(context, body.question, str(organization_id), body.dataset_id)
    return AgentAskResponseOut(**result)
