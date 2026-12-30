import hashlib
import os
import re
import uuid

import pandas as pd
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.file_storage import ensure_local, store_upload
from app.ingestion.parsers import FileParseError, UnsupportedFileTypeError, parse_uploaded_file, resolve_excel_sheet
from app.ingestion.schema_inference import infer_schema
from app.ingestion.validation import imported_rows, validate_dataframe
from app.models.dataset import Dataset, DatasetColumn, DatasetSourceType, DatasetStatus, ImportRecord
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.ingestion.loading import load_dataset_frame


def _source_type_for_filename(filename: str) -> DatasetSourceType:
    lower = filename.lower()
    return DatasetSourceType.CSV if lower.endswith(".csv") else DatasetSourceType.EXCEL


class IngestionService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.datasets = DatasetRepository(session)

    async def import_file(
        self,
        organization_id: uuid.UUID,
        uploaded_by_user_id: uuid.UUID,
        filename: str,
        raw_bytes: bytes,
        dataset_name: str | None = None,
        sheet_name: str | None = None,
        source_type: DatasetSourceType | None = None,
        source_label: str | None = None,
    ) -> tuple[Dataset | None, ImportRecord]:
        try:
            df: pd.DataFrame = parse_uploaded_file(filename, raw_bytes, sheet_name=sheet_name)
            is_excel = filename.lower().endswith((".xlsx", ".xls"))
            # Remembered so every later read uses this sheet, not the workbook's first.
            sheet_used = resolve_excel_sheet(raw_bytes, sheet_name) if is_excel else None
        except (UnsupportedFileTypeError, FileParseError) as exc:
            record = ImportRecord(
                dataset_id=None,
                organization_id=organization_id,
                uploaded_by_user_id=uploaded_by_user_id,
                filename=filename,
                status="failed",
                total_rows=0,
                valid_rows=0,
                error_count=1,
                error_report=[{"row_index": -1, "column": None, "message": str(exc)}],
                message=str(exc),
            )
            self.datasets.add_import_record(record)
            await self.session.commit()
            return None, record

        validation = validate_dataframe(df)
        # Column stats describe the rows the dataset is made of, not the flagged ones.
        schema = infer_schema(imported_rows(df))

        dataset = Dataset(
            organization_id=organization_id,
            created_by_user_id=uploaded_by_user_id,
            name=dataset_name or filename,
            source_type=source_type or _source_type_for_filename(filename),
            original_filename=filename,
            storage_path="",  # filled in after we know the dataset id
            sheet_name=sheet_used,
            content_sha256=hashlib.sha256(raw_bytes).hexdigest(),
            status=DatasetStatus.READY if validation.valid_rows > 0 else DatasetStatus.FAILED,
            row_count=validation.valid_rows,
            column_count=len(schema),
        )
        self.datasets.add(dataset)
        await self.session.flush()  # assign dataset.id before writing to disk/columns

        dataset.storage_path = await store_upload(self.session, organization_id, dataset.id, filename, raw_bytes)
        for col in schema:
            self.session.add(
                DatasetColumn(
                    dataset_id=dataset.id,
                    name=col["name"],
                    position=col["position"],
                    inferred_type=col["inferred_type"],
                    null_count=col["null_count"],
                    unique_count=col["unique_count"],
                    sample_values=col["sample_values"],
                )
            )

        record = ImportRecord(
            dataset_id=dataset.id,
            organization_id=organization_id,
            uploaded_by_user_id=uploaded_by_user_id,
            filename=filename,
            status=validation.status,
            total_rows=validation.total_rows,
            valid_rows=validation.valid_rows,
            error_count=validation.error_count,
            error_report=validation.to_report(),
            message=f"{validation.valid_rows}/{validation.total_rows} rows imported successfully"
            + (f" from {source_label}" if source_label else ""),
        )
        self.datasets.add_import_record(record)

        await self.session.commit()
        await self.session.refresh(dataset, attribute_names=["columns"])
        return dataset, record

    async def import_frame(
        self,
        organization_id: uuid.UUID,
        uploaded_by_user_id: uuid.UUID,
        frame: pd.DataFrame,
        dataset_name: str,
        source_type: DatasetSourceType,
        source_label: str,
    ) -> tuple[Dataset | None, ImportRecord]:
        """A table fetched from a database or an API, stored as a CSV and
        imported exactly like an uploaded one."""
        stem = re.sub(r"[^A-Za-z0-9._-]+", "-", dataset_name).strip("-.")[:80] or "import"
        return await self.import_file(
            organization_id=organization_id,
            uploaded_by_user_id=uploaded_by_user_id,
            filename=f"{stem}.csv",
            raw_bytes=frame.to_csv(index=False).encode("utf-8"),
            dataset_name=dataset_name,
            source_type=source_type,
            source_label=source_label,
        )

    async def find_duplicates(
        self,
        organization_id: uuid.UUID,
        sha256: str,
        size: int | None = None,
        sheet_name: str | None = None,
        exclude_id: uuid.UUID | None = None,
    ) -> list[tuple[Dataset, str | None]]:
        """Datasets in the organization uploaded from the same file (and, for
        a workbook, the same sheet), newest first, with who uploaded them.

        Datasets from before fingerprints were kept have none; any of those
        whose stored file is `size` bytes is fingerprinted now, so they are
        found too. Clean / Transform results are never duplicates."""
        sha256 = sha256.lower()
        if size is not None:
            await self._fingerprint_older_uploads(organization_id, size)
        stmt = (
            select(Dataset, User.full_name)
            .outerjoin(User, User.id == Dataset.created_by_user_id)
            .where(
                Dataset.organization_id == organization_id,
                Dataset.content_sha256 == sha256,
                Dataset.parent_dataset_id.is_(None),
            )
            .order_by(Dataset.created_at.desc())
        )
        if exclude_id is not None:
            stmt = stmt.where(Dataset.id != exclude_id)
        rows = (await self.session.execute(stmt)).all()
        # A workbook's sheets are separate datasets: only the same sheet is a duplicate.
        return [(d, name) for d, name in rows if sheet_name is None or d.sheet_name in (None, sheet_name)]

    async def _fingerprint_older_uploads(self, organization_id: uuid.UUID, size: int) -> None:
        stmt = select(Dataset).where(
            Dataset.organization_id == organization_id,
            Dataset.content_sha256.is_(None),
            Dataset.parent_dataset_id.is_(None),
            or_(Dataset.source_type == DatasetSourceType.CSV, Dataset.source_type == DatasetSourceType.EXCEL),
        )
        changed = False
        for dataset in (await self.session.execute(stmt)).scalars():
            try:
                ensure_local(dataset.storage_path)
                if os.path.getsize(dataset.storage_path) != size:
                    continue
                with open(dataset.storage_path, "rb") as handle:
                    dataset.content_sha256 = hashlib.sha256(handle.read()).hexdigest()
                changed = True
            except OSError:
                continue  # file gone: nothing to compare
        if changed:
            await self.session.commit()

    async def preview(self, dataset: Dataset, limit: int = 50) -> dict:
        df = load_dataset_frame(dataset)
        preview_df = df.head(limit).fillna("")
        return {
            "columns": [str(c) for c in preview_df.columns],
            "rows": preview_df.to_dict(orient="records"),
            "total_rows": len(df),
            "previewed_rows": len(preview_df),
        }
