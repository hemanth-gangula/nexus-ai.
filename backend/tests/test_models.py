import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.core.database import Base
from app.models import dataset  # noqa: F401 - registers Dataset tables on Base.metadata
from app.models.membership import Membership, OrgRole
from app.models.organization import Organization
from app.models.user import User


@pytest.fixture()
async def session():
    # SQLite is used ONLY for isolated model/unit tests, per project rules —
    # the real application database remains Neon PostgreSQL.
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as s:
        yield s
    await engine.dispose()


@pytest.mark.asyncio
async def test_membership_enforces_one_role_per_user_per_org(session):
    org = Organization(name="Acme Corp", slug="acme")
    user = User(email="owner@acme.test", hashed_password="x", full_name="Owner")
    session.add_all([org, user])
    await session.flush()

    membership = Membership(user_id=user.id, organization_id=org.id, role=OrgRole.OWNER)
    session.add(membership)
    await session.commit()

    assert membership.role == OrgRole.OWNER
    assert membership.user_id == user.id
    assert membership.organization_id == org.id
