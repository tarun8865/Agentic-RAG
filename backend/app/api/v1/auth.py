"""Authentication and current user endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_current_user, get_db_session
from app.core.config import Settings
from app.db.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserProfile
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register user and create organization workspace",
)
async def register(
    payload: RegisterRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TokenResponse:
    """Create a new organization owner account and return an access token."""
    return await auth_service.register_user(session, payload, settings)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate user credentials",
)
async def login(
    payload: LoginRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TokenResponse:
    """Verify email and password and issue a JWT bearer token."""
    return await auth_service.authenticate_user(session, payload, settings)


@router.get(
    "/me",
    response_model=UserProfile,
    summary="Get authenticated user profile",
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserProfile:
    """Return profile and organization details for the authenticated user."""
    return auth_service.build_user_profile(current_user)
