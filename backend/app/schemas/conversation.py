"""Conversation and message persistence schemas."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.agent import AgentTraceSummary

MessageRole = Literal["user", "assistant", "system", "tool"]


class CitationItem(BaseModel):
    """Structured source attribution attached to an assistant message."""

    source_type: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    url: str | None = Field(default=None, max_length=1024)
    snippet: str | None = Field(default=None, max_length=2000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConversationCreate(BaseModel):
    """Request payload to create a new conversation."""

    title: str | None = Field(default=None, max_length=255)


class ConversationUpdate(BaseModel):
    """Request payload to rename or update conversation metadata."""

    title: str = Field(min_length=1, max_length=255)


class MessageCreate(BaseModel):
    """Request payload to append a message to a conversation."""

    role: Literal["user", "assistant", "system"] = "user"
    content: str = Field(min_length=1, max_length=32000)
    citations: list[CitationItem] = Field(default_factory=list)
    model: str | None = Field(default=None, max_length=120)


class MessageRead(BaseModel):
    """Serialized conversation message."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    citations: list[CitationItem] = Field(default_factory=list)
    model: str | None = None
    token_count: int | None = None
    agent_trace: AgentTraceSummary | None = None
    created_at: datetime


class ConversationSummary(BaseModel):
    """Lightweight conversation row for sidebar and list endpoints."""

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    title: str
    message_count: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    """Paginated list of conversations."""

    items: list[ConversationSummary]
    total: int = Field(ge=0)


class ConversationDetail(BaseModel):
    """Full conversation payload including ordered messages."""

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageRead]
