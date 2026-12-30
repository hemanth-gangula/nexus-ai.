"""Loading a stored dataset back into a DataFrame - the one place that does it.

Every feature (profile, analytics, ML, Ask AI, ETL, reports, alerts, agents,
chat) reads datasets through `load_dataset_frame`, so:
- an Excel dataset comes back from the sheet it was imported from, not the
  workbook's first sheet;
- an uploaded dataset comes back without the rows the upload flagged
  (duplicates, empty rows), so every feature sees the rows its row count says.
  The stored file is the original, untouched; `raw=True` reads it as is.
"""

from pathlib import Path

import pandas as pd

from app.ingestion.file_storage import ensure_local
from app.ingestion.parsers import parse_csv
from app.ingestion.validation import imported_rows
from app.models.dataset import Dataset


def _read_file(dataset: Dataset) -> pd.DataFrame:
    ensure_local(dataset.storage_path)
    if dataset.source_type.value != "excel":  # uploads, and database and API imports stored as CSV
        try:
            return pd.read_csv(dataset.storage_path)
        except UnicodeDecodeError:
            # Not UTF-8: decode it the way the upload did (detected encoding).
            return parse_csv(Path(dataset.storage_path).read_bytes())
    return pd.read_excel(dataset.storage_path, sheet_name=dataset.sheet_name or 0)


def load_dataset_frame(dataset: Dataset, raw: bool = False) -> pd.DataFrame:
    df = _read_file(dataset)
    if raw or dataset.parent_dataset_id is not None:
        # Clean / Transform results are stored exactly as their steps produced them.
        return df
    return imported_rows(df)
