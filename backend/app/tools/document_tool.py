"""Document RAG retrieval tool wrapping tenant-isolated pgvector similarity search."""

from app.core.config import Settings
from app.schemas.conversation import CitationItem
from app.schemas.tools import (
    DocumentSearchToolInput,
    ToolCredentialStatus,
    ToolExecutionResult,
    ToolParameterField,
)
from app.services import document_service
from app.tools.base import RetrievalTool, ToolExecutionContext, truncate_text


class DocumentRetrievalTool(RetrievalTool[DocumentSearchToolInput]):
    """Search organization-isolated indexed documents via pgvector cosine similarity."""

    name = "document_search"
    display_name = "Document RAG Search"
    category = "document_rag"
    source_type = "document"
    description = (
        "Embed a natural-language query and retrieve top matching chunks from uploaded "
        "Knowledge Base documents."
    )
    input_model = DocumentSearchToolInput
    parameters = (
        ToolParameterField(
            name="query",
            type="string",
            required=True,
            description="Natural-language search query over uploaded documents.",
            default="architecture vector retrieval",
        ),
        ToolParameterField(
            name="top_k",
            type="integer",
            required=False,
            description="Maximum matching chunks to retrieve (1-20).",
            default=4,
        ),
        ToolParameterField(
            name="min_score",
            type="number",
            required=False,
            description="Minimum relevance threshold (0.0-1.0).",
            default=0.50,
        ),
    )
    example_arguments = {
        "query": "How does retrieval work?",
        "top_k": 4,
        "min_score": 0.50,
    }

    def credential_status(self, settings: Settings) -> ToolCredentialStatus:
        return ToolCredentialStatus(
            required=False,
            configured=True,
            mode="configured",
            env_var="OLLAMA_EMBED_MODEL",
            detail=f"Local pgvector + Ollama embeddings ({settings.ollama_embed_model}) active.",
        )

    async def run(
        self,
        args: DocumentSearchToolInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        hits = await document_service.search_documents(
            context.session,
            organization_id=context.organization_id,
            query=args.query,
            embedding_provider=context.embedding_provider,
            top_k=args.top_k,
            min_score=args.min_score,
            document_ids=args.document_ids,
        )

        citations = [
            CitationItem(
                source_type=self.source_type,
                title=hit.filename,
                url=None,
                snippet=truncate_text(hit.content, 400),
                metadata={
                    "document_id": str(hit.document_id),
                    "chunk_id": str(hit.chunk_id),
                    "chunk_index": hit.chunk_index,
                    "page_number": hit.page_number,
                    "file_type": hit.file_type,
                    "score": hit.score,
                },
            )
            for hit in hits
        ]

        if hits:
            top = hits[0]
            summary = (
                f"Retrieved {len(hits)} document chunk(s) matching '{args.query}'. "
                f"Top match: {top.filename} (similarity {top.score:.2f})."
            )
        else:
            summary = (
                f"No indexed document chunks met minimum similarity {args.min_score:.2f} "
                f"for '{args.query}'."
            )

        return self.make_result(
            summary=summary,
            data={
                "query": args.query,
                "total_hits": len(hits),
                "hits": [
                    {
                        "chunk_id": str(hit.chunk_id),
                        "document_id": str(hit.document_id),
                        "filename": hit.filename,
                        "file_type": hit.file_type,
                        "chunk_index": hit.chunk_index,
                        "page_number": hit.page_number,
                        "score": hit.score,
                        "content": hit.content,
                    }
                    for hit in hits
                ],
            },
            citations=citations,
            metadata={"embedding_model": context.embedding_provider.model_name},
        )
