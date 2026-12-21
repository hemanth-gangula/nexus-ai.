from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DuplicateEmailError, InvalidCredentialsError
from app.models.membership import Membership, OrgRole
from app.models.organization import Organization
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import RegisterRequest
from app.security.password import hash_password, verify_password
from app.services.audit_service import AuditAction, AuditService, RequestMeta
from app.services.organization_service import OrganizationService
from app.services.token_service import TokenService


class AuthService:
    def __init__(self, session: AsyncSession, meta: RequestMeta | None = None):
        self.session = session
        self.meta = meta
        self.audit = AuditService(session)
        self.users = UserRepository(session)
        self.orgs = OrganizationRepository(session)
        self.memberships = MembershipRepository(session)

    async def register(self, data: RegisterRequest) -> User:
        if await self.users.get_by_email(data.email) is not None:
            raise DuplicateEmailError(f"An account with email {data.email} already exists")

        if data.invite_token:
            return await self._register_via_invitation(data)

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
        self.audit.record(
            organization.id, AuditAction.ORG_CREATED, user, "organization", organization.id,
            {"name": organization.name}, self.meta,
        )

        await self.session.commit()
        await self.session.refresh(user, attribute_names=["memberships"])
        return user

    async def _register_via_invitation(self, data: RegisterRequest) -> User:
        """Creates the account and joins the inviting organization in one
        transaction - no personal organization is created. The invitation
        must be pending and addressed to this exact email."""
        orgs = OrganizationService(self.session, self.meta)
        invitation = await orgs.validate_invitation_for(data.invite_token, data.email)

        user = User(
            email=data.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
            is_active=True,
        )
        self.users.add(user)
        await self.session.flush()
        orgs.join_via_invitation(invitation, user)

        await self.session.commit()
        await self.session.refresh(user, attribute_names=["memberships"])
        return user

    def _record_for_all_orgs(self, user: User, action: str, details: dict | None = None) -> None:
        # A user-level event (login, password change) is relevant to every
        # organization the user belongs to, so each org's admins see it.
        for m in user.memberships:
            self.audit.record(m.organization_id, action, user, "user", user.id, details, self.meta)

    async def authenticate(self, email: str, password: str) -> User:
        user = await self.users.get_by_email(email)
        if user is None:
            raise InvalidCredentialsError("Incorrect email or password")
        if not verify_password(password, user.hashed_password):
            self._record_for_all_orgs(user, AuditAction.LOGIN_FAILED, {"reason": "wrong_password"})
            await self.session.commit()
            raise InvalidCredentialsError("Incorrect email or password")
        if not user.is_active:
            self._record_for_all_orgs(user, AuditAction.LOGIN_FAILED, {"reason": "deactivated"})
            await self.session.commit()
            raise InvalidCredentialsError("This account is deactivated")
        self._record_for_all_orgs(user, AuditAction.LOGIN_SUCCEEDED)
        await self.session.commit()
        return user

    async def change_password(self, user: User, current_password: str, new_password: str) -> None:
        if not verify_password(current_password, user.hashed_password):
            raise InvalidCredentialsError("Current password is incorrect")
        user.hashed_password = hash_password(new_password)
        # Every other session (another browser, a stolen token) ends now.
        await TokenService(self.session).revoke_all(user)
        self._record_for_all_orgs(user, AuditAction.PASSWORD_CHANGED)
        await self.session.commit()

    async def issue_tokens(self, user: User) -> tuple[str, str]:
        return await TokenService(self.session).issue(user, user_agent=self.meta.user_agent if self.meta else None)
