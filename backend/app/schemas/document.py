"""Pydantic schemas for Document RAG ingestion, management, and vector search."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class DocumentSummary(BaseModel):
    """Metadata summary of an uploaded and indexed document."""

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    filename: str
    content_type: str
    file_type: str
    file_size_bytes: int = Field(ge=0)
    status: str
    error_message: str | None = None
    chunk_count: int = Field(ge=0)
    embedding_model: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    """List of tenant-isolated documents."""

    items: list[DocumentSummary]
    total: int = Field(ge=0)


class DocumentChunkRead(BaseModel):
    """Individual chunk stored for a document."""

    id: uuid.UUID
    document_id: uuid.UUID
    chunk_index: int = Field(ge=0)
    content: str
    token_estimate: int = Field(ge=0)
    page_number: int | None = None
    created_at: datetime


class DocumentDetail(DocumentSummary):
    """Document metadata along with ordered chunk previews."""

    chunks: list[DocumentChunkRead]


class DocumentSearchRequest(BaseModel):
    """Vector/hybrid similarity search query across indexed documents."""

    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    document_ids: list[uuid.UUID] | None = None
    hybrid: bool = True
    rerank: bool = True


class DocumentSearchHit(BaseModel):
    """Single retrieved chunk with fused/reranked relevance diagnostics."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    file_type: str
    chunk_index: int
    page_number: int | None = None
    content: str
    score: float
    dense_score: float | None = None
    lexical_score: float | None = None
    rerank_score: float | None = None
    retrieval_method: str = "dense"


class DocumentSearchResponse(BaseModel):
    """Ranked vector search results."""

    query: str
    hits: list[DocumentSearchHit]
    total: int = Field(ge=0)
