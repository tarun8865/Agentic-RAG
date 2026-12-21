"""Deterministic extraction of durable semantic facts and episodic thread digests."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.db.models import Message
from app.schemas.memory import MemoryCategory, MemoryType

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?\n])\s+")

_SEMANTIC_RULES: tuple[tuple[re.Pattern[str], MemoryCategory, str, float], ...] = (
    (
        re.compile(r"^(?:please\s+)?remember\s+(?:that\s+)?(.+)$", re.IGNORECASE),
        "fact",
        "Saved User Note",
        0.95,
    ),
    (
        re.compile(
            r"^(?:my name is|call me|i am called)\s+([a-z0-9][a-z0-9\s.'-]{1,60})$",
            re.IGNORECASE,
        ),
        "fact",
        "User Identity",
        0.92,
    ),
    (
        re.compile(
            r"^(?:i am|i'm|my role is)\s+(?:an?\s+)?([a-z0-9][a-z0-9\s/&,'-]{2,80})$",
            re.IGNORECASE,
        ),
        "fact",
        "User Role",
        0.85,
    ),
    (
        re.compile(
            r"^(?:i\s+(?:always\s+)?prefer|my preference is|please always|"
            r"always reply|always use|respond in)\s+(.+)$",
            re.IGNORECASE,
        ),
        "preference",
        "Response Preference",
        0.88,
    ),
    (
        re.compile(
            r"^(?:i live in|i am based in|i'm based in|"
            r"my city is|my location is|my timezone is)\s+(.+)$",
            re.IGNORECASE,
        ),
        "fact",
        "Location & Timezone",
        0.82,
    ),
    (
        re.compile(
            r"^(?:we use|our (?:stack|project|app|platform|backend|frontend|database) "
            r"(?:uses|is|runs on)|my (?:stack|project) uses)\s+(.+)$",
            re.IGNORECASE,
        ),
        "project",
        "Project Stack",
        0.82,
    ),
)


@dataclass(frozen=True, slots=True)
class ExtractedMemoryCandidate:
    """Structured memory candidate ready for deduplication, embedding, and persistence."""

    memory_type: MemoryType
    category: MemoryCategory
    title: str
    content: str
    importance: float


def _compact(text: str, max_chars: int = 320) -> str:
    collapsed = " ".join(text.split()).strip()
    if len(collapsed) <= max_chars:
        return collapsed
    return f"{collapsed[: max_chars - 3].rstrip()}..."


def extract_semantic_candidates(user_text: str) -> list[ExtractedMemoryCandidate]:
    """Extract high-signal preferences, user facts, and project details from user text."""
    cleaned_input = user_text.strip()
    if len(cleaned_input) < 8:
        return []

    clauses = [item.strip() for item in _SENTENCE_SPLIT_RE.split(cleaned_input) if item.strip()]
    candidates: list[ExtractedMemoryCandidate] = []
    seen_normalized: set[str] = set()

    for clause in clauses:
        normalized_clause = " ".join(clause.split()).rstrip()
        if len(normalized_clause) < 8 or len(normalized_clause) > 360:
            continue
        is_question = normalized_clause.endswith("?")
        if is_question and not re.match(r"^(?:please\s+)?remember\b", normalized_clause, re.I):
            continue

        stripped_clause = normalized_clause.rstrip(".! ")
        for pattern, category, title, importance in _SEMANTIC_RULES:
            match = pattern.match(stripped_clause)
            if not match:
                continue

            # For explicit "remember that X", store the underlying statement cleanly.
            stored_text = match.group(1).strip() if title == "Saved User Note" else stripped_clause
            if len(stored_text) < 5:
                continue
            key = stored_text.lower()
            if key in seen_normalized:
                continue
            seen_normalized.add(key)

            formatted = stored_text[0].upper() + stored_text[1:]
            if not formatted.endswith("."):
                formatted = f"{formatted}."

            candidates.append(
                ExtractedMemoryCandidate(
                    memory_type="semantic",
                    category=category,
                    title=title,
                    content=formatted,
                    importance=importance,
                )
            )
            break

    return candidates


def build_episodic_digest(
    *,
    conversation_title: str,
    messages: Sequence[Message],
) -> ExtractedMemoryCandidate | None:
    """Summarize completed conversation turns into a compact cross-thread episodic memory."""
    user_turns = [msg.content for msg in messages if msg.role == "user" and msg.content.strip()]
    assistant_turns = [
        msg.content for msg in messages if msg.role == "assistant" and msg.content.strip()
    ]
    if not user_turns or not assistant_turns:
        return None

    topic = _compact(conversation_title, 100) or "Conversation Episode"
    recent_asks = " | ".join(_compact(text, 140) for text in user_turns[-3:])
    latest_outcome = _compact(assistant_turns[-1], 240)
    summary = (
        f"Conversation '{topic}' ({len(messages)} turns). "
        f"Topics asked: {recent_asks}. "
        f"Latest assistant outcome: {latest_outcome}"
    )

    return ExtractedMemoryCandidate(
        memory_type="episodic",
        category="conversation_summary",
        title=_compact(f"Thread: {topic}", 140),
        content=summary,
        importance=min(0.95, 0.55 + 0.05 * min(len(messages), 8)),
    )
