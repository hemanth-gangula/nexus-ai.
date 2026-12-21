import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.groq_client import ChatClient, get_chat_client
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.ai import AskRequest, AskResponseOut
from app.services.ai_service import AiService
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.security.rate_limit import AI_LIMIT, limiter

router = APIRouter(prefix="/ai", tags=["ai"])


def _get_chat_client_dependency() -> ChatClient | None:
    return get_chat_client()


@router.post("/datasets/{dataset_id}/ask", response_model=AskResponseOut)
@limiter.limit(AI_LIMIT)  # each call spends real Groq quota
async def ask_dataset(
    request: Request,
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: AskRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)

    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    df = (
        pd.read_csv(dataset.storage_path)
        if dataset.source_type.value == "csv"
        else pd.read_excel(dataset.storage_path)
    )
    columns = [{"name": c.name, "inferred_type": c.inferred_type} for c in dataset.columns]

    service = AiService(chat_client)
    result = service.ask(df, columns, body.question)
    return AskResponseOut(**result)
