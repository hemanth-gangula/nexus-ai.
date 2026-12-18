from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import DatabaseNotConfiguredError

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Both models are lru_cache'd, so the slow on-disk load otherwise
    # happens lazily on whichever request is unlucky enough to be first -
    # observed in testing as the first real /rag/documents/upload call
    # occasionally exceeding a 15s UI-side timeout while sentence-transformers
    # loaded from disk. Warming them here moves that one-time cost into
    # startup, where it's already budgeted for (see webServer timeout in
    # playwright.config.ts).
    from app.rag.embeddings import get_embedding_model
    from app.rag.reranker import get_reranker_model

    get_embedding_model()
    get_reranker_model()
    yield


app = FastAPI(
    title="NEXUS AI",
    description="Enterprise Autonomous Business Intelligence & AI Operations Platform",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DatabaseNotConfiguredError)
async def database_not_configured_handler(request: Request, exc: DatabaseNotConfiguredError):
    # Surface a clean, honest 503 instead of a raw 500 stack trace when a
    # DB-backed endpoint is hit before DATABASE_URL has been configured.
    return JSONResponse(
        status_code=503,
        content={"detail": str(exc), "blocked_reason": "database_not_configured"},
    )


app.include_router(api_router, prefix=settings.api_v1_prefix)
