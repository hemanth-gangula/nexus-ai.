from contextlib import asynccontextmanager

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIASGIMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import DatabaseNotConfiguredError
from app.core.logging_config import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.security.rate_limit import limiter

settings = get_settings()
configure_logging(json_output=settings.is_production, level=settings.log_level)
logger = logging.getLogger("nexus.app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Both models are lru_cache'd, so the slow on-disk load otherwise
    # happens lazily on whichever request is unlucky enough to be first -
    # observed in testing as the first real /rag/documents/upload call
    # occasionally exceeding a 15s UI-side timeout while sentence-transformers
    # loaded from disk. Warming them here moves that one-time cost into
    # startup, where it's already budgeted for (see webServer timeout in
    # playwright.config.ts).
    if settings.warm_up_on_start:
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

    from app.alerts.scheduler import AlertScheduler

    from app.ai_eval.scheduler import EvalScheduler
    from app.reporting.scheduler import ReportScheduler
    from app.retention.scheduler import RetentionScheduler

    scheduler = AlertScheduler(settings.alert_check_interval_seconds)
    scheduler.start()
    retention = RetentionScheduler(settings.retention_check_interval_seconds)
    retention.start()
    reports = ReportScheduler(settings.report_schedule_check_interval_seconds)
    reports.start()
    evals = EvalScheduler(settings.eval_schedule_check_interval_seconds)
    evals.start()
    try:
        yield
    finally:
        await scheduler.stop()
        await retention.stop()
        await reports.stop()
        await evals.stop()


app = FastAPI(
    title="NEXUS AI",
    description="Enterprise Autonomous Business Intelligence & AI Operations Platform",
    version="0.1.0",
    # The interactive docs describe every endpoint; keep them off the public
    # internet in production.
    docs_url=None if settings.is_production else "/api/docs",
    openapi_url=None if settings.is_production else "/api/openapi.json",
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
    # Content-Disposition: downloads keep the file name the server gives them.
    expose_headers=["X-Request-ID", "Content-Disposition"],
)
# Added last, so it runs first: every response (CORS preflights and 429s
# included) gets a request ID and the security headers.
app.add_middleware(RequestContextMiddleware, hsts=settings.is_production)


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


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Log the full error server-side; give the client only an ID to quote,
    # never a stack trace or internal message.
    request_id = getattr(request.state, "request_id", None)
    logger.exception("Unhandled error on %s %s", request.method, request.url.path, extra={"request_id": request_id})
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong on our side. Please try again.", "request_id": request_id},
        headers={"X-Request-ID": request_id} if request_id else None,
    )


app.include_router(api_router, prefix=settings.api_v1_prefix)
