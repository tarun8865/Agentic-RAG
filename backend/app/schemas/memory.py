"""Pydantic schemas for Short-Term, Episodic, and Semantic memory management."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

MemoryType = Literal["episodic", "semantic"]
MemoryCategory = Literal[
    "preference",
    "fact",
    "project",
    "constraint",
    "conversation_summary",
    "task_outcome",
]


class MemoryCreateRequest(BaseModel):
    """Request payload for creating an episodic or semantic memory entry."""

    memory_type: MemoryType = "semantic"
    category: MemoryCategory = "fact"
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=3, max_length=4000)
    importance: float = Field(default=0.75, ge=0.0, le=1.0)
    source_conversation_id: uuid.UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryUpdateRequest(BaseModel):
    """Partial update payload for an existing persistent memory entry."""

    title: str | None = Field(default=None, min_length=1, max_length=160)
    content: str | None = Field(default=None, min_length=3, max_length=4000)
    category: MemoryCategory | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)


class MemoryRecordRead(BaseModel):
    """Serialized episodic or semantic memory record."""

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    source_conversation_id: uuid.UUID | None = None
    memory_type: MemoryType
    category: str
    title: str
    content: str
    importance: float
    access_count: int = Field(ge=0)
    last_accessed_at: datetime | None = None
    embedding_model: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class MemoryListResponse(BaseModel):
    """Paginated/filtered persistent memory collection with per-tier counts."""

    items: list[MemoryRecordRead]
    total: int = Field(ge=0)
    counts_by_type: dict[str, int] = Field(default_factory=dict)


class MemorySearchRequest(BaseModel):
    """Vector similarity search query across episodic and semantic memories."""

    query: str = Field(min_length=1, max_length=2000)
    memory_types: list[MemoryType] | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: float = Field(default=0.1, ge=0.0, le=1.0)


class MemorySearchHit(BaseModel):
    """Ranked memory hit returned by semantic vector recall."""

    memory: MemoryRecordRead
    score: float


class MemorySearchResponse(BaseModel):
    """Ranked memory search results."""

    query: str
    hits: list[MemorySearchHit]
    total: int = Field(ge=0)


class ShortTermTurnPreview(BaseModel):
    """Single message turn inside an active conversation buffer."""

    id: uuid.UUID
    role: str
    content: str
    created_at: datetime


class ShortTermSessionSummary(BaseModel):
    """Active rolling conversation window and overflow indicator for a thread."""

    conversation_id: uuid.UUID
    title: str
    total_messages: int = Field(ge=0)
    window_limit: int = Field(ge=1)
    active_window_count: int = Field(ge=0)
    overflow_count: int = Field(ge=0)
    has_episodic_digest: bool = False
    updated_at: datetime
    recent_turns: list[ShortTermTurnPreview] = Field(default_factory=list)


class ShortTermMemoryResponse(BaseModel):
    """Short-term conversational buffer state for the authenticated user."""

    window_limit: int = Field(ge=1)
    total_active_threads: int = Field(ge=0)
    sessions: list[ShortTermSessionSummary]


class MemoryConsolidateResponse(BaseModel):
    """Result of consolidating a conversation into episodic and semantic memories."""

    conversation_id: uuid.UUID
    created_count: int = Field(ge=0)
    updated_count: int = Field(ge=0)
    memories: list[MemoryRecordRead]
