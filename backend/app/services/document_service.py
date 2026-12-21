"""Tenant-isolated document ingestion, management, and pgvector similarity search."""

import hashlib
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.exceptions import AppError, BadRequestError, NotFoundError
from app.db.base import utc_now
from app.db.models import Document, DocumentChunk
from app.schemas.document import (
    DocumentChunkRead,
    DocumentDetail,
    DocumentListResponse,
    DocumentSearchHit,
    DocumentSummary,
)
from app.services.chunking import chunk_sections
from app.services.document_parser import parse_document_bytes
from app.services.embedding_provider import EmbeddingProvider
from app.services.retrieval_reranker import (
    RankedCandidate,
    compute_bm25_scores,
    passes_hybrid_relevance,
    rerank_candidates,
    tokenize_for_lexical,
)
from app.services.vector_utils import cosine_similarity

_EMBED_BATCH_SIZE = 32


def _to_document_summary(doc: Document) -> DocumentSummary:
    return DocumentSummary(
        id=doc.id,
        organization_id=doc.organization_id,
        user_id=doc.user_id,
        filename=doc.filename,
        content_type=doc.content_type,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        status=doc.status,
        error_message=doc.error_message,
        chunk_count=doc.chunk_count,
        embedding_model=doc.embedding_model,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _to_chunk_read(chunk: DocumentChunk) -> DocumentChunkRead:
    return DocumentChunkRead(
        id=chunk.id,
        document_id=chunk.document_id,
        chunk_index=chunk.chunk_index,
        content=chunk.content,
        token_estimate=chunk.token_estimate,
        page_number=chunk.page_number,
        created_at=chunk.created_at,
    )


async def _get_owned_document(
    session: AsyncSession,
    *,
    document_id: uuid.UUID,
    organization_id: uuid.UUID,
    include_chunks: bool = False,
) -> Document:
    stmt = select(Document).where(
        Document.id == document_id,
        Document.organization_id == organization_id,
    )
    if include_chunks:
        stmt = stmt.options(selectinload(Document.chunks))
    document = await session.scalar(stmt)
    if document is None:
        raise NotFoundError("Document not found")
    return document


async def ingest_document(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    filename: str,
    content_type: str,
    raw_bytes: bytes,
    embedding_provider: EmbeddingProvider,
    settings: Settings,
) -> DocumentDetail:
    """Parse, chunk, embed, and persist an uploaded document for an organization."""
    parsed = parse_document_bytes(
        filename=filename,
        raw_bytes=raw_bytes,
        max_size_bytes=settings.max_upload_size_bytes,
    )
    chunks = chunk_sections(
        parsed.sections,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    if not chunks:
        raise BadRequestError("Uploaded document produced zero indexable chunks.")

    checksum = hashlib.sha256(raw_bytes).hexdigest()
    document = Document(
        organization_id=organization_id,
        user_id=user_id,
        filename=parsed.filename,
        content_type=content_type or "application/octet-stream",
        file_type=parsed.file_type,
        file_size_bytes=len(raw_bytes),
        checksum_sha256=checksum,
        status="processing",
        chunk_count=0,
        embedding_model=embedding_provider.model_name,
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)
    doc_id = document.id

    try:
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), _EMBED_BATCH_SIZE):
            batch = chunks[start : start + _EMBED_BATCH_SIZE]
            batch_vectors = await embedding_provider.embed_documents(
                [item.content for item in batch]
            )
            vectors.extend(batch_vectors)

        chunk_models = [
            DocumentChunk(
                document_id=doc_id,
                organization_id=organization_id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                token_estimate=chunk.token_estimate,
                page_number=chunk.page_number,
                metadata_json={"filename": parsed.filename, "file_type": parsed.file_type},
                embedding=vector,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        session.add_all(chunk_models)
        document.status = "indexed"
        document.chunk_count = len(chunk_models)
        document.updated_at = utc_now()
        await session.commit()
    except Exception as exc:
        await session.rollback()
        failed_doc = await session.scalar(select(Document).where(Document.id == doc_id))
        if failed_doc is not None:
            failed_doc.status = "failed"
            failed_doc.error_message = (
                exc.message
                if isinstance(exc, AppError)
                else f"Ingestion error: {type(exc).__name__}"
            )
            failed_doc.updated_at = utc_now()
            await session.commit()
        raise

    return await get_document_detail(
        session,
        document_id=doc_id,
        organization_id=organization_id,
    )


async def list_documents(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    search: str | None = None,
) -> DocumentListResponse:
    """List documents belonging to the organization ordered newest first."""
    filters = [Document.organization_id == organization_id]
    if search and search.strip():
        filters.append(Document.filename.ilike(f"%{search.strip()}%"))

    total = await session.scalar(select(func.count(Document.id)).where(*filters)) or 0
    stmt = (
        select(Document)
        .where(*filters)
        .order_by(Document.created_at.desc(), Document.filename.asc())
    )
    docs = list((await session.scalars(stmt)).all())
    return DocumentListResponse(
        items=[_to_document_summary(doc) for doc in docs],
        total=int(total),
    )


async def get_document_detail(
    session: AsyncSession,
    *,
    document_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> DocumentDetail:
    """Fetch a single tenant-owned document with ordered chunks."""
    document = await _get_owned_document(
        session,
        document_id=document_id,
        organization_id=organization_id,
        include_chunks=True,
    )
    ordered_chunks = sorted(document.chunks, key=lambda chunk: chunk.chunk_index)
    summary = _to_document_summary(document)
    return DocumentDetail(
        **summary.model_dump(),
        chunks=[_to_chunk_read(chunk) for chunk in ordered_chunks],
    )


async def delete_document(
    session: AsyncSession,
    *,
    document_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> None:
    """Delete a tenant-owned document and cascade delete all its vector chunks."""
    document = await _get_owned_document(
        session,
        document_id=document_id,
        organization_id=organization_id,
    )
    await session.delete(document)
    await session.commit()


async def search_documents(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    query: str,
    embedding_provider: EmbeddingProvider,
    top_k: int = 4,
    min_score: float = 0.2,
    document_ids: list[uuid.UUID] | None = None,
    hybrid: bool = True,
    rerank: bool = True,
    dense_weight: float = 0.65,
    sparse_weight: float = 0.25,
    phrase_weight: float = 0.10,
) -> list[DocumentSearchHit]:
    """Perform dense or hybrid sparse+dense vector search scoped to the organization."""
    cleaned_query = query.strip()
    if not cleaned_query:
        raise BadRequestError("Search query cannot be empty.")

    doc_filters = [
        Document.organization_id == organization_id,
        Document.status == "indexed",
    ]
    if document_ids:
        doc_filters.append(Document.id.in_(document_ids))

    indexed_count = await session.scalar(select(func.count(Document.id)).where(*doc_filters)) or 0
    if indexed_count == 0:
        return []

    query_vector = await embedding_provider.embed_query(cleaned_query)
    bind = session.get_bind()
    dialect_name = bind.dialect.name if bind is not None else "postgresql"

    candidate_limit = max(top_k * 4, 16) if hybrid else top_k
    candidates_by_id: dict[uuid.UUID, RankedCandidate] = {}

    if dialect_name == "postgresql":
        distance_expr = DocumentChunk.embedding.cosine_distance(query_vector)
        stmt = (
            select(
                DocumentChunk,
                Document.filename,
                Document.file_type,
                distance_expr.label("distance"),
            )
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(*doc_filters, DocumentChunk.organization_id == organization_id)
            .order_by(distance_expr.asc())
            .limit(candidate_limit)
        )
        rows = (await session.execute(stmt)).all()
        for chunk, filename, file_type, distance in rows:
            dense_score = round(max(0.0, min(1.0, 1.0 - float(distance))), 4)
            hit = DocumentSearchHit(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                filename=filename,
                file_type=file_type,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                content=chunk.content,
                score=dense_score,
                dense_score=dense_score,
                retrieval_method="dense",
            )
            candidates_by_id[chunk.id] = RankedCandidate(hit=hit, dense_score=dense_score)

        # Supplement dense candidates with sparse lexical term matches so exact tokens/IDs surface.
        if hybrid:
            lexical_terms = tokenize_for_lexical(cleaned_query)[:6]
            if lexical_terms:
                term_clauses = [
                    or_(
                        DocumentChunk.content.ilike(f"%{term}%"),
                        Document.filename.ilike(f"%{term}%"),
                    )
                    for term in lexical_terms
                ]
                sparse_stmt = (
                    select(
                        DocumentChunk,
                        Document.filename,
                        Document.file_type,
                        distance_expr.label("distance"),
                    )
                    .join(Document, DocumentChunk.document_id == Document.id)
                    .where(
                        *doc_filters,
                        DocumentChunk.organization_id == organization_id,
                        or_(*term_clauses),
                    )
                    .limit(candidate_limit)
                )
                sparse_rows = (await session.execute(sparse_stmt)).all()
                for chunk, filename, file_type, distance in sparse_rows:
                    if chunk.id in candidates_by_id:
                        continue
                    dense_score = round(max(0.0, min(1.0, 1.0 - float(distance))), 4)
                    hit = DocumentSearchHit(
                        chunk_id=chunk.id,
                        document_id=chunk.document_id,
                        filename=filename,
                        file_type=file_type,
                        chunk_index=chunk.chunk_index,
                        page_number=chunk.page_number,
                        content=chunk.content,
                        score=dense_score,
                        dense_score=dense_score,
                        retrieval_method="sparse_candidate",
                    )
                    candidates_by_id[chunk.id] = RankedCandidate(hit=hit, dense_score=dense_score)
    else:
        # Fallback cosine scoring for non-pgvector test dialects (SQLite).
        fallback_stmt = (
            select(DocumentChunk, Document.filename, Document.file_type)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(*doc_filters, DocumentChunk.organization_id == organization_id)
        )
        fallback_rows = (await session.execute(fallback_stmt)).all()
        for chunk, filename, file_type in fallback_rows:
            dense_score = round(cosine_similarity(query_vector, list(chunk.embedding)), 4)
            hit = DocumentSearchHit(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                filename=filename,
                file_type=file_type,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                content=chunk.content,
                score=dense_score,
                dense_score=dense_score,
                retrieval_method="dense",
            )
            candidates_by_id[chunk.id] = RankedCandidate(hit=hit, dense_score=dense_score)

    candidates = list(candidates_by_id.values())
    if not candidates:
        return []

    if not hybrid:
        dense_only = [c.hit for c in candidates if c.dense_score >= min_score]
        dense_only.sort(key=lambda item: item.score, reverse=True)
        return dense_only[:top_k]

    if rerank:
        return rerank_candidates(
            query=cleaned_query,
            candidates=candidates,
            top_k=top_k,
            min_score=min_score,
            dense_weight=dense_weight,
            sparse_weight=sparse_weight,
            phrase_weight=phrase_weight,
        )

    bm25_scores = compute_bm25_scores(cleaned_query, [c.hit.content for c in candidates])
    fused_hits: list[DocumentSearchHit] = []
    for candidate, lexical_score in zip(candidates, bm25_scores, strict=True):
        fused = round(max(0.0, min(1.0, 0.7 * candidate.dense_score + 0.3 * lexical_score)), 4)
        if not passes_hybrid_relevance(
            score=fused,
            dense_score=candidate.dense_score,
            min_score=min_score,
        ):
            continue
        fused_hits.append(
            candidate.hit.model_copy(
                update={
                    "score": fused,
                    "dense_score": candidate.dense_score,
                    "lexical_score": lexical_score,
                    "retrieval_method": "hybrid",
                }
            )
        )
    fused_hits.sort(key=lambda item: item.score, reverse=True)
    return fused_hits[:top_k]
