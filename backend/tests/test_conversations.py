"""Tests for conversation CRUD, message persistence, and organization isolation."""

from fastapi.testclient import TestClient

from tests.conftest import register_and_get_headers


def test_conversation_crud_and_message_persistence(client: TestClient) -> None:
    headers, token_data = register_and_get_headers(client)
    user = token_data["user"]
    assert isinstance(user, dict)

    # Create
    create_resp = client.post(
        "/api/v1/conversations",
        json={"title": "Q4 Architecture Review"},
        headers=headers,
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    conv_id = created["id"]
    assert created["title"] == "Q4 Architecture Review"
    assert created["organization_id"] == user["organization_id"]
    assert created["message_count"] == 0

    # Append messages
    msg1 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"role": "user", "content": "Summarize the latest NASA mission telemetry."},
        headers=headers,
    )
    assert msg1.status_code == 201
    assert msg1.json()["role"] == "user"

    msg2 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={
            "role": "assistant",
            "content": "Here is the summary backed by NASA telemetry.",
            "model": "llama3.1:8b",
            "citations": [
                {
                    "source_type": "api",
                    "title": "NASA NeoWs API",
                    "url": "https://api.nasa.gov/",
                }
            ],
        },
        headers=headers,
    )
    assert msg2.status_code == 201
    assert len(msg2.json()["citations"]) == 1

    # Detail
    detail_resp = client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["messages"]) == 2
    assert detail["messages"][0]["role"] == "user"
    assert detail["messages"][1]["role"] == "assistant"

    # List & Search
    list_resp = client.get("/api/v1/conversations?search=Architecture", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert list_resp.json()["items"][0]["message_count"] == 2

    # Rename
    patch_resp = client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"title": "NASA Telemetry Briefing"},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["title"] == "NASA Telemetry Briefing"

    # Delete (cascades messages)
    del_resp = client.delete(f"/api/v1/conversations/{conv_id}", headers=headers)
    assert del_resp.status_code == 204

    missing_resp = client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
    assert missing_resp.status_code == 404


def test_default_conversation_auto_titles_from_first_user_message(client: TestClient) -> None:
    headers, _ = register_and_get_headers(client, email="autotitle@acme.ai")

    create_resp = client.post("/api/v1/conversations", json={}, headers=headers)
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["id"]
    assert create_resp.json()["title"] == "New Conversation"

    client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"role": "user", "content": "What is the current EUR to USD exchange rate?"},
        headers=headers,
    )

    detail_resp = client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["title"] == "What is the current EUR to USD exchange rate?"


def test_organization_isolation_prevents_cross_tenant_access(client: TestClient) -> None:
    org_a_headers, _ = register_and_get_headers(
        client, email="usera@orga.io", organization_name="Org Alpha"
    )
    org_b_headers, _ = register_and_get_headers(
        client, email="userb@orgb.io", organization_name="Org Beta"
    )

    created = client.post(
        "/api/v1/conversations",
        json={"title": "Confidential Org A Thread"},
        headers=org_a_headers,
    )
    assert created.status_code == 201
    conv_id = created.json()["id"]

    # Org B cannot list, read, update, append messages to, or delete Org A's conversation
    assert client.get("/api/v1/conversations", headers=org_b_headers).json()["total"] == 0
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=org_b_headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/conversations/{conv_id}",
            json={"title": "Hijacked"},
            headers=org_b_headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"role": "user", "content": "Injected"},
            headers=org_b_headers,
        ).status_code
        == 404
    )
    del_cross_org = client.delete(f"/api/v1/conversations/{conv_id}", headers=org_b_headers)
    assert del_cross_org.status_code == 404
