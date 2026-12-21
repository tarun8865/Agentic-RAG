"""Streaming chat orchestration powered by Phase 7 LangGraph Agentic RAG."""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from app.agent import run_agentic_rag
from app.core.config import Settings
from app.core.exceptions import AppError, BadRequestError, ServiceUnavailableError
from app.core.logging import request_id_ctx
from app.db.base import utc_now
from app.db.models import Conversation, Message
from app.db.session import DatabaseManager
from app.schemas.agent import AgentTraceSummary
from app.schemas.chat import ChatStreamRequest
from app.schemas.conversation import CitationItem, MessageRead
from app.services import memory_service
from app.services.conversation_service import (
    DEFAULT_CONVERSATION_TITLE,
    derive_title_from_content,
    get_owned_conversation,
    to_message_read,
)
from app.services.embedding_provider import EmbeddingProvider
from app.services.llm_provider import ChatTurn, LLMProvider
from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PreparedChatContext:
    """Validated conversation state, LangGraph turns, citations, and execution trace."""

    conversation_id: uuid.UUID
    conversation_title: str
    user_message_id: uuid.UUID
    user_id: uuid.UUID
    user_prompt: str
    model: str
    temperature: float
    turns: list[ChatTurn]
    citations: list[CitationItem]
    agent_trace: AgentTraceSummary
    use_memory: bool = True
    memory_auto_extract: bool = True
    embedding_provider: EmbeddingProvider | None = None


def format_sse(event: str, data: dict[str, Any]) -> str:
    """Serialize an event name and JSON payload into SSE wire format."""
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def prepare_chat_context(
    *,
    db_manager: DatabaseManager,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ChatStreamRequest,
    settings: Settings,
    embedding_provider: EmbeddingProvider | None = None,
    llm_provider: LLMProvider | None = None,
    tool_registry: ToolRegistry | None = None,
) -> PreparedChatContext:
    """Persist user input, load short-term history, and run LangGraph orchestration."""
    if db_manager.session_factory is None:
        raise ServiceUnavailableError("Database is not configured")

    content = payload.message.strip()
    if not content:
        raise BadRequestError("Message content cannot be empty")

    model = (payload.model or "").strip() or settings.ollama_chat_model
    system_prompt = (payload.system_prompt or "").strip() or settings.chat_default_system_prompt

    async with db_manager.session_factory() as session:
        if payload.conversation_id is not None:
            conversation = await get_owned_conversation(
                session,
                conversation_id=payload.conversation_id,
                organization_id=organization_id,
                user_id=user_id,
            )
            if conversation.title == DEFAULT_CONVERSATION_TITLE:
                conversation.title = derive_title_from_content(content)
        else:
            conversation = Conversation(
                organization_id=organization_id,
                user_id=user_id,
                title=derive_title_from_content(content),
            )
            session.add(conversation)
            await session.flush()

        user_message = Message(
            conversation_id=conversation.id,
            organization_id=organization_id,
            role="user",
            content=content,
            citations_json=[],
        )
        session.add(user_message)
        conversation.updated_at = utc_now()
        await session.commit()
        await session.refresh(conversation)
        await session.refresh(user_message)

        history_stmt = (
            select(Message)
            .where(
                Message.conversation_id == conversation.id,
                Message.organization_id == organization_id,
            )
            .order_by(Message.created_at.desc())
            .limit(settings.chat_history_window)
        )
        recent_desc = list((await session.scalars(history_stmt)).all())
        recent_chronological = list(reversed(recent_desc))

        history_turns: list[ChatTurn] = []
        for msg in recent_chronological[:-1]:
            if msg.role in {"user", "assistant"}:
                role: Any = msg.role
                history_turns.append(ChatTurn(role=role, content=msg.content))

        turns, citations, agent_trace = await run_agentic_rag(
            query=content,
            conversation_id=conversation.id,
            organization_id=organization_id,
            user_id=user_id,
            model=model,
            system_prompt=system_prompt,
            history_turns=history_turns,
            requested_use_documents=payload.use_documents,
            requested_use_live_apis=payload.use_live_apis,
            requested_use_memory=payload.use_memory,
            use_agent=payload.use_agent,
            document_ids=payload.document_ids,
            top_k=payload.top_k,
            memory_top_k=payload.memory_top_k,
            settings=settings,
            session=session,
            embedding_provider=embedding_provider,
            llm_provider=llm_provider,
            tool_registry=tool_registry,
        )

        return PreparedChatContext(
            conversation_id=conversation.id,
            conversation_title=conversation.title,
            user_message_id=user_message.id,
            user_id=user_id,
            user_prompt=content,
            model=model,
            temperature=payload.temperature,
            turns=turns,
            citations=citations,
            agent_trace=agent_trace,
            use_memory=payload.use_memory,
            memory_auto_extract=settings.memory_auto_extract,
            embedding_provider=embedding_provider,
        )


