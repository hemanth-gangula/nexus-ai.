"""FILE_STORE=database: copies of files in the database, restored when the
disk copy is gone (a host that wipes its disk on restart)."""


import pytest
from sqlalchemy import create_engine, insert, select

from app.core.config import get_settings
from app.ingestion import file_storage
from app.models.stored_file import StoredFile
from tests.org_helpers import auth, register

SALES = b"region,revenue\nEast,100\nWest,200\n"
DOC = b"The refund policy allows returns within 30 days of delivery."


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(file_storage.settings, "upload_storage_path", str(tmp_path))
    return tmp_path


@pytest.fixture
def database_store(monkeypatch, uploads):
    monkeypatch.setattr(get_settings(), "file_store", "database")
    return uploads


async def _copies(db_session) -> dict[str, bytes]:
    rows = (await db_session.execute(select(StoredFile.path, StoredFile.content))).all()
    return {path: content for path, content in rows}


@pytest.mark.asyncio
async def test_files_are_copied_restored_and_deleted(async_client, db_session, database_store, monkeypatch):
    token, org = await register(async_client, "files1@example.com")
    params = {"organization_id": org}

    upload = await async_client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data=params, files={"file": ("sales.csv", SALES, "text/csv")}
    )
    assert upload.status_code == 201, upload.text
    ds = upload.json()["dataset"]["id"]
    report = await async_client.post(
        f"/api/v1/reports/datasets/{ds}/generate", headers=auth(token), params=params,
        json={"format": "csv", "metric_column": "revenue", "groupby_column": "region"},
    )
    assert report.status_code == 201, report.text
    document = await async_client.post(
        "/api/v1/rag/documents/upload", headers=auth(token), params=params,
        files={"file": ("policy.txt", DOC, "text/plain")},
    )
    assert document.status_code == 201, document.text

    # A copy of each file, under its path in the uploads folder.
    copies = await _copies(db_session)
    assert copies[f"{org}/{ds}/sales.csv"] == SALES
    assert copies[f"{org}/{document.json()['id']}/policy.txt"] == DOC
    report_key = next(k for k in copies if k.startswith(f"{org}/{report.json()['id']}/"))

    # The disk is wiped (a restart on Render's free plan)...
    for path in database_store.rglob("*"):
        if path.is_file():
            path.unlink()
    # ...and the files come back from their copies when read. (_fetch_copy reads
    # over its own connection; the test database lives in this session.)
    monkeypatch.setattr(file_storage, "_fetch_copy", lambda key: copies.get(key))
    preview = await async_client.get(f"/api/v1/ingestion/datasets/{ds}/preview", headers=auth(token), params=params)
    assert preview.status_code == 200, preview.text
    assert [row["revenue"] for row in preview.json()["rows"]] == [100, 200]
    assert (database_store / org / ds / "sales.csv").read_bytes() == SALES
    download = await async_client.get(f"/api/v1/reports/{report.json()['id']}/download", headers=auth(token), params=params)
    assert download.status_code == 200 and download.content == copies[report_key]

    # Deleting a document or a dataset deletes their copies (the dataset's report's too).
    assert (await async_client.delete(f"/api/v1/rag/documents/{document.json()['id']}", headers=auth(token), params=params)).status_code == 204
    assert (await async_client.delete(f"/api/v1/ingestion/datasets/{ds}", headers=auth(token), params=params)).status_code == 204
    assert await _copies(db_session) == {}


@pytest.mark.asyncio
async def test_disk_only_by_default(async_client, db_session, uploads):
    token, org = await register(async_client, "files2@example.com")
    upload = await async_client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": ("sales.csv", SALES, "text/csv")},
    )
    assert upload.status_code == 201
    assert await _copies(db_session) == {}


def test_restoring_reads_the_copy_from_the_database(tmp_path, monkeypatch):
    """ensure_local's own database read, against a real (SQLite) database."""
    uploads = tmp_path / "uploads"
    monkeypatch.setattr(file_storage.settings, "upload_storage_path", str(uploads))
    monkeypatch.setattr(get_settings(), "file_store", "database")
    engine = create_engine(f"sqlite:///{(tmp_path / 'files.db').as_posix()}")
    StoredFile.__table__.create(engine)
    with engine.begin() as connection:
        connection.execute(insert(StoredFile).values(path="org/ds/sales.csv", size=len(SALES), content=SALES))
    monkeypatch.setattr(file_storage, "_sync_engine", lambda: engine)

    path = uploads / "org" / "ds" / "sales.csv"
    file_storage.ensure_local(str(path))
    assert path.read_bytes() == SALES
    assert not list(path.parent.glob("*.restoring"))

    # No copy: nothing is written, and the caller's read reports the missing file.
    missing = uploads / "org" / "other" / "gone.csv"
    file_storage.ensure_local(str(missing))
    assert not missing.exists()
    # Outside the uploads folder: never touched.
    outside = tmp_path / "elsewhere.csv"
    file_storage.ensure_local(str(outside))
    assert not outside.exists()


def test_disk_mode_never_restores(tmp_path, monkeypatch):
    monkeypatch.setattr(file_storage.settings, "upload_storage_path", str(tmp_path))
    monkeypatch.setattr(file_storage, "_fetch_copy", lambda key: pytest.fail("disk mode read the database"))
    file_storage.ensure_local(str(tmp_path / "org" / "ds" / "x.csv"))


def test_file_store_setting_is_checked(monkeypatch):
    from app.core.config import Settings

    with pytest.raises(ValueError, match="FILE_STORE must be disk or database"):
        Settings(FILE_STORE="s3")
    with pytest.raises(ValueError, match="needs DATABASE_URL_SYNC"):
        Settings(FILE_STORE="database", DATABASE_URL="", DATABASE_URL_SYNC="")
    assert Settings(FILE_STORE=" Database ", DATABASE_URL_SYNC="postgresql+psycopg://x").file_store == "database"
