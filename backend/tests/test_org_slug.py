import pytest
from sqlalchemy import event

from app.models.organization import Organization
from app.repositories.organization_repository import OrganizationRepository, slugify


def test_slugify():
    assert slugify("  Acme E2E Corp! ") == "acme-e2e-corp"
    assert len(slugify("!!!")) == 8  # random fallback for names with no slug characters


@pytest.mark.asyncio
async def test_unique_slug_picks_the_smallest_free_suffix_in_one_query(db_session):
    repo = OrganizationRepository(db_session)
    assert await repo.generate_unique_slug("Acme") == "acme"

    for slug in ["acme", "acme-2", "acme-3", "acme-5", "acme-corp", "acmeish"]:
        db_session.add(Organization(name=slug, slug=slug))
    await db_session.flush()

    statements: list[str] = []

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    sync_engine = db_session.bind.sync_engine
    event.listen(sync_engine, "before_cursor_execute", record)
    try:
        # acme-4 is the first gap; acme-corp / acmeish aren't numeric suffixes.
        assert await repo.generate_unique_slug("ACME") == "acme-4"
    finally:
        event.remove(sync_engine, "before_cursor_execute", record)
    # Regression (BUG_FIX_LOG #18): this used to be one query per taken slug.
    assert len([s for s in statements if "organizations" in s]) == 1
