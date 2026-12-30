"""Saved analyses: named KPIs and charts from the Analytics page.

Only the settings are kept. Opening one runs it again, so it shows the
dataset's current values, and one saved on a monthly upload can be run on
next month's upload when that has the same columns."""

import uuid

import pandas as pd
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.analytics.charts import InvalidChartRequestError, UnsupportedChartTypeError, build_chart
from app.analytics.kpi import InvalidMetricColumnError, compute_kpi
from app.models.dashboard import DashboardTile
from app.models.dataset import Dataset
from app.models.saved_analysis import SavedAnalysis
from app.models.user import User
from app.schemas.analytics import ChartRequest, KpiRequest

NUMBER_TYPES = {"integer", "float"}
SUMMARISED_CHARTS = {"bar", "line", "pie"}


class AnalysisInputError(ValueError):
    """The settings are malformed, or don't work on this dataset."""


class DuplicateAnalysisNameError(ValueError):
    pass


def clean_settings(kind: str, settings: dict) -> dict:
    """Validates the settings against the request the API takes for that kind
    and keeps only the fields that are set."""
    model = KpiRequest if kind == "kpi" else ChartRequest
    try:
        parsed = model.model_validate(settings)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors(include_url=False))
        raise AnalysisInputError(f"These settings aren't valid for a {kind}: {problems}") from exc
    return parsed.model_dump(exclude_none=True)


def columns_used(kind: str, settings: dict) -> list[tuple[str, bool]]:
    """(column, must be a number) for every column the analysis reads."""
    if kind == "kpi":
        cols = [(settings["metric_column"], True)]
        cols += [(settings[k], False) for k in ("groupby_column", "date_column") if settings.get(k)]
        return cols
    chart_type = settings.get("chart_type")
    x, y, color = settings.get("x"), settings.get("y"), settings.get("color")
    numeric_y = chart_type in {"scatter", "box"} or (chart_type in SUMMARISED_CHARTS and settings.get("agg") != "count")
    cols: list[tuple[str, bool]] = []
    if x:
        cols.append((x, chart_type == "scatter"))
    if y:
        cols.append((y, numeric_y))
    if color:
        cols.append((color, False))
    return cols


def fit_problem(kind: str, settings: dict, dataset: Dataset) -> str | None:
    """Why the analysis can't run on this dataset, judged from its columns
    alone (no data is read), or None if it fits."""
    types = {c.name: c.inferred_type for c in dataset.columns}
    if kind == "chart" and settings.get("chart_type") == "correlation_heatmap":
        return None if sum(t in NUMBER_TYPES for t in types.values()) >= 2 else "it needs two number columns"
    for name, needs_number in columns_used(kind, settings):
        if name not in types:
            return f"it has no '{name}' column"
        if needs_number and types[name] not in NUMBER_TYPES:
            return f"'{name}' isn't a number column"
    return None


def run_analysis(kind: str, df: pd.DataFrame, settings: dict) -> None:
    """Runs the analysis the same way the KPI and chart endpoints do, to
    prove it works before it's saved. Raises AnalysisInputError if not."""
    try:
        if kind == "kpi":
            compute_kpi(df, settings["metric_column"], settings.get("groupby_column"), settings.get("date_column"))
        else:
            build_chart(
                df,
                settings["chart_type"],
                x=settings.get("x"),
                y=settings.get("y"),
                color=settings.get("color"),
                nbins=settings.get("nbins"),
                agg=settings.get("agg"),
            )
    except (InvalidMetricColumnError, InvalidChartRequestError, UnsupportedChartTypeError) as exc:
        raise AnalysisInputError(str(exc)) from exc


