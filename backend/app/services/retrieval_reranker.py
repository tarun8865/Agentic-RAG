"""Hybrid sparse lexical scoring, candidate fusion, and multi-signal reranking."""

import math
import re
from collections import Counter
from dataclasses import dataclass

from app.schemas.document import DocumentSearchHit

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SEMANTIC_PARAPHRASE_MIN_DENSE = 0.72

LEXICAL_STOPWORDS = frozenset(
    {
        "about",
        "above",
        "after",
        "all",
        "also",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "been",
        "before",
        "being",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "each",
        "for",
        "from",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "him",
        "his",
        "how",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "may",
        "me",
        "might",
        "more",
        "most",
        "must",
        "my",
        "no",
        "nor",
        "not",
        "of",
        "on",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "out",
        "over",
        "please",
        "say",
        "says",
        "shall",
        "she",
        "should",
        "since",
        "so",
        "some",
        "such",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "under",
        "until",
        "up",
        "us",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
    }
)


def tokenize_for_lexical(text: str) -> list[str]:
    """Tokenize text into normalized lowercase content terms without stopwords."""
    return [
        tok
        for tok in _TOKEN_RE.findall(text.lower())
        if len(tok) >= 2 and tok not in LEXICAL_STOPWORDS
    ]


def passes_hybrid_relevance(
    *,
    score: float,
    dense_score: float,
    min_score: float,
) -> bool:
    """Allow hits meeting min_score or strongly confident dense semantic paraphrases."""
    if min_score <= 0.0:
        return True
    return score >= min_score or dense_score >= max(min_score, _SEMANTIC_PARAPHRASE_MIN_DENSE)


def _bigrams(tokens: list[str]) -> set[tuple[str, str]]:
    if len(tokens) < 2:
        return set()
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def compute_bm25_scores(
    query: str,
    documents: list[str],
    *,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    """Compute normalized BM25 [0.0, 1.0] scores for a list of candidate chunks."""
    if not documents:
        return []

    query_tokens = tokenize_for_lexical(query)
    if not query_tokens:
        return [0.0] * len(documents)

    unique_q_tokens = list(dict.fromkeys(query_tokens))
    doc_tokens_list = [tokenize_for_lexical(doc) for doc in documents]
    doc_counters = [Counter(tokens) for tokens in doc_tokens_list]
    num_docs = len(documents)
    avg_dl = sum(len(toks) for toks in doc_tokens_list) / max(1, num_docs)

    doc_freq: dict[str, int] = {
        term: sum(1 for counter in doc_counters if counter.get(term, 0) > 0)
        for term in unique_q_tokens
    }

    raw_scores: list[float] = []
    for tokens, counter in zip(doc_tokens_list, doc_counters, strict=True):
        doc_len = len(tokens)
        if doc_len == 0:
            raw_scores.append(0.0)
            continue
        score = 0.0
        for term in unique_q_tokens:
            tf = counter.get(term, 0)
            if tf == 0:
                continue
            df = doc_freq[term]
            idf = math.log((num_docs - df + 0.5) / (df + 0.5) + 1.0)
            denom = tf + k1 * (1.0 - b + b * (doc_len / max(1.0, avg_dl)))
            score += idf * ((tf * (k1 + 1.0)) / max(1e-9, denom))
        raw_scores.append(score)

    max_raw = max(raw_scores, default=0.0)
    if max_raw <= 0.0:
        return [0.0] * num_docs

    # Calibrate by query-term coverage so matching one generic word doesn't saturate to 1.0.
    normalized: list[float] = []
    for raw, counter in zip(raw_scores, doc_counters, strict=True):
        coverage = sum(1 for term in unique_q_tokens if counter.get(term, 0) > 0) / len(
            unique_q_tokens
        )
        rel = (raw / max_raw) * (coverage**1.35)
        normalized.append(round(max(0.0, min(1.0, rel)), 4))
    return normalized


@dataclass(frozen=True, slots=True)
class RankedCandidate:
    """Candidate chunk score components before producing DocumentSearchHit."""

    hit: DocumentSearchHit
    dense_score: float


def rerank_candidates(
    *,
    query: str,
    candidates: list[RankedCandidate],
    top_k: int,
    min_score: float,
    dense_weight: float = 0.65,
    sparse_weight: float = 0.25,
    phrase_weight: float = 0.10,
) -> list[DocumentSearchHit]:
    """Fuse dense vector scores with BM25 lexical, bigram phrase, and filename signals."""
    if not candidates:
        return []

    query_tokens = tokenize_for_lexical(query)
    query_bigrams = _bigrams(query_tokens)
    bm25_scores = compute_bm25_scores(query, [c.hit.content for c in candidates])

    reranked: list[DocumentSearchHit] = []
    lowered_query = " ".join(query.lower().split())

    for candidate, lexical_score in zip(candidates, bm25_scores, strict=True):
        hit = candidate.hit
        dense_score = round(max(0.0, min(1.0, candidate.dense_score)), 4)

        chunk_tokens = tokenize_for_lexical(hit.content)
        bigram_overlap = (
            len(query_bigrams & _bigrams(chunk_tokens)) / len(query_bigrams)
            if query_bigrams
            else 0.0
        )
        exact_substring = (
            1.0 if len(lowered_query) >= 6 and lowered_query in hit.content.lower() else 0.0
        )
        filename_tokens = set(tokenize_for_lexical(re.sub(r"[._-]+", " ", hit.filename)))
        filename_overlap = (
            len(set(query_tokens) & filename_tokens) / max(1, len(filename_tokens))
            if filename_tokens and query_tokens
            else 0.0
        )
        phrase_and_title_bonus = min(
            1.0,
            max(bigram_overlap, exact_substring) * 0.7 + filename_overlap * 0.6,
        )

        combined = round(
            max(
                0.0,
                min(
                    1.0,
                    dense_weight * dense_score
                    + sparse_weight * lexical_score
                    + phrase_weight * phrase_and_title_bonus,
                ),
            ),
            4,
        )

        if not passes_hybrid_relevance(
            score=combined,
            dense_score=dense_score,
            min_score=min_score,
        ):
            continue

        reranked.append(
            hit.model_copy(
                update={
                    "score": combined,
                    "dense_score": dense_score,
                    "lexical_score": lexical_score,
                    "rerank_score": combined,
                    "retrieval_method": "hybrid_reranked",
                }
            )
        )

    reranked.sort(key=lambda item: (item.score, item.dense_score or 0.0), reverse=True)
    return reranked[:top_k]
