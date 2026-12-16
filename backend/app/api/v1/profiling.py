import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.profiling.profiler import profile_dataset
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.profiling import DatasetProfileOut

router = APIRouter(prefix="/profiling", tags=["profiling"])


def _require_membership(current_user: User, organization_id: uuid.UUID):
    membership = next(
        (m for m in current_user.memberships if m.organization_id == organization_id), None
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a member of this organization"
        )


@router.get("/datasets/{dataset_id}", response_model=DatasetProfileOut)
async def profile_dataset_endpoint(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)

    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    df = (
        pd.read_csv(dataset.storage_path)
        if dataset.source_type.value == "csv"
        else pd.read_excel(dataset.storage_path)
    )
    inferred_types = {c.name: c.inferred_type for c in dataset.columns}

    result = profile_dataset(df, inferred_types)
    return DatasetProfileOut(dataset_id=str(dataset.id), **result)