class SavedAnalysisService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def _name_taken(self, dataset_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None) -> bool:
        stmt = select(func.count()).select_from(SavedAnalysis).where(
            SavedAnalysis.dataset_id == dataset_id, func.lower(SavedAnalysis.name) == name.strip().lower()
        )
        if exclude_id is not None:
            stmt = stmt.where(SavedAnalysis.id != exclude_id)
        return int((await self.session.execute(stmt)).scalar_one()) > 0

    async def save(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        dataset: Dataset,
        df: pd.DataFrame,
        kind: str,
        settings: dict,
        name: str,
        note: str,
    ) -> SavedAnalysis:
        settings = clean_settings(kind, settings)
        name = name.strip()
        if not name:
            raise AnalysisInputError("Give the analysis a name.")
        if await self._name_taken(dataset.id, name):
            raise DuplicateAnalysisNameError(f"This dataset already has an analysis called '{name}'.")
        # Plotly is synchronous and can be slow, so charts are tried off the event loop.
        await run_in_threadpool(run_analysis, kind, df, settings)
        analysis = SavedAnalysis(
            organization_id=organization_id,
            dataset_id=dataset.id,
            created_by_user_id=user_id,
            name=name,
            note=note.strip(),
            kind=kind,
            settings=settings,
        )
        self.session.add(analysis)
        await self.session.flush()
        await self.session.refresh(analysis)
        return analysis

    async def get(self, analysis_id: uuid.UUID, organization_id: uuid.UUID) -> SavedAnalysis | None:
        stmt = select(SavedAnalysis).where(
            SavedAnalysis.id == analysis_id, SavedAnalysis.organization_id == organization_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def rename(self, analysis: SavedAnalysis, name: str | None, note: str | None) -> SavedAnalysis:
        if name is not None:
            name = name.strip()
            if not name:
                raise AnalysisInputError("Give the analysis a name.")
            if await self._name_taken(analysis.dataset_id, name, exclude_id=analysis.id):
                raise DuplicateAnalysisNameError(f"This dataset already has an analysis called '{name}'.")
            analysis.name = name
        if note is not None:
            analysis.note = note.strip()
        await self.session.flush()
        await self.session.refresh(analysis)
        return analysis

    async def delete(self, analysis: SavedAnalysis) -> None:
        """Deletes it and its tiles on dashboards."""
        await self.session.execute(delete(DashboardTile).where(DashboardTile.saved_analysis_id == analysis.id))
        await self.session.delete(analysis)

    async def dashboard_counts(self, analysis_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """How many dashboards show each analysis."""
        if not analysis_ids:
            return {}
        rows = await self.session.execute(
            select(DashboardTile.saved_analysis_id, func.count(func.distinct(DashboardTile.dashboard_id)))
            .where(DashboardTile.saved_analysis_id.in_(analysis_ids))
            .group_by(DashboardTile.saved_analysis_id)
        )
        return {analysis_id: int(n) for analysis_id, n in rows.all()}

    async def all_for_org(self, organization_id: uuid.UUID) -> list[tuple[SavedAnalysis, str, str | None]]:
        """Every saved analysis in the organization, by dataset name, then name."""
        rows = await self.session.execute(
            select(SavedAnalysis, Dataset.name, User.full_name)
            .join(Dataset, Dataset.id == SavedAnalysis.dataset_id)
            .outerjoin(User, User.id == SavedAnalysis.created_by_user_id)
            .where(SavedAnalysis.organization_id == organization_id)
            .order_by(Dataset.name, SavedAnalysis.name)
        )
        return [tuple(r) for r in rows.all()]

    async def for_dataset(
        self, organization_id: uuid.UUID, dataset: Dataset
    ) -> tuple[list[tuple[SavedAnalysis, str, str | None]], list[tuple[SavedAnalysis, str, str | None]]]:
        """(saved on this dataset, saved on others that fit it), each as
        (analysis, dataset name, saved-by name), newest first."""
        rows = (
            await self.session.execute(
                select(SavedAnalysis, Dataset, User.full_name)
                .join(Dataset, Dataset.id == SavedAnalysis.dataset_id)
                .outerjoin(User, User.id == SavedAnalysis.created_by_user_id)
                .where(SavedAnalysis.organization_id == organization_id)
                .options(selectinload(Dataset.columns))
                .order_by(SavedAnalysis.created_at.desc(), SavedAnalysis.name)
            )
        ).all()
        own, others = [], []
        for analysis, source, user_name in rows:
            entry = (analysis, source.name, user_name)
            if analysis.dataset_id == dataset.id:
                own.append(entry)
            elif fit_problem(analysis.kind, analysis.settings, dataset) is None:
                others.append(entry)
        return own, others
