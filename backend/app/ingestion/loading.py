"""Loading a stored dataset back into a DataFrame - the one place that does it.

Every feature (profile, analytics, ML, Ask AI, ETL, reports, alerts, agents,
chat) reads datasets through `load_dataset_frame`, so an Excel dataset always
comes back from the sheet it was imported from, not the workbook's first sheet.
"""

from pathlib import Path

import pandas as pd

from app.ingestion.parsers import parse_csv
from app.models.dataset import Dataset


def load_dataset_frame(dataset: Dataset) -> pd.DataFrame:
    if dataset.source_type.value == "csv":
        try:
            return pd.read_csv(dataset.storage_path)
        except UnicodeDecodeError:
            # Not UTF-8: decode it the way the upload did (detected encoding).
            return parse_csv(Path(dataset.storage_path).read_bytes())
    return pd.read_excel(dataset.storage_path, sheet_name=dataset.sheet_name or 0)
