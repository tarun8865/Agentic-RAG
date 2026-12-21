"""Authentication and workspace onboarding service."""

import re
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.exceptions import ConflictError, ForbiddenError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import Organization, User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserProfile

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    cleaned = _SLUG_CLEAN_RE.sub("-", value.strip().lower()).strip("-")
    base = cleaned[:80] if cleaned else "workspace"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def build_user_profile(user: User) -> UserProfile:
    """Map a User ORM instance (with loaded organization) to UserProfile."""
    return UserProfile(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        organization_id=user.organization_id,
        organization_name=user.organization.name,
        created_at=user.created_at,
    )


def _issue_token_response(user: User, settings: Settings) -> TokenResponse:
    token, expires_in = create_access_token(
        user_id=user.id,
        organization_id=user.organization_id,
        role=user.role,
        settings=settings,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user=build_user_profile(user),
    )


async def register_user(
    session: AsyncSession,
    payload: RegisterRequest,
    settings: Settings,
) -> TokenResponse:
    """Create a new tenant organization and owner user account."""
    normalized_email = payload.email.strip().lower()
    existing = await session.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        raise ConflictError("An account with this email already exists")

    full_name = payload.full_name.strip()
    org_name = (
        payload.organization_name.strip()
        if payload.organization_name and payload.organization_name.strip()
        else f"{full_name}'s Workspace"
    )

    organization = Organization(name=org_name, slug=_slugify(org_name))
    session.add(organization)
    await session.flush()

    user = User(
        organization_id=organization.id,
        email=normalized_email,
        full_name=full_name,
        hashed_password=hash_password(payload.password),
        role="owner",
        is_active=True,
    )
    user.organization = organization
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("An account with this email already exists") from exc
    await session.refresh(user)

    return _issue_token_response(user, settings)


async def authenticate_user(
    session: AsyncSession,
    payload: LoginRequest,
    settings: Settings,
) -> TokenResponse:
    """Authenticate an existing user by email and password."""
    normalized_email = payload.email.strip().lower()
    stmt = (
        select(User).options(selectinload(User.organization)).where(User.email == normalized_email)
    )
    user = await session.scalar(stmt)

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise UnauthorizedError("Invalid email or password")

    if not user.is_active:
        raise ForbiddenError("Account is disabled")

    return _issue_token_response(user, settings)
