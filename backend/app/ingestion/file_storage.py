import uuid
from pathlib import Path

from app.core.config import get_settings

settings = get_settings()


def save_upload(organization_id: uuid.UUID, dataset_id: uuid.UUID, filename: str, raw_bytes: bytes) -> str:
    """Persists the raw uploaded file to disk under a per-org/per-dataset
    path and returns the path actually written, so it can be stored as
    Dataset.storage_path and re-opened later by analytics/ETL modules."""
    directory = Path(settings.upload_storage_path) / str(organization_id) / str(dataset_id)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / filename
    destination.write_bytes(raw_bytes)
    return str(destination)
