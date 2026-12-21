"""Schemas for Ollama LLM discovery and streaming chat."""

import uuid

from pydantic import BaseModel, Field


class OllamaModelDetails(BaseModel):
    """Subset of Ollama model metadata returned by /api/tags."""

    parameter_size: str | None = None
    quantization_level: str | None = None
    family: str | None = None


class OllamaTagModel(BaseModel):
    """Individual model entry from Ollama /api/tags."""

    name: str
    model: str | None = None
    size: int | None = None
    details: OllamaModelDetails = Field(default_factory=OllamaModelDetails)


class OllamaTagsResponse(BaseModel):
    """Validated response schema for Ollama /api/tags."""

    models: list[OllamaTagModel] = Field(default_factory=list)


class LLMModelInfo(BaseModel):
    """Normalized model metadata exposed to the frontend."""

    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    family: str | None = None


class LLMModelsResponse(BaseModel):
    """Available LLM runtime models and connectivity status."""

    provider: str = "ollama"
    base_url: str
    default_model: str
    reachable: bool
    error: str | None = None
    models: list[LLMModelInfo] = Field(default_factory=list)


class ChatStreamRequest(BaseModel):
    """Payload to initiate a streaming LLM chat turn."""

    conversation_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=32000)
    model: str | None = Field(default=None, max_length=120)
    system_prompt: str | None = Field(default=None, max_length=4000)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    use_documents: bool = True
    document_ids: list[uuid.UUID] | None = None
    top_k: int = Field(default=4, ge=1, le=12)
    use_memory: bool = True
    memory_top_k: int = Field(default=4, ge=1, le=12)
    use_live_apis: bool = True
    use_agent: bool = True
