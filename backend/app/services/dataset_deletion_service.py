"""Deleting a dataset: its file, and everything that only makes sense with it.

What goes with the dataset: its columns, reports (and their files), report
schedules, alert rules (and the alerts they raised), data chats, saved ML
models, saved analyses and its Clean / Transform history.

What stays, with the link to the dataset cleared: import history (the record
of the upload), logged AI questions (observability) and AI agent chats.

A dataset that other datasets were made from (Clean / Transform results) can't
be deleted until they are: they record it as their source.
"""

import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.file_storage import forget_copies
from app.core.config import get_settings
from app.models.agent_chat import AgentTurn
from app.models.ai_observability import AIInteraction
from app.models.alert import AlertEvent, AlertRule
from app.models.chat import ChatConversation, ChatMessage
from app.models.dashboard import DashboardTile
from app.models.dataset import Dataset, DatasetColumn, ImportRecord, TransformationHistory
from app.models.ml_model import MLModel
from app.models.report import Report
from app.models.report_schedule import ReportSchedule
from app.models.saved_analysis import SavedAnalysis


@dataclass
class DeletionImpact:
    reports: int = 0
    report_schedules: int = 0
    alert_rules: int = 0
    chats: int = 0
    ml_models: int = 0
    saved_analyses: int = 0
    transformations: int = 0
    # Datasets made from this one: while there are any, it can't be deleted.
    derived_datasets: list[dict] = field(default_factory=list)


class DatasetInUseError(Exception):
    def __init__(self, derived: list[dict]):
        names = ", ".join(d["name"] for d in derived)
        super().__init__(
            f"Other datasets were made from this one in Clean / Transform ({names}). Delete them first."
        )
        self.derived = derived


def _inside_uploads(path: Path) -> bool:
    root = Path(get_settings().upload_storage_path).resolve()
    try:
        return path.resolve().is_relative_to(root) and path.resolve() != root
    except OSError:
        return False


def _remove_folder_of(file_path: str) -> None:
    """Each dataset and report has a folder of its own under the uploads root."""
    if not file_path:
        return
    folder = Path(file_path).parent
    if _inside_uploads(folder):
        shutil.rmtree(folder, ignore_errors=True)


class DatasetDeletionService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def _count(self, model, *conditions) -> int:
        return int((await self.session.execute(select(func.count()).select_from(model).where(*conditions))).scalar_one())

    async def impact(self, dataset: Dataset) -> DeletionImpact:
        derived = (
            await self.session.execute(
                select(Dataset.id, Dataset.name).where(Dataset.parent_dataset_id == dataset.id).order_by(Dataset.created_at)
            )
        ).all()
        return DeletionImpact(
            reports=await self._count(Report, Report.dataset_id == dataset.id),
            report_schedules=await self._count(ReportSchedule, ReportSchedule.dataset_id == dataset.id),
            alert_rules=await self._count(AlertRule, AlertRule.dataset_id == dataset.id),
            chats=await self._count(ChatConversation, ChatConversation.dataset_id == dataset.id),
            ml_models=await self._count(MLModel, MLModel.dataset_id == dataset.id),
            saved_analyses=await self._count(SavedAnalysis, SavedAnalysis.dataset_id == dataset.id),
            transformations=await self._count(
                TransformationHistory,
                or_(TransformationHistory.source_dataset_id == dataset.id, TransformationHistory.result_dataset_id == dataset.id),
            ),
            derived_datasets=[{"id": str(i), "name": n} for i, n in derived],
        )

    async def delete(self, dataset: Dataset) -> DeletionImpact:
        """Deletes the dataset and what depends on it, and commits. Files are
        removed after the commit, so a failed delete never loses the data."""
        impact = await self.impact(dataset)
        if impact.derived_datasets:
            raise DatasetInUseError(impact.derived_datasets)

        ds_id: uuid.UUID = dataset.id
        report_paths = list(
            (await self.session.execute(select(Report.storage_path).where(Report.dataset_id == ds_id))).scalars()
        )
        dataset_path = dataset.storage_path
        s = self.session

        rule_ids = select(AlertRule.id).where(AlertRule.dataset_id == ds_id)
        await s.execute(delete(AlertEvent).where(AlertEvent.alert_rule_id.in_(rule_ids)))
        await s.execute(delete(AlertRule).where(AlertRule.dataset_id == ds_id))
        await s.execute(delete(ReportSchedule).where(ReportSchedule.dataset_id == ds_id))
        await s.execute(delete(Report).where(Report.dataset_id == ds_id))
        await forget_copies(s, [dataset_path, *report_paths])
        chat_ids = select(ChatConversation.id).where(ChatConversation.dataset_id == ds_id)
        await s.execute(delete(ChatMessage).where(ChatMessage.conversation_id.in_(chat_ids)))
        await s.execute(delete(ChatConversation).where(ChatConversation.dataset_id == ds_id))
        await s.execute(delete(MLModel).where(MLModel.dataset_id == ds_id))
        analysis_ids = select(SavedAnalysis.id).where(SavedAnalysis.dataset_id == ds_id)
        await s.execute(delete(DashboardTile).where(DashboardTile.saved_analysis_id.in_(analysis_ids)))
        await s.execute(delete(SavedAnalysis).where(SavedAnalysis.dataset_id == ds_id))
        await s.execute(
            delete(TransformationHistory).where(
                or_(TransformationHistory.source_dataset_id == ds_id, TransformationHistory.result_dataset_id == ds_id)
            )
        )
        # Kept as history, no longer pointing at the dataset.
        await s.execute(update(ImportRecord).where(ImportRecord.dataset_id == ds_id).values(dataset_id=None))
        await s.execute(update(AIInteraction).where(AIInteraction.dataset_id == ds_id).values(dataset_id=None))
        await s.execute(update(AgentTurn).where(AgentTurn.dataset_id == ds_id).values(dataset_id=None))
        await s.execute(delete(DatasetColumn).where(DatasetColumn.dataset_id == ds_id))
        await s.execute(delete(Dataset).where(Dataset.id == ds_id))
        await s.commit()

        _remove_folder_of(dataset_path)
        for path in report_paths:
            _remove_folder_of(path)
        return impact
