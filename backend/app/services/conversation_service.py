"""Tenant-isolated conversation and message persistence service."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import BadRequestError, NotFoundError
from app.db.base import utc_now
from app.db.models import Conversation, Message
from app.schemas.agent import AgentTraceSummary
from app.schemas.conversation import (
    CitationItem,
    ConversationCreate,
    ConversationDetail,
    ConversationListResponse,
    ConversationSummary,
    ConversationUpdate,
    MessageCreate,
    MessageRead,
)

DEFAULT_CONVERSATION_TITLE = "New Conversation"


def derive_title_from_content(content: str) -> str:
    single_line = " ".join(content.strip().split())
    if len(single_line) <= 60:
        return single_line or DEFAULT_CONVERSATION_TITLE
    return f"{single_line[:57].rstrip()}..."


def to_message_read(message: Message) -> MessageRead:
    citations = [CitationItem.model_validate(item) for item in (message.citations_json or [])]
    agent_trace = (
        AgentTraceSummary.model_validate(message.trace_json)
        if message.trace_json is not None
        else None
    )
    return MessageRead(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role,
        content=message.content,
        citations=citations,
        model=message.model,
        token_count=message.token_count,
        agent_trace=agent_trace,
        created_at=message.created_at,
    )


async def get_owned_conversation(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    include_messages: bool = False,
) -> Conversation:
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == organization_id,
        Conversation.user_id == user_id,
    )
    if include_messages:
        stmt = stmt.options(selectinload(Conversation.messages))

    conversation = await session.scalar(stmt)
    if conversation is None:
        raise NotFoundError("Conversation not found")
    return conversation


async def list_conversations(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
) -> ConversationListResponse:
    """List conversations belonging to the authenticated user within their organization."""
    filters = [
        Conversation.organization_id == organization_id,
        Conversation.user_id == user_id,
    ]
    if search and search.strip():
        filters.append(Conversation.title.ilike(f"%{search.strip()}%"))

    total = await session.scalar(select(func.count(Conversation.id)).where(*filters)) or 0

    msg_count_subq = (
        select(
            Message.conversation_id,
            func.count(Message.id).label("message_count"),
        )
        .group_by(Message.conversation_id)
        .subquery()
    )

    stmt = (
        select(
            Conversation,
            func.coalesce(msg_count_subq.c.message_count, 0).label("message_count"),
        )
        .outerjoin(msg_count_subq, Conversation.id == msg_count_subq.c.conversation_id)
        .where(*filters)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()

    items = [
        ConversationSummary(
            id=conv.id,
            organization_id=conv.organization_id,
            user_id=conv.user_id,
            title=conv.title,
            message_count=int(msg_count),
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv, msg_count in rows
    ]
    return ConversationListResponse(items=items, total=int(total))


async def create_conversation(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ConversationCreate,
) -> ConversationSummary:
    """Create a new persisted conversation thread."""
    raw_title = (payload.title or "").strip()
    title = raw_title or DEFAULT_CONVERSATION_TITLE

    conversation = Conversation(
        organization_id=organization_id,
        user_id=user_id,
        title=title,
    )
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)

    return ConversationSummary(
        id=conversation.id,
        organization_id=conversation.organization_id,
        user_id=conversation.user_id,
        title=conversation.title,
        message_count=0,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


async def get_conversation_detail(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
) -> ConversationDetail:
    """Load a conversation and its ordered messages for the owning tenant user."""
    conversation = await get_owned_conversation(
        session,
        conversation_id=conversation_id,
        organization_id=organization_id,
        user_id=user_id,
        include_messages=True,
    )
    ordered_messages = sorted(conversation.messages, key=lambda msg: msg.created_at)
    return ConversationDetail(
        id=conversation.id,
        organization_id=conversation.organization_id,
        user_id=conversation.user_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[to_message_read(msg) for msg in ordered_messages],
    )


async def update_conversation(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ConversationUpdate,
) -> ConversationSummary:
    """Update a conversation title after verifying tenant ownership."""
    title = payload.title.strip()
    if not title:
        raise BadRequestError("Conversation title cannot be empty")

    conversation = await get_owned_conversation(
        session,
        conversation_id=conversation_id,
        organization_id=organization_id,
        user_id=user_id,
    )
    conversation.title = title
    conversation.updated_at = utc_now()
    await session.commit()
    await session.refresh(conversation)

    message_count = (
        await session.scalar(
            select(func.count(Message.id)).where(Message.conversation_id == conversation.id)
        )
        or 0
    )

    return ConversationSummary(
        id=conversation.id,
        organization_id=conversation.organization_id,
        user_id=conversation.user_id,
        title=conversation.title,
        message_count=int(message_count),
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


async def delete_conversation(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Delete a conversation and all its messages after verifying ownership."""
    conversation = await get_owned_conversation(
        session,
        conversation_id=conversation_id,
        organization_id=organization_id,
        user_id=user_id,
    )
    await session.delete(conversation)
    await session.commit()


async def append_message(
    session: AsyncSession,
    *,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MessageCreate,
) -> MessageRead:
    """Persist a message inside a tenant-owned conversation."""
    content = payload.content.strip()
    if not content:
        raise BadRequestError("Message content cannot be empty")

    conversation = await get_owned_conversation(
        session,
        conversation_id=conversation_id,
        organization_id=organization_id,
        user_id=user_id,
    )

    message = Message(
        conversation_id=conversation.id,
        organization_id=organization_id,
        role=payload.role,
        content=content,
        citations_json=[citation.model_dump() for citation in payload.citations],
        model=payload.model,
    )
    session.add(message)

    if payload.role == "user" and conversation.title == DEFAULT_CONVERSATION_TITLE:
        conversation.title = derive_title_from_content(content)
    conversation.updated_at = utc_now()

    await session.commit()
    await session.refresh(message)
    return to_message_read(message)
