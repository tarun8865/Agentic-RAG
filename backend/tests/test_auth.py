"""Tests for user registration, login, JWT verification, and profile endpoints."""

from fastapi.testclient import TestClient


def test_register_creates_user_and_organization(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "founder@nexus.ai",
            "password": "StrongPassword123!",
            "full_name": "Ada Lovelace",
            "organization_name": "Analytical Labs",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["user"]["email"] == "founder@nexus.ai"
    assert data["user"]["organization_name"] == "Analytical Labs"
    assert data["user"]["role"] == "owner"

    me_response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["id"] == data["user"]["id"]


def test_register_duplicate_email_returns_conflict(client: TestClient) -> None:
    payload = {
        "email": "dup@nexus.ai",
        "password": "StrongPassword123!",
        "full_name": "First User",
    }
    first = client.post("/api/v1/auth/register", json=payload)
    assert first.status_code == 201

    second = client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "CONFLICT"


def test_login_validates_credentials(client: TestClient) -> None:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "user@nexus.ai",
            "password": "CorrectPassword99!",
            "full_name": "Valid User",
        },
    )

    bad_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "user@nexus.ai", "password": "WrongPassword"},
    )
    assert bad_resp.status_code == 401
    assert bad_resp.json()["error"]["code"] == "UNAUTHORIZED"

    ok_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "USER@nexus.ai", "password": "CorrectPassword99!"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["access_token"]


def test_protected_endpoint_rejects_missing_or_invalid_token(client: TestClient) -> None:
    missing = client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "UNAUTHORIZED"

    invalid = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-real-jwt"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "UNAUTHORIZED"
