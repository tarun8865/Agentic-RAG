"""Persistent short-term, episodic, and semantic memory service with pgvector recall."""

import logging
import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError, BadRequestError, NotFoundError
from app.db.base import utc_now
from app.db.models import Conversation, MemoryRecord, Message
from app.db.session import DatabaseManager
from app.schemas.memory import (
    MemoryConsolidateResponse,
    MemoryCreateRequest,
    MemoryListResponse,
    MemoryRecordRead,
    MemorySearchHit,
    MemoryType,
    MemoryUpdateRequest,
    ShortTermMemoryResponse,
    ShortTermSessionSummary,
    ShortTermTurnPreview,
)
from app.services.embedding_provider import EmbeddingProvider
from app.services.memory_extractor import build_episodic_digest, extract_semantic_candidates
from app.services.vector_utils import cosine_similarity

logger = logging.getLogger(__name__)


def to_memory_read(record: MemoryRecord) -> MemoryRecordRead:
    """Convert a MemoryRecord ORM entity into an API response schema."""
    memory_type: MemoryType = "episodic" if record.memory_type == "episodic" else "semantic"
    return MemoryRecordRead(
        id=record.id,
        organization_id=record.organization_id,
        user_id=record.user_id,
        source_conversation_id=record.source_conversation_id,
        memory_type=memory_type,
        category=record.category,
        title=record.title,
        content=record.content,
        importance=round(float(record.importance), 3),
        access_count=record.access_count,
        last_accessed_at=record.last_accessed_at,
        embedding_model=record.embedding_model,
        metadata=dict(record.metadata_json or {}),
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


async def _get_owned_memory(
    session: AsyncSession,
    *,
    memory_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
) -> MemoryRecord:
    stmt = select(MemoryRecord).where(
        MemoryRecord.id == memory_id,
        MemoryRecord.organization_id == organization_id,
        MemoryRecord.user_id == user_id,
    )
    record = await session.scalar(stmt)
    if record is None:
        raise NotFoundError("Memory record not found")
    return record


async def _verify_owned_conversation(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Conversation:
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == organization_id,
        Conversation.user_id == user_id,
    )
    conversation = await session.scalar(stmt)
    if conversation is None:
        raise NotFoundError("Conversation not found")
    return conversation


async def _upsert_memory_entry(
    session: AsyncSession,
    embedding_provider: EmbeddingProvider,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    memory_type: MemoryType,
    category: str,
    title: str,
    content: str,
    importance: float,
    source_conversation_id: uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
    match_by_source_episode: bool = False,
) -> tuple[MemoryRecord, bool]:
    """Create or update a deduplicated persistent memory with vector embedding.

    Returns `(record, created)` where `created` is True when a new row was inserted.
    """
    cleaned_content = content.strip()
    cleaned_title = title.strip()

    existing: MemoryRecord | None = None
    if match_by_source_episode and memory_type == "episodic" and source_conversation_id is not None:
        existing = await session.scalar(
            select(MemoryRecord).where(
                MemoryRecord.organization_id == organization_id,
                MemoryRecord.user_id == user_id,
                MemoryRecord.memory_type == "episodic",
                MemoryRecord.source_conversation_id == source_conversation_id,
            )
        )
    else:
        existing = await session.scalar(
            select(MemoryRecord).where(
                MemoryRecord.organization_id == organization_id,
                MemoryRecord.user_id == user_id,
                MemoryRecord.memory_type == memory_type,
                func.lower(MemoryRecord.content) == cleaned_content.lower(),
            )
        )

    if existing is not None:
        needs_reembed = existing.content != cleaned_content
        existing.title = cleaned_title
        existing.category = category
        existing.content = cleaned_content
        existing.importance = max(existing.importance, importance)
        if source_conversation_id is not None:
            existing.source_conversation_id = source_conversation_id
        if metadata:
            existing.metadata_json = {**(existing.metadata_json or {}), **metadata}
        if needs_reembed:
            existing.embedding = await embedding_provider.embed_query(cleaned_content)
            existing.embedding_model = embedding_provider.model_name
        existing.updated_at = utc_now()
        await session.flush()
        return existing, False

    vector = await embedding_provider.embed_query(cleaned_content)
    record = MemoryRecord(
        organization_id=organization_id,
        user_id=user_id,
        source_conversation_id=source_conversation_id,
        memory_type=memory_type,
        category=category,
        title=cleaned_title,
        content=cleaned_content,
        importance=importance,
        embedding=vector,
        embedding_model=embedding_provider.model_name,
        access_count=0,
        metadata_json=dict(metadata or {}),
    )
    session.add(record)
    await session.flush()
    return record, True


async def get_short_term_memory(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    settings: Settings,
    limit: int = 12,
) -> ShortTermMemoryResponse:
    """Inspect active thread buffers and rolling window capacity for the user."""
    conv_stmt = (
        select(Conversation)
        .where(
            Conversation.organization_id == organization_id,
            Conversation.user_id == user_id,
        )
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
    )
    conversations = list((await session.scalars(conv_stmt)).all())
    if not conversations:
        return ShortTermMemoryResponse(
            window_limit=settings.chat_history_window,
            total_active_threads=0,
            sessions=[],
        )

    conv_ids = [conv.id for conv in conversations]
    digest_ids = set(
        (
            await session.scalars(
                select(MemoryRecord.source_conversation_id).where(
                    MemoryRecord.organization_id == organization_id,
                    MemoryRecord.user_id == user_id,
                    MemoryRecord.memory_type == "episodic",
                    MemoryRecord.source_conversation_id.in_(conv_ids),
                )
            )
        ).all()
    )

    sessions: list[ShortTermSessionSummary] = []
    window_limit = settings.chat_history_window
    preview_limit = settings.memory_short_term_preview_turns

    for conv in conversations:
        total_messages = (
            await session.scalar(
                select(func.count(Message.id)).where(
                    Message.conversation_id == conv.id,
                    Message.organization_id == organization_id,
                )
            )
            or 0
        )
        recent_desc = list(
            (
                await session.scalars(
                    select(Message)
                    .where(
                        Message.conversation_id == conv.id,
                        Message.organization_id == organization_id,
                    )
                    .order_by(Message.created_at.desc())
                    .limit(preview_limit)
                )
            ).all()
        )
        recent_chronological = list(reversed(recent_desc))
        active_window_count = min(int(total_messages), window_limit)
        overflow_count = max(0, int(total_messages) - window_limit)
        sessions.append(
            ShortTermSessionSummary(
                conversation_id=conv.id,
                title=conv.title,
                total_messages=int(total_messages),
                window_limit=window_limit,
                active_window_count=active_window_count,
                overflow_count=overflow_count,
                has_episodic_digest=conv.id in digest_ids,
                updated_at=conv.updated_at,
                recent_turns=[
                    ShortTermTurnPreview(
                        id=msg.id,
                        role=msg.role,
                        content=msg.content[:300] + ("..." if len(msg.content) > 300 else ""),
                        created_at=msg.created_at,
                    )
                    for msg in recent_chronological
                ],
            )
        )

    return ShortTermMemoryResponse(
        window_limit=window_limit,
        total_active_threads=len(sessions),
        sessions=sessions,
    )


async def list_memories(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    memory_type: MemoryType | None = None,
    search: str | None = None,
) -> MemoryListResponse:
    """List tenant- and user-isolated persistent memories with per-tier counts."""
    count_rows = (
        await session.execute(
            select(MemoryRecord.memory_type, func.count(MemoryRecord.id))
            .where(
                MemoryRecord.organization_id == organization_id,
                MemoryRecord.user_id == user_id,
            )
            .group_by(MemoryRecord.memory_type)
        )
    ).all()
    counts_by_type = {"episodic": 0, "semantic": 0}
    for mtype, count in count_rows:
        counts_by_type[str(mtype)] = int(count)

    stmt = select(MemoryRecord).where(
        MemoryRecord.organization_id == organization_id,
        MemoryRecord.user_id == user_id,
    )
    if memory_type is not None:
        stmt = stmt.where(MemoryRecord.memory_type == memory_type)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                MemoryRecord.title.ilike(pattern),
                MemoryRecord.content.ilike(pattern),
            )
        )
    stmt = stmt.order_by(MemoryRecord.updated_at.desc())

    records = list((await session.scalars(stmt)).all())
    items = [to_memory_read(rec) for rec in records]
    return MemoryListResponse(items=items, total=len(items), counts_by_type=counts_by_type)


