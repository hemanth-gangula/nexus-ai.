from fastapi import APIRouter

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
