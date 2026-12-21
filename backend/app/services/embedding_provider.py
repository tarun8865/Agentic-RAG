"""Embedding provider abstraction and Ollama embedding implementation."""

import logging
from typing import Literal, Protocol

import httpx
from langchain_ollama import OllamaEmbeddings
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ServiceUnavailableError
from app.schemas.chat import OllamaTagsResponse

logger = logging.getLogger(__name__)

EmbedHealthStatus = Literal["ready", "not_configured", "error"]


class EmbeddingProvider(Protocol):
    """Protocol decoupling vector ingestion/search from concrete embedding backends."""

    @property
    def model_name(self) -> str: ...

    async def check_health(self) -> tuple[EmbedHealthStatus, str]: ...

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


def _model_matches(installed_name: str, configured_name: str) -> bool:
    if installed_name == configured_name:
        return True
    return (
        ":" not in configured_name and installed_name.split(":", maxsplit=1)[0] == configured_name
    )


class OllamaEmbeddingProvider:
    """Generates document and query embeddings using Ollama via langchain-ollama."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def model_name(self) -> str:
        return self._settings.ollama_embed_model

    def _validate_vector(self, vector: list[float]) -> list[float]:
        expected = self._settings.embedding_dimensions
        if len(vector) != expected:
            raise ServiceUnavailableError(
                f"Embedding dimension mismatch: expected {expected}, got {len(vector)} "
                f"from model '{self.model_name}'."
            )
        return [float(val) for val in vector]

    def _map_exception(self, exc: Exception) -> ServiceUnavailableError | BadRequestError:
        detail = str(exc)
        lowered = detail.lower()
        if "not found" in lowered and "model" in lowered:
            return BadRequestError(
                f"Embedding model '{self.model_name}' is not installed. "
                f"Run `ollama pull {self.model_name}`."
            )
        if isinstance(exc, (httpx.ConnectError, httpx.TimeoutException)) or (
            "connection" in lowered or "refused" in lowered or "connect" in lowered
        ):
            return ServiceUnavailableError(
                f"Ollama embedding service unreachable at {self._settings.ollama_base_url}"
            )
        logger.exception(
            "Embedding generation failed for model=%s",
            self.model_name,
            exc_info=exc,
        )
        return ServiceUnavailableError(
            f"Embedding generation failed: {detail or type(exc).__name__}"
        )

    async def check_health(self) -> tuple[EmbedHealthStatus, str]:
        """Check whether Ollama is reachable and the configured embedding model exists."""
        if not self._settings.ollama_base_url or not self.model_name:
            return ("not_configured", "Ollama embedding model is not configured")

        url = f"{self._settings.ollama_base_url}/api/tags"
        timeout = min(self._settings.ollama_timeout_seconds, 10.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(url)
                response.raise_for_status()
                tags = OllamaTagsResponse.model_validate(response.json())
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError, ValidationError):
            return (
                "error",
                f"Ollama embedding runtime unreachable at {self._settings.ollama_base_url}",
            )

        if any(_model_matches(model.name, self.model_name) for model in tags.models):
            return ("ready", f"Embedding model '{self.model_name}' ready")
        return (
            "error",
            f"Embedding model '{self.model_name}' not pulled; run `ollama pull {self.model_name}`",
        )

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document chunk texts."""
        if not texts:
            return []
        if not self._settings.ollama_base_url:
            raise ServiceUnavailableError("OLLAMA_BASE_URL is not configured")

        client = OllamaEmbeddings(
            base_url=self._settings.ollama_base_url,
            model=self.model_name,
            client_kwargs={"timeout": self._settings.ollama_timeout_seconds},
        )
        try:
            vectors = await client.aembed_documents(texts)
        except Exception as exc:
            raise self._map_exception(exc) from exc

        if len(vectors) != len(texts):
            raise ServiceUnavailableError("Embedding response count mismatch")
        return [self._validate_vector(vec) for vec in vectors]

    async def embed_query(self, text: str) -> list[float]:
        """Embed a single retrieval query string."""
        if not self._settings.ollama_base_url:
            raise ServiceUnavailableError("OLLAMA_BASE_URL is not configured")

        client = OllamaEmbeddings(
            base_url=self._settings.ollama_base_url,
            model=self.model_name,
            client_kwargs={"timeout": self._settings.ollama_timeout_seconds},
        )
        try:
            vector = await client.aembed_query(text)
        except Exception as exc:
            raise self._map_exception(exc) from exc
        return self._validate_vector(vector)
