from fastapi import APIRouter

from app.api.v1.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)

# Additional routers (auth, organizations, datasets, ingestion, etl, profiling,
# analytics, ml, ai, agents, rag, automation, reporting, notifications, audit)
# are registered here as each module is implemented. See MASTER_PROGRESS.md
# for current status — do not assume a router exists just because its module
# folder exists under app/.
