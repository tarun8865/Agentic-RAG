"""Document upload, management, and semantic vector search endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db_session,
    get_embedding_provider,
)
from app.core.config import Settings
from app.db.models import User
from app.schemas.document import (
    DocumentDetail,
    DocumentListResponse,
    DocumentSearchRequest,
    DocumentSearchResponse,
)
from app.services import document_service
from app.services.embedding_provider import EmbeddingProvider

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post(
    "/upload",
    response_model=DocumentDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Upload, parse, chunk, and embed a document",
)
async def upload_document(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File(...)],
) -> DocumentDetail:
    """Ingest a PDF, DOCX, or TXT document into the organization's vector index."""
    raw_bytes = await file.read()
    return await document_service.ingest_document(
        session,
        organization_id=current_user.organization_id,
        user_id=current_user.id,
        filename=file.filename or "untitled",
        content_type=file.content_type or "application/octet-stream",
        raw_bytes=raw_bytes,
        embedding_provider=embedding_provider,
        settings=settings,
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List indexed documents for current organization",
)
async def list_documents(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    search: Annotated[str | None, Query(max_length=120)] = None,
) -> DocumentListResponse:
    """Return uploaded documents scoped to the authenticated user's organization."""
    return await document_service.list_documents(
        session,
        organization_id=current_user.organization_id,
        search=search,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentDetail,
    summary="Get document metadata and extracted chunks",
)
async def get_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DocumentDetail:
    """Fetch a document and its chunk previews after verifying organization ownership."""
    return await document_service.get_document_detail(
        session,
        document_id=document_id,
        organization_id=current_user.organization_id,
    )


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete document and vector chunks",
)
async def delete_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    """Delete an organization's document and cascade remove its vector embeddings."""
    await document_service.delete_document(
        session,
        document_id=document_id,
        organization_id=current_user.organization_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/search",
    response_model=DocumentSearchResponse,
    summary="Semantic vector search across indexed documents",
)
async def search_documents(
    payload: DocumentSearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> DocumentSearchResponse:
    """Search document chunks by semantic vector similarity within the organization."""
    hits = await document_service.search_documents(
        session,
        organization_id=current_user.organization_id,
        query=payload.query,
        embedding_provider=embedding_provider,
        top_k=payload.top_k,
        min_score=payload.min_score,
        document_ids=payload.document_ids,
        hybrid=payload.hybrid,
        rerank=payload.rerank,
    )
    return DocumentSearchResponse(
        query=payload.query.strip(),
        hits=hits,
        total=len(hits),
    )
