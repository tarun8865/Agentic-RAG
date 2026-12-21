"""Document parsing utilities for PDF, DOCX, and plain-text uploads."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Literal

from docx import Document as DocxDocument
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.exceptions import BadRequestError

SupportedFileType = Literal["pdf", "docx", "txt"]

_EXTENSION_MAP: dict[str, SupportedFileType] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
}


@dataclass(frozen=True, slots=True)
class ParsedSection:
    """Extracted text segment with optional 1-based page attribution."""

    text: str
    page_number: int | None = None


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    """Normalized document output ready for chunking."""

    filename: str
    file_type: SupportedFileType
    sections: list[ParsedSection]


def _normalize_whitespace(text: str) -> str:
    cleaned = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in cleaned.split("\n")]
    return "\n".join(lines).strip()


def _parse_txt(raw_bytes: bytes) -> list[ParsedSection]:
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        decoded = raw_bytes.decode("latin-1")
    normalized = _normalize_whitespace(decoded)
    return [ParsedSection(text=normalized)] if normalized else []


def _parse_pdf(raw_bytes: bytes) -> list[ParsedSection]:
    try:
        reader = PdfReader(BytesIO(raw_bytes))
    except PdfReadError as exc:
        raise BadRequestError("Uploaded PDF is corrupted or unreadable.") from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception as exc:
            raise BadRequestError("Encrypted PDFs are not supported.") from exc
        if not decrypted:
            raise BadRequestError("Encrypted PDFs are not supported.")

    sections: list[ParsedSection] = []
    for idx, page in enumerate(reader.pages, start=1):
        extracted = _normalize_whitespace(page.extract_text() or "")
        if extracted:
            sections.append(ParsedSection(text=extracted, page_number=idx))
    return sections


def _parse_docx(raw_bytes: bytes) -> list[ParsedSection]:
    try:
        document = DocxDocument(BytesIO(raw_bytes))
    except Exception as exc:
        raise BadRequestError("Uploaded DOCX file is corrupted or unreadable.") from exc

    blocks: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            blocks.append(text)

    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                blocks.append(" | ".join(cells))

    joined = _normalize_whitespace("\n\n".join(blocks))
    return [ParsedSection(text=joined)] if joined else []


def parse_document_bytes(
    *,
    filename: str,
    raw_bytes: bytes,
    max_size_bytes: int,
) -> ParsedDocument:
    """Validate and extract normalized text sections from an uploaded file."""
    raw_name = (filename or "").replace("\x00", "").replace("\\", "/")
    safe_name = Path(raw_name).name.strip()
    if not safe_name:
        raise BadRequestError("Uploaded file must include a filename.")

    ext = Path(safe_name).suffix.lower()
    file_type = _EXTENSION_MAP.get(ext)
    if file_type is None:
        raise BadRequestError("Unsupported file type. Allowed formats: PDF, DOCX, TXT.")

    if not raw_bytes:
        raise BadRequestError("Uploaded file is empty.")
    if len(raw_bytes) > max_size_bytes:
        limit_mb = round(max_size_bytes / (1024 * 1024), 1)
        raise BadRequestError(f"File exceeds maximum upload size of {limit_mb} MB.")

    if file_type == "pdf":
        sections = _parse_pdf(raw_bytes)
    elif file_type == "docx":
        sections = _parse_docx(raw_bytes)
    else:
        sections = _parse_txt(raw_bytes)

    if not sections:
        raise BadRequestError("Uploaded document contains no extractable text.")

    return ParsedDocument(
        filename=safe_name,
        file_type=file_type,
        sections=sections,
    )
