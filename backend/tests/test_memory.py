"""Integration tests for Phase 6 Short-Term, Episodic, and Semantic Memory."""

import json

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from tests.conftest import FakeEmbeddingProvider, FakeLLMProvider, register_and_get_headers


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


def test_memory_endpoints_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/memory/short-term").status_code == 401
    assert client.get("/api/v1/memory").status_code == 401
    assert client.post("/api/v1/memory", json={}).status_code == 401
    assert client.post("/api/v1/memory/search", json={"query": "preferences"}).status_code == 401


def test_memory_crud_vector_search_and_user_isolation(client: TestClient) -> None:
    alice_headers, _ = register_and_get_headers(
        client,
        email="alice.mem@acme.ai",
        organization_name="Acme Memory",
    )
    bob_headers, _ = register_and_get_headers(
        client,
        email="bob.mem@other.ai",
        organization_name="Other Org",
    )

    created = client.post(
        "/api/v1/memory",
        headers=alice_headers,
        json={
            "memory_type": "semantic",
            "category": "preference",
            "title": "Code Formatting Preference",
            "content": "Always provide concise FastAPI examples with strict Python type hints.",
            "importance": 0.9,
        },
    )
    assert created.status_code == 201, created.text
    record = created.json()
    memory_id = record["id"]
    assert record["memory_type"] == "semantic"
    assert record["access_count"] == 0

    # Deduplication: re-submitting identical normalized content updates rather than duplicating
    duplicate = client.post(
        "/api/v1/memory",
        headers=alice_headers,
        json={
            "memory_type": "semantic",
            "category": "preference",
            "title": "Code Formatting Preference",
            "content": "always provide concise fastapi examples with strict python type hints.",
            "importance": 0.95,
        },
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == memory_id

    listed = client.get("/api/v1/memory?memory_type=semantic", headers=alice_headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["counts_by_type"]["semantic"] == 1

    search_resp = client.post(
        "/api/v1/memory/search",
        headers=alice_headers,
        json={"query": "FastAPI Python type hints examples", "min_score": 0.1},
    )
    assert search_resp.status_code == 200
    hits = search_resp.json()["hits"]
    assert len(hits) == 1
    assert hits[0]["memory"]["id"] == memory_id
    assert hits[0]["memory"]["access_count"] == 1
    assert hits[0]["score"] > 0.2

    # Bob in another org cannot search, edit, or delete Alice's memory
    bob_search = client.post(
        "/api/v1/memory/search",
        headers=bob_headers,
        json={"query": "FastAPI Python type hints", "min_score": 0.05},
    )
    assert bob_search.status_code == 200
    assert bob_search.json()["total"] == 0

    assert (
        client.patch(
            f"/api/v1/memory/{memory_id}",
            headers=bob_headers,
            json={"title": "Tampered"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/memory/{memory_id}", headers=bob_headers).status_code == 404

    updated = client.patch(
        f"/api/v1/memory/{memory_id}",
        headers=alice_headers,
        json={
            "title": "Updated Style Rule",
            "content": "Always provide async SQLAlchemy examples with strict Python type hints.",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated Style Rule"

    deleted = client.delete(f"/api/v1/memory/{memory_id}", headers=alice_headers)
    assert deleted.status_code == 204
    assert client.get("/api/v1/memory", headers=alice_headers).json()["total"] == 0


def test_short_term_window_overflow_and_manual_consolidation(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    windowed_settings = test_settings.model_copy(
        update={
            "chat_history_window": 2,
            "memory_auto_extract": False,
        }
    )
    app = create_app(
        settings=windowed_settings,
        db_manager=db_manager,
        llm_provider=FakeLLMProvider(),
        embedding_provider=FakeEmbeddingProvider(),
    )

    with TestClient(app, raise_server_exceptions=False) as local_client:
        headers, _ = register_and_get_headers(local_client, email="shortterm@acme.ai")
        conv = local_client.post(
            "/api/v1/conversations",
            headers=headers,
            json={"title": "Database Migration Setup"},
        ).json()
        conv_id = conv["id"]

        for content, role in [
            ("My name is Tarun. We use PostgreSQL 18 on port 5433.", "user"),
            ("Noted your PostgreSQL 18 setup on port 5433.", "assistant"),
            ("I prefer concise checklist answers.", "user"),
            ("Understood, keeping checklists concise.", "assistant"),
        ]:
            resp = local_client.post(
                f"/api/v1/conversations/{conv_id}/messages",
                headers=headers,
                json={"role": role, "content": content},
            )
            assert resp.status_code == 201

        st_resp = local_client.get("/api/v1/memory/short-term", headers=headers)
        assert st_resp.status_code == 200
        st_data = st_resp.json()
        assert st_data["window_limit"] == 2
        assert st_data["total_active_threads"] == 1
        session_info = st_data["sessions"][0]
        assert session_info["total_messages"] == 4
        assert session_info["active_window_count"] == 2
        assert session_info["overflow_count"] == 2
        assert session_info["has_episodic_digest"] is False

        consolidate_resp = local_client.post(
            f"/api/v1/memory/consolidate/{conv_id}",
            headers=headers,
        )
        assert consolidate_resp.status_code == 200, consolidate_resp.text
        c_data = consolidate_resp.json()
        assert c_data["created_count"] >= 3
        types_created = {item["memory_type"] for item in c_data["memories"]}
        assert types_created == {"semantic", "episodic"}

        st_after = local_client.get("/api/v1/memory/short-term", headers=headers).json()
        assert st_after["sessions"][0]["has_episodic_digest"] is True


def test_chat_auto_extracts_and_recalls_persistent_memories_across_threads(
    client: TestClient,
    fake_llm: FakeLLMProvider,
) -> None:
    headers, _ = register_and_get_headers(client, email="autochat@acme.ai")

    # Thread 1: user shares durable identity & stack details
    turn1 = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={
            "message": "My name is Tarun. Our stack uses FastAPI and PostgreSQL 18 on port 5433.",
            "use_memory": True,
        },
    )
    assert turn1.status_code == 200
    events_1 = _parse_sse_events(turn1.text)
    assert events_1[-1][0] == "done"

    mem_list = client.get("/api/v1/memory", headers=headers).json()
    assert mem_list["counts_by_type"]["semantic"] >= 2
    assert mem_list["counts_by_type"]["episodic"] == 1

    # Thread 2 (new conversation): recall across threads when use_memory=True
    turn2 = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={
            "message": "What is my name and what PostgreSQL port does our stack use?",
            "use_memory": True,
        },
    )
    assert turn2.status_code == 200
    events_2 = _parse_sse_events(turn2.text)
    meta_2 = events_2[0][1]
    citations_2 = meta_2["citations"]
    assert isinstance(citations_2, list)
    assert len(citations_2) >= 1
    assert any(cit["source_type"] == "memory" for cit in citations_2)

    injected_turns = fake_llm.recorded_calls[-1]["messages"]
    assert isinstance(injected_turns, list)
    assert any(
        "Persistent User & Episodic Memory Context" in turn.content for turn in injected_turns
    )

    # Disabling use_memory omits memory context and citations cleanly
    turn3 = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={
            "message": "What is my name and what PostgreSQL port does our stack use?",
            "use_memory": False,
        },
    )
    assert turn3.status_code == 200
    events_3 = _parse_sse_events(turn3.text)
    assert events_3[0][1]["citations"] == []
