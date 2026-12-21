"""Tests for LLM model discovery, SSE streaming chat, and grounded Document RAG."""

import json

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from tests.conftest import (
    FakeEmbeddingProvider,
    FakeLLMProvider,
    make_failing_llm,
    register_and_get_headers,
)


def _parse_sse_events(raw_body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_line = "{}"
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_line = line[len("data:") :].strip()
        events.append((event_name, json.loads(data_line)))
    return events


def test_list_llm_models_requires_auth_and_returns_models(client: TestClient) -> None:
    unauth = client.get("/api/v1/llm/models")
    assert unauth.status_code == 401

    headers, _ = register_and_get_headers(client, email="models@acme.ai")
    resp = client.get("/api/v1/llm/models", headers=headers)

    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "ollama"
    assert body["reachable"] is True
    assert body["default_model"] == "gemma3:1B"
    assert body["models"][0]["name"] == "gemma3:1B"


def test_streaming_chat_creates_thread_streams_tokens_and_persists_turns(
    client: TestClient,
    fake_llm: FakeLLMProvider,
) -> None:
    headers, _ = register_and_get_headers(client, email="chat@acme.ai")

    stream_resp = client.post(
        "/api/v1/chat/stream",
        json={"message": "Explain Agentic RAG briefly."},
        headers=headers,
    )

    assert stream_resp.status_code == 200
    assert stream_resp.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse_events(stream_resp.text)
    event_names = [name for name, _ in events]
    assert event_names[0] == "meta"
    assert event_names[-1] == "done"
    assert event_names[1:-1] == ["delta", "delta", "delta"]

    meta = events[0][1]
    done = events[-1][1]
    conversation_id = str(meta["conversation_id"])
    assert meta["model"] == "gemma3:1B"
    assert meta["citations"] == []
    assert "".join(str(data["content"]) for name, data in events if name == "delta") == (
        "Hello from Nexus AI."
    )

    assistant_msg = done["assistant_message"]
    assert isinstance(assistant_msg, dict)
    assert assistant_msg["content"] == "Hello from Nexus AI."
    assert assistant_msg["token_count"] == 18

    detail_resp = client.get(f"/api/v1/conversations/{conversation_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["title"] == "Explain Agentic RAG briefly."
    assert [msg["role"] for msg in detail["messages"]] == ["user", "assistant"]

    second_resp = client.post(
        "/api/v1/chat/stream",
        json={
            "conversation_id": conversation_id,
            "message": "Now summarize it in one sentence.",
            "model": "gemma3:1B",
        },
        headers=headers,
    )
    assert second_resp.status_code == 200
    assert len(fake_llm.recorded_calls) == 2
    second_turns = fake_llm.recorded_calls[1]["messages"]
    assert isinstance(second_turns, list)
    assert [turn.role for turn in second_turns] == ["system", "user", "assistant", "user"]


def test_streaming_chat_retrieves_documents_and_persists_citations(
    client: TestClient,
    fake_llm: FakeLLMProvider,
) -> None:
    headers, _ = register_and_get_headers(client, email="ragchat@acme.ai")

    upload = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "platform_handbook.txt",
                b"Nexus AI uses PostgreSQL with pgvector for semantic retrieval and citations.",
                "text/plain",
            )
        },
    )
    assert upload.status_code == 201, upload.text

    stream_resp = client.post(
        "/api/v1/chat/stream",
        json={
            "message": "How does Nexus AI handle semantic retrieval?",
            "use_documents": True,
        },
        headers=headers,
    )
    assert stream_resp.status_code == 200
    events = _parse_sse_events(stream_resp.text)
    meta = events[0][1]
    done = events[-1][1]

    citations = meta["citations"]
    assert isinstance(citations, list)
    assert len(citations) == 1
    assert citations[0]["source_type"] == "document"
    assert citations[0]["title"] == "platform_handbook.txt"

    # Grounded context injected into LLM turns
    turns = fake_llm.recorded_calls[0]["messages"]
    assert isinstance(turns, list)
    assert any("Retrieved Knowledge Base Context" in turn.content for turn in turns)

    assistant_msg = done["assistant_message"]
    assert isinstance(assistant_msg, dict)
    assert len(assistant_msg["citations"]) == 1


def test_streaming_chat_enforces_organization_isolation(client: TestClient) -> None:
    org_a_headers, _ = register_and_get_headers(
        client, email="orga@nexus.ai", organization_name="Org A"
    )
    org_b_headers, _ = register_and_get_headers(
        client, email="orgb@nexus.ai", organization_name="Org B"
    )

    created = client.post(
        "/api/v1/conversations",
        json={"title": "Org A Private Thread"},
        headers=org_a_headers,
    )
    conv_id = created.json()["id"]

    cross_org_resp = client.post(
        "/api/v1/chat/stream",
        json={"conversation_id": conv_id, "message": "Leak private context"},
        headers=org_b_headers,
    )
    assert cross_org_resp.status_code == 404
    assert cross_org_resp.json()["error"]["code"] == "NOT_FOUND"


def test_streaming_chat_emits_error_event_when_ollama_unavailable(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    failing_app = create_app(
        settings=test_settings,
        db_manager=db_manager,
        llm_provider=make_failing_llm(),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with TestClient(failing_app, raise_server_exceptions=False) as local_client:
        headers, _ = register_and_get_headers(local_client, email="err@nexus.ai")
        resp = local_client.post(
            "/api/v1/chat/stream",
            json={"message": "Will this emit an error event?"},
            headers=headers,
        )

    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    assert events[0][0] == "meta"
    assert events[-1][0] == "error"
    assert events[-1][1]["code"] == "SERVICE_UNAVAILABLE"
