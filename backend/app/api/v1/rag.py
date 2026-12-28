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
from app.rag import evaluation
from app.rag.answering import answer_from_excerpts
from app.rag.embeddings import embed_texts
from app.rag.reranker import rerank
from app.models.rag_evaluation import RagEvalCase, RagEvalRun
from sqlalchemy import func, select
from app.schemas.rag import (
    AskDocumentsRequest,
    AskDocumentsResponseOut,
    DocumentOut,
    EvalCaseCreate,
    EvalCaseOut,
    EvalRunOut,
    EvalRunRequest,
    EvalRunSummaryOut,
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
                organization_id, body.question, body.document_ids, body.top_k, use_reranker=True,
                balance_documents=True,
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


# Retrieval evaluation

MAX_EVAL_CASES = 200


async def _cases(session: AsyncSession, organization_id: uuid.UUID) -> list[RagEvalCase]:
    stmt = select(RagEvalCase).where(RagEvalCase.organization_id == organization_id).order_by(RagEvalCase.created_at)
    return list((await session.execute(stmt)).scalars())


def _case_out(case: RagEvalCase, chunks: list[dict]) -> EvalCaseOut:
    out = EvalCaseOut.model_validate(case)
    document_id = str(case.document_id) if case.document_id else None
    out.relevant_passages = len(evaluation.relevant_keys(chunks, case.expected_text, document_id))
    return out


@router.get("/evaluation/cases", response_model=list[EvalCaseOut])
async def list_eval_cases(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    chunks = await RagService(session).chunk_dicts(organization_id)
    return [_case_out(c, chunks) for c in await _cases(session, organization_id)]


@router.post("/evaluation/cases", response_model=EvalCaseOut, status_code=status.HTTP_201_CREATED)
async def create_eval_case(
    organization_id: uuid.UUID,
    body: EvalCaseCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """A test question with the text its answer passage contains. Refused
    when no passage contains that text, so every saved case can be scored."""
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    count = await session.scalar(select(func.count()).select_from(RagEvalCase).where(RagEvalCase.organization_id == organization_id))
    if count >= MAX_EVAL_CASES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"An organization can have at most {MAX_EVAL_CASES} test questions.")
    if body.document_id is not None and await DocumentRepository(session).get_by_id_for_org(body.document_id, organization_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    chunks = await RagService(session).chunk_dicts(organization_id, [body.document_id] if body.document_id else None)
    if not evaluation.relevant_keys(chunks, body.expected_text, str(body.document_id) if body.document_id else None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No passage in your documents contains that text. Copy a short phrase exactly as it appears in the document.",
        )
    case = RagEvalCase(
        organization_id=organization_id,
        created_by_user_id=current_user.id,
        question=body.question.strip(),
        expected_text=body.expected_text.strip(),
        document_id=body.document_id,
    )
    session.add(case)
    await session.commit()
    return _case_out(case, chunks)


@router.delete("/evaluation/cases/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_eval_case(
    case_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    case = await session.scalar(
        select(RagEvalCase).where(RagEvalCase.id == case_id, RagEvalCase.organization_id == organization_id)
    )
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test question not found")
    await session.delete(case)
    await session.commit()


@router.post("/evaluation/runs", response_model=EvalRunOut, status_code=status.HTTP_201_CREATED)
async def run_evaluation(
    organization_id: uuid.UUID,
    body: EvalRunRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Scores every retrieval strategy on the organization's test questions."""
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    cases = await _cases(session, organization_id)
    if not cases:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Add a test question first.")
    chunks = await RagService(session).chunk_dicts(organization_id)
    case_dicts = [
        {
            "id": str(c.id),
            "question": c.question,
            "expected_text": c.expected_text,
            "document_id": str(c.document_id) if c.document_id else None,
        }
        for c in cases
    ]
    # Embedding and reranking are CPU-bound: keep them off the event loop.
    result = await run_in_threadpool(evaluation.evaluate, case_dicts, chunks, body.k, embed_texts, rerank)
    if result["cases_scored"] == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="None of the test questions match a passage any more. Were their documents deleted?",
        )
    run = RagEvalRun(
        organization_id=organization_id,
        created_by_user_id=current_user.id,
        k=body.k,
        cases_scored=result["cases_scored"],
        cases_skipped=result["cases_skipped"],
        passages=len(chunks),
        summary=result["summary"],
        cases=result["cases"],
    )
    session.add(run)
    await session.commit()
    production = result["summary"][evaluation.PRODUCTION_MODE]
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.RAG_EVALUATION_RUN, current_user, "rag_eval_run", run.id,
        {"k": body.k, "cases_scored": run.cases_scored, "hit_rate": production["hit_rate"], "mrr": production["mrr"]},
        meta,
    )
    out = EvalRunOut.model_validate(run)
    out.modes = evaluation.MODES
    return out


@router.get("/evaluation/runs", response_model=list[EvalRunSummaryOut])
async def list_evaluation_runs(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    stmt = (
        select(RagEvalRun)
        .where(RagEvalRun.organization_id == organization_id)
        .order_by(RagEvalRun.created_at.desc())
        .limit(50)
    )
    return [EvalRunSummaryOut.model_validate(r) for r in (await session.execute(stmt)).scalars()]


@router.get("/evaluation/runs/{run_id}", response_model=EvalRunOut)
async def get_evaluation_run(
    run_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    run = await session.scalar(
        select(RagEvalRun).where(RagEvalRun.id == run_id, RagEvalRun.organization_id == organization_id)
    )
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found")
    out = EvalRunOut.model_validate(run)
    out.modes = evaluation.MODES
    return out

