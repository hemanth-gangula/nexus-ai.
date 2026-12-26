import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.profiling.profiler import profile_dataset
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.profiling import DatasetProfileOut
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.ingestion.loading import load_dataset_frame

router = APIRouter(prefix="/profiling", tags=["profiling"])


@router.get("/datasets/{dataset_id}", response_model=DatasetProfileOut)
async def profile_dataset_endpoint(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)

    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    # The quality profile describes the uploaded file, flagged rows included:
    # that's where duplicates and empty rows show up and lower the score.
    df = load_dataset_frame(dataset, raw=True)
    inferred_types = {c.name: c.inferred_type for c in dataset.columns}

    result = profile_dataset(df, inferred_types)
    return DatasetProfileOut(dataset_id=str(dataset.id), **result)
