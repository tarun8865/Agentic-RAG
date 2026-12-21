"""Tests for health, readiness, root discovery, and system metadata endpoints."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from tests.conftest import FakeEmbeddingProvider, FakeLLMProvider, make_failing_llm


def test_root_discovery(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "Nexus AI Test"
    assert payload["health_url"] == "/api/v1/health"
    assert "X-Request-ID" in response.headers
    assert "X-Process-Time-Ms" in response.headers


def test_health_endpoint_returns_liveness_payload(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Nexus AI Test"
    assert payload["environment"] == "development"
    assert payload["uptime_seconds"] >= 0
    assert "timestamp" in payload


def test_readiness_endpoint_reports_database_llm_and_embeddings_ready(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    checks = {check["name"]: check for check in payload["checks"]}
    assert checks["configuration"]["status"] == "ready"
    assert checks["database"]["status"] == "ready"
    assert checks["llm_runtime"]["status"] == "ready"
    assert checks["embedding_runtime"]["status"] == "ready"


def test_readiness_reports_not_ready_when_dependencies_unavailable(
    db_manager: DatabaseManager,
) -> None:
    settings = Settings(database_url="")
    empty_db = DatabaseManager(settings)
    app = create_app(
        settings=settings,
        db_manager=empty_db,
        llm_provider=FakeLLMProvider(),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with TestClient(app) as local_client:
        response = local_client.get("/api/v1/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "not_ready"
    checks = {check["name"]: check for check in payload["checks"]}
    assert checks["database"]["status"] == "not_configured"

    llm_down_app = create_app(
        settings=Settings(),
        db_manager=db_manager,
        llm_provider=make_failing_llm(),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with TestClient(llm_down_app) as llm_client:
        llm_resp = llm_client.get("/api/v1/ready")
    assert llm_resp.status_code == 200
    assert llm_resp.json()["status"] == "not_ready"


def test_system_info_endpoint_exposes_phase8_active(client: TestClient) -> None:
    response = client.get("/api/v1/system/info")

    assert response.status_code == 200
    payload = response.json()
    assert payload["api_prefix"] == "/api/v1"
    assert payload["python_version"]
    capabilities = {item["id"]: item for item in payload["capabilities"]}
    assert capabilities["platform_core"]["status"] == "active"
    assert capabilities["persistence"]["status"] == "active"
    assert capabilities["llm_streaming"]["status"] == "active"
    assert capabilities["document_rag"]["status"] == "active"
    assert capabilities["live_apis"]["status"] == "active"
    assert capabilities["memory"]["status"] == "active"
    assert capabilities["langgraph_orchestration"]["status"] == "active"
    assert capabilities["hybrid_retrieval"]["status"] == "active"


def test_request_id_header_is_propagated(client: TestClient) -> None:
    custom_id = "trace-phase4-check"
    response = client.get("/api/v1/health", headers={"X-Request-ID": custom_id})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == custom_id
