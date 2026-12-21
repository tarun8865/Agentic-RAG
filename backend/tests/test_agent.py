"""Integration tests for Phase 7 LangGraph orchestration, routing, and verification."""

import asyncio
import json
from collections.abc import Callable

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.tools.registry import ToolRegistry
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


def _mock_live_transport(request: httpx.Request) -> httpx.Response:
    if request.url.host == "geocoding-api.open-meteo.com":
        city = request.url.params.get("name", "Unknown")
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 1,
                        "name": city,
                        "latitude": 28.4595,
                        "longitude": 77.0266,
                        "country": "India",
                        "admin1": "Haryana",
                        "timezone": "Asia/Kolkata",
                    }
                ]
            },
        )
    if request.url.host == "api.open-meteo.com":
        return httpx.Response(
            200,
            json={
                "latitude": 28.46,
                "longitude": 77.03,
                "timezone": "Asia/Kolkata",
                "current_units": {"temperature_2m": "°C", "wind_speed_10m": "km/h"},
                "current": {
                    "time": "2026-12-11T18:00",
                    "temperature_2m": 19.4,
                    "relative_humidity_2m": 44,
                    "apparent_temperature": 18.9,
                    "wind_speed_10m": 7.2,
                    "weather_code": 1,
                },
                "daily": {
                    "time": ["2026-12-11"],
                    "temperature_2m_max": [23.0],
                    "temperature_2m_min": [11.0],
                    "precipitation_probability_max": [0],
                    "weather_code": [1],
                },
            },
        )
    if request.url.host == "api.frankfurter.dev":
        return httpx.Response(
            200,
            json={
                "amount": 250.0,
                "base": "USD",
                "date": "2026-12-11",
                "rates": {"EUR": 230.25, "INR": 23195.0},
            },
        )
    if request.url.host == "api.github.com" and request.url.path == "/repos/fastapi/fastapi":
        return httpx.Response(
            200,
            json={
                "full_name": "fastapi/fastapi",
                "description": "FastAPI framework",
                "html_url": "https://github.com/fastapi/fastapi",
                "language": "Python",
                "stargazers_count": 105400,
                "forks_count": 8250,
                "open_issues_count": 40,
                "updated_at": "2026-12-11T10:00:00Z",
            },
        )
    if request.url.host == "api.nasa.gov" and request.url.path == "/neo/rest/v1/feed":
        return httpx.Response(
            200,
            json={
                "element_count": 3,
                "near_earth_objects": {
                    "2026-12-10": [
                        {
                            "id": "3001",
                            "name": "(2026 AB)",
                            "nasa_jpl_url": "https://ssd.jpl.nasa.gov/?sstr=3001",
                            "is_potentially_hazardous_asteroid": False,
                            "close_approach_data": [
                                {
                                    "close_approach_date": "2026-12-10",
                                    "miss_distance": {"kilometers": "2500000.0"},
                                }
                            ],
                        }
                    ]
                },
            },
        )
    return httpx.Response(404, json={"message": "Not Found"})


def _build_agent_test_app(
    db_manager: DatabaseManager,
    test_settings: Settings,
    *,
    handler: Callable[[httpx.Request], httpx.Response] = _mock_live_transport,
    fake_llm: FakeLLMProvider | None = None,
) -> tuple[TestClient, ToolRegistry, FakeLLMProvider]:
    llm = fake_llm or FakeLLMProvider()
    registry = ToolRegistry(test_settings, transport=httpx.MockTransport(handler))
    app = create_app(
        settings=test_settings,
        db_manager=db_manager,
        llm_provider=llm,
        embedding_provider=FakeEmbeddingProvider(),
        tool_registry=registry,
    )
    return TestClient(app, raise_server_exceptions=False), registry, llm


