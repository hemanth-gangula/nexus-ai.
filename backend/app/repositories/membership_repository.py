from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership


class MembershipRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, membership: Membership) -> None:
        self.session.add(membership)
