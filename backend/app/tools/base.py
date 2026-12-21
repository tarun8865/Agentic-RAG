"""Abstract retrieval tool interface, shared context, and validation helpers."""

import time
import uuid
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.db.base import utc_now
from app.schemas.conversation import CitationItem
from app.schemas.tools import (
    ToolCredentialStatus,
    ToolExecutionResult,
    ToolMetadata,
    ToolParameterField,
)
from app.services.embedding_provider import EmbeddingProvider


def truncate_text(value: str | None, max_chars: int = 320) -> str | None:
    """Trim whitespace and cap long snippets without breaking empty values."""
    if value is None:
        return None
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[: max_chars - 3].rstrip()}..."


@dataclass(frozen=True)
class ToolExecutionContext:
    """Tenant-scoped runtime dependencies provided to each retrieval tool."""

    settings: Settings
    session: AsyncSession
    organization_id: uuid.UUID
    user_id: uuid.UUID
    embedding_provider: EmbeddingProvider


class RetrievalTool[TInput: BaseModel](ABC):
    """Base contract shared by live external API tools and Document RAG tools."""

    name: str
    display_name: str
    category: Literal["live_api", "document_rag"]
    source_type: str
    description: str
    input_model: type[TInput]
    parameters: Sequence[ToolParameterField]
    example_arguments: dict[str, Any]

    @abstractmethod
    def credential_status(self, settings: Settings) -> ToolCredentialStatus:
        """Report whether required or optional credentials are configured without secrets."""

    @abstractmethod
    async def run(
        self,
        args: TInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        """Execute the tool with pre-validated input arguments."""

    def to_metadata(self, settings: Settings) -> ToolMetadata:
        """Build the discovery metadata published by the tool catalog endpoint."""
        return ToolMetadata(
            name=self.name,
            display_name=self.display_name,
            category=self.category,
            source_type=self.source_type,
            description=self.description,
            credential_status=self.credential_status(settings),
            parameters=list(self.parameters),
            input_schema=self.input_model.model_json_schema(),
            example_arguments=dict(self.example_arguments),
        )

    async def execute(
        self,
        raw_arguments: dict[str, Any],
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        """Validate arguments, time execution, and return a normalized ToolExecutionResult."""
        try:
            validated_args = self.input_model.model_validate(raw_arguments)
        except ValidationError as exc:
            first_error = exc.errors()[0] if exc.errors() else {"msg": "Invalid tool arguments"}
            raise BadRequestError(
                f"Invalid arguments for tool '{self.name}': {first_error.get('msg')}",
                details=exc.errors(),
            ) from exc

        started = time.perf_counter()
        result = await self.run(validated_args, context=context)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        return result.model_copy(
            update={
                "latency_ms": elapsed_ms,
                "fetched_at": utc_now(),
            }
        )

    def make_result(
        self,
        *,
        summary: str,
        data: dict[str, Any],
        citations: list[CitationItem],
        metadata: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        """Construct a ToolExecutionResult skeleton completed by `execute`."""
        return ToolExecutionResult(
            tool_name=self.name,
            source_type=self.source_type,
            ok=True,
            summary=summary,
            data=data,
            citations=citations,
            latency_ms=0.0,
            fetched_at=utc_now(),
            metadata=metadata or {},
        )