def test_langgraph_routes_live_weather_github_fx_and_nasa_queries(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    test_client, registry, fake_llm = _build_agent_test_app(db_manager, test_settings)
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client, email="agent.live@acme.ai")

        # 1. Open-Meteo Gurgaon query inside Chat
        weather_resp = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={"message": "What is the weather in Gurgaon today?", "use_live_apis": True},
        )
        assert weather_resp.status_code == 200
        events = _parse_sse_events(weather_resp.text)
        meta = events[0][1]
        trace = meta["agent_trace"]
        assert isinstance(trace, dict)
        assert trace["orchestrator"] == "langgraph"
        assert trace["plan"]["intent"] == "live_data"
        assert trace["plan"]["tool_calls"][0]["tool_name"] == "open_meteo_weather"
        assert trace["plan"]["tool_calls"][0]["arguments"]["location"] == "Gurgaon"
        assert trace["verification"]["status"] == "verified"

        citations = meta["citations"]
        assert isinstance(citations, list)
        assert citations[0]["source_type"] == "open_meteo"
        assert "Gurgaon" in citations[0]["title"]

        # Prompt injected real observed weather data into LLM synthesis
        last_turns = fake_llm.recorded_calls[-1]["messages"]
        assert isinstance(last_turns, list)
        assert any("19.4" in turn.content and "Gurgaon" in turn.content for turn in last_turns)

        # Persisted message retains trace_json across GET /conversations/{id}
        conv_id = str(meta["conversation_id"])
        conv_detail = local_client.get(f"/api/v1/conversations/{conv_id}", headers=headers).json()
        assistant_msg = conv_detail["messages"][1]
        assert assistant_msg["agent_trace"]["verification"]["status"] == "verified"
        assert assistant_msg["agent_trace"]["plan"]["tool_calls"][0]["tool_name"] == (
            "open_meteo_weather"
        )

        # 2. GitHub repo stats + NASA NEO
        gh_resp = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={"message": "How many stars does fastapi/fastapi have on GitHub?"},
        )
        gh_trace = _parse_sse_events(gh_resp.text)[0][1]["agent_trace"]
        assert isinstance(gh_trace, dict)
        assert gh_trace["plan"]["tool_calls"][0]["tool_name"] == "github_lookup"
        assert gh_trace["plan"]["tool_calls"][0]["arguments"]["repository"] == "fastapi/fastapi"

        nasa_resp = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={"message": "Show NASA near-earth asteroids for 2026-12-10"},
        )
        nasa_trace = _parse_sse_events(nasa_resp.text)[0][1]["agent_trace"]
        assert isinstance(nasa_trace, dict)
        assert nasa_trace["plan"]["tool_calls"][0]["tool_name"] == "nasa_space_data"

        # 3. Disabling use_live_apis skips live tool execution cleanly
        no_live = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={
                "message": "What is the weather in Gurgaon?",
                "use_live_apis": False,
                "use_memory": False,
            },
        )
        no_live_meta = _parse_sse_events(no_live.text)[0][1]
        assert no_live_meta["agent_trace"]["plan"]["tool_calls"] == []
        assert no_live_meta["citations"] == []

    asyncio.run(registry.aclose())


def test_langgraph_multi_source_rag_memory_and_fx_combining(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    test_client, registry, fake_llm = _build_agent_test_app(db_manager, test_settings)
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client, email="agent.multi@acme.ai")

        upload = local_client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={
                "file": (
                    "cloud_budget.txt",
                    b"Q4 cloud infrastructure budget reserve is 250 USD for vector hosting.",
                    "text/plain",
                )
            },
        )
        assert upload.status_code == 201

        mem = local_client.post(
            "/api/v1/memory",
            headers=headers,
            json={
                "memory_type": "semantic",
                "category": "preference",
                "title": "Budget Reporting Format",
                "content": "Format cloud budget reserve figures in both EUR and USD.",
                "importance": 0.9,
            },
        )
        assert mem.status_code == 201

        multi = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={
                "message": (
                    "According to my uploaded cloud_budget.txt report, "
                    "convert the 250 USD cloud budget reserve to EUR."
                ),
                "use_documents": True,
                "use_live_apis": True,
                "use_memory": True,
            },
        )
        assert multi.status_code == 200
        meta = _parse_sse_events(multi.text)[0][1]
        trace = meta["agent_trace"]
        assert isinstance(trace, dict)
        assert trace["plan"]["intent"] == "multi_source"
        assert trace["verification"]["status"] == "verified"

        source_types = {cit["source_type"] for cit in meta["citations"]}
        assert source_types == {"document", "memory", "frankfurter"}

        # Ensure sequential 1-based citation indexing
        indices = [cit["metadata"]["citation_index"] for cit in meta["citations"]]
        assert indices == list(range(1, len(indices) + 1))

        turns = fake_llm.recorded_calls[-1]["messages"]
        assert isinstance(turns, list)
        joined = "\n".join(turn.content for turn in turns)
        assert "Retrieved Knowledge Base Context" in joined
        assert "Persistent User & Episodic Memory Context" in joined
        assert "Verified Live External API Evidence" in joined

    asyncio.run(registry.aclose())


