import uuid

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession

from app.etl.transformations import InvalidTransformationError, apply_steps, joined_dataset_ids
from app.ingestion.file_storage import store_upload
from app.ingestion.schema_inference import infer_schema
from app.models.dataset import Dataset, DatasetColumn, DatasetSourceType, DatasetStatus, TransformationHistory
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.transformation_repository import TransformationRepository
from app.ingestion.loading import load_dataset_frame


def _load_dataframe(dataset: Dataset) -> pd.DataFrame:
    return load_dataset_frame(dataset)


class EtlService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.datasets = DatasetRepository(session)
        self.transformations = TransformationRepository(session)

    async def load_joined(self, organization_id: uuid.UUID, steps: list[dict]) -> dict[str, tuple[str, pd.DataFrame]]:
        """The datasets the join steps name, loaded only from this organization."""
        others: dict[str, tuple[str, pd.DataFrame]] = {}
        for raw_id in joined_dataset_ids(steps):
            try:
                dataset_id = uuid.UUID(raw_id)
            except ValueError:
                raise InvalidTransformationError("The dataset to join with wasn't found") from None
            other = await self.datasets.get_by_id_for_org(dataset_id, organization_id)
            if other is None:
                raise InvalidTransformationError("The dataset to join with wasn't found")
            others[raw_id] = (other.name, _load_dataframe(other))
        return others

    def preview(
        self, dataset: Dataset, steps: list[dict], preview_rows: int, others: dict[str, tuple[str, pd.DataFrame]] | None = None
    ) -> dict:
        """Pure in-memory preview - never writes to disk or the database,
        per spec: 'Users must be able to preview transformations before
        applying them.'"""
        df = _load_dataframe(dataset)
        result_df, summaries = apply_steps(df, steps, others)
        preview_df = result_df.head(preview_rows).fillna("")
        return {
            "columns": [str(c) for c in preview_df.columns],
            "rows": preview_df.to_dict(orient="records"),
            "row_count_before": len(df),
            "row_count_after": len(result_df),
            "step_summaries": summaries,
        }

    async def apply(
        self,
        source_dataset: Dataset,
        organization_id: uuid.UUID,
        applied_by_user_id: uuid.UUID,
        steps: list[dict],
        new_dataset_name: str | None,
    ) -> tuple[Dataset, TransformationHistory]:
        """Never mutates the source dataset - writes the transformed result
        as a brand-new Dataset row + file, linked via parent_dataset_id, so
        the original upload is always preserved and the change is
        reversible by simply using the earlier dataset."""
        df = _load_dataframe(source_dataset)
        result_df, summaries = apply_steps(df, steps, await self.load_joined(organization_id, steps))
        schema = infer_schema(result_df)

        new_dataset = Dataset(
            organization_id=organization_id,
            created_by_user_id=applied_by_user_id,
            name=new_dataset_name or f"{source_dataset.name} (transformed)",
            source_type=DatasetSourceType.CSV,
            original_filename=f"{source_dataset.original_filename}.transformed.csv",
            storage_path="",
            status=DatasetStatus.READY,
            row_count=len(result_df),
            column_count=len(schema),
            parent_dataset_id=source_dataset.id,
        )
        self.datasets.add(new_dataset)
        await self.session.flush()

        storage_path = await store_upload(
            self.session,
            organization_id,
            new_dataset.id,
            f"{new_dataset.id}.csv",
            result_df.to_csv(index=False).encode("utf-8"),
        )
        new_dataset.storage_path = storage_path

        for col in schema:
            self.session.add(
                DatasetColumn(
                    dataset_id=new_dataset.id,
                    name=col["name"],
                    position=col["position"],
                    inferred_type=col["inferred_type"],
                    null_count=col["null_count"],
                    unique_count=col["unique_count"],
                    sample_values=col["sample_values"],
                )
            )

        history = TransformationHistory(
            organization_id=organization_id,
            source_dataset_id=source_dataset.id,
            result_dataset_id=new_dataset.id,
            applied_by_user_id=applied_by_user_id,
            steps=steps,
            step_summaries=summaries,
            row_count_before=len(df),
            row_count_after=len(result_df),
        )
        self.transformations.add(history)

        await self.session.commit()
        await self.session.refresh(new_dataset, attribute_names=["columns"])
        return new_dataset, history
