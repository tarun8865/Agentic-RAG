"""Shared FastAPI dependencies for settings, database sessions, and auth."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, ServiceUnavailableError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.models import User
from app.db.session import DatabaseManager
from app.services.embedding_provider import EmbeddingProvider, OllamaEmbeddingProvider
from app.services.llm_provider import LLMProvider, OllamaLLMProvider
from app.tools.registry import ToolRegistry

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Provide application settings bound to the app instance or global cache."""
    app_settings = getattr(request.app.state, "settings", None)
    if isinstance(app_settings, Settings):
        return app_settings
    return get_settings()


def get_started_at(request: Request) -> datetime:
    """Return the service startup timestamp stored on application state."""
    started_at = getattr(request.app.state, "started_at", None)
    if isinstance(started_at, datetime):
        return started_at
    return datetime.now(UTC)


def get_db_manager(request: Request) -> DatabaseManager:
    """Return the DatabaseManager stored on application state."""
    manager = getattr(request.app.state, "db_manager", None)
    if isinstance(manager, DatabaseManager):
        return manager
    raise ServiceUnavailableError("Database manager is not initialized")


def get_llm_provider(request: Request) -> LLMProvider:
    """Return the configured LLM provider stored on application state."""
    provider = getattr(request.app.state, "llm_provider", None)
    if provider is not None:
        return provider  # type: ignore[return-value]
    return OllamaLLMProvider(get_app_settings(request))


def get_embedding_provider(request: Request) -> EmbeddingProvider:
    """Return the configured embedding provider stored on application state."""
    provider = getattr(request.app.state, "embedding_provider", None)
    if provider is not None:
        return provider  # type: ignore[return-value]
    return OllamaEmbeddingProvider(get_app_settings(request))


def get_tool_registry(request: Request) -> ToolRegistry:
    """Return the retrieval ToolRegistry stored on application state."""
    registry = getattr(request.app.state, "tool_registry", None)
    if isinstance(registry, ToolRegistry):
        return registry
    return ToolRegistry(get_app_settings(request))


async def get_db_session(
    db_manager: Annotated[DatabaseManager, Depends(get_db_manager)],
) -> AsyncIterator[AsyncSession]:
    """Yield an async SQLAlchemy session per HTTP request."""
    if db_manager.session_factory is None:
        raise ServiceUnavailableError("Database is not configured")

    async with db_manager.session_factory() as session:
        yield session


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> User:
    """Validate JWT bearer token and load the active tenant-scoped User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication required")

    token_payload = decode_access_token(credentials.credentials, settings)
    stmt = (
        select(User)
        .options(selectinload(User.organization))
        .where(
            User.id == token_payload.user_id,
            User.organization_id == token_payload.organization_id,
        )
    )
    user = await session.scalar(stmt)
    if user is None:
        raise UnauthorizedError("Invalid authentication credentials")
    if not user.is_active:
        raise ForbiddenError("Account is disabled")
    return user
