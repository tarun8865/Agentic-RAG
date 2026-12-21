"""Tests for centralized error handling and settings parsing."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError


def test_http_404_uses_standard_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "req-404"})

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["request_id"] == "req-404"
    assert body["error"]["message"]


def test_domain_exceptions_and_unexpected_errors_map_cleanly(app: FastAPI) -> None:
    @app.get("/_test/bad-request")
    async def trigger_bad_request() -> None:
        raise BadRequestError("Invalid query parameter", details={"field": "limit"})

    @app.get("/_test/not-found")
    async def trigger_not_found() -> None:
        raise NotFoundError("Document missing")

    @app.get("/_test/unhandled")
    async def trigger_unhandled() -> None:
        raise RuntimeError("sensitive internal detail")

    with TestClient(app, raise_server_exceptions=False) as local_client:
        bad_resp = local_client.get("/_test/bad-request", headers={"X-Request-ID": "req-bad"})
        assert bad_resp.status_code == 400
        assert bad_resp.json()["error"] == {
            "code": "BAD_REQUEST",
            "message": "Invalid query parameter",
            "details": {"field": "limit"},
            "request_id": "req-bad",
        }

        nf_resp = local_client.get("/_test/not-found", headers={"X-Request-ID": "req-nf"})
        assert nf_resp.status_code == 404
        assert nf_resp.json()["error"]["code"] == "NOT_FOUND"
        assert nf_resp.json()["error"]["message"] == "Document missing"

        err_resp = local_client.get("/_test/unhandled", headers={"X-Request-ID": "req-500"})
        assert err_resp.status_code == 500
        assert err_resp.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "sensitive internal detail" not in err_resp.text


def test_cors_origins_parses_csv_and_json_formats() -> None:
    csv_settings = Settings(cors_origins="http://localhost:5173, https://app.nexus.local")
    json_settings = Settings(cors_origins='["http://localhost:5173","http://127.0.0.1:5173"]')

    assert csv_settings.cors_origins == ["http://localhost:5173", "https://app.nexus.local"]
    assert json_settings.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_connection_error_maps_to_service_unavailable(app: FastAPI) -> None:
    @app.get("/_test/db-down")
    async def trigger_db_down() -> None:
        raise ConnectionRefusedError("postgres offline")

    with TestClient(app, raise_server_exceptions=False) as local_client:
        resp = local_client.get("/_test/db-down", headers={"X-Request-ID": "req-db"})

    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert resp.json()["error"]["request_id"] == "req-db"