async def _persist_assistant_message(
    *,
    db_manager: DatabaseManager,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    content: str,
    model: str,
    token_count: int | None,
    citations: list[CitationItem],
    agent_trace: AgentTraceSummary | None = None,
) -> MessageRead:
    if db_manager.session_factory is None:
        raise ServiceUnavailableError("Database is not configured")

    async with db_manager.session_factory() as session:
        conversation = await session.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
            )
        )
        assistant_message = Message(
            conversation_id=conversation_id,
            organization_id=organization_id,
            role="assistant",
            content=content,
            citations_json=[citation.model_dump(mode="json") for citation in citations],
            model=model,
            token_count=token_count,
            trace_json=agent_trace.model_dump(mode="json") if agent_trace is not None else None,
        )
        session.add(assistant_message)
        if conversation is not None:
            conversation.updated_at = utc_now()
        await session.commit()
        await session.refresh(assistant_message)
        return to_message_read(assistant_message)


async def stream_chat_events(
    *,
    context: PreparedChatContext,
    organization_id: uuid.UUID,
    db_manager: DatabaseManager,
    llm_provider: LLMProvider,
) -> AsyncIterator[str]:
    """Stream SSE events (`meta`, `delta`, `done`, `error`) and persist assistant reply."""
    request_id = request_id_ctx.get("-")
    yield format_sse(
        "meta",
        {
            "conversation_id": str(context.conversation_id),
            "user_message_id": str(context.user_message_id),
            "title": context.conversation_title,
            "model": context.model,
            "citations": [citation.model_dump(mode="json") for citation in context.citations],
            "agent_trace": context.agent_trace.model_dump(mode="json"),
        },
    )

    chunks: list[str] = []
    token_count: int | None = None

    try:
        async for chunk in llm_provider.stream_chat(
            messages=context.turns,
            model=context.model,
            temperature=context.temperature,
        ):
            if chunk.token_count is not None:
                token_count = chunk.token_count
            if chunk.content:
                chunks.append(chunk.content)
                yield format_sse("delta", {"content": chunk.content})

        full_text = "".join(chunks).strip()
        if not full_text:
            raise ServiceUnavailableError("Model completed without generating text.")

        saved = await _persist_assistant_message(
            db_manager=db_manager,
            conversation_id=context.conversation_id,
            organization_id=organization_id,
            content=full_text,
            model=context.model,
            token_count=token_count,
            citations=context.citations,
            agent_trace=context.agent_trace,
        )
        if (
            context.use_memory
            and context.memory_auto_extract
            and context.embedding_provider is not None
        ):
            await memory_service.record_turn_memories(
                db_manager,
                context.embedding_provider,
                conversation_id=context.conversation_id,
                organization_id=organization_id,
                user_id=context.user_id,
                user_message_text=context.user_prompt,
            )
        yield format_sse(
            "done",
            {
                "conversation_id": str(context.conversation_id),
                "assistant_message": saved.model_dump(mode="json"),
            },
        )
    except asyncio.CancelledError:
        partial = "".join(chunks).strip()
        if partial:
            try:
                await asyncio.shield(
                    _persist_assistant_message(
                        db_manager=db_manager,
                        conversation_id=context.conversation_id,
                        organization_id=organization_id,
                        content=partial,
                        model=context.model,
                        token_count=token_count,
                        citations=context.citations,
                        agent_trace=context.agent_trace,
                    )
                )
            except Exception as persist_exc:
                logger.warning("Failed to save cancelled partial response: %s", persist_exc)
        raise
    except AppError as exc:
        logger.warning(
            "Streaming chat failed (%s): %s",
            exc.error_code,
            exc.message,
            extra={"conversation_id": str(context.conversation_id), "request_id": request_id},
        )
        yield format_sse(
            "error",
            {
                "code": exc.error_code,
                "message": exc.message,
                "request_id": request_id,
            },
        )
    except Exception as exc:
        logger.exception(
            "Unexpected error during streaming chat",
            extra={"conversation_id": str(context.conversation_id), "request_id": request_id},
            exc_info=exc,
        )
        yield format_sse(
            "error",
            {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred while generating a response.",
                "request_id": request_id,
            },
        )
