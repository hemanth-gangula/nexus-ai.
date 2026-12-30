import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.analytics import SavedAnalysisOut

TileWidth = Literal["half", "full"]


class CreateDashboardRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class UpdateDashboardRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class AddTileRequest(BaseModel):
    saved_analysis_id: uuid.UUID
    width: TileWidth = "half"


class UpdateTileRequest(BaseModel):
    width: TileWidth


class ReorderTilesRequest(BaseModel):
    # Every tile of the dashboard, in the new order.
    tile_ids: list[uuid.UUID]


class DashboardSummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    created_by_user_id: uuid.UUID
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
    tile_count: int
    # Whoever made it (still an analyst), or an admin, may change it.
    can_edit: bool


class DashboardTileOut(BaseModel):
    id: uuid.UUID
    position: int
    width: TileWidth
    analysis: SavedAnalysisOut


class DashboardOut(DashboardSummaryOut):
    tiles: list[DashboardTileOut]
