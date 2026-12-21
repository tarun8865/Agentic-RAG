"""Unit and API integration tests for Phase 5 external API & document retrieval tools."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.tools.registry import ToolRegistry
from tests.conftest import FakeEmbeddingProvider, FakeLLMProvider, register_and_get_headers


def _build_mock_tools_client(
    db_manager: DatabaseManager,
    test_settings: Settings,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    github_token: str = "",
    nasa_api_key: str = "DEMO_KEY",
) -> tuple[TestClient, ToolRegistry]:
    configured_settings = test_settings.model_copy(
        update={
            "github_token": github_token,
            "nasa_api_key": nasa_api_key,
        }
    )
    transport = httpx.MockTransport(handler)
    registry = ToolRegistry(configured_settings, transport=transport)
    app = create_app(
        settings=configured_settings,
        db_manager=db_manager,
        llm_provider=FakeLLMProvider(),
        embedding_provider=FakeEmbeddingProvider(),
        tool_registry=registry,
    )
    return TestClient(app, raise_server_exceptions=False), registry


def test_tools_endpoints_require_authentication(client: TestClient) -> None:
    list_resp = client.get("/api/v1/tools")
    assert list_resp.status_code == 401

    exec_resp = client.post(
        "/api/v1/tools/frankfurter_fx/execute",
        json={"arguments": {"base": "USD", "targets": ["EUR"]}},
    )
    assert exec_resp.status_code == 401


def test_list_tools_exposes_phase5_catalog_without_leaking_secrets(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    secret_gh = "ghp_super_secret_token_value"
    secret_nasa = "nasa_private_api_key_value"

    test_client, registry = _build_mock_tools_client(
        db_manager,
        test_settings,
        lambda req: httpx.Response(200, json={}),
        github_token=secret_gh,
        nasa_api_key=secret_nasa,
    )
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client)
        resp = local_client.get("/api/v1/tools", headers=headers)

    assert resp.status_code == 200
    body_text = resp.text
    assert secret_gh not in body_text
    assert secret_nasa not in body_text

    payload = resp.json()
    assert payload["total"] == 5
    by_name = {item["name"]: item for item in payload["items"]}
    assert set(by_name) == {
        "github_lookup",
        "open_meteo_weather",
        "frankfurter_fx",
        "nasa_space_data",
        "document_search",
    }
    assert by_name["github_lookup"]["credential_status"]["mode"] == "configured"
    assert by_name["nasa_space_data"]["credential_status"]["mode"] == "configured"
    assert by_name["open_meteo_weather"]["credential_status"]["mode"] == "not_required"
    assert by_name["frankfurter_fx"]["credential_status"]["mode"] == "not_required"
    assert by_name["document_search"]["category"] == "document_rag"
    asyncio.run(registry.aclose())


def test_github_tool_repo_issues_and_search(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    captured_auth_headers: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_auth_headers.append(request.headers.get("Authorization"))
        if request.url.path == "/repos/fastapi/fastapi":
            return httpx.Response(
                200,
                json={
                    "full_name": "fastapi/fastapi",
                    "description": "FastAPI framework, high performance, easy to learn",
                    "html_url": "https://github.com/fastapi/fastapi",
                    "language": "Python",
                    "stargazers_count": 105344,
                    "forks_count": 8200,
                    "open_issues_count": 42,
                    "default_branch": "master",
                    "topics": ["python", "fastapi", "async"],
                    "updated_at": "2026-12-10T10:00:00Z",
                    "license": {"spdx_id": "MIT", "name": "MIT License"},
                },
            )
        if request.url.path == "/repos/fastapi/fastapi/issues":
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 101,
                        "title": "Improve lifespan error handling",
                        "state": "open",
                        "html_url": "https://github.com/fastapi/fastapi/issues/101",
                        "comments": 3,
                        "created_at": "2026-12-09T09:00:00Z",
                        "updated_at": "2026-12-10T09:00:00Z",
                        "user": {"login": "contributor"},
                        "labels": [{"name": "bug"}],
                        "body": "Detailed repro steps",
                    },
                    {
                        "number": 102,
                        "title": "Docs update for Python 3.13",
                        "state": "open",
                        "html_url": "https://github.com/fastapi/fastapi/pull/102",
                        "comments": 1,
                        "created_at": "2026-12-10T01:00:00Z",
                        "updated_at": "2026-12-10T02:00:00Z",
                        "pull_request": {
                            "url": "https://api.github.com/repos/fastapi/fastapi/pulls/102"
                        },
                    },
                ],
            )
        if request.url.path == "/search/repositories":
            return httpx.Response(
                200,
                json={
                    "total_count": 2,
                    "items": [
                        {
                            "full_name": "langchain-ai/langgraph",
                            "description": "Build resilient language agents as graphs.",
                            "html_url": "https://github.com/langchain-ai/langgraph",
                            "language": "Python",
                            "stargazers_count": 18000,
                            "forks_count": 2500,
                            "open_issues_count": 90,
                            "updated_at": "2026-12-10T08:00:00Z",
                        }
                    ],
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    test_client, registry = _build_mock_tools_client(
        db_manager,
        test_settings,
        handler,
        github_token="ghp_test_token",
    )
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client)

        repo_resp = local_client.post(
            "/api/v1/tools/github_lookup/execute",
            headers=headers,
            json={"arguments": {"mode": "repo", "repository": "fastapi/fastapi"}},
        )
        assert repo_resp.status_code == 200, repo_resp.text
        repo_data = repo_resp.json()
        assert repo_data["data"]["stars"] == 105344
        assert repo_data["data"]["license"] == "MIT"
        assert repo_data["citations"][0]["url"] == "https://github.com/fastapi/fastapi"

        issues_resp = local_client.post(
            "/api/v1/tools/github_lookup/execute",
            headers=headers,
            json={"arguments": {"mode": "issues", "repository": "fastapi/fastapi", "limit": 5}},
        )
        assert issues_resp.status_code == 200
        issues_items = issues_resp.json()["data"]["items"]
        assert issues_items[0]["kind"] == "issue"
        assert issues_items[1]["kind"] == "pull_request"

        search_resp = local_client.post(
            "/api/v1/tools/github_lookup/execute",
            headers=headers,
            json={"arguments": {"mode": "search", "query": "langgraph", "limit": 3}},
        )
        assert search_resp.status_code == 200
        assert search_resp.json()["data"]["items"][0]["full_name"] == "langchain-ai/langgraph"

        missing_resp = local_client.post(
            "/api/v1/tools/github_lookup/execute",
            headers=headers,
            json={"arguments": {"mode": "repo", "repository": "unknown/missing"}},
        )
        assert missing_resp.status_code == 404
        assert missing_resp.json()["error"]["code"] == "NOT_FOUND"

    assert all(header == "Bearer ghp_test_token" for header in captured_auth_headers)
    asyncio.run(registry.aclose())


def test_open_meteo_weather_geocoding_and_forecast(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "geocoding-api.open-meteo.com":
            if request.url.params.get("name") == "AtlantisNowhere":
                return httpx.Response(200, json={"results": []})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 2643743,
                            "name": "London",
                            "latitude": 51.50853,
                            "longitude": -0.12574,
                            "country": "United Kingdom",
                            "admin1": "England",
                            "timezone": "Europe/London",
                        }
                    ]
                },
            )
        if request.url.host == "api.open-meteo.com":
            return httpx.Response(
                200,
                json={
                    "latitude": 51.5,
                    "longitude": -0.12,
                    "timezone": "Europe/London",
                    "elevation": 25.0,
                    "current_units": {"temperature_2m": "°C", "wind_speed_10m": "km/h"},
                    "current": {
                        "time": "2026-12-11T12:00",
                        "temperature_2m": 6.3,
                        "relative_humidity_2m": 62,
                        "apparent_temperature": 2.8,
                        "wind_speed_10m": 9.4,
                        "weather_code": 3,
                    },
                    "daily": {
                        "time": ["2026-12-11", "2026-12-12"],
                        "temperature_2m_max": [10.2, 10.5],
                        "temperature_2m_min": [3.0, 1.7],
                        "precipitation_probability_max": [88, 77],
                        "weather_code": [51, 61],
                    },
                },
            )
        return httpx.Response(404)

    test_client, registry = _build_mock_tools_client(db_manager, test_settings, handler)
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client)

        resp = local_client.post(
            "/api/v1/tools/open_meteo_weather/execute",
            headers=headers,
            json={"arguments": {"location": "London", "forecast_days": 2}},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["data"]["current"]["condition"] == "Overcast"
        assert data["data"]["current"]["temperature"] == 6.3
        assert len(data["data"]["daily"]) == 2
        assert "London" in data["summary"]
        assert "open-meteo.com" in (data["citations"][0]["url"] or "")

        not_found = local_client.post(
            "/api/v1/tools/open_meteo_weather/execute",
            headers=headers,
            json={"arguments": {"location": "AtlantisNowhere"}},
        )
        assert not_found.status_code == 404

    asyncio.run(registry.aclose())


def test_frankfurter_fx_conversion_and_validation(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/latest"
        assert request.url.params.get("base") == "USD"
        return httpx.Response(
            200,
            json={
                "amount": 100.0,
                "base": "USD",
                "date": "2026-12-10",
                "rates": {"EUR": 92.12, "INR": 9278.0},
            },
        )

    test_client, registry = _build_mock_tools_client(db_manager, test_settings, handler)
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client)

        resp = local_client.post(
            "/api/v1/tools/frankfurter_fx/execute",
            headers=headers,
            json={"arguments": {"base": "usd", "targets": "eur, inr", "amount": 100}},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["data"]["rates"]["INR"] == 9278.0
        assert data["data"]["conversions"][0]["unit_rate"] == 0.9212
        assert "frankfurter.dev" in (data["citations"][0]["url"] or "")

        invalid = local_client.post(
            "/api/v1/tools/frankfurter_fx/execute",
            headers=headers,
            json={"arguments": {"base": "USD", "targets": ["USD"], "amount": 10}},
        )
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "BAD_REQUEST"

    asyncio.run(registry.aclose())


def test_nasa_tool_apod_neo_and_upstream_error_mapping(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    secret_key = "secret_nasa_key_do_not_expose"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("api_key") == secret_key
        if request.url.path == "/planetary/apod":
            return httpx.Response(
                200,
                json={
                    "title": "Andromeda Galaxy",
                    "date": "2026-12-11",
                    "explanation": "A deep telescopic view of M31.",
                    "media_type": "image",
                    "url": "https://apod.nasa.gov/apod/image/m31.jpg",
                    "hdurl": "https://apod.nasa.gov/apod/image/m31_hd.jpg",
                    "copyright": "NASA/ESA",
                },
            )
        if request.url.path == "/neo/rest/v1/feed":
            return httpx.Response(
                200,
                json={
                    "element_count": 2,
                    "near_earth_objects": {
                        "2026-12-11": [
                            {
                                "id": "2001",
                                "name": "(2026 XY)",
                                "nasa_jpl_url": "https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html#/?sstr=2001",
                                "is_potentially_hazardous_asteroid": True,
                                "estimated_diameter": {
                                    "meters": {
                                        "estimated_diameter_min": 120.0,
                                        "estimated_diameter_max": 260.0,
                                    }
                                },
                                "close_approach_data": [
                                    {
                                        "close_approach_date": "2026-12-11",
                                        "relative_velocity": {"kilometers_per_hour": "54000.5"},
                                        "miss_distance": {"kilometers": "1200000.2"},
                                    }
                                ],
                            }
                        ]
                    },
                },
            )
        return httpx.Response(503, text="upstream connect error")

    test_client, registry = _build_mock_tools_client(
        db_manager,
        test_settings,
        handler,
        nasa_api_key=secret_key,
    )
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client)

        apod_resp = local_client.post(
            "/api/v1/tools/nasa_space_data/execute",
            headers=headers,
            json={"arguments": {"dataset": "apod"}},
        )
        assert apod_resp.status_code == 200, apod_resp.text
        assert secret_key not in apod_resp.text
        assert apod_resp.json()["data"]["title"] == "Andromeda Galaxy"

        neo_resp = local_client.post(
            "/api/v1/tools/nasa_space_data/execute",
            headers=headers,
            json={
                "arguments": {
                    "dataset": "neo",
                    "start_date": "2026-12-11",
                    "end_date": "2026-12-11",
                }
            },
        )
        assert neo_resp.status_code == 200, neo_resp.text
        neo_data = neo_resp.json()["data"]
        assert neo_data["element_count"] == 2
        assert neo_data["hazardous_count"] == 1
        assert neo_data["objects"][0]["name"] == "(2026 XY)"

    asyncio.run(registry.aclose())


def test_malformed_external_payload_and_upstream_outage_raise_503(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    def broken_schema_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/latest"):
            # Missing required `rates` dict -> Pydantic validation failure
            return httpx.Response(200, json={"amount": 1.0, "base": "USD", "date": "2026-12-11"})
        if "timeout" in request.url.path:
            raise httpx.ReadTimeout("upstream timeout", request=request)
        return httpx.Response(503, text="upstream connect error")

    test_client, registry = _build_mock_tools_client(
        db_manager,
        test_settings,
        broken_schema_handler,
    )
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client)

        bad_schema = local_client.post(
            "/api/v1/tools/frankfurter_fx/execute",
            headers=headers,
            json={"arguments": {"base": "USD", "targets": ["EUR"]}},
        )
        assert bad_schema.status_code == 503
        assert bad_schema.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

        outage = local_client.post(
            "/api/v1/tools/nasa_space_data/execute",
            headers=headers,
            json={"arguments": {"dataset": "apod"}},
        )
        assert outage.status_code == 503
        assert "NASA APOD API" in outage.json()["error"]["message"]

    asyncio.run(registry.aclose())


def test_document_search_tool_is_tenant_isolated_and_langchain_compatible(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    def fx_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"amount": 1.0, "base": "USD", "date": "2026-12-11", "rates": {"EUR": 0.92}},
        )

    test_client, registry = _build_mock_tools_client(db_manager, test_settings, fx_handler)
    with test_client as local_client:
        alice_headers, _ = register_and_get_headers(
            local_client,
            email="alice@orgone.ai",
            organization_name="Org One",
        )
        bob_headers, _ = register_and_get_headers(
            local_client,
            email="bob@orgtwo.ai",
            organization_name="Org Two",
        )

        upload_resp = local_client.post(
            "/api/v1/documents/upload",
            headers=alice_headers,
            files={
                "file": (
                    "phase5_notes.txt",
                    b"Nexus AI executes validated external API tools via LiveApiHttpClient.",
                    "text/plain",
                )
            },
        )
        assert upload_resp.status_code == 201, upload_resp.text

        alice_search = local_client.post(
            "/api/v1/tools/document_search/execute",
            headers=alice_headers,
            json={
                "arguments": {"query": "LiveApiHttpClient external API tools", "min_score": 0.05}
            },
        )
        assert alice_search.status_code == 200, alice_search.text
        alice_data = alice_search.json()
        assert alice_data["data"]["total_hits"] == 1
        assert alice_data["citations"][0]["title"] == "phase5_notes.txt"

        bob_search = local_client.post(
            "/api/v1/tools/document_search/execute",
            headers=bob_headers,
            json={
                "arguments": {"query": "LiveApiHttpClient external API tools", "min_score": 0.05}
            },
        )
        assert bob_search.status_code == 200
        assert bob_search.json()["data"]["total_hits"] == 0

        # Verify LangChain StructuredTool adapter generation works seamlessly for Phase 7
        async def _verify_langchain_adapter() -> dict[str, Any]:
            assert db_manager.session_factory is not None
            async with db_manager.session_factory() as session:
                from uuid import uuid4

                from app.tools.base import ToolExecutionContext

                ctx = ToolExecutionContext(
                    settings=test_settings,
                    session=session,
                    organization_id=uuid4(),
                    user_id=uuid4(),
                    embedding_provider=FakeEmbeddingProvider(),
                )
                lc_tools = registry.build_langchain_tools(context=ctx, names={"frankfurter_fx"})
                assert len(lc_tools) == 1
                result: dict[str, Any] = await lc_tools[0].ainvoke(
                    {"base": "USD", "targets": ["EUR"], "amount": 1}
                )
                return result

        lc_output = asyncio.run(_verify_langchain_adapter())
        assert lc_output["tool_name"] == "frankfurter_fx"
        assert json.loads(json.dumps(lc_output))["data"]["rates"]["EUR"] == 0.92

    asyncio.run(registry.aclose())