async def create_memory(
    session: AsyncSession,
    embedding_provider: EmbeddingProvider,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MemoryCreateRequest,
) -> MemoryRecordRead:
    """Persist a new manual episodic or semantic memory with vector embedding."""
    if payload.source_conversation_id is not None:
        await _verify_owned_conversation(
            session,
            conversation_id=payload.source_conversation_id,
            organization_id=organization_id,
            user_id=user_id,
        )

    record, _created = await _upsert_memory_entry(
        session,
        embedding_provider,
        organization_id=organization_id,
        user_id=user_id,
        memory_type=payload.memory_type,
        category=payload.category,
        title=payload.title,
        content=payload.content,
        importance=payload.importance,
        source_conversation_id=payload.source_conversation_id,
        metadata={**payload.metadata, "origin": "manual"},
        match_by_source_episode=False,
    )
    await session.commit()
    await session.refresh(record)
    return to_memory_read(record)


async def update_memory(
    session: AsyncSession,
    embedding_provider: EmbeddingProvider,
    *,
    memory_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MemoryUpdateRequest,
) -> MemoryRecordRead:
    """Edit memory fields and refresh vector embedding when content changes."""
    record = await _get_owned_memory(
        session,
        memory_id=memory_id,
        organization_id=organization_id,
        user_id=user_id,
    )
    if payload.title is not None:
        record.title = payload.title.strip()
    if payload.category is not None:
        record.category = payload.category
    if payload.importance is not None:
        record.importance = payload.importance
    if payload.content is not None:
        cleaned = payload.content.strip()
        if cleaned != record.content:
            record.content = cleaned
            record.embedding = await embedding_provider.embed_query(cleaned)
            record.embedding_model = embedding_provider.model_name
    record.updated_at = utc_now()
    await session.commit()
    await session.refresh(record)
    return to_memory_read(record)


