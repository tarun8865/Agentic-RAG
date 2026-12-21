"""Tests for PDF/DOCX/TXT ingestion, chunking, semantic vector search, and org isolation."""

from io import BytesIO

from docx import Document as DocxDocument
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.db.session import DatabaseManager
from app.main import create_app
from tests.conftest import (
    FakeEmbeddingProvider,
    FakeLLMProvider,
    register_and_get_headers,
)


def _build_sample_pdf_bytes(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content_stream = f"BT\n/F1 12 Tf\n72 720 Td\n({escaped}) Tj\nET\n".encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(content_stream)} >>\nstream\n".encode("latin-1")
            + content_stream
            + b"endstream\nendobj\n"
        ),
    ]

    buffer = BytesIO()
    buffer.write(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(buffer.tell())
        buffer.write(obj)

    xref_pos = buffer.tell()
    buffer.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buffer.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buffer.write(f"{offset:010d} 00000 n \n".encode("latin-1"))
    buffer.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n"
        ).encode("latin-1")
    )
    return buffer.getvalue()


def _build_sample_docx_bytes(paragraphs: list[str]) -> bytes:
    doc = DocxDocument()
    for para in paragraphs:
        doc.add_paragraph(para)
    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def test_upload_list_inspect_search_and_delete_documents(client: TestClient) -> None:
    headers, _ = register_and_get_headers(client, email="docs@acme.ai")

    # 1. Upload TXT, DOCX, and PDF
    txt_resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "weather_notes.txt",
                b"Open-Meteo returns hourly temperature and wind forecasts without an API key.",
                "text/plain",
            )
        },
    )
    assert txt_resp.status_code == 201, txt_resp.text
    txt_doc = txt_resp.json()
    assert txt_doc["status"] == "indexed"
    assert txt_doc["file_type"] == "txt"
    assert txt_doc["chunk_count"] >= 1

    docx_bytes = _build_sample_docx_bytes(
        ["Frankfurter API provides foreign exchange reference rates published by the ECB."]
    )
    docx_resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "fx_guide.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert docx_resp.status_code == 201, docx_resp.text
    assert docx_resp.json()["file_type"] == "docx"

    pdf_bytes = _build_sample_pdf_bytes(
        "pgvector stores 768 dimensional embeddings for Nexus AI document search."
    )
    pdf_resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("vector_spec.pdf", pdf_bytes, "application/pdf")},
    )
    assert pdf_resp.status_code == 201, pdf_resp.text
    pdf_doc = pdf_resp.json()
    assert pdf_doc["file_type"] == "pdf"
    assert pdf_doc["chunks"][0]["page_number"] == 1

    # 2. List & filter
    list_resp = client.get("/api/v1/documents", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 3

    filtered = client.get("/api/v1/documents?search=vector", headers=headers)
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1

    # 3. Detail
    detail_resp = client.get(f"/api/v1/documents/{pdf_doc['id']}", headers=headers)
    assert detail_resp.status_code == 200
    assert "pgvector" in detail_resp.json()["chunks"][0]["content"]

    # 4. Semantic vector search ranks the matching document first
    search_resp = client.post(
        "/api/v1/documents/search",
        headers=headers,
        json={"query": "pgvector embeddings Nexus AI", "top_k": 3},
    )
    assert search_resp.status_code == 200
    hits = search_resp.json()["hits"]
    assert len(hits) >= 1
    assert hits[0]["filename"] == "vector_spec.pdf"
    assert hits[0]["score"] > 0

    # 5. Delete cascades chunks
    del_resp = client.delete(f"/api/v1/documents/{pdf_doc['id']}", headers=headers)
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/documents/{pdf_doc['id']}", headers=headers).status_code == 404


def test_upload_rejects_unsupported_and_empty_files(client: TestClient) -> None:
    headers, _ = register_and_get_headers(client, email="validate@acme.ai")

    bad_ext = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("script.py", b"print('hi')", "text/x-python")},
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["error"]["code"] == "BAD_REQUEST"

    empty_txt = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("empty.txt", b"   \n  ", "text/plain")},
    )
    assert empty_txt.status_code == 400
    assert empty_txt.json()["error"]["code"] == "BAD_REQUEST"


def test_document_isolation_across_organizations(client: TestClient) -> None:
    org_a_headers, _ = register_and_get_headers(
        client, email="doc_a@orga.io", organization_name="Org Alpha"
    )
    org_b_headers, _ = register_and_get_headers(
        client, email="doc_b@orgb.io", organization_name="Org Beta"
    )

    upload = client.post(
        "/api/v1/documents/upload",
        headers=org_a_headers,
        files={"file": ("secret_roadmap.txt", b"Confidential Org Alpha Q4 plans", "text/plain")},
    )
    assert upload.status_code == 201
    doc_id = upload.json()["id"]

    assert client.get("/api/v1/documents", headers=org_b_headers).json()["total"] == 0
    assert client.get(f"/api/v1/documents/{doc_id}", headers=org_b_headers).status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=org_b_headers).status_code == 404

    cross_search = client.post(
        "/api/v1/documents/search",
        headers=org_b_headers,
        json={"query": "Confidential Org Alpha plans", "top_k": 5},
    )
    assert cross_search.status_code == 200
    assert cross_search.json()["total"] == 0


def test_failed_embedding_marks_document_failed(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    failing_embed = FakeEmbeddingProvider(
        fail_with=ServiceUnavailableError("Ollama embedding service unreachable")
    )
    failing_app = create_app(
        settings=test_settings,
        db_manager=db_manager,
        llm_provider=FakeLLMProvider(),
        embedding_provider=failing_embed,
    )

    with TestClient(failing_app, raise_server_exceptions=False) as local_client:
        headers, _ = register_and_get_headers(local_client, email="embedfail@acme.ai")
        resp = local_client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={"file": ("notes.txt", b"Sample text to embed", "text/plain")},
        )
        assert resp.status_code == 503

        listed = local_client.get("/api/v1/documents", headers=headers)
        assert listed.status_code == 200
        assert listed.json()["items"][0]["status"] == "failed"
        assert "unreachable" in (listed.json()["items"][0]["error_message"] or "").lower()
