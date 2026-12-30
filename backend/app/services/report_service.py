import uuid

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.file_storage import store_upload
from app.models.report import Report, ReportFormat
from app.repositories.report_repository import ReportRepository
from app.reporting.content_builder import build_report_content
from app.reporting.csv_renderer import render_csv
from app.reporting.excel_renderer import render_excel
from app.reporting.json_renderer import render_json
from app.reporting.pdf_renderer import render_pdf

_RENDERERS = {
    ReportFormat.PDF: (render_pdf, "pdf"),
    ReportFormat.EXCEL: (render_excel, "xlsx"),
    ReportFormat.CSV: (render_csv, "csv"),
    ReportFormat.JSON: (render_json, "json"),
}


class ReportService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.reports = ReportRepository(session)

    async def generate(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        dataset_id: uuid.UUID,
        dataset_name: str,
        df: pd.DataFrame,
        columns: list[dict],
        report_format: ReportFormat,
        metric_column: str | None = None,
        groupby_column: str | None = None,
        date_column: str | None = None,
        include_forecast: bool = False,
        extra_parameters: dict | None = None,
    ) -> Report:
        content = build_report_content(
            df, columns, dataset_name, metric_column, groupby_column, date_column, include_forecast
        )
        renderer, extension = _RENDERERS[report_format]
        file_bytes = renderer(content)

        report = Report(
            organization_id=organization_id,
            dataset_id=dataset_id,
            generated_by_user_id=user_id,
            format=report_format,
            storage_path="",
            parameters={
                "metric_column": metric_column,
                "groupby_column": groupby_column,
                "date_column": date_column,
                "include_forecast": include_forecast,
                **(extra_parameters or {}),
            },
        )
        self.reports.add(report)
        await self.session.flush()

        report.storage_path = await store_upload(
            self.session, organization_id, report.id, f"report.{extension}", file_bytes
        )
        await self.session.commit()
        return report
