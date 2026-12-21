from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIASGIMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import DatabaseNotConfiguredError
from app.security.rate_limit import limiter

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

    # Same idea for Plotly's lazy imports: the first chart in a process took
    # 11-25s and blocked the event loop (BUG_FIX_LOG #20).
    from app.analytics.charts import warm_up_charts

    warm_up_charts()

    # And the first database connection (BUG_FIX_LOG #21).
    from app.core.database import warm_up_database

    await warm_up_database()
    yield


app = FastAPI(
    title="NEXUS AI",
    description="Enterprise Autonomous Business Intelligence & AI Operations Platform",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.state.limiter = limiter
# Applies the default per-user limit to every route; tighter per-endpoint
# limits are declared with @limiter.limit(...) on the route itself.
# The pure-ASGI variant on purpose: SlowAPIMiddleware is built on
# BaseHTTPMiddleware, which wedged a later request after the browser aborted
# earlier ones (found by the Playwright analytics test - BUG_FIX_LOG #16).
app.add_middleware(SlowAPIASGIMiddleware)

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


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": f"Too many requests - limit is {exc.detail}. Please wait a moment and try again."},
        headers={"Retry-After": "60"},
    )


app.include_router(api_router, prefix=settings.api_v1_prefix)
