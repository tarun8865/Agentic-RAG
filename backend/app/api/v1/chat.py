"""LLM model discovery and streaming chat endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db_manager,
    get_embedding_provider,
    get_llm_provider,
    get_tool_registry,
)
from app.core.config import Settings
from app.db.models import User
from app.db.session import DatabaseManager
from app.schemas.chat import ChatStreamRequest, LLMModelsResponse
from app.services import chat_service
from app.services.embedding_provider import EmbeddingProvider
from app.services.llm_provider import LLMProvider
from app.tools.registry import ToolRegistry

router = APIRouter(tags=["chat"])


@router.get(
    "/llm/models",
    response_model=LLMModelsResponse,
    summary="List locally available Ollama models",
)
async def list_llm_models(
    _current_user: Annotated[User, Depends(get_current_user)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
) -> LLMModelsResponse:
    """Inspect available models on the configured Ollama runtime."""
    return await llm_provider.list_models()


@router.post(
    "/chat/stream",
    summary="Stream an LLM response for a conversation turn via SSE",
)
async def stream_chat(
    payload: ChatStreamRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db_manager: Annotated[DatabaseManager, Depends(get_db_manager)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    tool_registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> StreamingResponse:
    """Persist user input, run LangGraph retrieval/verification, and stream tokens."""
    context = await chat_service.prepare_chat_context(
        db_manager=db_manager,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        payload=payload,
        settings=settings,
        embedding_provider=embedding_provider,
        llm_provider=llm_provider,
        tool_registry=tool_registry,
    )
    event_stream = chat_service.stream_chat_events(
        context=context,
        organization_id=current_user.organization_id,
        db_manager=db_manager,
        llm_provider=llm_provider,
    )
    return StreamingResponse(
        event_stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
