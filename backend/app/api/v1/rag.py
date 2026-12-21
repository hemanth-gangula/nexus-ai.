import time
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai.groq_client import ChatClient, get_chat_client

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.repositories.document_repository import DocumentRepository
from app.observability.checks import evaluate_rag
from app.observability.recording import record_failure, traced
from app.rag.answering import answer_from_excerpts
from app.schemas.rag import (
    AskDocumentsRequest,
    AskDocumentsResponseOut,
    DocumentOut,
    SearchRequest,
    SearchResponseOut,
)
from app.security.rate_limit import AI_LIMIT, limiter
from app.services.ai_observability_service import AIObservabilityService
from app.services.rag_service import RagService
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta

router = APIRouter(prefix="/rag", tags=["rag"])
settings = get_settings()


def _get_chat_client_dependency() -> ChatClient | None:
    return get_chat_client()


@router.post("/documents/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    organization_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)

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
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.DOCUMENT_UPLOADED, current_user, "document", document.id,
        {"filename": document.filename, "status": document.status.value, "chunks": document.chunk_count}, meta,
    )
    return DocumentOut.model_validate(document)


@router.get("/documents", response_model=list[DocumentOut])
async def list_documents(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    documents = await DocumentRepository(session).list_for_org(organization_id)
    return [DocumentOut.model_validate(d) for d in documents]


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    repo = DocumentRepository(session)
    document = await repo.get_by_id_for_org(document_id, organization_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    filename = document.filename
    await repo.delete(document)
    await session.commit()
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.DOCUMENT_DELETED, current_user, "document", document_id,
        {"filename": filename}, meta,
    )


@router.post("/search", response_model=SearchResponseOut)
async def search_documents(
    organization_id: uuid.UUID,
    body: SearchRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    service = RagService(session)
    result = await service.search(
        organization_id, body.query, body.document_ids, body.top_k, body.use_reranker
    )
    return SearchResponseOut(**result)


@router.post("/ask", response_model=AskDocumentsResponseOut)
@limiter.limit(AI_LIMIT)  # each call spends real Groq quota
async def ask_documents(
    request: Request,
    organization_id: uuid.UUID,
    body: AskDocumentsRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
):
    """Answers a question from the organization's documents, citing the
    excerpts it used. Retrieval is the same hybrid search + rerank as
    /rag/search; the answer is recorded for AI observability like the
    dataset assistant and the agents."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)

    client, trace = traced(chat_client)
    obs = AIObservabilityService(session)
    started = time.perf_counter()
    reranked = False
    try:
        excerpts: list[dict] = []
        if client is not None:  # don't spend time retrieving when we can't answer
            search = await RagService(session).search(
                organization_id, body.question, body.document_ids, body.top_k, use_reranker=True
            )
            excerpts, reranked = search["results"], search["reranked"]
        # Blocking LLM/HTTP work runs in a worker thread, off the event loop.
        result = await run_in_threadpool(answer_from_excerpts, client, body.question, excerpts)
    except Exception as exc:
        http_error = await record_failure(
            obs, exc, organization_id=organization_id, user_id=current_user.id, kind="rag",
            dataset_id=None, question=body.question, trace=trace,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        if http_error is not None:
            raise http_error from exc
        raise
    latency_ms = int((time.perf_counter() - started) * 1000)

    checks, grounding = evaluate_rag(result)
    interaction = await obs.record_interaction(
        organization_id=organization_id,
        user_id=current_user.id,
        kind="rag",
        dataset_id=None,
        question=body.question,
        outcome="blocked" if result["blocked"] else "no_documents" if result["no_excerpts"] else "answered",
        trace=trace,
        total_latency_ms=latency_ms,
        answer=result["answer"],
        checks=checks,
        grounding=grounding,
    )
    return AskDocumentsResponseOut(**result, reranked=reranked, interaction_id=interaction.id, checks=checks, grounding=grounding)
