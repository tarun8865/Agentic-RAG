"""Tests for hybrid retrieval and cross-signal reranking."""

import uuid

from fastapi.testclient import TestClient

from app.schemas.document import DocumentSearchHit
from app.services.retrieval_reranker import (
    RankedCandidate,
    compute_bm25_scores,
    rerank_candidates,
    tokenize_for_lexical,
)
from tests.conftest import register_and_get_headers


def test_hybrid_bm25_reranker_scores_and_filename_boost(client: TestClient) -> None:
    bm25 = compute_bm25_scores(
        "RAG-2026 deployment checklist",
        [
            "General cloud hosting overview and quarterly budget guidelines.",
            "Release RAG-2026 deployment checklist covers pgvector HNSW verification.",
        ],
    )
    assert bm25[1] > bm25[0]

    headers, _ = register_and_get_headers(client, email="hybrid@acme.ai")

    doc1 = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "general_ops.txt",
                b"Cloud operations overview with generic deployment notes.",
                "text/plain",
            )
        },
    )
    assert doc1.status_code == 201

    doc2 = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "rag2026_checklist.txt",
                b"Exact code RAG-2026 confirms reranked sparse lexical retrieval.",
                "text/plain",
            )
        },
    )
    assert doc2.status_code == 201

    hybrid_resp = client.post(
        "/api/v1/documents/search",
        headers=headers,
        json={
            "query": "rag2026_checklist RAG-2026 lexical retrieval",
            "top_k": 5,
            "hybrid": True,
            "rerank": True,
        },
    )
    assert hybrid_resp.status_code == 200
    hybrid_hits = hybrid_resp.json()["hits"]
    assert len(hybrid_hits) >= 1
    assert hybrid_hits[0]["filename"] == "rag2026_checklist.txt"
    assert hybrid_hits[0]["retrieval_method"] == "hybrid_reranked"
    assert hybrid_hits[0]["lexical_score"] is not None
    assert hybrid_hits[0]["dense_score"] is not None

    dense_resp = client.post(
        "/api/v1/documents/search",
        headers=headers,
        json={
            "query": "rag2026_checklist RAG-2026 lexical retrieval",
            "top_k": 5,
            "hybrid": False,
            "rerank": False,
        },
    )
    assert dense_resp.status_code == 200
    assert dense_resp.json()["hits"][0]["retrieval_method"] == "dense"


def test_reranker_rejects_off_topic_chunks_and_filters_stopwords() -> None:
    assert tokenize_for_lexical("What is the weather for this city?") == ["weather", "city"]

    invoice_text = "Invoice #onujh8 for consulting services totaling 450 USD billed to Acme Corp."
    unrelated_query = "What is the capital city of this country?"
    assert compute_bm25_scores(unrelated_query, [invoice_text]) == [0.0]

    candidate = RankedCandidate(
        hit=DocumentSearchHit(
            chunk_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            filename="invoice-onujh8.pdf",
            file_type="pdf",
            chunk_index=0,
            page_number=1,
            content=invoice_text,
            score=0.62,
            dense_score=0.62,
        ),
        dense_score=0.62,
    )

    # Off-topic query with realistic 0.62 background dense score must be excluded at min_score=0.50
    off_topic_hits = rerank_candidates(
        query=unrelated_query,
        candidates=[candidate],
        top_k=4,
        min_score=0.50,
    )
    assert off_topic_hits == []

    # Relevant query about the invoice must pass and include filename/lexical reinforcement
    on_topic_hits = rerank_candidates(
        query="What is total amount for invoice onujh8?",
        candidates=[candidate],
        top_k=4,
        min_score=0.50,
    )
    assert len(on_topic_hits) == 1
    assert on_topic_hits[0].filename == "invoice-onujh8.pdf"
    assert on_topic_hits[0].score >= 0.50
