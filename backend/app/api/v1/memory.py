"""Tenant- and user-isolated Short-Term, Episodic, and Semantic memory endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db_session,
    get_embedding_provider,
)
from app.core.config import Settings
from app.db.models import User
from app.schemas.memory import (
    MemoryConsolidateResponse,
    MemoryCreateRequest,
    MemoryListResponse,
    MemoryRecordRead,
    MemorySearchRequest,
    MemorySearchResponse,
    MemoryType,
    MemoryUpdateRequest,
    ShortTermMemoryResponse,
)
from app.services import memory_service
from app.services.embedding_provider import EmbeddingProvider

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get(
    "/short-term",
    response_model=ShortTermMemoryResponse,
    summary="Inspect short-term rolling session buffers across recent threads",
)
async def get_short_term_memory(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    limit: Annotated[int, Query(ge=1, le=30)] = 12,
) -> ShortTermMemoryResponse:
    """Return active session turn buffers and overflow status for consolidation."""
    return await memory_service.get_short_term_memory(
        session,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        settings=settings,
        limit=limit,
    )


@router.get(
    "",
    response_model=MemoryListResponse,
    summary="List persistent episodic and semantic memories for the caller",
)
async def list_memories(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_type: Annotated[MemoryType | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> MemoryListResponse:
    """Return persistent episodic/semantic memories scoped by organization and user."""
    return await memory_service.list_memories(
        session,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        memory_type=memory_type,
        search=search,
    )


@router.post(
    "",
    response_model=MemoryRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create or deduplicate an episodic or semantic memory entry",
)
async def create_memory(
    payload: MemoryCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> MemoryRecordRead:
    """Persist and embed a long-term episodic or semantic memory record."""
    return await memory_service.create_memory(
        session,
        embedding_provider,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        payload=payload,
    )


@router.post(
    "/search",
    response_model=MemorySearchResponse,
    summary="Semantic vector similarity search across persistent memories",
)
async def search_memories(
    payload: MemorySearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> MemorySearchResponse:
    """Embed the query and rank persistent episodic/semantic memories by cosine similarity."""
    hits = await memory_service.search_memories(
        session,
        embedding_provider,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        query=payload.query,
        top_k=payload.top_k,
        min_score=payload.min_score,
        memory_types=payload.memory_types,
    )
    return MemorySearchResponse(query=payload.query, hits=hits, total=len(hits))


@router.post(
    "/consolidate/{conversation_id}",
    response_model=MemoryConsolidateResponse,
    summary="Consolidate a conversation thread into episodic and semantic memories",
)
async def consolidate_conversation_memory(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> MemoryConsolidateResponse:
    """Extract durable user facts and update the thread's episodic digest."""
    return await memory_service.consolidate_conversation(
        session,
        embedding_provider,
        conversation_id=conversation_id,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
    )


@router.patch(
    "/{memory_id}",
    response_model=MemoryRecordRead,
    summary="Update a persistent memory entry",
)
async def update_memory(
    memory_id: uuid.UUID,
    payload: MemoryUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> MemoryRecordRead:
    """Update title, content, category, or importance and re-embed if content changed."""
    return await memory_service.update_memory(
        session,
        embedding_provider,
        memory_id=memory_id,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        payload=payload,
    )


@router.delete(
    "/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a persistent memory entry",
)
async def delete_memory(
    memory_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    """Remove an episodic or semantic memory owned by the caller."""
    await memory_service.delete_memory(
        session,
        memory_id=memory_id,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
