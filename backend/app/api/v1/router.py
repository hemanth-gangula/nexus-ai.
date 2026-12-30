from fastapi import APIRouter

from app.api.v1.agents import router as agents_router
from app.api.v1.api_keys import router as api_keys_router
from app.api.v1.ai import router as ai_router
from app.api.v1.ai_observability import router as ai_observability_router
from app.api.v1.alerts import router as alerts_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.automation import router as automation_router
from app.api.v1.auth import router as auth_router
from app.api.v1.chat import router as chat_router
from app.api.v1.dashboards import router as dashboards_router
from app.api.v1.etl import router as etl_router
from app.api.v1.health import router as health_router
from app.api.v1.ingestion import router as ingestion_router
from app.api.v1.ml import router as ml_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.organizations import invitations_router
from app.api.v1.organizations import router as organizations_router
from app.api.v1.overview import router as overview_router
from app.api.v1.profiling import router as profiling_router
from app.api.v1.rag import router as rag_router
from app.api.v1.remote_import import router as remote_import_router
from app.api.v1.reports import router as reports_router
from app.api.v1.report_schedules import router as report_schedules_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(chat_router)
api_router.include_router(organizations_router)
api_router.include_router(api_keys_router)
api_router.include_router(invitations_router)
api_router.include_router(ingestion_router)
api_router.include_router(remote_import_router)
api_router.include_router(etl_router)
api_router.include_router(profiling_router)
api_router.include_router(analytics_router)
api_router.include_router(dashboards_router)
api_router.include_router(ml_router)
api_router.include_router(ai_router)
api_router.include_router(rag_router)
api_router.include_router(agents_router)
api_router.include_router(ai_observability_router)
api_router.include_router(automation_router)
api_router.include_router(reports_router)
api_router.include_router(report_schedules_router)
api_router.include_router(alerts_router)
api_router.include_router(overview_router)
api_router.include_router(notifications_router)

# Additional routers (auth, organizations, datasets, ingestion, etl, profiling,
# analytics, ml, ai, agents, rag, automation, reporting, notifications, audit)
# are registered here as each module is implemented. See MASTER_PROGRESS.md
# for current status — do not assume a router exists just because its module
# folder exists under app/.
