import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.v1.analytics import analysis_out, may_edit_analysis
from app.core.database import get_db
from app.models.dashboard import Dashboard
from app.models.membership import OrgRole
from app.models.user import User
from app.schemas.dashboards import (
    AddTileRequest,
    CreateDashboardRequest,
    DashboardOut,
    DashboardSummaryOut,
    DashboardTileOut,
    ReorderTilesRequest,
    UpdateDashboardRequest,
    UpdateTileRequest,
)
from app.security.rbac import require_org_role, role_at_least
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.dashboard_service import DashboardInputError, DashboardService, DuplicateDashboardNameError
from app.services.saved_analysis_service import SavedAnalysisService

router = APIRouter(prefix="/dashboards", tags=["dashboards"])


def _may_edit(current_user: User, membership, dashboard: Dashboard) -> bool:
    """Whoever made it (still an analyst or above), or an admin."""
    if role_at_least(membership.role, OrgRole.ADMIN):
        return True
    return role_at_least(membership.role, OrgRole.ANALYST) and dashboard.created_by_user_id == current_user.id


def _summary(dashboard: Dashboard, user_name: str | None, tile_count: int, can_edit: bool) -> dict:
    return {
        "id": dashboard.id,
        "name": dashboard.name,
        "description": dashboard.description,
        "created_by_user_id": dashboard.created_by_user_id,
        "created_by_name": user_name,
        "created_at": dashboard.created_at,
        "updated_at": dashboard.updated_at,
        "tile_count": tile_count,
        "can_edit": can_edit,
    }


async def _full(session: AsyncSession, dashboard: Dashboard, current_user: User, membership) -> DashboardOut:
    tiles = await DashboardService(session).tiles(dashboard)
    counts = await SavedAnalysisService(session).dashboard_counts([a.id for _, a, _, _ in tiles])
    owner = await session.get(User, dashboard.created_by_user_id)
    return DashboardOut(
        **_summary(dashboard, owner.full_name if owner else None, len(tiles), _may_edit(current_user, membership, dashboard)),
        tiles=[
            DashboardTileOut(
                id=tile.id,
                position=tile.position,
                width=tile.width,
                analysis=analysis_out(
                    analysis, dataset_name, user_name, may_edit_analysis(current_user, membership, analysis),
                    counts.get(analysis.id, 0),
                ),
            )
            for tile, analysis, dataset_name, user_name in tiles
        ],
    )


async def _get(session: AsyncSession, dashboard_id: uuid.UUID, organization_id: uuid.UUID) -> Dashboard:
    dashboard = await DashboardService(session).get(dashboard_id, organization_id)
    if dashboard is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard not found")
    return dashboard


async def _get_editable(
    session: AsyncSession, dashboard_id: uuid.UUID, organization_id: uuid.UUID, current_user: User
) -> tuple[Dashboard, object]:
    membership = require_org_role(current_user, organization_id, OrgRole.ANALYST)
    dashboard = await _get(session, dashboard_id, organization_id)
    if not _may_edit(current_user, membership, dashboard):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the person who made this dashboard, or an admin, can change it",
        )
    return dashboard, membership


def _input_error(exc: Exception) -> HTTPException:
    if isinstance(exc, DuplicateDashboardNameError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


@router.get("", response_model=list[DashboardSummaryOut])
async def list_dashboards(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    rows = await DashboardService(session).list_for_org(organization_id)
    return [DashboardSummaryOut(**_summary(d, u, n, _may_edit(current_user, membership, d))) for d, u, n in rows]


@router.post("", response_model=DashboardOut, status_code=status.HTTP_201_CREATED)
async def create_dashboard(
    organization_id: uuid.UUID,
    body: CreateDashboardRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    membership = require_org_role(current_user, organization_id, OrgRole.ANALYST)
    try:
        dashboard = await DashboardService(session).create(organization_id, current_user.id, body.name, body.description)
    except (DashboardInputError, DuplicateDashboardNameError) as exc:
        raise _input_error(exc) from exc
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.DASHBOARD_CREATED, current_user, "dashboard", dashboard.id, {"name": dashboard.name}, meta
    )
    return await _full(session, dashboard, current_user, membership)


@router.get("/{dashboard_id}", response_model=DashboardOut)
async def get_dashboard(
    dashboard_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    return await _full(session, await _get(session, dashboard_id, organization_id), current_user, membership)


@router.patch("/{dashboard_id}", response_model=DashboardOut)
async def update_dashboard(
    dashboard_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: UpdateDashboardRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    dashboard, membership = await _get_editable(session, dashboard_id, organization_id, current_user)
    old = {"name": dashboard.name, "description": dashboard.description}
    try:
        dashboard = await DashboardService(session).update(dashboard, body.name, body.description)
    except (DashboardInputError, DuplicateDashboardNameError) as exc:
        raise _input_error(exc) from exc
    changes = {k: {"from": v, "to": getattr(dashboard, k)} for k, v in old.items() if getattr(dashboard, k) != v}
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.DASHBOARD_UPDATED, current_user, "dashboard", dashboard.id, changes, meta
    )
    return await _full(session, dashboard, current_user, membership)


@router.delete("/{dashboard_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_dashboard(
    dashboard_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    dashboard, _ = await _get_editable(session, dashboard_id, organization_id, current_user)
    name = dashboard.name
    await DashboardService(session).delete(dashboard)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.DASHBOARD_DELETED, current_user, "dashboard", dashboard_id, {"name": name}, meta
    )


@router.post("/{dashboard_id}/tiles", response_model=DashboardOut, status_code=status.HTTP_201_CREATED)
async def add_tile(
    dashboard_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: AddTileRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Adds a saved analysis (from any dataset in the organization) at the end."""
    dashboard, membership = await _get_editable(session, dashboard_id, organization_id, current_user)
    try:
        await DashboardService(session).add_tile(dashboard, body.saved_analysis_id, body.width)
    except DashboardInputError as exc:
        raise _input_error(exc) from exc
    await session.commit()
    return await _full(session, dashboard, current_user, membership)


@router.patch("/{dashboard_id}/tiles/{tile_id}", response_model=DashboardOut)
async def update_tile(
    dashboard_id: uuid.UUID,
    tile_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: UpdateTileRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    dashboard, membership = await _get_editable(session, dashboard_id, organization_id, current_user)
    service = DashboardService(session)
    tile = await service.get_tile(dashboard, tile_id)
    if tile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tile not found")
    tile.width = body.width
    await service.touch(dashboard)
    await session.commit()
    return await _full(session, dashboard, current_user, membership)


@router.delete("/{dashboard_id}/tiles/{tile_id}", response_model=DashboardOut)
async def remove_tile(
    dashboard_id: uuid.UUID,
    tile_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Takes the tile off the dashboard; the saved analysis itself stays."""
    dashboard, membership = await _get_editable(session, dashboard_id, organization_id, current_user)
    service = DashboardService(session)
    tile = await service.get_tile(dashboard, tile_id)
    if tile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tile not found")
    await service.remove_tile(dashboard, tile)
    await session.commit()
    return await _full(session, dashboard, current_user, membership)


@router.put("/{dashboard_id}/tiles/order", response_model=DashboardOut)
async def reorder_tiles(
    dashboard_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ReorderTilesRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    dashboard, membership = await _get_editable(session, dashboard_id, organization_id, current_user)
    try:
        await DashboardService(session).reorder(dashboard, body.tile_ids)
    except DashboardInputError as exc:
        raise _input_error(exc) from exc
    await session.commit()
    return await _full(session, dashboard, current_user, membership)
