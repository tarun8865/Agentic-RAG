"""Authenticated API routes for Phase 5 tool catalog discovery and execution."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db_session,
    get_embedding_provider,
    get_tool_registry,
)
from app.core.config import Settings
from app.db.models import User
from app.schemas.tools import ToolExecutionResult, ToolInvokeRequest, ToolListResponse
from app.services.embedding_provider import EmbeddingProvider
from app.tools.base import ToolExecutionContext
from app.tools.registry import ToolRegistry

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get(
    "",
    response_model=ToolListResponse,
    summary="List registered live external API and document retrieval tools",
)
async def list_tools(
    current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
) -> ToolListResponse:
    """Return available retrieval tools with parameter schemas and safe credential status."""
    _ = current_user
    items = registry.list_metadata(settings)
    return ToolListResponse(items=items, total=len(items))


@router.post(
    "/{tool_name}/execute",
    response_model=ToolExecutionResult,
    status_code=status.HTTP_200_OK,
    summary="Execute an individual live API or Document RAG retrieval tool",
)
async def execute_tool(
    tool_name: str,
    payload: ToolInvokeRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
) -> ToolExecutionResult:
    """Validate arguments, invoke the selected retrieval tool, and return structured evidence."""
    context = ToolExecutionContext(
        settings=settings,
        session=session,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        embedding_provider=embedding_provider,
    )
    return await registry.execute_tool(tool_name, payload.arguments, context=context)
