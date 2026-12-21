"""Shared pytest fixtures for backend API and database tests."""

import asyncio
import hashlib
import math
import re
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.db.models  # noqa: F401
from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.db.base import Base
from app.db.session import DatabaseManager
from app.main import create_app
from app.schemas.chat import LLMModelInfo, LLMModelsResponse
from app.services.embedding_provider import EmbedHealthStatus
from app.services.llm_provider import ChatTurn, LlmHealthStatus, StreamChunk

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class FakeLLMProvider:
    """Deterministic in-memory LLMProvider for unit and integration tests."""

    def __init__(
        self,
        *,
        chunks: list[str] | None = None,
        token_count: int = 18,
        fail_with: Exception | None = None,
        plan_response: str | None = None,
    ) -> None:
        self.chunks = chunks or ["Hello ", "from ", "Nexus AI."]
        self.token_count = token_count
        self.fail_with = fail_with
        self.plan_response = plan_response
        self.recorded_calls: list[dict[str, object]] = []
        self.recorded_completions: list[dict[str, object]] = []

    async def check_health(self) -> tuple[LlmHealthStatus, str]:
        if self.fail_with is not None:
            return ("error", "Ollama test failure")
        return ("ready", "Ollama connected (1 model(s): gemma3:1B)")

    async def list_models(self) -> LLMModelsResponse:
        return LLMModelsResponse(
            base_url="http://localhost:11434",
            default_model="gemma3:1B",
            reachable=self.fail_with is None,
            error="unreachable" if self.fail_with else None,
            models=[
                LLMModelInfo(
                    name="gemma3:1B",
                    size_bytes=806_067_407,
                    parameter_size="999.89M",
                    quantization_level="Q4_K_M",
                    family="gemma3",
                )
            ],
        )

    async def stream_chat(
        self,
        *,
        messages: list[ChatTurn],
        model: str,
        temperature: float,
    ) -> AsyncIterator[StreamChunk]:
        self.recorded_calls.append(
            {"messages": messages, "model": model, "temperature": temperature}
        )
        if self.fail_with is not None:
            raise self.fail_with
        for idx, text in enumerate(self.chunks):
            is_last = idx == len(self.chunks) - 1
            yield StreamChunk(
                content=text,
                token_count=self.token_count if is_last else None,
            )

    async def complete_chat(
        self,
        *,
        messages: list[ChatTurn],
        model: str,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        self.recorded_completions.append(
            {
                "messages": messages,
                "model": model,
                "temperature": temperature,
                "json_mode": json_mode,
            }
        )
        if self.fail_with is not None:
            raise self.fail_with
        if self.plan_response is not None:
            return self.plan_response
        return "{}"


class FakeEmbeddingProvider:
    """Deterministic feature-hashed embedding provider for semantic search tests."""

    def __init__(
        self,
        *,
        dimensions: int = 768,
        fail_with: Exception | None = None,
    ) -> None:
        self._dimensions = dimensions
        self.fail_with = fail_with

    @property
    def model_name(self) -> str:
        return "nomic-embed-text"

    def _embed_text(self, text: str) -> list[float]:
        vec = [0.0] * self._dimensions
        tokens = _TOKEN_RE.findall(text.lower())
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            slot = int.from_bytes(digest[:4], "big") % self._dimensions
            vec[slot] += 1.0
        norm = math.sqrt(sum(val * val for val in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [val / norm for val in vec]

    async def check_health(self) -> tuple[EmbedHealthStatus, str]:
        if self.fail_with is not None:
            return ("error", "Embedding test failure")
        return ("ready", "Embedding model 'nomic-embed-text' ready")

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if self.fail_with is not None:
            raise self.fail_with
        return [self._embed_text(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        if self.fail_with is not None:
            raise self.fail_with
        return self._embed_text(text)


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Provide deterministic test configuration backed by an isolated SQLite test DB."""
    db_file = tmp_path / "test_nexus.db"
    return Settings(
        app_name="Nexus AI Test",
        app_version="0.4.0-test",
        environment="development",
        debug=False,
        log_level="INFO",
        log_format="json",
        api_v1_prefix="/api/v1",
        cors_origins=["http://localhost:5173"],
        database_url=f"sqlite+aiosqlite:///{db_file}",
        jwt_secret_key="test-jwt-secret-key-for-unit-tests-only-32bytes",
        jwt_access_token_expire_minutes=60,
        ollama_base_url="http://localhost:11434",
        ollama_chat_model="gemma3:1B",
        ollama_embed_model="nomic-embed-text",
        rag_min_score=0.05,
    )


@pytest.fixture()
def db_manager(test_settings: Settings) -> Iterator[DatabaseManager]:
    """Create a fresh DatabaseManager with schema initialized for each test."""
    manager = DatabaseManager(test_settings)
    assert manager.engine is not None

    async def _init_schema() -> None:
        assert manager.engine is not None
        async with manager.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def _dispose() -> None:
        await manager.dispose()

    asyncio.run(_init_schema())
    try:
        yield manager
    finally:
        asyncio.run(_dispose())


@pytest.fixture()
def fake_llm() -> FakeLLMProvider:
    """Provide a deterministic FakeLLMProvider instance per test."""
    return FakeLLMProvider()


@pytest.fixture()
def fake_embeddings() -> FakeEmbeddingProvider:
    """Provide a deterministic FakeEmbeddingProvider instance per test."""
    return FakeEmbeddingProvider()


@pytest.fixture()
def app(
    test_settings: Settings,
    db_manager: DatabaseManager,
    fake_llm: FakeLLMProvider,
    fake_embeddings: FakeEmbeddingProvider,
) -> FastAPI:
    """Create a fresh FastAPI app configured with test settings, DB, LLM, and embeddings."""
    return create_app(
        settings=test_settings,
        db_manager=db_manager,
        llm_provider=fake_llm,
        embedding_provider=fake_embeddings,
    )


@pytest.fixture()
def client(app: FastAPI) -> Iterator[TestClient]:
    """Provide a FastAPI TestClient with lifespan hooks executed."""
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def register_and_get_headers(
    client: TestClient,
    *,
    email: str = "alice@acme.ai",
    password: str = "SuperSecret123!",
    full_name: str = "Alice Builder",
    organization_name: str = "Acme AI",
) -> tuple[dict[str, str], dict[str, object]]:
    """Register a user via API and return `(auth_headers, token_payload)`."""
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "organization_name": organization_name,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data


def make_failing_llm() -> FakeLLMProvider:
    """Helper to build a FakeLLMProvider that raises ServiceUnavailableError."""
    return FakeLLMProvider(fail_with=ServiceUnavailableError("Ollama runtime unreachable"))
