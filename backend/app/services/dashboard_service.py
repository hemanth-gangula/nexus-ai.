"""Dashboards: pages of saved analyses, possibly from several datasets.

A tile only points at a saved analysis; the page runs each one live, so a
dashboard always shows current numbers."""

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dashboard import Dashboard, DashboardTile
from app.models.dataset import Dataset
from app.models.saved_analysis import SavedAnalysis
from app.models.user import User

MAX_TILES = 24


class DashboardInputError(ValueError):
    pass


class DuplicateDashboardNameError(ValueError):
    pass


class DashboardService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def _name_taken(self, organization_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None) -> bool:
        stmt = select(func.count()).select_from(Dashboard).where(
            Dashboard.organization_id == organization_id, func.lower(Dashboard.name) == name.lower()
        )
        if exclude_id is not None:
            stmt = stmt.where(Dashboard.id != exclude_id)
        return int((await self.session.execute(stmt)).scalar_one()) > 0

    async def _check_name(self, organization_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None) -> str:
        name = name.strip()
        if not name:
            raise DashboardInputError("Give the dashboard a name.")
        if await self._name_taken(organization_id, name, exclude_id):
            raise DuplicateDashboardNameError(f"There's already a dashboard called '{name}'.")
        return name

    async def create(self, organization_id: uuid.UUID, user_id: uuid.UUID, name: str, description: str) -> Dashboard:
        dashboard = Dashboard(
            organization_id=organization_id,
            created_by_user_id=user_id,
            name=await self._check_name(organization_id, name),
            description=description.strip(),
        )
        self.session.add(dashboard)
        await self.session.flush()
        await self.session.refresh(dashboard)
        return dashboard

    async def update(self, dashboard: Dashboard, name: str | None, description: str | None) -> Dashboard:
        if name is not None:
            dashboard.name = await self._check_name(dashboard.organization_id, name, exclude_id=dashboard.id)
        if description is not None:
            dashboard.description = description.strip()
        await self.touch(dashboard)
        return dashboard

    async def touch(self, dashboard: Dashboard) -> None:
        """Marks it as changed (tile changes count) and reloads it."""
        dashboard.updated_at = func.now()
        await self.session.flush()
        await self.session.refresh(dashboard)

    async def get(self, dashboard_id: uuid.UUID, organization_id: uuid.UUID) -> Dashboard | None:
        stmt = select(Dashboard).where(Dashboard.id == dashboard_id, Dashboard.organization_id == organization_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def delete(self, dashboard: Dashboard) -> None:
        await self.session.execute(delete(DashboardTile).where(DashboardTile.dashboard_id == dashboard.id))
        await self.session.delete(dashboard)

    async def list_for_org(self, organization_id: uuid.UUID) -> list[tuple[Dashboard, str | None, int]]:
        """(dashboard, made-by name, tile count), most recently changed first."""
        tiles = (
            select(DashboardTile.dashboard_id, func.count().label("n"))
            .group_by(DashboardTile.dashboard_id)
            .subquery()
        )
        rows = await self.session.execute(
            select(Dashboard, User.full_name, func.coalesce(tiles.c.n, 0))
            .outerjoin(User, User.id == Dashboard.created_by_user_id)
            .outerjoin(tiles, tiles.c.dashboard_id == Dashboard.id)
            .where(Dashboard.organization_id == organization_id)
            .order_by(Dashboard.updated_at.desc(), Dashboard.name)
        )
        return [(d, u, int(n)) for d, u, n in rows.all()]

    async def tiles(self, dashboard: Dashboard) -> list[tuple[DashboardTile, SavedAnalysis, str, str | None]]:
        """(tile, its analysis, the analysis's dataset name, saved-by name), in order."""
        rows = await self.session.execute(
            select(DashboardTile, SavedAnalysis, Dataset.name, User.full_name)
            .join(SavedAnalysis, SavedAnalysis.id == DashboardTile.saved_analysis_id)
            .join(Dataset, Dataset.id == SavedAnalysis.dataset_id)
            .outerjoin(User, User.id == SavedAnalysis.created_by_user_id)
            .where(DashboardTile.dashboard_id == dashboard.id)
            .order_by(DashboardTile.position, DashboardTile.created_at)
        )
        return [tuple(r) for r in rows.all()]

    async def _tile_rows(self, dashboard: Dashboard) -> list[DashboardTile]:
        rows = await self.session.execute(
            select(DashboardTile)
            .where(DashboardTile.dashboard_id == dashboard.id)
            .order_by(DashboardTile.position, DashboardTile.created_at)
        )
        return list(rows.scalars())

    async def add_tile(self, dashboard: Dashboard, analysis_id: uuid.UUID, width: str) -> DashboardTile:
        analysis = (
            await self.session.execute(
                select(SavedAnalysis).where(
                    SavedAnalysis.id == analysis_id, SavedAnalysis.organization_id == dashboard.organization_id
                )
            )
        ).scalar_one_or_none()
        if analysis is None:
            raise DashboardInputError("That saved analysis wasn't found.")
        existing = await self._tile_rows(dashboard)
        if any(t.saved_analysis_id == analysis_id for t in existing):
            raise DashboardInputError(f"'{analysis.name}' is already on this dashboard.")
        if len(existing) >= MAX_TILES:
            raise DashboardInputError(f"A dashboard can have at most {MAX_TILES} tiles.")
        tile = DashboardTile(
            dashboard_id=dashboard.id,
            saved_analysis_id=analysis_id,
            position=(max((t.position for t in existing), default=-1) + 1),
            width=width,
        )
        self.session.add(tile)
        await self.touch(dashboard)
        return tile

    async def get_tile(self, dashboard: Dashboard, tile_id: uuid.UUID) -> DashboardTile | None:
        stmt = select(DashboardTile).where(DashboardTile.id == tile_id, DashboardTile.dashboard_id == dashboard.id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def remove_tile(self, dashboard: Dashboard, tile: DashboardTile) -> None:
        await self.session.delete(tile)
        await self.session.flush()
        # Close the gap, so positions stay 0..n-1.
        for i, t in enumerate(await self._tile_rows(dashboard)):
            t.position = i
        await self.touch(dashboard)

    async def reorder(self, dashboard: Dashboard, tile_ids: list[uuid.UUID]) -> None:
        tiles = {t.id: t for t in await self._tile_rows(dashboard)}
        if len(tile_ids) != len(set(tile_ids)) or set(tile_ids) != set(tiles):
            raise DashboardInputError("Send every tile of this dashboard exactly once, in the new order.")
        for i, tile_id in enumerate(tile_ids):
            tiles[tile_id].position = i
        await self.touch(dashboard)
