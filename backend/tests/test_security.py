"""Tests for Phase 9 security headers, rate limiting, production guards, and sanitization."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from tests.conftest import FakeEmbeddingProvider, FakeLLMProvider, register_and_get_headers


def test_security_headers_and_request_id_sanitization(client: TestClient) -> None:
    resp = client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "bad\r\nid with spaces"},
    )
    assert resp.status_code == 200
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"
    assert resp.headers["X-XSS-Protection"] == "0"
    # Invalid request ID replaced with safe generated UUID hex
    assert resp.headers["X-Request-ID"] != "bad\r\nid with spaces"
    assert len(resp.headers["X-Request-ID"]) == 32


def test_auth_endpoints_set_no_store_cache_and_enforce_rate_limits(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    limited_settings = test_settings.model_copy(
        update={
            "rate_limit_enabled": True,
            "rate_limit_auth_per_minute": 2,
            "rate_limit_api_per_minute": 10,
            "trust_proxy_headers": False,
        }
    )
    app = create_app(
        settings=limited_settings,
        db_manager=db_manager,
        llm_provider=FakeLLMProvider(),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with TestClient(app, raise_server_exceptions=False) as local_client:
        r1 = local_client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@acme.ai", "password": "WrongPassword123"},
            headers={"X-Forwarded-For": "1.1.1.1"},
        )
        assert r1.status_code == 401
        assert r1.headers["Cache-Control"] == "no-store"
        assert r1.headers["X-RateLimit-Limit"] == "2"
        assert r1.headers["X-RateLimit-Remaining"] == "1"

        # Spoofed X-Forwarded-For does not bypass limit when trust_proxy_headers=False
        r2 = local_client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@acme.ai", "password": "WrongPassword123"},
            headers={"X-Forwarded-For": "2.2.2.2"},
        )
        assert r2.status_code == 401
        assert r2.headers["X-RateLimit-Remaining"] == "0"

        r3 = local_client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@acme.ai", "password": "WrongPassword123"},
            headers={"X-Forwarded-For": "3.3.3.3"},
        )
        assert r3.status_code == 429
        assert r3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert int(r3.headers["Retry-After"]) >= 1
        assert r3.headers["X-Content-Type-Options"] == "nosniff"

        # Health endpoint stays exempt from rate limits
        health = local_client.get("/api/v1/health")
        assert health.status_code == 200


def test_production_config_guards_and_hidden_docs(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production")

    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            jwt_secret_key="a-very-strong-production-secret-key-at-least-32-chars",
            cors_origins="*",
        )

    prod_settings = test_settings.model_copy(
        update={
            "environment": "production",
            "debug": False,
            "jwt_secret_key": "prod-secret-key-with-more-than-thirty-two-characters-ok",
            "cors_origins": ["https://app.nexus.example"],
        }
    )
    prod_app = create_app(
        settings=prod_settings,
        db_manager=db_manager,
        llm_provider=FakeLLMProvider(),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with TestClient(prod_app, raise_server_exceptions=False) as prod_client:
        health = prod_client.get("/api/v1/health")
        assert health.status_code == 200
        assert "max-age=31536000" in health.headers["Strict-Transport-Security"]
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404


def test_upload_sanitizes_windows_and_posix_path_traversal_filenames(client: TestClient) -> None:
    headers, _ = register_and_get_headers(client, email="sec.upload@acme.ai")

    resp = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "file": (
                "..\\..\\nested\\evil_report.txt",
                b"Clean\x00 document body content for secure indexing.",
                "text/plain",
            )
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["filename"] == "evil_report.txt"
    assert "\x00" not in resp.json()["chunks"][0]["content"]
