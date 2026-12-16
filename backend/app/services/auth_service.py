from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DuplicateEmailError, InvalidCredentialsError
from app.models.membership import Membership, OrgRole
from app.models.organization import Organization
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import RegisterRequest
from app.security.jwt import create_access_token, create_refresh_token
from app.security.password import hash_password, verify_password


class AuthService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.users = UserRepository(session)
        self.orgs = OrganizationRepository(session)
        self.memberships = MembershipRepository(session)

    async def register(self, data: RegisterRequest) -> User:
        if await self.users.get_by_email(data.email) is not None:
            raise DuplicateEmailError(f"An account with email {data.email} already exists")

        organization = Organization(
            name=data.organization_name,
            slug=await self.orgs.generate_unique_slug(data.organization_name),
        )
        self.orgs.add(organization)

        user = User(
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
            is_active=True,
        )
        self.users.add(user)

        await self.session.flush()  # assign PKs before linking the membership

        membership = Membership(
            user_id=user.id,
            organization_id=organization.id,
            role=OrgRole.OWNER,
        )
        self.memberships.add(membership)

        await self.session.commit()
        await self.session.refresh(user, attribute_names=["memberships"])
        return user

    async def authenticate(self, email: str, password: str) -> User:
        user = await self.users.get_by_email(email)
        if user is None or not verify_password(password, user.hashed_password):
            raise InvalidCredentialsError("Incorrect email or password")
        if not user.is_active:
            raise InvalidCredentialsError("This account is deactivated")
        return user

    @staticmethod
    def issue_tokens(user: User) -> tuple[str, str]:
        return create_access_token(user.id), create_refresh_token(user.id)
