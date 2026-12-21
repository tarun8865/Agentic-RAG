"""Text chunking pipeline built on LangChain text splitters."""

from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.services.document_parser import ParsedSection


@dataclass(frozen=True, slots=True)
class TextChunk:
    """Chunk produced from a parsed document section."""

    chunk_index: int
    content: str
    token_estimate: int
    page_number: int | None = None


def chunk_sections(
    sections: list[ParsedSection],
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[TextChunk]:
    """Split extracted sections into overlapping chunks while preserving page attribution."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    chunks: list[TextChunk] = []
    index = 0
    for section in sections:
        pieces = splitter.split_text(section.text)
        for piece in pieces:
            cleaned = piece.strip()
            if not cleaned:
                continue
            chunks.append(
                TextChunk(
                    chunk_index=index,
                    content=cleaned,
                    token_estimate=max(1, len(cleaned) // 4),
                    page_number=section.page_number,
                )
            )
            index += 1

    return chunks
