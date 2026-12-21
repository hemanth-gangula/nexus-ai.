import re
import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import Organization


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or uuid.uuid4().hex[:8]


class OrganizationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_slug(self, slug: str) -> Organization | None:
        result = await self.session.execute(select(Organization).where(Organization.slug == slug))
        return result.scalar_one_or_none()

    async def generate_unique_slug(self, name: str) -> str:
        """`base`, or `base-N` with the smallest free N >= 2.

        One query for every taken slug in the family, instead of probing
        base, base-2, base-3, ... one round trip at a time - with 120 orgs
        named "Acme" that loop made registration take ~13s against Neon.
        """
        base = slugify(name)
        # slugify() only emits [a-z0-9-], so the base has no LIKE wildcards.
        result = await self.session.execute(
            select(Organization.slug).where(or_(Organization.slug == base, Organization.slug.like(f"{base}-%")))
        )
        taken = set(result.scalars())
        if base not in taken:
            return base
        suffix = 2
        while f"{base}-{suffix}" in taken:
            suffix += 1
        return f"{base}-{suffix}"

    def add(self, organization: Organization) -> None:
        self.session.add(organization)