async def delete_memory(
    session: AsyncSession,
    *,
    memory_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Delete a user-owned persistent memory entry."""
    record = await _get_owned_memory(
        session,
        memory_id=memory_id,
        organization_id=organization_id,
        user_id=user_id,
    )
    await session.delete(record)
    await session.commit()


async def search_memories(
    session: AsyncSession,
    embedding_provider: EmbeddingProvider,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    query: str,
    top_k: int = 4,
    min_score: float = 0.2,
    memory_types: list[MemoryType] | None = None,
    exclude_conversation_id: uuid.UUID | None = None,
    record_access: bool = True,
) -> list[MemorySearchHit]:
    """Perform semantic similarity search across persistent episodic and semantic memories."""
    cleaned_query = query.strip()
    if not cleaned_query:
        raise BadRequestError("Memory search query cannot be empty.")

    filters: list[Any] = [
        MemoryRecord.organization_id == organization_id,
        MemoryRecord.user_id == user_id,
    ]
    if memory_types:
        filters.append(MemoryRecord.memory_type.in_(memory_types))
    if exclude_conversation_id is not None:
        filters.append(
            or_(
                MemoryRecord.memory_type != "episodic",
                MemoryRecord.source_conversation_id.is_(None),
                MemoryRecord.source_conversation_id != exclude_conversation_id,
            )
        )

    total_candidates = (
        await session.scalar(select(func.count(MemoryRecord.id)).where(*filters)) or 0
    )
    if total_candidates == 0:
        return []

    query_vector = await embedding_provider.embed_query(cleaned_query)
    bind = session.get_bind()
    dialect_name = bind.dialect.name if bind is not None else "postgresql"

    hits: list[tuple[MemoryRecord, float]] = []
    if dialect_name == "postgresql":
        distance_expr = MemoryRecord.embedding.cosine_distance(query_vector)
        stmt = (
            select(MemoryRecord, distance_expr.label("distance"))
            .where(*filters)
            .order_by(distance_expr.asc())
            .limit(top_k)
        )
        rows = (await session.execute(stmt)).all()
        for record, distance in rows:
            score = round(max(0.0, min(1.0, 1.0 - float(distance))), 4)
            if score >= min_score:
                hits.append((record, score))
    else:
        candidates = list((await session.scalars(select(MemoryRecord).where(*filters))).all())
        scored: list[tuple[MemoryRecord, float]] = []
        for record in candidates:
            score = round(cosine_similarity(query_vector, list(record.embedding)), 4)
            if score >= min_score:
                scored.append((record, score))
        scored.sort(key=lambda item: item[1], reverse=True)
        hits = scored[:top_k]

    if hits and record_access:
        now = utc_now()
        for record, _score in hits:
            record.access_count += 1
            record.last_accessed_at = now
        await session.commit()

    return [MemorySearchHit(memory=to_memory_read(rec), score=score) for rec, score in hits]


async def consolidate_conversation(
    session: AsyncSession,
    embedding_provider: EmbeddingProvider,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
) -> MemoryConsolidateResponse:
    """Consolidate an existing conversation into episodic summary and semantic facts."""
    conversation = await _verify_owned_conversation(
        session,
        conversation_id=conversation_id,
        organization_id=organization_id,
        user_id=user_id,
    )
    messages = list(
        (
            await session.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.organization_id == organization_id,
                )
                .order_by(Message.created_at.asc())
            )
        ).all()
    )
    if not messages:
        raise BadRequestError("Conversation has no messages to consolidate.")

    created_count = 0
    updated_count = 0
    persisted: list[MemoryRecord] = []

    for msg in messages:
        if msg.role != "user":
            continue
        for candidate in extract_semantic_candidates(msg.content):
            record, created = await _upsert_memory_entry(
                session,
                embedding_provider,
                organization_id=organization_id,
                user_id=user_id,
                memory_type=candidate.memory_type,
                category=candidate.category,
                title=candidate.title,
                content=candidate.content,
                importance=candidate.importance,
                source_conversation_id=conversation.id,
                metadata={"origin": "consolidated"},
                match_by_source_episode=False,
            )
            persisted.append(record)
            if created:
                created_count += 1
            else:
                updated_count += 1

    episodic_candidate = build_episodic_digest(
        conversation_title=conversation.title,
        messages=messages,
    )
    if episodic_candidate is not None:
        ep_record, ep_created = await _upsert_memory_entry(
            session,
            embedding_provider,
            organization_id=organization_id,
            user_id=user_id,
            memory_type=episodic_candidate.memory_type,
            category=episodic_candidate.category,
            title=episodic_candidate.title,
            content=episodic_candidate.content,
            importance=episodic_candidate.importance,
            source_conversation_id=conversation.id,
            metadata={"origin": "consolidated", "message_count": len(messages)},
            match_by_source_episode=True,
        )
        persisted.append(ep_record)
        if ep_created:
            created_count += 1
        else:
            updated_count += 1

    await session.commit()
    for rec in persisted:
        await session.refresh(rec)

    return MemoryConsolidateResponse(
        conversation_id=conversation.id,
        created_count=created_count,
        updated_count=updated_count,
        memories=[to_memory_read(rec) for rec in persisted],
    )


async def record_turn_memories(
    db_manager: DatabaseManager,
    embedding_provider: EmbeddingProvider,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    user_message_text: str,
) -> None:
    """Auto-extract semantic facts and update thread episodic digest after a chat turn."""
    if db_manager.session_factory is None:
        return

    try:
        async with db_manager.session_factory() as session:
            conversation = await session.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id,
                    Conversation.organization_id == organization_id,
                    Conversation.user_id == user_id,
                )
            )
            if conversation is None:
                return

            for candidate in extract_semantic_candidates(user_message_text):
                await _upsert_memory_entry(
                    session,
                    embedding_provider,
                    organization_id=organization_id,
                    user_id=user_id,
                    memory_type=candidate.memory_type,
                    category=candidate.category,
                    title=candidate.title,
                    content=candidate.content,
                    importance=candidate.importance,
                    source_conversation_id=conversation.id,
                    metadata={"origin": "auto_extract"},
                    match_by_source_episode=False,
                )

            messages = list(
                (
                    await session.scalars(
                        select(Message)
                        .where(
                            Message.conversation_id == conversation.id,
                            Message.organization_id == organization_id,
                        )
                        .order_by(Message.created_at.asc())
                    )
                ).all()
            )
            episodic_candidate = build_episodic_digest(
                conversation_title=conversation.title,
                messages=messages,
            )
            if episodic_candidate is not None:
                await _upsert_memory_entry(
                    session,
                    embedding_provider,
                    organization_id=organization_id,
                    user_id=user_id,
                    memory_type=episodic_candidate.memory_type,
                    category=episodic_candidate.category,
                    title=episodic_candidate.title,
                    content=episodic_candidate.content,
                    importance=episodic_candidate.importance,
                    source_conversation_id=conversation.id,
                    metadata={"origin": "auto_episode", "message_count": len(messages)},
                    match_by_source_episode=True,
                )

            await session.commit()
    except AppError as exc:
        logger.warning("Skipping post-turn memory extraction: %s", exc.message)
    except Exception as exc:
        logger.warning("Unexpected error during post-turn memory persistence: %s", exc)
