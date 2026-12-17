import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.repositories.document_repository import DocumentRepository
from app.schemas.rag import DocumentOut, SearchRequest, SearchResponseOut
from app.services.rag_service import RagService

router = APIRouter(prefix="/rag", tags=["rag"])
settings = get_settings()


def _require_membership(current_user: User, organization_id: uuid.UUID):
    if not any(m.organization_id == organization_id for m in current_user.memberships):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a member of this organization"
        )


@router.post("/documents/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    organization_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)

    raw_bytes = await file.read()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_size_mb}MB upload limit",
        )

    service = RagService(session)
    document = await service.ingest_document(
        organization_id, current_user.id, file.filename or "document", raw_bytes
    )
    return DocumentOut.model_validate(document)


@router.get("/documents", response_model=list[DocumentOut])
async def list_documents(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
    documents = await DocumentRepository(session).list_for_org(organization_id)
    return [DocumentOut.model_validate(d) for d in documents]


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
    repo = DocumentRepository(session)
    document = await repo.get_by_id_for_org(document_id, organization_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    await repo.delete(document)
    await session.commit()


@router.post("/search", response_model=SearchResponseOut)
async def search_documents(
    organization_id: uuid.UUID,
    body: SearchRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
    service = RagService(session)
    result = await service.search(
        organization_id, body.query, body.document_ids, body.top_k, body.use_reranker
    )
    return SearchResponseOut(**result)
