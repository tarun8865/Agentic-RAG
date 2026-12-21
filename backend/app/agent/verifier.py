"""Evidence verification, citation deduplication, and retry judgment for Phase 7."""

import re

from app.schemas.agent import AgentExecutionPlan, EvidenceVerificationResult, VerificationStatus
from app.schemas.conversation import CitationItem
from app.schemas.document import DocumentSearchHit
from app.schemas.memory import MemorySearchHit
from app.schemas.tools import ToolExecutionResult
from app.services.retrieval_reranker import LEXICAL_STOPWORDS

_WORD_RE = re.compile(r"[a-zA-Z0-9_.-]{3,}")
_BROAD_DOC_CUES = frozenset(
    {
        "document",
        "documents",
        "doc",
        "docs",
        "pdf",
        "docx",
        "txt",
        "file",
        "files",
        "uploaded",
        "knowledge",
    }
)
_BROAD_SUMMARY_TERMS = frozenset(
    {
        "base",
        "brief",
        "check",
        "content",
        "contents",
        "describe",
        "detail",
        "details",
        "explain",
        "extract",
        "give",
        "highlight",
        "highlights",
        "inside",
        "key",
        "main",
        "overview",
        "points",
        "read",
        "review",
        "show",
        "summarize",
        "summary",
        "takeaways",
    }
)
_STOPWORDS = LEXICAL_STOPWORDS | _BROAD_DOC_CUES | _BROAD_SUMMARY_TERMS


def is_broad_document_query(query: str) -> bool:
    """Return True when the user asks to summarize uploaded files without a specific topic."""
    words = {tok.lower() for tok in re.findall(r"[a-zA-Z0-9]+", query)}
    if not (words & _BROAD_DOC_CUES):
        return False
    remaining_topics = [tok for tok in words if len(tok) >= 2 and tok not in _STOPWORDS]
    return len(remaining_topics) == 0


def build_keyword_retry_query(original_query: str) -> str | None:
    """Extract focused content keywords when an initial natural-language RAG query misses."""
    tokens = [tok for tok in _WORD_RE.findall(original_query) if tok.lower() not in _STOPWORDS]
    if not tokens:
        return None
    rewritten = " ".join(dict.fromkeys(tokens))
    if rewritten.lower() == " ".join(original_query.split()).lower():
        return None
    return rewritten


def verify_collected_evidence(
    *,
    plan: AgentExecutionPlan,
    document_hits: list[DocumentSearchHit],
    memory_hits: list[MemorySearchHit],
    tool_results: list[ToolExecutionResult],
    tool_errors: list[str],
    retry_count: int,
    max_retries: int,
) -> tuple[EvidenceVerificationResult, list[CitationItem]]:
    """Validate retrieved evidence quality, build indexed citations, and check retry rules."""
    citations: list[CitationItem] = []

    for hit in document_hits:
        snippet = hit.content[:280].strip()
        if len(hit.content) > 280:
            snippet = f"{snippet}..."
        citations.append(
            CitationItem(
                source_type="document",
                title=hit.filename,
                snippet=snippet,
                metadata={
                    "citation_index": len(citations) + 1,
                    "document_id": str(hit.document_id),
                    "chunk_id": str(hit.chunk_id),
                    "chunk_index": hit.chunk_index,
                    "page_number": hit.page_number,
                    "score": hit.score,
                    "file_type": hit.file_type,
                },
            )
        )

    for mem_hit in memory_hits:
        rec = mem_hit.memory
        snippet = rec.content[:280].strip()
        if len(rec.content) > 280:
            snippet = f"{snippet}..."
        citations.append(
            CitationItem(
                source_type="memory",
                title=rec.title,
                snippet=snippet,
                metadata={
                    "citation_index": len(citations) + 1,
                    "memory_id": str(rec.id),
                    "memory_type": rec.memory_type,
                    "category": rec.category,
                    "score": mem_hit.score,
                },
            )
        )

    seen_urls: set[str] = set()
    for tool_res in tool_results:
        for cit in tool_res.citations:
            dedup_key = f"{cit.source_type}:{cit.url or cit.title}"
            if dedup_key in seen_urls:
                continue
            seen_urls.add(dedup_key)
            citations.append(
                cit.model_copy(
                    update={
                        "metadata": {
                            **cit.metadata,
                            "citation_index": len(citations) + 1,
                            "tool_name": tool_res.tool_name,
                        }
                    }
                )
            )

    warnings: list[str] = list(tool_errors)
    successful_tools = sum(1 for item in tool_results if item.ok)
    evidence_count = len(document_hits) + len(memory_hits) + successful_tools

    # Bounded fallback retry when Document RAG returned nothing on a conversational query
    if (
        plan.use_documents
        and not document_hits
        and retry_count < max_retries
        and plan.document_query
        and build_keyword_retry_query(plan.document_query) is not None
    ):
        return (
            EvidenceVerificationResult(
                status="partial",
                grounding_score=0.0,
                evidence_count=evidence_count,
                needs_retry=True,
                retry_reason="Document RAG returned 0 hits; retrying with focused keywords.",
                warnings=warnings,
                notes="Retrying document search with keyword extraction.",
            ),
            citations,
        )

    retrieval_planned = plan.use_documents or plan.use_memory or bool(plan.tool_calls)
    if not retrieval_planned:
        return (
            EvidenceVerificationResult(
                status="no_retrieval",
                grounding_score=1.0,
                evidence_count=0,
                needs_retry=False,
                warnings=[],
                notes="Answered from short-term session context and model knowledge.",
            ),
            citations,
        )

    scores: list[float] = []
    scores.extend(hit.score for hit in document_hits)
    scores.extend(hit.score for hit in memory_hits)
    scores.extend(1.0 for res in tool_results if res.ok)
    avg_score = round(sum(scores) / len(scores), 3) if scores else 0.0

    status: VerificationStatus
    if tool_errors and evidence_count == 0:
        status = "insufficient"
        notes = "Planned live tool retrieval failed; disclose unavailability clearly."
    elif tool_errors:
        status = "partial"
        notes = "Partial evidence verified; at least one live API call encountered an error."
    elif evidence_count > 0:
        status = "verified"
        notes = f"Verified {evidence_count} evidence source(s) across selected retrieval channels."
    elif plan.tool_calls and successful_tools == 0:
        status = "insufficient"
        notes = "No usable live API evidence retrieved."
    else:
        status = "no_retrieval"
        notes = "No indexed documents or prior memories matched; using short-term session context."

    return (
        EvidenceVerificationResult(
            status=status,
            grounding_score=avg_score,
            evidence_count=evidence_count,
            needs_retry=False,
            warnings=warnings,
            notes=notes,
        ),
        citations,
    )
