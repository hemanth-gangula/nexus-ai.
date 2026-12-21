import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import get_settings
from app.security.rate_limit import limiter

router = APIRouter(tags=["health"])


@router.get("/health")
@limiter.exempt  # polled by Playwright/uptime checks - never throttle
async def health_check() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "app_env": settings.app_env,
        "database_configured": settings.database_configured,
        "groq_configured": settings.groq_configured,
    }


@router.get("/health/ready")
@limiter.exempt
async def readiness_check():
    """For load balancers: 200 only when the database answers within 5 seconds."""
    from app.core.database import engine

    if engine is None:
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "not_configured"})
    try:
        async with asyncio.timeout(5):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - any failure means "not ready"
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unreachable"})
    return {"status": "ready", "database": "ok"}
