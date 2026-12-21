"""Typed state container shared across Phase 7 LangGraph orchestration nodes."""

import uuid
from typing import TypedDict

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.schemas.agent import (
    AgentExecutionPlan,
    AgentStepRecord,
    EvidenceVerificationResult,
)
from app.schemas.conversation import CitationItem
from app.schemas.document import DocumentSearchHit
from app.schemas.memory import MemorySearchHit
from app.schemas.tools import ToolExecutionResult
from app.services.embedding_provider import EmbeddingProvider
from app.services.llm_provider import ChatTurn, LLMProvider
from app.tools.registry import ToolRegistry


class AgentGraphState(TypedDict, total=False):
    """Mutable graph state passed across LangGraph planner, retriever, and verifier nodes."""

    # Request inputs & scope flags
    query: str
    conversation_id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    model: str
    system_prompt: str
    history_turns: list[ChatTurn]
    requested_use_documents: bool
    requested_use_live_apis: bool
    requested_use_memory: bool
    use_agent: bool
    document_ids: list[uuid.UUID] | None
    top_k: int
    memory_top_k: int

    # Runtime dependencies
    settings: Settings
    session: AsyncSession
    embedding_provider: EmbeddingProvider | None
    llm_provider: LLMProvider | None
    tool_registry: ToolRegistry | None

    # Mutable execution outputs
    plan: AgentExecutionPlan
    retry_count: int
    document_hits: list[DocumentSearchHit]
    memory_hits: list[MemorySearchHit]
    tool_results: list[ToolExecutionResult]
    tool_errors: list[str]
    verification: EvidenceVerificationResult
    citations: list[CitationItem]
    final_turns: list[ChatTurn]
    steps: list[AgentStepRecord]