def test_langgraph_hybrid_llm_disambiguation_and_verification_failure_handling(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    hybrid_llm = FakeLLMProvider(
        plan_response=json.dumps(
            {
                "tool_calls": [
                    {
                        "tool_name": "open_meteo_weather",
                        "arguments": {"location": "Paris", "forecast_days": 2},
                        "reason": "Eiffel Tower is located in Paris.",
                    }
                ]
            }
        )
    )
    test_client, registry, llm = _build_agent_test_app(
        db_manager,
        test_settings,
        fake_llm=hybrid_llm,
    )
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client, email="agent.hybrid@acme.ai")
        resp = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={"message": "What is the weather near the Eiffel Tower right now?"},
        )
        assert resp.status_code == 200
        meta = _parse_sse_events(resp.text)[0][1]
        trace = meta["agent_trace"]
        assert isinstance(trace, dict)
        assert trace["plan"]["planner_mode"] == "hybrid_llm"
        assert trace["plan"]["tool_calls"][0]["arguments"]["location"] == "Paris"
        assert len(llm.recorded_completions) == 1
        assert len(llm.recorded_calls) == 1

    asyncio.run(registry.aclose())

    # Simulate upstream API outage -> verify_evidence flags insufficient + disclosure directive
    def failing_api(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="upstream outage")

    err_client, err_registry, err_llm = _build_agent_test_app(
        db_manager,
        test_settings,
        handler=failing_api,
    )
    with err_client as local_client:
        headers, _ = register_and_get_headers(local_client, email="agent.outage@acme.ai")
        outage_resp = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={"message": "What is the weather in London?"},
        )
        assert outage_resp.status_code == 200
        events = _parse_sse_events(outage_resp.text)
        assert events[-1][0] == "done"
        trace = events[0][1]["agent_trace"]
        assert isinstance(trace, dict)
        assert trace["verification"]["status"] == "insufficient"
        assert len(trace["verification"]["warnings"]) == 1
        assert any(
            "Verification Directive" in turn.content
            for turn in err_llm.recorded_calls[-1]["messages"]
        )

    asyncio.run(err_registry.aclose())


def test_langgraph_skips_off_topic_invoice_citations_but_answers_invoice_queries(
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    strict_settings = test_settings.model_copy(update={"rag_min_score": 0.50})
    test_client, registry, fake_llm = _build_agent_test_app(db_manager, strict_settings)
    with test_client as local_client:
        headers, _ = register_and_get_headers(local_client, email="agent.gating@acme.ai")

        upload = local_client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={
                "file": (
                    "invoice-onujh8.txt",
                    b"Invoice #onujh8 total payable amount 450 USD due May 2026.",
                    "text/plain",
                )
            },
        )
        assert upload.status_code == 201, upload.text

        # 1. Unrelated question with Document RAG enabled should NOT cite the invoice
        off_topic = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={
                "message": "What is photosynthesis in green plants?",
                "use_documents": True,
                "use_memory": False,
                "use_live_apis": False,
            },
        )
        assert off_topic.status_code == 200
        off_meta = _parse_sse_events(off_topic.text)[0][1]
        assert off_meta["citations"] == []
        assert off_meta["agent_trace"]["verification"]["status"] == "no_retrieval"
        off_turns = fake_llm.recorded_calls[-1]["messages"]
        assert isinstance(off_turns, list)
        assert not any("Retrieved Knowledge Base Context" in turn.content for turn in off_turns)

        # 2. Directly relevant question MUST still retrieve and cite invoice-onujh8
        on_topic = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={
                "message": "What is the total amount due on invoice-onujh8?",
                "use_documents": True,
                "use_memory": False,
                "use_live_apis": False,
            },
        )
        assert on_topic.status_code == 200
        on_meta = _parse_sse_events(on_topic.text)[0][1]
        assert len(on_meta["citations"]) == 1
        assert on_meta["citations"][0]["title"] == "invoice-onujh8.txt"
        assert on_meta["agent_trace"]["verification"]["status"] == "verified"

        # 3. Broad summary request MUST still summarize uploaded document cleanly
        summary_req = local_client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={
                "message": "Summarize my uploaded document",
                "use_documents": True,
                "use_memory": False,
                "use_live_apis": False,
            },
        )
        assert summary_req.status_code == 200
        summary_meta = _parse_sse_events(summary_req.text)[0][1]
        assert len(summary_meta["citations"]) == 1
        assert summary_meta["citations"][0]["title"] == "invoice-onujh8.txt"

    asyncio.run(registry.aclose())
